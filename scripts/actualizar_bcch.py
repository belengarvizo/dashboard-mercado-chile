"""
Descarga las series macro del Banco Central de Chile (y de Yahoo Finance y
FRED, para los datos de EEUU que el BCCh no publica) y las guarda en la BD.
Este script lo corre el cron job de Railway una vez al día.

Requiere las variables de entorno:
  BCCH_TOKEN   -> API key/token gratuito de la API del BCCh (autenticación REST)
  DATABASE_URL -> conexión a PostgreSQL (la da Railway)

Estrategia de descarga (mismo motivo que actualizar_acciones.py: que una
corrida diaria no vuelva a pasarse de 30 min y ser matada por el límite
del contenedor):

  Fase 1 — incremental: para todas las series se baja solo una ventana
  reciente (DIAS_VENTANA_INCREMENTAL según la frecuencia). guardar_
  observaciones ya hace UPDATE de los valores que cambiaron, así que las
  revisiones (IPC/IMACEC/UNRATE se revisan hasta ~3 meses hacia atrás) se
  corrigen igual dentro de esa ventana.

  Fase 2 — re-sync de historia completa: baja desde el inicio real de cada
  serie, pero solo una porción del total por corrida, empezando en un
  offset rotativo por fecha e iterando circular hasta agotar PRESUPUESTO_
  REFRESH_SEG. Cada serie se re-sincroniza por completo cada pocos días
  sin que ninguna corrida baje las ~31 series enteras de una. Un corte por
  presupuesto o un SIGKILL no pierde nada (commit por serie).

  --full fuerza el re-sync completo de todas las series (uso manual).

Las series del BCCh no tienen splits (son tasas, índices y tipo de cambio),
así que acá no hay detector de reajuste como en actualizar_acciones.py.
"""

import os
import sys
import time
from datetime import datetime, date, timedelta

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

# En un dev local en Windows la consola es cp1252 y un print con un carácter
# no-latino aborta el script; con errors="replace" degrada a "?" en vez de
# tirar UnicodeEncodeError. En el cron (Linux, UTF-8) es un no-op.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

import requests
import yfinance as yf
from models import get_session, SerieMacro, MetadataActualizacion
from retry_utils import con_reintentos_db

