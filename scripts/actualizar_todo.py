"""
Corre las cuatro actualizaciones diarias (series del BCCh, precios de
acciones del IPSA, titulares de noticias, y el resumen diario generado
por IA) en un solo paso. Pensado para usarse como único comando del cron
job de Railway.

Cada paso corre en su propio try/except: si uno falla, los siguientes
igual se intentan (ej. si noticias falla, el brief se genera igual con
los titulares que ya había en la base, en vez de no generarse). Al final
se imprime un resumen con el estado de cada paso.

Código de salida (lo que Railway pinta verde/rojo):
  - Falla un paso CRÍTICO (noticias, BCCh, acciones) -> exit 1. Datos
    desactualizados rompen el dashboard: hay que ir a mirar.
  - Falla solo un paso NO crítico (el brief): normalmente exit 0 (Railway
    verde) + línea "CORRIDA PARCIAL" + el detalle queda en la tabla
    errores_actualizacion. El dashboard muestra el brief del día anterior,
    que es cosmético. PERO si ese mismo paso (`fuente`) acumula fallas en
    más de MAX_FALLAS_NO_CRITICAS_TOLERADAS corridas dentro de
    HORAS_VENTANA_RACHA, se escala a exit 1 -> Railway se pone rojo cuando
    el problema deja de ser un bache puntual y se vuelve recurrente (para
    que no quede invisible detrás de un semáforo siempre verde).

Orden: noticias y brief van PRIMERO, antes de los pulls de series del BCCh
y precios de acciones. Esos dos pulls bajan la historia completa de cada
serie/ticker en cada corrida y pueden tardar >30 min y ser matados por el
límite de ejecución del contenedor (pasó el 2026-09-02) — poniéndolos al
final, un kill del pull de acciones ya no se lleva por delante los
titulares ni el resumen. El costo: el brief se arma con los indicadores de
la corrida anterior (~1 día de atraso) en vez de los del mismo día; para
un brief premercado de las 10:00 eso es aceptable (aún no hay cierre de
hoy) y los titulares sí quedan frescos. Revisar este orden cuando los
pulls pasen a ser incrementales y una corrida vuelva a durar pocos
minutos.
"""

import os
import sys
import time
import threading
import traceback
from collections import namedtuple
from datetime import datetime, timedelta, timezone

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

from models import get_session, ErrorActualizacion
from scripts.actualizar_bcch import actualizar_todas_las_series
from scripts.actualizar_acciones import actualizar_todas_las_acciones
from scripts.actualizar_noticias import actualizar_todas_las_noticias
from scripts.generar_brief import generar_brief_diario
from scripts import publicar_informe_semanal as semanal
from scripts.actualizar_cmf import actualizar_estadisticas_cmf
from scripts.actualizar_cochilco import actualizar as actualizar_cochilco
import politica_fuentes as pf  # M-Y1

# `fuente` es la clave que el paso usa al registrar en errores_actualizacion
# (solo generar_brief lo hace hoy; si se agrega otro paso no crítico, debe
# registrar sus fallas ahí para que la racha lo cuente).
Paso = namedtuple("Paso", "nombre funcion critico fuente")
Resultado = namedtuple("Resultado", "paso ok error")

PASOS = [
    Paso("Titulares de noticias", actualizar_todas_las_noticias, True, "noticias"),
    Paso("Resumen diario (IA)", generar_brief_diario, False, "brief"),
    Paso("Series del BCCh", actualizar_todas_las_series, True, "bcch"),
    Paso("Acciones del IPSA", actualizar_todas_las_acciones, True, "yfinance"),
    Paso("Estadísticas bancarias (CMF)", actualizar_estadisticas_cmf, False, "cmf"),   # FRI 2.0 · Banca; no crítico
    Paso("Producción de cobre (Cochilco, lunes)", actualizar_cochilco, False, "cochilco"),   # 10-12-2026; no crítico y semanal
]
# Informe semanal: solo con FRI_INFORME_SEMANAL_AUTOMATICO=si (apagado por defecto). Va PRIMERO para publicar a las 10:00 de
# Santiago y no después de la descarga diaria, que puede tardar más de una hora. Es no crítico y por sí solo no hace nada fuera del
# domingo desde las 10:00, ni si la semana ya tiene edición (ver scripts/publicar_informe_semanal.py).
PASO_SEMANAL = Paso("Informe semanal (domingo 10:00)", semanal.publicar_semanal, False, semanal.FUENTE)
if semanal.automatico():
    PASOS = [PASO_SEMANAL] + PASOS
