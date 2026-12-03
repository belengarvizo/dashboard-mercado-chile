"""Paso del cron: publica el informe semanal los domingos a las 10:00 de Santiago. APAGADO hasta que la propietaria lo active.

ACTIVACIÓN (todo con autorización, en este orden)
    1. Crear la tabla: python scripts/crear_tabla_informes_semanales.py --crear
    2. Variable del servicio del cron: FRI_INFORME_SEMANAL_AUTOMATICO=si
    3. Expresión del cron: «0 13,14 * * *» (antes «0 14 * * *»). Railway usa UTC y una sola expresión; las 10:00 de Santiago son
       las 13:00 UTC en horario de verano y las 14:00 UTC en horario de invierno. El disparo de las 13:00 UTC SOLO corre este paso
       (y sale en segundos si no toca); el de las 14:00 UTC sigue haciendo la actualización diaria de siempre.
Sin el paso 2, el cron hace exactamente lo de hoy.

CUÁNDO PUBLICA: domingo en Santiago, desde las 10:00 (zoneinfo America/Santiago, con los cambios de horario de Chile) y solo si
la semana aún no tiene edición. En verano publica el disparo de las 13:00 UTC (10:00) y el de las 14:00 UTC ve que ya existe; en
invierno el de las 13:00 UTC (09:00) no hace nada y publica el de las 14:00 UTC (10:00). Si el primero falla, el segundo reintenta
(en verano, a las 11:00). Fuera del domingo no publica: una semana sin edición se publica a mano (scripts/generar_informe_semanal.py).
DUPLICADOS: se comprueba antes y la base lo impide igual (clave única semana + versión).
DATOS, según su naturaleza (no por antigüedad a secas):
    - Dólar observado (dato de mercado de días hábiles): debe haber uno en los últimos DIAS_HABILES_MAX días hábiles antes del corte;
      eso cubre fines de semana y feriados. Si no, la descarga diaria falló y la edición sería engañosa: no se publica.
    - TPM (tasa vigente hasta que el Banco Central la cambie): basta con que exista; un último cambio antiguo no la invalida.
    - Series mensuales (IPC, Imacec, empleo): no bloquean; la edición muestra el mes de cada dato.
FECHAS: cada cifra lleva la fecha que le da su fuente (observación; en el dólar observado, la de publicación del BCCh, que resume
las operaciones del día hábil anterior). La edición usa lo disponible en la base al generarla, sin datos posteriores al corte, y
guarda la fecha de corte y la de publicación.
FALLAS: no se escribe nada; las ediciones anteriores quedan intactas y el error va a errores_actualizacion (fuente
«informe_semanal»), igual que los demás pasos del cron."""
from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd

import reloj

VARIABLE = "FRI_INFORME_SEMANAL_AUTOMATICO"
FUENTE = "informe_semanal"
HORA = 10
DIAS_HABILES_MAX = 5
HORA_UTC_SOLO_SEMANAL = 13


class DatosInsuficientes(RuntimeError):
    pass


def automatico() -> bool:
    return os.environ.get(VARIABLE, "").strip().lower() == "si"


def es_disparo_solo_semanal(ahora_utc: datetime) -> bool:
    """El disparo de las 13:00 UTC existe solo para cubrir el domingo 10:00 en horario de verano. NUNCA corre la actualización diaria
    (ni el Brief), esté o no activado el informe: así cambiar la expresión del cron no duplica nada, en cualquier orden."""
    return ahora_utc.hour == HORA_UTC_SOLO_SEMANAL


def toca_publicar(ahora_santiago: datetime) -> bool:
    return ahora_santiago.weekday() == 6 and ahora_santiago.hour >= HORA


def faltantes(macro: pd.DataFrame, corte) -> list[str]:
    """Motivos por los que la edición no se publica (lista vacía = se publica)."""
    from catalogo_fx import NOMBRE_TASA_CHILE, NOMBRE_TIPO_DE_CAMBIO_OBSERVADO
    corte = pd.Timestamp(corte).normalize()
    fechas = lambda n: pd.to_datetime(macro.loc[macro["nombre"] == n, "fecha"])[lambda f: f <= corte]  # noqa: E731
    salida = []
    obs = fechas(NOMBRE_TIPO_DE_CAMBIO_OBSERVADO)
    if obs.empty:
        salida.append(f"{NOMBRE_TIPO_DE_CAMBIO_OBSERVADO}: sin datos")
    else:
        habiles = len(pd.bdate_range(obs.max(), corte)) - 1          # días hábiles entre el último dato y el corte
        if habiles > DIAS_HABILES_MAX:
            salida.append(f"{NOMBRE_TIPO_DE_CAMBIO_OBSERVADO}: último dato del {obs.max():%d-%m-%Y}, {habiles} días hábiles antes del corte")
    if fechas(NOMBRE_TASA_CHILE).empty:
        salida.append(f"{NOMBRE_TASA_CHILE}: sin datos")
    return salida


def _registrar(e: BaseException) -> None:
    """Best-effort, como en generar_brief: si el registro falla, no tapa el error real."""
    try:
        from models import ErrorActualizacion, get_session
        s = get_session()
        try:
            s.add(ErrorActualizacion(fuente=FUENTE, ocurrido_en=datetime.now(), categoria="otro", tipo_excepcion=type(e).__name__, mensaje=str(e)[:4000]))
            s.commit()
        finally:
            s.close()
    except Exception as x:  # noqa: BLE001
        print(f"  (no se pudo registrar el error en errores_actualizacion: {x})")


def publicar_semanal(ahora_santiago: datetime | None = None, cargar=None) -> str:
    """Publica la edición de la semana si corresponde. Devuelve qué hizo. Si falla, registra el error y lo relanza."""
    import archivo_semanal
    import informe_semanal
    ahora = ahora_santiago or reloj.ahora_santiago()
    if not toca_publicar(ahora):
        return f"no corresponde: {ahora:%A %H:%M} en Santiago (se publica el domingo desde las {HORA}:00)"
    lunes = informe_semanal.ag.lunes_de(ahora.date())
    if archivo_semanal.existe_semana(lunes.isoformat()):
        return f"la semana del {lunes:%d-%m-%Y} ya tiene edición: no se duplica"
    try:
        if cargar is None:
            from scripts.generar_informe_semanal import cargar
        macro, precios, briefs = cargar()
        corte = ahora.date().isoformat()
        falta = faltantes(macro, corte)
        if falta:
            raise DatosInsuficientes(f"{'; '.join(falta)}. No se publica una edición incompleta")
        ed = informe_semanal.construir(macro, precios, briefs, corte, prueba=False)
        datos = informe_semanal.pdf(ed)
        e = archivo_semanal.publicar(datos, ed.lunes.isoformat(), ed.domingo.isoformat(), corte, "Informe semanal de mercados",
                                     ed.resumen, informe_semanal.paginas(datos), False)
        return f"publicada {e.id} ({e.paginas} páginas, {len(datos) / 1e3:.0f} KB, SHA-256 {e.sha256[:12]}…)"
    except FileExistsError as x:       # otro disparo la publicó entre la comprobación y la escritura
        return str(x)
    except Exception as x:
        traceback.print_exc()
        _registrar(x)
        raise


if __name__ == "__main__":
    print(publicar_semanal())