# El codigo_serie es el identificador que usa el BCCh para cada serie.
# Todos los códigos fueron verificados contra SearchSeries de la propia API.
SERIES_A_DESCARGAR = {
    "F073.TCO.PRE.Z.D": {"nombre": "Tipo de cambio observado", "frecuencia": "diaria"},
    # Unidad de Fomento: encontrada vía SearchSeries (function=SearchSeries
    # no filtra por texto del lado del servidor pese al parámetro "series" --
    # hay que traer el catálogo completo de la frecuencia y filtrar client-
    # side por título) -- verificada con GetSeries antes de agregarla, con
    # el valor del día devuelto coincidiendo con el orden de magnitud real
    # de la UF (~40.870 CLP en 2026).
    "F073.UFF.PRE.Z.D": {"nombre": "Unidad de fomento (UF)", "frecuencia": "diaria"},
    "F022.TPM.TIN.D001.NO.Z.D": {"nombre": "Tasa de política monetaria (TPM)", "frecuencia": "diaria"},
    # El BCCh discontinuó la serie base 2018=100 (G073.IPC.IND.2018.M) en
    # diciembre de 2023 al cambiar de año base; esta es la serie "empalmada"
    # (spliced) que la reemplaza, con historia completa desde 2015 y datos
    # vigentes - encontrada vía SearchSeries al notar que el IPC no se
    # actualizaba en el dashboard.
    "G073.IPC.IND.2023.M": {"nombre": "IPC (índice, empalme base 2023=100)", "frecuencia": "mensual"},
    # Variación a 12 meses del IPC: la cifra de "inflación anual" que
    # normalmente se reporta (distinta del nivel del índice o de su
    # variación mensual, que pueden confundirse con "la inflación").
    "G073.IPC.V12.2023.M": {"nombre": "IPC variación 12 meses (inflación anual, empalme base 2023=100)", "frecuencia": "mensual"},
    "F032.IMC.IND.Z.Z.EP18.Z.Z.0.M": {"nombre": "IMACEC", "frecuencia": "mensual"},
    # Variación a 12 meses del Imacec (mismo problema que el IPC arriba: el
    # nivel del índice por sí solo no sirve para mostrar "cuánto subió/bajó
    # la actividad económica" -- calcular un % entre dos observaciones
    # mensuales consecutivas del índice da un cambio mes a mes sin
    # desestacionalizar, que no es la cifra que se reporta como "el Imacec
    # cayó/subió X%". Encontrada vía SearchSeries; verificada contra el
    # comunicado de prensa del Banco Central: julio 2026 da -1.49% acá vs.
    # -1,5% publicado — descubierta porque el dashboard mostraba -3,29% para
    # julio 2026 (el cambio mes a mes del índice bruto) mientras la prensa
    # reportaba -1,5% interanual.
    "F032.IMC.V12.Z.Z.2018.Z.Z.0.M": {"nombre": "IMACEC variación 12 meses", "frecuencia": "mensual"},
    # El nombre decía "USD/oz troy" pero el valor guardado (~6.5 en 2026) es
    # US$/libra -- confirmado comparando contra el cobre LME (US$/tonelada)
    # y COMEX (centavos/libra) convertidos a la misma unidad, ambos
    # convergiendo en ~6.5-6.6, no en un valor compatible con oz troy.
    "F019.PPB.PRE.100.D": {"nombre": "Precio del cobre (USD/lb)", "frecuencia": "diaria"},
    "F022.SPC.TPR.D090.NO.Z.D": {"nombre": "Swap Promedio Cámara nominal (90 días)", "frecuencia": "diaria"},
    "F022.PDBC.TIN.D014.NO.Z.D": {"nombre": "Tasa libre de riesgo CLP (PDBC 14 días)", "frecuencia": "diaria"},
    "F022.BCLP.TIS.AN10.NO.Z.D": {"nombre": "Bono BCCh en pesos (BCP) a 10 años - tasa mercado secundario", "frecuencia": "diaria"},
    # Tasa real (bonos en UF, indexados a inflación): BCP - BCU al mismo plazo
    # es el diferencial que se usa como aproximación a la compensación por
    # inflación, no la inflación esperada (ver calcular_serie_inflacion_breakeven
    # en app/dashboard.py y diferencial_bcp_bcu.py).
    "F022.BUF.TIS.AN10.UF.Z.D": {"nombre": "Bono BCCh en UF (BCU) a 10 años - tasa mercado secundario", "frecuencia": "diaria"},
    # Resto de la curva chilena en pesos y en UF, para la sección "Renta Fija"
    # (curva real y el diferencial BCP − BCU por plazo). Los códigos salen del
    # mismo catálogo del BCCh que el BCP/BCU a 10 años y se probaron contra la
    # API antes de agregarlos. Quedó fuera el BCU a 20 años (AN20): la API lo
    # devuelve sin observaciones. Son series que transan poco, así que pueden
    # tener días sin dato (el BCP a 2 años, sobre todo).
    "F022.BCLP.TIS.AN02.NO.Z.D": {"nombre": "Bono BCCh en pesos (BCP) a 2 años - tasa mercado secundario", "frecuencia": "diaria"},
    "F022.BCLP.TIS.AN05.NO.Z.D": {"nombre": "Bono BCCh en pesos (BCP) a 5 años - tasa mercado secundario", "frecuencia": "diaria"},
    "F022.BUF.TIS.AN05.UF.Z.D": {"nombre": "Bono BCCh en UF (BCU) a 5 años - tasa mercado secundario", "frecuencia": "diaria"},
    "F022.BUF.TIS.AN30.UF.Z.D": {"nombre": "Bono BCCh en UF (BCU) a 30 años - tasa mercado secundario", "frecuencia": "diaria"},
    "F049.DES.TAS.INE.10.M": {"nombre": "Tasa de desocupación nacional (INE, desestacionalizada)", "frecuencia": "mensual"},
    # Misma tasa de desocupación nacional pero SIN ajuste estacional ("No
    # Ajustada" en el catálogo del BCCh) -- es la cifra que titula la prensa
    # y el Boletín ENE del INE. Encontrada vía SearchSeries (MONTHLY): el
    # código con "INE9" es la serie cruda, el "INE" es la desestacionalizada.
    # Verificada contra el Boletín ENE N°334: trimestre may-jul 2026 da
    # 9.53% acá (-> 9,5% publicado) vs. 9,3% de la desestacionalizada.
    "F049.DES.TAS.INE9.10.M": {"nombre": "Tasa de desocupación nacional (INE, sin ajuste estacional)", "frecuencia": "mensual"},
}

# Expectativas de mercado (EEE y EOF) del BCCh: mismos endpoint y token que las demás series. El catálogo de códigos vive en
# expectativas.py (fuente única, compartida con catalogo_series y el Informe de Perspectivas).
import expectativas as _expectativas  # noqa: E402
SERIES_A_DESCARGAR.update(_expectativas.para_cron())

BCCH_URL = "https://si3.bcentral.cl/SieteRestWS/SieteRestWS.ashx"

# El BCCh no publica la tasa de la Fed ni el bono del Tesoro de EEUU como
# series propias (no existen en su catálogo SearchSeries), así que los bonos
# de EEUU se descargan aparte desde Yahoo Finance.
CODIGO_UST10 = "YF.^TNX"
NOMBRE_UST10 = "Bono del Tesoro de EEUU a 10 años (UST10Y)"

# Yahoo Finance no tiene un índice "^" para el UST 2 años (solo 13 semanas,
# 5, 10 y 30 años). El sustituto verificado es 2YY=F (2-Year Yield Futures,
# CME), que cotiza directamente en rendimiento (no en precio) y tiene ~5
# años de historia con valores económicamente coherentes (0.2% en 2021,
# subiendo con el ciclo de alzas de la Fed hasta ~4% hoy).
CODIGO_UST2 = "YF.2YY=F"
NOMBRE_UST2 = "Bono del Tesoro de EEUU a 2 años (UST2Y, proxy 2YY=F)"

# El BCCh tampoco publica la tasa de política monetaria de EEUU. Se usa la
# Effective Federal Funds Rate (serie "DFF") de FRED (Federal Reserve
# Economic Data), vía su endpoint CSV público que no requiere autenticación.
CODIGO_TPM_EEUU = "FRED.DFF"
NOMBRE_TPM_EEUU = "Tasa de política monetaria de EEUU (Effective Federal Funds Rate)"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
# API oficial de FRED (23-12-2026). El CSV de la página de gráficos es para personas y FRED lo bloquea a ratos (403 del 21-12);
# la API es el canal para programas, con clave gratuita (FRED_API_KEY). Sin clave, FRI sigue usando el CSV como antes.
FRED_API_URL = "https://api.stlouisfed.org/fred/series/observations"