# M-Y1: sin FRI_YAHOO_AUTORIZADO=si, el paso de Yahoo no corre (ni cuenta como falla).
if not pf.yahoo_autorizado():
    print(f"[M-Y1] {pf.VARIABLE} no está en «si»: se omite la descarga de Yahoo Finance.")
    PASOS = [p for p in PASOS if p.fuente != "yfinance"]

# Límite de pared por paso: si una llamada de red futura queda colgada sin
# lanzar excepción (pasó con el fetch RSS de actualizar_noticias.py, que dejó
# el cron "Running" 7+ horas en producción sosteniendo abierta una sesión de
# BD), este watchdog corta el paso igual y la corrida sigue con el resto en
# vez de quedar zombie indefinidamente. BCCh y acciones bajan la serie
# histórica completa y ya se sabe que pueden tardar >30 min (ver el
# comentario del módulo); noticias y el brief son fetches puntuales.
LIMITE_SEGUNDOS_POR_FUENTE = {
    "noticias": 10 * 60,
    # 10 min y no 5: el paso hace dos llamadas a Gemini (brief + traducción
    # bilingüe) y cada una puede tener que dormir lo que pide la API cuando
    # pega contra el límite de 5 peticiones por minuto del plan gratuito (ver
    # PRESUPUESTO_TOTAL_ESPERAS_SEGUNDOS en generar_brief.py: hasta 150s de
    # espera por llamada). Con el tope anterior de 5 min, honrar esas esperas
    # habría hecho que el watchdog matara el paso justo cuando estaba por
    # tener éxito.
    "brief": 10 * 60,
    "informe_semanal": 5 * 60,
    "cochilco": 5 * 60,
    "cmf": 10 * 60,
    "cochilco": 5 * 60,
    "bcch": 45 * 60,
    "yfinance": 45 * 60,
}
LIMITE_SEGUNDOS_DEFAULT = 15 * 60


def _correr_con_limite(func, segundos):
    """Corre func() en un hilo daemon con timeout de pared. Si no termina a
    tiempo, lanza TimeoutError y el paso se registra como fallido. El hilo
    colgado NO se puede matar (Python no lo permite) pero, al ser daemon, no
    bloquea la salida del proceso cuando actualizar_todo() termina -- muere
    con el proceso en vez de dejarlo "Running" para siempre."""
    resultado: dict = {}

    def _wrapper():
        try:
            resultado["valor"] = func()
        except BaseException as e:
            resultado["error"] = e

    hilo = threading.Thread(target=_wrapper, daemon=True)
    hilo.start()
    hilo.join(timeout=segundos)
    if hilo.is_alive():
        raise TimeoutError(
            f"no terminó en {segundos}s (se abandona el hilo colgado y se sigue con el próximo paso)"
        )
    if "error" in resultado:
        raise resultado["error"]
    return resultado.get("valor")

# Ventana para contar la racha de fallas de un paso no crítico. El cron
# corre 1 vez al día (14:00 UTC), así que ~40h cubre "hoy y ayer".
HORAS_VENTANA_RACHA = 40
# Cuántas fallas consecutivas de un paso no crítico se toleran como exit 0.
# 1 = un bache puntual pasa; a la 2ª falla dentro de la ventana, exit 1.
MAX_FALLAS_NO_CRITICAS_TOLERADAS = 1


def _racha_de_fallas(fuente: str) -> int:
    """Cuántas filas tiene `fuente` en errores_actualizacion en las últimas
    HORAS_VENTANA_RACHA horas — incluye la falla de esta corrida, que el paso
    ya registró antes de re-lanzar. Best-effort: si la consulta falla,
    devuelve 0 (no escala) para no poner rojo el semáforo por un problema de
    lectura."""
    try:
        s = get_session()
        try:
            corte = datetime.now() - timedelta(hours=HORAS_VENTANA_RACHA)
            return (
                s.query(ErrorActualizacion)
                .filter(
                    ErrorActualizacion.fuente == fuente,
                    ErrorActualizacion.ocurrido_en >= corte,
                )
                .count()
            )
        finally:
            s.close()
    except Exception as e:
        print(f"  (no se pudo consultar la racha de fallas de '{fuente}': {e})")
        return 0