class FredError(RuntimeError):
    """Falla de FRED con un mensaje claro y SIN la URL (la de la API lleva la clave)."""


_FRED_CLAVE_RECHAZADA = False   # si FRED rechaza la clave, el resto de la corrida usa el CSV (se avisa una sola vez)

# Treasury Constant Maturity a 1 año (serie "DGS1" del H.15 de la Reserva
# Federal, publicada en FRED) — la tasa libre de riesgo que pide
# específicamente "Laboratorio Financiero" (distinta de la Effective Federal
# Funds Rate de arriba, que es la tasa de política monetaria, no un
# rendimiento de bonos del Tesoro). Mismo endpoint CSV público sin API key.
CODIGO_TREASURY_1Y = "FRED.DGS1"
NOMBRE_TREASURY_1Y = "Bono del Tesoro de EEUU a 1 año (Treasury Constant Maturity, H.15)"

# Resto de la curva de Treasury Constant Maturity (H.15), para ajustar
# Nelson-Siegel y Svensson en "Laboratorio Financiero" (Pregunta 2:
# Modelos de Estructura de Tasas). DGS1 (1 año) ya se descarga arriba con
# su propio nombre porque además se usa como Rf en otras partes del
# laboratorio; estos 10 plazos son exclusivos de la curva completa.
# Incluye DGS10 aunque ya existe un "UST10Y" (vía Yahoo Finance, ^TNX,
# usado en otras partes del dashboard) a propósito: para ajustar una
# curva bien necesitas que TODOS los puntos vengan de la misma fuente
# (acá, el H.15 real vía FRED) — mezclar un punto de Yahoo con el resto
# de FRED introduciría una inconsistencia metodológica en el ajuste.
SERIES_TREASURY_FRED = {
    "DGS1MO": "1 mes",
    "DGS3MO": "3 meses",
    "DGS6MO": "6 meses",
    "DGS2": "2 años",
    "DGS3": "3 años",
    "DGS5": "5 años",
    "DGS7": "7 años",
    "DGS10": "10 años",
    "DGS20": "20 años",
    "DGS30": "30 años",
}

# Predictores adicionales para el modelo Probit de recesión de EEUU
# ("Modelo de Recesión EEUU" en el dashboard, que extiende recesion.py con
# variables de FRED buscando mejorar la sensibilidad del modelo original,
# que solo usaba g_lag y p_lag). Mismo endpoint CSV público sin API key.
# Ninguna de estas 4 series tiene historia hasta 1962 en FRED (a diferencia
# de g y p del Excel original): UNRATE arranca en 1948, ICSA en 1967,
# BAA10Y en 1986, NFCI en 1971 -- por eso se piden desde 1948 acá (lo más
# atrás que existe cualquiera de ellas) y el merge posterior con el Excel
# recorta cada modelo a la ventana que sus propias variables permiten.
SERIES_RECESION_FRED = {
    "UNRATE": {"nombre": "Tasa de desempleo de EEUU (UNRATE)", "frecuencia": "mensual"},
    "ICSA": {"nombre": "Solicitudes iniciales de seguro de desempleo de EEUU (ICSA)", "frecuencia": "semanal"},
    "BAA10Y": {"nombre": "Spread bonos corporativos Baa vs Treasury 10 años (BAA10Y)", "frecuencia": "diaria"},
    "NFCI": {"nombre": "Índice de condiciones financieras nacionales de Chicago Fed (NFCI)", "frecuencia": "semanal"},
}

# Tasas cortas de OTROS países, para el carry trade de la sección "FX y Carry Trade"
# (el diferencial de tasas entre dos monedas). Mismo endpoint CSV público de FRED.
# Verificadas el 29-10-2026 con una descarga real (existen, son gratis y están al día):
#   - ECBDFR: tasa de la facilidad de depósito del BCE (zona euro), diaria.
#   - IUDSOIA: SONIA, la tasa overnight de Reino Unido, diaria.
#   - IRSTCI01xxM156N: tasa interbancaria de corto plazo de la OCDE, mensual, para Japón,
#     México y Brasil. Es una tasa de mercado muy cercana a la de política, no la de
#     política misma, y llega con ~1 mes de rezago.
# Canadá, Suiza, Australia y Nueva Zelanda NO están: sus series en FRED no existen o
# terminan en 2023-2024, y no se rellenan con otra cosa.
SERIES_TASAS_PAISES_FRED = {
    "ECBDFR": {"nombre": "Tasa de política del BCE, zona euro (facilidad de depósito, ECBDFR)", "frecuencia": "diaria"},
    "IUDSOIA": {"nombre": "Tasa overnight SONIA de Reino Unido (IUDSOIA)", "frecuencia": "diaria"},
    "IRSTCI01JPM156N": {"nombre": "Tasa interbancaria de corto plazo de Japón (OCDE, IRSTCI01JPM156N)", "frecuencia": "mensual"},
    "IRSTCI01MXM156N": {"nombre": "Tasa interbancaria de corto plazo de México (OCDE, IRSTCI01MXM156N)", "frecuencia": "mensual"},
    "IRSTCI01BRM156N": {"nombre": "Tasa interbancaria de corto plazo de Brasil (OCDE, IRSTCI01BRM156N)", "frecuencia": "mensual"},
}


# FRI 2.0 (Internacional): series de FRED verificadas el 03-12-2026 (existen, gratis, CSV público sin clave, al día salvo
# donde se indica). Se excluyen a propósito: SP500 (no se usa), LRHUTTTTEZM156S (desempleo zona euro, sin datos desde 2023) y JPNCPIALLMINMEI (IPC Japón, sin datos desde 2021).
SERIES_FRI2_FRED = {
    "GDPC1": {"nombre": "PIB real de EEUU (GDPC1, miles de millones de USD encadenados de 2017, anualizado)", "frecuencia": "trimestral"},
    "INDPRO": {"nombre": "Producción industrial de EEUU (INDPRO, índice 2017=100)", "frecuencia": "mensual"},
    "CPIAUCSL": {"nombre": "IPC de EEUU (CPIAUCSL, índice 1982-84=100, desestacionalizado)", "frecuencia": "mensual"},
    "PCEPILFE": {"nombre": "Deflactor PCE subyacente de EEUU (PCEPILFE, índice 2017=100)", "frecuencia": "mensual"},
    "PAYEMS": {"nombre": "Empleo no agrícola de EEUU (PAYEMS, miles de personas)", "frecuencia": "mensual"},
    "SOFR": {"nombre": "Tasa SOFR de EEUU (Secured Overnight Financing Rate)", "frecuencia": "diaria"},
    "DFII10": {"nombre": "Rendimiento real del Tesoro de EEUU a 10 años (TIPS, DFII10)", "frecuencia": "diaria"},
    "T10YIE": {"nombre": "Inflación implícita (breakeven) a 10 años de EEUU (T10YIE)", "frecuencia": "diaria"},
    "DTWEXBGS": {"nombre": "Índice amplio del dólar de EEUU (DTWEXBGS, nominal, ene-2006=100)", "frecuencia": "diaria"},
    "CP0000EZ19M086NEST": {"nombre": "IPC armonizado de la zona euro (HICP, CP0000EZ19M086NEST, índice 2025=100)", "frecuencia": "mensual"},
    "CLVMNACSCAB1GQEA19": {"nombre": "PIB real de la zona euro (CLVMNACSCAB1GQEA19, millones de euros encadenados de 2010)", "frecuencia": "trimestral"},
    "IRLTLT01EZM156N": {"nombre": "Rendimiento del bono soberano a 10 años de la zona euro (OCDE, IRLTLT01EZM156N)", "frecuencia": "mensual"},
    "IRLTLT01JPM156N": {"nombre": "Rendimiento del bono soberano a 10 años de Japón (OCDE, IRLTLT01JPM156N)", "frecuencia": "mensual"},
    "LRUNTTTTJPM156S": {"nombre": "Tasa de desempleo de Japón (OCDE, LRUNTTTTJPM156S)", "frecuencia": "mensual"},
    "IRSTCI01CNM156N": {"nombre": "Tasa interbancaria de corto plazo de China (OCDE, IRSTCI01CNM156N)", "frecuencia": "mensual"},
    # Fase G (07-12-2026): la propietaria trata todas las fuentes contempladas como autorizadas. Series NUEVAS, sin empalmes:
    # - OAS de ICE BofA: otra medida que el spread Baa (BAA10Y, Moody's); FRED entrega solo ~3 años de historia (desde dic-2023).
    # - China a 3 meses (OCDE): serie distinta de la interbancaria inmediata IRSTCI01CNM156N (detenida en jun-2025); no la continúa.
    "BAMLC0A0CM": {"nombre": "Spread ajustado por opciones (OAS) de bonos corporativos grado de inversión de EEUU (ICE BofA, BAMLC0A0CM)",
                   "frecuencia": "diaria"},
    "BAMLH0A0HYM2": {"nombre": "Spread ajustado por opciones (OAS) de bonos corporativos de alto rendimiento de EEUU (ICE BofA, BAMLH0A0HYM2)",
                     "frecuencia": "diaria"},
    "IR3TIB01CNM156N": {"nombre": "Tasa interbancaria a 3 meses de China (OCDE, IR3TIB01CNM156N)", "frecuencia": "mensual"},
}