def _decidir_exit_code(resultados, racha_por_fuente: dict) -> tuple[int, list[str]]:
    """Función pura (para poder testearla sin BD): dado el resultado de cada
    paso y la racha de fallas por fuente, devuelve (exit_code, mensajes)."""
    mensajes = []
    if any(not r.ok and r.paso.critico for r in resultados):
        mensajes.append("Al menos un paso CRÍTICO falló - la corrida se marca como fallida.")
        return 1, mensajes

    exit_code = 0
    for r in resultados:
        if r.ok or r.paso.critico:
            continue
        racha = racha_por_fuente.get(r.paso.fuente, 0)
        if racha > MAX_FALLAS_NO_CRITICAS_TOLERADAS:
            mensajes.append(
                f"'{r.paso.nombre}' (no crítico) lleva {racha} fallas en {HORAS_VENTANA_RACHA}h "
                "- ya no es un bache puntual, se escala a fallo."
            )
            exit_code = 1
        else:
            mensajes.append(
                f"CORRIDA PARCIAL: '{r.paso.nombre}' (no crítico) falló, pero es un bache "
                f"puntual ({racha} falla(s) en {HORAS_VENTANA_RACHA}h). Detalle en "
                f"errores_actualizacion (fuente='{r.paso.fuente}')."
            )
    return exit_code, mensajes


def pasos_para(ahora_utc: datetime) -> list:
    """Qué pasos corre este disparo. El de las 13:00 UTC nunca corre la actualización diaria ni el Brief; el informe, solo si está activado."""
    if semanal.es_disparo_solo_semanal(ahora_utc):
        return [PASO_SEMANAL] if semanal.automatico() else []
    return PASOS


def clasificar_error_conexion(exc: Exception) -> str:
    """Motivo de una falla de conexión a PostgreSQL SIN datos sensibles (nunca imprime la URL, el usuario ni la contraseña)."""
    texto = str(exc).lower()
    if "password authentication failed" in texto or "authentication" in texto:
        return "autenticación rechazada (¿DATABASE_URL del servicio desactualizada tras la rotación de la contraseña?)"
    if "could not translate host name" in texto or "name or service not known" in texto or "nodename" in texto:
        return "nombre de host no resuelto (DNS o host de la base incorrecto)"
    if "timeout" in texto or "timed out" in texto:
        return "tiempo de espera agotado al conectar (red o proxy de la base)"
    if "connection refused" in texto:
        return "conexión rechazada (base detenida o puerto incorrecto)"
    if "does not exist" in texto:
        return "la base o el usuario no existen"
    return f"{type(exc).__name__} (sin detalle: el mensaje puede contener datos de conexión)"


def verificar_base() -> None:
    """Verificación previa (incidente del 08-12-2026): si la base no responde, el cron falla en segundos con un motivo claro, en
    vez de que cada paso reintente cientos de escrituras hasta agotar su límite de 45 minutos."""
    from sqlalchemy import text

    from models import get_engine
    ultimo = None
    for espera in (0, 5, 15):
        time.sleep(espera)
        try:
            with get_engine().connect() as c:
                c.execute(text("SELECT 1"))
            print("Verificación previa: la base de datos responde.")
            return
        except Exception as e:  # noqa: BLE001
            ultimo = e
    motivo = clasificar_error_conexion(ultimo)
    print(f"Verificación previa FALLIDA: no hay conexión con PostgreSQL ({motivo}). No se ejecuta ningún paso.")
    sys.exit(1)


def actualizar_todo():
    verificar_base()
    resultados = []
    pasos = pasos_para(datetime.now(timezone.utc))
    if pasos is not PASOS:
        print("Disparo de las 13:00 UTC: " + ("solo el informe semanal." if pasos else "informe semanal apagado; nada que hacer.")
              + " La actualización diaria es a las 14:00 UTC.")

    for paso in pasos:
        print(f"\n== Actualizando {paso.nombre.lower()} ==")
        limite = LIMITE_SEGUNDOS_POR_FUENTE.get(paso.fuente, LIMITE_SEGUNDOS_DEFAULT)
        try:
            _correr_con_limite(paso.funcion, limite)
            resultados.append(Resultado(paso, True, None))
        except Exception as e:
            print(f"ERROR en '{paso.nombre}': {e}")
            traceback.print_exc()
            resultados.append(Resultado(paso, False, str(e)))

    print("\n== Resumen de la corrida ==")
    for r in resultados:
        print(f"  {'OK   ' if r.ok else 'FALLO'} {r.paso.nombre}" + ("" if r.ok else f": {r.error}"))

    racha_por_fuente = {
        r.paso.fuente: _racha_de_fallas(r.paso.fuente)
        for r in resultados if not r.ok and not r.paso.critico
    }
    exit_code, mensajes = _decidir_exit_code(resultados, racha_por_fuente)
    for m in mensajes:
        print(f"\n{m}")

    if exit_code != 0:
        sys.exit(exit_code)
    if not any(not r.ok for r in resultados):
        print("\nTodos los pasos se completaron correctamente.")


if __name__ == "__main__":
    actualizar_todo()