def descargar_serie(codigo_serie: str, first_date: str = "2015-01-01") -> list[dict]:
    """Pide una serie a la API del BCCh y devuelve una lista de {fecha, valor}."""
    token = os.environ["BCCH_TOKEN"]

    params = {
        "token": token,
        "firstdate": first_date,
        "lastdate": date.today().isoformat(),
        "timeseries": codigo_serie,
        "function": "GetSeries",
    }

    try:
        response = requests.get(BCCH_URL, params=params, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        # G5: el mensaje de requests trae la URL con el token (HTTPError «for url: …?token=…», ConnectionError «with url: …»), y
        # actualizar_todo imprime el error y su traza en los registros. Se re-emite sin la URL ni la excepción original.
        estado = getattr(getattr(e, "response", None), "status_code", None)
        raise RuntimeError(f"API del BCCh: {type(e).__name__}{f' (HTTP {estado})' if estado else ''} al pedir {codigo_serie}; "
                           "URL omitida porque lleva la credencial") from None
    data = response.json()

 # La API devuelve la serie en Series.Obs -> lista de {indexDateString, value}
    series = data.get("Series") or {}
    observaciones = series.get("Obs") or []

    if not observaciones:
        print(f"  Respuesta completa de la API para {codigo_serie}:")
        print(f"  {data}")

    resultado = []
    for obs in observaciones:
        try:
            fecha = datetime.strptime(obs["indexDateString"], "%d-%m-%Y").date()
            valor = float(obs["value"])
            # float("NaN") no lanza excepción: el BCCh manda value="NaN" para
            # días sin observación (fines de semana en series diarias), así
            # que hay que descartarlo explícitamente en vez de confiar en el
            # try/except.
            if valor != valor:  # NaN nunca es igual a sí mismo
                continue
            resultado.append({"fecha": fecha, "valor": valor})
        except (ValueError, KeyError, TypeError):
            # Algunos valores vienen vacíos o con formato inválido - los saltamos
            continue

    return resultado


def descargar_serie_yfinance(ticker: str, first_date: str = "2015-01-01") -> list[dict]:
    """Descarga un rendimiento (ya expresado en %, no en precio) vía Yahoo Finance."""
    historico = yf.Ticker(ticker).history(start=first_date)
    resultado = []
    for fecha_idx, fila in historico.iterrows():
        valor = float(fila["Close"])
        # Yahoo Finance a veces devuelve NaN para el día más reciente (ej.
        # sesión de mercado todavía incompleta) - mismo criterio que
        # descargar_serie() para no guardar un "dato" que en realidad no existe.
        if valor != valor:  # NaN nunca es igual a sí mismo
            continue
        resultado.append({"fecha": fecha_idx.date(), "valor": valor})
    return resultado


def _clave_fred() -> str:
    return (os.environ.get("FRED_API_KEY") or "").strip()


def _descargar_fred_api(fred_id: str, first_date: str, clave: str) -> list[dict]:
    try:
        r = requests.get(FRED_API_URL, params={"series_id": fred_id, "api_key": clave, "file_type": "json",
                                               "observation_start": first_date}, timeout=30)
    except requests.RequestException as e:
        raise FredError(f"FRED (API) sin respuesta para {fred_id}: {type(e).__name__}") from None
    if r.status_code != 200:
        try:
            detalle = str(r.json().get("error_message", ""))[:160]
        except ValueError:
            detalle = ""
        detalle = detalle.replace(clave, "***") if clave else detalle
        raise FredError(f"FRED (API) respondió {r.status_code} para {fred_id}" + (f": {detalle}" if detalle else ""))
    resultado = []
    for o in r.json().get("observations", []):
        try:
            resultado.append({"fecha": datetime.strptime(o["date"], "%Y-%m-%d").date(), "valor": float(o["value"])})
        except (KeyError, ValueError):   # FRED usa "." para datos faltantes
            continue
    return resultado


def descargar_serie_fred(fred_id: str, first_date: str = "2015-01-01") -> list[dict]:
    """Descarga una serie de FRED: por la API oficial si existe FRED_API_KEY; si no (o si FRED rechaza la clave), por el CSV
    público de la página de gráficos. En ambos casos pide solo desde `first_date`."""
    global _FRED_CLAVE_RECHAZADA
    clave = _clave_fred()
    if clave and not _FRED_CLAVE_RECHAZADA:
        try:
            return _descargar_fred_api(fred_id, first_date, clave)
        except FredError as e:
            if " 400 " not in f" {e} " and " 401 " not in f" {e} " and " 403 " not in f" {e} ":
                raise
            _FRED_CLAVE_RECHAZADA = True
            print(f"  [!] FRED rechazó la clave de la API ({e}); el resto de esta corrida usa el CSV público. Revisa FRED_API_KEY.")
    try:
        response = requests.get(FRED_URL, params={"id": fred_id, "cosd": first_date}, timeout=30)
    except requests.RequestException as e:
        raise FredError(f"FRED (CSV) sin respuesta para {fred_id}: {type(e).__name__}") from None
    if response.status_code != 200:
        raise FredError(f"FRED (CSV) respondió {response.status_code} para {fred_id}"
                        + (": FRED está bloqueando las descargas automáticas; la API oficial con FRED_API_KEY lo evita"
                           if response.status_code == 403 else ""))

    primera_fecha = datetime.strptime(first_date, "%Y-%m-%d").date()
    resultado = []
    lineas = response.text.splitlines()
    for linea in lineas[1:]:  # la primera línea es el encabezado "observation_date,<id>"
        partes = linea.split(",")
        if len(partes) != 2:
            continue
        fecha_str, valor_str = partes
        try:
            fecha = datetime.strptime(fecha_str, "%Y-%m-%d").date()
            valor = float(valor_str)  # FRED usa "." para datos faltantes -> ValueError, se salta
        except ValueError:
            continue
        if fecha < primera_fecha:
            continue
        resultado.append({"fecha": fecha, "valor": valor})

    return resultado


def _registra_eventos(session) -> bool:
    """¿Existe series_macro_eventos? (se consulta una vez por conexión). Sin la tabla, todo funciona como antes."""
    bind = session.get_bind()
    if not hasattr(bind, "_fri_eventos"):
        from sqlalchemy import inspect
        try:
            bind._fri_eventos = inspect(session.connection()).has_table("series_macro_eventos")   # misma conexión: sin rollback ajeno
        except Exception:  # noqa: BLE001  ante cualquier duda, no registrar (comportamiento anterior)
            bind._fri_eventos = False
    return bind._fri_eventos


def guardar_observaciones(session, codigo: str, nombre: str, frecuencia: str, observaciones: list[dict], notas: dict | None = None):
    """Inserta o actualiza (por fecha+serie) las observaciones de una serie en la BD.

    Trae fecha+valor ya guardados para esa serie en una sola consulta (en vez de
    una consulta por observación), inserta en bloque las fechas nuevas, y solo
    emite un UPDATE cuando el valor realmente cambió respecto a lo guardado
    (los datos históricos casi nunca se revisan, así que en una re-corrida
    normal esto evita miles de idas y vueltas innecesarias a la base de datos).
    """
    if not observaciones:
        return

    existentes = {
        fecha: float(valor)
        for fecha, valor in session.query(SerieMacro.fecha, SerieMacro.valor).filter_by(codigo_serie=codigo)
    }

    nuevas, revisadas = [], []
    for obs in observaciones:
        if obs["fecha"] not in existentes:
            nuevas.append(
                SerieMacro(codigo_serie=codigo, nombre=nombre, fecha=obs["fecha"], valor=obs["valor"], frecuencia=frecuencia)
            )
        elif existentes[obs["fecha"]] != obs["valor"]:
            session.query(SerieMacro).filter_by(codigo_serie=codigo, fecha=obs["fecha"]).update({"valor": obs["valor"]})
            revisadas.append((obs["fecha"], existentes[obs["fecha"]], obs["valor"]))

    if nuevas:
        session.bulk_save_objects(nuevas)
    if (revisadas or notas) and _registra_eventos(session):
        _registrar_eventos(session, codigo, revisadas, notas or {})


def _registrar_eventos(session, codigo: str, revisadas: list, notas: dict) -> None:
    """Revisiones (valor anterior → nuevo) y notas oficiales nuevas de una serie. Una nota igual a la ya guardada no se repite."""
    from models import SerieMacroEvento
    ahora = datetime.now()
    eventos = [SerieMacroEvento(codigo_serie=codigo, fecha=f, tipo="revision", valor_anterior=a, valor_nuevo=n, detectado_en=ahora)
               for f, a, n in revisadas]
    if notas:
        ya = {(f, t) for f, t in session.query(SerieMacroEvento.fecha, SerieMacroEvento.nota)
              .filter_by(codigo_serie=codigo, tipo="nota")}
        for f, texto in notas.items():
            if texto and (f, texto) not in ya:
                eventos.append(SerieMacroEvento(codigo_serie=codigo, fecha=f, tipo="nota", nota=texto, detectado_en=ahora,
                                                condicion="preliminar" if "en revisi" in texto.lower() else None))
    if eventos:
        session.bulk_save_objects(eventos)


# Cuánto hacia atrás baja la fase incremental, por frecuencia de la serie.
# Margen holgado sobre la ventana real de revisiones (IPC/IMACEC/UNRATE se
# revisan hasta ~3 meses; tasas y tipo de cambio no se revisan).
DIAS_VENTANA_INCREMENTAL = {"diaria": 180, "semanal": 300, "mensual": 500}

# Presupuesto de tiempo (segundos) para la fase 2 en una corrida normal.
# Medido: fase 1 (~31 series, ventana reciente) ~10s; fase 2 completa de
# las 31 series ~135s en un día con APIs rápidas. Con este presupuesto un
# día lento se trunca y rota en vez de acumular tiempo.
PRESUPUESTO_REFRESH_SEG = 200

# Tolerancia a fallas de descarga (10-12-2026). El 10-12 un 404 momentáneo de FRED en una serie secundaria (SONIA, IUDSOIA)
# cortó el paso entero y dejó 51 series sin actualizar. Ahora cada descarga se reintenta una vez; si vuelve a fallar se registra
# y se sigue con las demás. El paso se marca fallido solo si falla una serie CENTRAL del BCCh (las de SERIES_A_DESCARGAR: TPM,
# dólar, UF, IPC, Imacec, cobre, BCP/BCU, desocupación…) o si fallan demasiadas a la vez (señal de una caída general).
# Los errores al GUARDAR en la base siguen deteniendo el paso: indican un problema general, no de una serie.
ESPERA_REINTENTO_SEG = 5
MAX_FALLAS_SECUNDARIAS = 10


def es_central(job: dict) -> bool:
    return job["kind"] == "bcch" and job["codigo"] in SERIES_A_DESCARGAR


def _descargar_con_reintento(job: dict, incremental: bool) -> list[dict]:
    try:
        return _descargar_job(job, incremental)
    except Exception as e:  # noqa: BLE001 -- un reintento ante cualquier falla de descarga (red, HTTP, respuesta)
        print(f"  [!] {type(e).__name__} al descargar {job['codigo']}; se reintenta en {ESPERA_REINTENTO_SEG} s.")
        time.sleep(ESPERA_REINTENTO_SEG)
        return _descargar_job(job, incremental)


def _registrar_fallas(session, fallas: list[str]) -> None:
    """Una sola fila en errores_actualizacion con el resumen (best-effort: si falla, no tapa el resultado del paso)."""
    try:
        from models import ErrorActualizacion
        session.add(ErrorActualizacion(fuente="bcch", ocurrido_en=datetime.now(), categoria="transitorio", tipo_excepcion="varias",
                                       mensaje=(f"{len(fallas)} serie(s) secundaria(s) sin actualizar: " + "; ".join(fallas))[:4000]))
        session.commit()
    except Exception:  # noqa: BLE001
        session.rollback()


def _first_date_incremental(frecuencia: str) -> str:
    dias = DIAS_VENTANA_INCREMENTAL.get(frecuencia, 180)
    return (date.today() - timedelta(days=dias)).isoformat()


def _construir_jobs() -> list[dict]:
    """Lista unificada de todas las series a descargar, cada una con su
    fuente (`kind`), su identificador en esa fuente y el inicio real de su
    historia (`first_date_completo`)."""
    jobs = []
    for codigo, info in SERIES_A_DESCARGAR.items():
        jobs.append({
            "codigo": codigo, "nombre": info["nombre"], "frecuencia": info["frecuencia"],
            "kind": "bcch", "ident": codigo, "first_date_completo": "2015-01-01",
        })
    import politica_fuentes as pf   # M-Y1: las dos series de Yahoo solo con autorización
    if pf.yahoo_autorizado():
        jobs.append({"codigo": CODIGO_UST10, "nombre": NOMBRE_UST10, "frecuencia": "diaria",
                     "kind": "yf", "ident": "^TNX", "first_date_completo": "2015-01-01"})
        jobs.append({"codigo": CODIGO_UST2, "nombre": NOMBRE_UST2, "frecuencia": "diaria",
                     "kind": "yf", "ident": "2YY=F", "first_date_completo": "2021-08-13"})
    jobs.append({"codigo": CODIGO_TPM_EEUU, "nombre": NOMBRE_TPM_EEUU, "frecuencia": "diaria",
                 "kind": "fred", "ident": "DFF", "first_date_completo": "2015-01-01"})
    jobs.append({"codigo": CODIGO_TREASURY_1Y, "nombre": NOMBRE_TREASURY_1Y, "frecuencia": "diaria",
                 "kind": "fred", "ident": "DGS1", "first_date_completo": "2015-01-01"})
    for fred_id, plazo in SERIES_TREASURY_FRED.items():
        jobs.append({
            "codigo": f"FRED.{fred_id}",
            "nombre": f"Bono del Tesoro de EEUU a {plazo} (Treasury Constant Maturity, H.15)",
            "frecuencia": "diaria", "kind": "fred", "ident": fred_id,
            "first_date_completo": "2015-01-01",
        })
    for fred_id, info in SERIES_RECESION_FRED.items():
        jobs.append({
            "codigo": f"FRED.{fred_id}", "nombre": info["nombre"], "frecuencia": info["frecuencia"],
            "kind": "fred", "ident": fred_id, "first_date_completo": "1948-01-01",
        })
    for fred_id, info in SERIES_TASAS_PAISES_FRED.items():
        jobs.append({
            "codigo": f"FRED.{fred_id}", "nombre": info["nombre"], "frecuencia": info["frecuencia"],
            "kind": "fred", "ident": fred_id, "first_date_completo": "2015-01-01",
        })
    import fuente_bde   # FRI 2.0 · Derivados: series del SIID-TR publicadas por el BCCh (misma API y token del cron)
    for d in fuente_bde.CATALOGO:
        jobs.append({"codigo": d["codigo"], "nombre": fuente_bde.nombre(d), "frecuencia": d["frecuencia"],
                     "kind": "bcch", "ident": d["codigo"], "first_date_completo": "2015-01-01"})
    for fred_id, info in SERIES_FRI2_FRED.items():
        jobs.append({
            "codigo": f"FRED.{fred_id}", "nombre": info["nombre"], "frecuencia": info["frecuencia"],
            "kind": "fred", "ident": fred_id, "first_date_completo": "2010-01-01",
        })
    # Monitor SIID ampliado: NO críticas (una falla no detiene el paso) y SEMANALES (casi todas son mensuales), para no
    # multiplicar las solicitudes diarias a la API del BCCh. Ver _toca_siid_ampliado.
    for d in fuente_bde.CATALOGO_AMPLIADO:
        jobs.append({"codigo": d["codigo"], "nombre": fuente_bde.nombre(d), "frecuencia": d["frecuencia"],
                     "kind": "bcch", "ident": d["codigo"], "first_date_completo": "2015-01-01", "ampliado": True})
    return jobs


def _toca_siid_ampliado(hoy: date | None = None) -> bool:
    """Las series ampliadas del SIID se actualizan los lunes (o siempre con FRI_SIID_AMPLIADO=1)."""
    hoy = hoy or date.today()
    return os.environ.get("FRI_SIID_AMPLIADO") == "1" or hoy.weekday() == 0


def _descargar_job(job: dict, incremental: bool) -> list[dict]:
    if incremental:
        # nunca antes del inicio real de la serie (comparación lexicográfica
        # de fechas ISO, válida para YYYY-MM-DD)
        first_date = max(_first_date_incremental(job["frecuencia"]), job["first_date_completo"])
    else:
        first_date = job["first_date_completo"]

    if job["kind"] == "bcch":
        return descargar_serie(job["ident"], first_date)
    if job["kind"] == "yf":
        return descargar_serie_yfinance(job["ident"], first_date)
    if job["kind"] == "fred":
        return descargar_serie_fred(job["ident"], first_date)
    raise ValueError(f"kind desconocido: {job['kind']}")


def actualizar_todas_las_series(refresh_completo=False):
    session = get_session()
    jobs = _construir_jobs()

    def _guardar_y_commitear(codigo, nombre, frecuencia, observaciones):
        def _hacerlo():
            guardar_observaciones(session, codigo, nombre, frecuencia, observaciones)
            session.commit()

        # La descarga vía API no se reintenta acá (no es el problema
        # observado); solo la escritura a la BD, propensa a cortes
        # transitorios de la conexión serverless de Neon. guardar_observaciones
        # es idempotente (compara contra lo ya guardado), así que reintentar
        # la función completa -no solo el commit- es seguro.
        con_reintentos_db(session, _hacerlo)

    try:
        # --- Fase 1: ventana incremental para todas las series (una falla de descarga no corta las demás) ---
        fallas_centrales, fallas_secundarias = [], []
        toca_ampliado = _toca_siid_ampliado()
        existentes = None
        fallidas_ampliadas = []
        for job in jobs:
            if job.get("ampliado"):
                if not toca_ampliado:
                    continue
                if existentes is None:   # una sola consulta: qué series ya tienen historia
                    existentes = {c for (c,) in session.query(SerieMacro.codigo_serie).distinct()}
                try:
                    observaciones = _descargar_job(job, incremental=job["codigo"] in existentes)
                    _guardar_y_commitear(job["codigo"], job["nombre"], job["frecuencia"], observaciones)
                except Exception as e:  # noqa: BLE001 -- no crítica: se registra y se sigue
                    session.rollback()
                    fallidas_ampliadas.append(f"{job['codigo']}: {type(e).__name__}")
                continue
            print(f"Descargando {job['nombre']} ({job['codigo']})...")
            try:
                observaciones = _descargar_con_reintento(job, incremental=True)
            except Exception as e:  # noqa: BLE001
                detalle = f"{job['codigo']}: {type(e).__name__}: {str(e)[:160]}"
                (fallas_centrales if es_central(job) else fallas_secundarias).append(detalle)
                print(f"  -> FALLA tras el reintento ({'CENTRAL' if es_central(job) else 'secundaria'}): {detalle}")
                continue
            _guardar_y_commitear(job["codigo"], job["nombre"], job["frecuencia"], observaciones)
            print(f"  -> {len(observaciones)} observaciones (ventana reciente)")
        if toca_ampliado:
            print(f"Monitor SIID ampliado: {sum(1 for j in jobs if j.get('ampliado')) - len(fallidas_ampliadas)} series al día; "
                  f"{len(fallidas_ampliadas)} con error" + (f" (p. ej., {fallidas_ampliadas[:3]})" if fallidas_ampliadas else ""))
        jobs = [j for j in jobs if not j.get("ampliado")]   # la re-sincronización rotativa sigue solo con las series base
        if fallas_secundarias:
            _registrar_fallas(session, fallas_secundarias)
        if fallas_centrales or len(fallas_secundarias) > MAX_FALLAS_SECUNDARIAS:
            raise RuntimeError(f"{len(fallas_centrales)} serie(s) central(es) y {len(fallas_secundarias)} secundaria(s) sin "
                               f"actualizar; p. ej.: {(fallas_centrales or fallas_secundarias)[0]}")

        # --- Fase 2: re-sync de historia completa, offset rotativo + presupuesto ---
        if refresh_completo:
            objetivo = jobs
        else:
            offset = date.today().toordinal() % len(jobs)
            objetivo = jobs[offset:] + jobs[:offset]

        print(f"\n-- Re-sync historia completa: hasta {len(objetivo)} serie(s), presupuesto {PRESUPUESTO_REFRESH_SEG}s --")
        inicio = time.monotonic()
        for i, job in enumerate(objetivo):
            if not refresh_completo and time.monotonic() - inicio > PRESUPUESTO_REFRESH_SEG:
                print(f"  Presupuesto agotado; {len(objetivo) - i} serie(s) quedan para la próxima rotación.")
                break
            print(f"Re-sync completo {job['nombre']} ({job['codigo']})...")
            try:   # la re-sincronización de historia es de mejor esfuerzo: una falla no corta el resto
                observaciones = _descargar_job(job, incremental=False)
            except Exception as e:  # noqa: BLE001
                print(f"  -> re-sync omitido: {type(e).__name__}")
                continue
            _guardar_y_commitear(job["codigo"], job["nombre"], job["frecuencia"], observaciones)
            print(f"  -> {len(observaciones)} observaciones (historia completa)")

        def _guardar_metadata():
            # Registra que esta fuente se actualizó ahora
            meta = session.query(MetadataActualizacion).filter_by(fuente="bcch").first()
            if meta:
                meta.ultima_actualizacion = datetime.now()
            else:
                session.add(MetadataActualizacion(fuente="bcch", ultima_actualizacion=datetime.now()))
            session.commit()

        con_reintentos_db(session, _guardar_metadata)
        print("Actualización del BCCh completada." + (f" {len(fallas_secundarias)} serie(s) secundaria(s) sin actualizar hoy "
                                                     "(registradas en errores_actualizacion)." if fallas_secundarias else ""))

    except Exception as e:
        session.rollback()
        print(f"Error actualizando datos del BCCh: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    actualizar_todas_las_series(refresh_completo="--full" in sys.argv)
