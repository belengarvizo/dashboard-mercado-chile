"""CAPM en pesos chilenos para las acciones del IPSA (H3-B).

MODELO
    Ke_i = Rf_CLP + β_i × ERP_Chile
    Rf_CLP    = rendimiento del BCP a 10 años − spread soberano ESTIMADO POR CLASIFICACIÓN (Damodaran: promedio de
                spreads de CDS y bonos soberanos en dólares por categoría de clasificación, actualizado por versión;
                NO es un spread de mercado de Chile observado diariamente).
                ESTIMACIÓN APROXIMADA: restar ese spread a una tasa en pesos no es una corrección exacta; solo evita
                contar dos veces el riesgo de incumplimiento, que ya está en ERP_Chile.
    PRECISIÓN: los cálculos usan los valores de Damodaran con precisión completa (tal como están en el archivo); el
    redondeo es solo de presentación.
    ERP_Chile = ERP madura + CRP_Chile (Damodaran). El riesgo país va UNA sola vez, dentro de ERP_Chile: no se suma
                otro CRP. BCP10 − UST10 NO se usa como prima de riesgo país (mezcla monedas, inflación y riesgo).
    β_i       = MCO de excesos de retorno semanales de 2 años de la acción sobre el ETF ECH convertido a pesos.

MONEDA, FRECUENCIA Y CALIDAD DE DATOS
    - Todo en CLP: ECH (ETF en dólares de la NYSE Arca) × dólar observado. ECH es un ETF PROXY del mercado chileno
      (MSCI Chile), NO el IPSA oficial; mientras no haya un IPSA diario en pesos verificado, las betas y el Ke son
      estimaciones provisionales.
    - Dólar observado: según la BDE del BCCh, el valor publicado el día D corresponde a operaciones del día hábil
      bancario ANTERIOR. Por eso a cada valor se le asigna como fecha de transacción la fecha anterior de la misma
      serie (que es el día hábil bancario anterior), sin depender de un calendario. El precio de ECH del día d se
      convierte con el tipo de las operaciones de ese mismo día d: es un promedio diario de la jornada cambiaria
      chilena, no un tipo al cierre de ECH (16:00 ET), y su horario exacto no se verificó. Si d no fue día hábil
      bancario en Chile, no hay tipo para d y ese día no se usa (no se rellena).
    - Precios congelados (misma regla que market_data.calcular_retornos_reales): un precio igual al anterior SIN
      evidencia de transacción (volumen 0, ausente o idéntico al anterior) es un dato congelado y se descarta. Un
      precio igual con volumen propio es un retorno legítimo de 0 % y se conserva. Nunca se rellenan precios.
    - Retornos de precio ajustado: acciones y ECH vienen del mismo proveedor (Yahoo Finance, precios ajustados por
      dividendos al momento de cada descarga), con el mismo tratamiento a ambos lados. No es un índice de retorno
      total verificado.
    - Alineación: solo fechas donde la acción y ECH_CLP tienen precio válido. Semanal: el último día común de cada
      semana (viernes a viernes) y retornos solo entre semanas consecutivas. Diaria: días comunes consecutivos separados
      por 5 días corridos o menos.
    - Tasa libre de riesgo histórica por intervalo (para los excesos): la PDBC 14 días publicada al inicio del
      intervalo (la última con hasta 10 días de antigüedad). Convención: el BCCh la define como «tasa anual equivalente
      base 360 días» (Notas del Informativo Diario: «PDBC [T]: Resultado de las subastas de Pagarés Descontables del
      BCCh, tasa anual equivalente base 360 días»), así que Rf del intervalo = (1 + r)^(días corridos / 360) − 1.
      SUPUESTOS: «equivalente» se interpreta como capitalizada (la misma nota rotula «base 360 simple» a la TPM y a la
      TIB, no a la PDBC), y se supone que la serie de la BDE (F022.PDBC.TIN.D014) usa la misma convención que la nota.
    - Fecha de corte: con `corte`, solo se usan datos PUBLICADOS hasta esa fecha. El dólar observado de las operaciones
      del día d se publica el día hábil siguiente, así que con corte = d el precio de ECH del día d no se convierte.

COBERTURA MÍNIMA (si no se cumple: «No disponible»)
    Semanal 2 años: 52 semanas con precio válido de la acción y del ETF en pesos y PDBC (la mitad de ~104 posibles).
    Diaria 1 año: 150 días; diaria 2 años: 300; semanal 3 años: 104 (comparaciones).

ERRORES ESTÁNDAR
    Convencionales de MCO (homocedásticos, sin corrección por heterocedasticidad ni autocorrelación); intervalo del
    95 % con t de Student y n − 2 grados de libertad. No son robustos.

TREYNOR
    (media de los excesos de retorno de la acción en los MISMOS intervalos de la beta, × 52) / β MCO: misma moneda,
    ventana y tasa libre por intervalo que la beta. Solo se muestra si β es positiva y su intervalo del 95 % excluye el
    cero; si no, «no interpretable» (con β negativa, cercana a cero o no estimable el cociente no mide desempeño).

ALFA DE JENSEN
    (R_i,t − Rf_t) = α + β × (R_m,t − Rf_t) + ε_t, con los mismos intervalos. α anualizada = α del intervalo × 52
    (semanal) o × 252 (diaria): convención SIMPLE, sin capitalizar. No usa el Ke de largo plazo.
"""
from __future__ import annotations
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import math
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
from scipy import stats

NOMBRE_BCP10 = "Bono BCCh en pesos (BCP) a 10 años - tasa mercado secundario"
NOMBRE_PDBC = "Tasa libre de riesgo CLP (PDBC 14 días)"
NOMBRE_OBSERVADO = "Tipo de cambio observado"
TICKER_ETF_PROXY = "ECH"

DIAS_MAX_ANTIGUEDAD_PDBC = 10
DIAS_MAX_ENTRE_DIAS = 5
DIAS_MAX_ENTRE_PUBLICACIONES_OBSERVADO = 7      # un hueco mayor en la serie: no se puede asignar la fecha de transacción
MESES_DE_VIGENCIA_DAMODARAN = 7                  # julio → enero siguiente (+1 mes de margen)


@dataclass(frozen=True)
class PrimaDamodaran:
    version: str
    url_datos: str
    url_metodologia: str
    url_documento: str
    fecha_datos: date
    fecha_correccion: date
    fecha_consulta: date
    calificacion: str
    spread_soberano: float      # pp: «Rating-based Default Spread» de Chile en esta versión
    multiplicador: float        # volatilidad relativa acciones/bonos (global, no de Chile)
    crp: float                  # pp
    erp_madura: float           # pp
    erp_total_publicada: float  # pp: la publicada para Chile (= erp_madura + crp)
    permisos: str
    politica: str

    @property
    def erp_chile(self) -> float:
        return self.erp_madura + self.crp


# Valores leídos del archivo ctrypremJuly26.xlsx (hoja «ERPs by country», fila de Chile; cabecera: «Date of update:
# 2026-07-01», «Default spreads corrected on July 9, 2026»; prima madura 0,042; multiplicador 1,554495526).
DAMODARAN = PrimaDamodaran(
    version="Damodaran, «Country Default Spreads and Risk Premiums», actualización de julio de 2026",
    url_datos="https://pages.stern.nyu.edu/~adamodar/pc/datasets/ctrypremJuly26.xlsx",
    url_metodologia="https://aswathdamodaran.blogspot.com/2026/07/country-risk-drivers-measures-and.html",
    url_documento="https://pages.stern.nyu.edu/~adamodar/pdfiles/blog/countryrisk2026.pdf",
    fecha_datos=date(2026, 7, 1),
    fecha_correccion=date(2026, 7, 9),
    fecha_consulta=date(2026, 11, 27),
    calificacion="A2 (Moody's)",
    spread_soberano=0.6737510594427911,
    multiplicador=1.554495526258941,
    crp=1.0473430077160405,
    erp_madura=4.20,
    erp_total_publicada=5.2473430077160405,
    permisos=("Uso conforme a las reglas publicadas por el autor: la guía de su sitio («Rules on using data and "
              "spreadsheets») permite usar los datos en la actividad profesional o de investigación, pide reconocer la "
              "fuente y prohíbe revenderlos; su blog («Data Update 1 for 2026», sección «Usage») los declara de acceso "
              "abierto y no exige pedir permiso a quien lo cita. FRI los usa con atribución, en un proyecto académico y "
              "no comercial, y solo muestra los parámetros que usa: no redistribuye sus planillas ni datos de "
              "proveedores externos (Bloomberg, Moody's)."),
    politica=("Damodaran actualiza el riesgo país en julio (artículo anual) y publica datos al inicio de cada año. FRI "
              "debe revisar estos valores en enero y julio; pasados 7 meses desde la fecha de los datos se advierte "
              "que la versión puede estar superada. Los valores no se mezclan entre versiones."),
)

# Contraste regulatorio (NO combinable con Damodaran: otra base, otra fecha, Rf real en UF).
CNE_CONTRASTE = {
    "texto": ("CNE, Informe Técnico Definitivo de la tasa de costo de capital 2026-2029 (febrero de 2026, datos a junio "
              "de 2025): PRM de Chile 6,75%, sobre una tasa libre de riesgo REAL en UF (BTU-10, 2,55%) y una prima de "
              "EE. UU. de 5.5% (Kroll). Es un contraste regulatorio con otra base y otra fecha: no se combina ni se "
              "promedia con la prima de Damodaran."),
    "url": ("https://www.cne.cl/wp-content/uploads/2026/02/Informe-Tecnico-Definitivo-que-fija-la-Tasa-de-Costo-de-"
            "Capital-correspondiente-al-cuatrienio-2026-2029-1.pdf"),
}


@dataclass(frozen=True)
class Especificacion:
    clave: str
    nombre: str
    frecuencia: str          # "semanal" | "diaria"
    anios: int
    minimo_de_intervalos: int
    periodos_por_anio: int


PRINCIPAL = Especificacion("semanal_2a", "Semanal, 2 años (principal)", "semanal", 2, 52, 52)
ALTERNATIVAS = (
    Especificacion("diaria_1a", "Diaria, 1 año", "diaria", 1, 150, 252),
    Especificacion("diaria_2a", "Diaria, 2 años", "diaria", 2, 300, 252),
    Especificacion("semanal_3a", "Semanal, 3 años", "semanal", 3, 104, 52),
)


@dataclass(frozen=True)
class Regresion:
    n: int
    beta: float
    ee_beta: float
    alfa: float              # por intervalo, en proporción
    ee_alfa: float
    r2: float
    ic_beta: tuple[float, float]
    inicio: pd.Timestamp
    fin: pd.Timestamp
    media_exceso_i: float = float("nan")   # media de (R_i − Rf) por intervalo, en proporción (para Treynor)

    @property
    def beta_blume(self) -> float:
        return (2 / 3) * self.beta + 1 / 3


# ---------------------------------------------------------------------------
# Datos: precios válidos, tipo de cambio por fecha de transacción, ECH en pesos
# ---------------------------------------------------------------------------
def precios_validos(precio: pd.Series, volumen: pd.Series | None = None) -> pd.Series:
    """Precios sin los datos congelados (precio igual al anterior sin evidencia de transacción). No rellena."""
    precio = precio.dropna().sort_index()
    if volumen is None:
        volumen = pd.Series(np.nan, index=precio.index)
    volumen = volumen.reindex(precio.index)
    empatado = precio.eq(precio.shift(1))
    sin_transaccion = volumen.isna() | volumen.eq(0) | volumen.eq(volumen.shift(1))
    return precio[~(empatado & sin_transaccion)]


def observado_por_fecha_de_transaccion(observado: pd.Series) -> pd.Series:
    """El valor publicado el día D corresponde a operaciones del día hábil bancario anterior, que es la fecha anterior
    de la misma serie. Se descarta el primer valor (sin fecha anterior) y los que siguen a un hueco de más de 7 días
    corridos (no se puede saber a qué día corresponden)."""
    obs = observado.dropna().sort_index()
    fechas = pd.Series(obs.index, index=obs.index)
    anteriores = fechas.shift(1)
    ok = anteriores.notna() & ((fechas - anteriores).dt.days <= DIAS_MAX_ENTRE_PUBLICACIONES_OBSERVADO)
    resultado = pd.Series(obs.values[ok.values], index=pd.DatetimeIndex(anteriores[ok].values))
    return resultado[~resultado.index.duplicated(keep="last")]


def etf_en_clp(precio_usd: pd.Series, volumen: pd.Series | None, observado: pd.Series, corte=None) -> pd.Series:
    """ECH_CLP(d) = ECH_USD(d) × CLP por USD de las operaciones del día d. Solo días con ambos datos. Con `corte`, solo
    valores del observado PUBLICADOS hasta el corte (fecha de publicación, no de operaciones) y precios hasta el corte."""
    if corte is not None:
        corte = pd.Timestamp(corte)
        precio_usd = precio_usd[precio_usd.index <= corte]
        observado = observado[observado.index <= corte]
    validos = precios_validos(precio_usd, volumen)
    tipo = observado_por_fecha_de_transaccion(observado)
    comunes = validos.index.intersection(tipo.index)
    return (validos.loc[comunes] * tipo.loc[comunes]).rename("ECH_CLP")


# ---------------------------------------------------------------------------
# Intervalos alineados y excesos de retorno
# ---------------------------------------------------------------------------
def intervalos_alineados(precio_accion: pd.Series, precio_mercado: pd.Series, frecuencia: str) -> pd.DataFrame:
    """Retornos de la acción y del mercado sobre los MISMOS intervalos [inicio, fin], con precios válidos en ambos
    extremos. Columnas: inicio, fin, dias, r_i, r_m."""
    comunes = precio_accion.index.intersection(precio_mercado.index).sort_values()
    if len(comunes) < 2:
        return pd.DataFrame(columns=["inicio", "fin", "dias", "r_i", "r_m"])
    if frecuencia == "semanal":
        semanas = pd.Series(comunes, index=comunes).groupby(comunes.to_period("W-FRI")).max()
        fechas = pd.DatetimeIndex(semanas.values)
        consecutivo = np.diff(semanas.index.asi8) == 1
    elif frecuencia == "diaria":
        fechas = comunes
        consecutivo = (np.diff(fechas.values).astype("timedelta64[D]").astype(int) <= DIAS_MAX_ENTRE_DIAS)
    else:
        raise ValueError(f"frecuencia desconocida: {frecuencia}")
    pi, pm = precio_accion.loc[fechas].values, precio_mercado.loc[fechas].values
    df = pd.DataFrame({"inicio": fechas[:-1], "fin": fechas[1:], "r_i": pi[1:] / pi[:-1] - 1, "r_m": pm[1:] / pm[:-1] - 1})
    df["dias"] = (df["fin"] - df["inicio"]).dt.days
    return df[consecutivo].reset_index(drop=True)


def tasa_libre_por_intervalo(intervalos: pd.DataFrame, pdbc: pd.Series) -> pd.Series:
    """Rf de cada intervalo (proporción): (1 + PDBC/100)^(días/360) − 1, con la PDBC vigente al inicio (tasa anual
    equivalente base 360, BCCh). NaN si no hay una PDBC con hasta 10 días de antigüedad al inicio del intervalo."""
    if intervalos.empty:
        return pd.Series(dtype=float)
    serie = pdbc.dropna().sort_index()
    if serie.empty:
        return pd.Series(np.nan, index=intervalos.index)
    pos = serie.index.searchsorted(intervalos["inicio"].values, side="right") - 1
    tasa = np.full(len(intervalos), np.nan)
    validas = pos >= 0
    fechas_tasa = serie.index[np.clip(pos, 0, None)]
    antiguedad = (intervalos["inicio"].values - fechas_tasa.values).astype("timedelta64[D]").astype(int)
    validas &= antiguedad <= DIAS_MAX_ANTIGUEDAD_PDBC
    tasa[validas] = serie.values[pos[validas]]
    return pd.Series((1 + tasa / 100) ** (intervalos["dias"].values / 360) - 1, index=intervalos.index)


def mco(y: np.ndarray, x: np.ndarray, inicio=None, fin=None, minimo: int = 3) -> Regresion | None:
    """MCO simple y = α + βx con errores estándar clásicos e intervalo de confianza del 95 % (t de Student, n−2)."""
    y, x = np.asarray(y, dtype=float), np.asarray(x, dtype=float)
    n = len(y)
    if n < max(minimo, 3) or len(x) != n:
        return None
    xm, ym = x.mean(), y.mean()
    sxx = float(((x - xm) ** 2).sum())
    if sxx <= 0:
        return None
    beta = float(((x - xm) * (y - ym)).sum() / sxx)
    alfa = float(ym - beta * xm)
    residuos = y - alfa - beta * x
    ssr = float((residuos ** 2).sum())
    sst = float(((y - ym) ** 2).sum())
    s2 = ssr / (n - 2)
    ee_beta = math.sqrt(s2 / sxx)
    ee_alfa = math.sqrt(s2 * (1 / n + xm ** 2 / sxx))
    t = float(stats.t.ppf(0.975, n - 2))
    r2 = 1 - ssr / sst if sst > 0 else float("nan")
    return Regresion(n, beta, ee_beta, alfa, ee_alfa, r2, (beta - t * ee_beta, beta + t * ee_beta), inicio, fin)


def estimar(precio_accion: pd.Series, volumen_accion: pd.Series | None, mercado_clp: pd.Series, pdbc: pd.Series,
            esp: Especificacion = PRINCIPAL, corte=None, tasa_por_intervalo=None) -> Regresion | None:
    """Regresión de excesos de retorno de la acción sobre el ETF proxy en CLP, en la ventana que termina en el último
    intervalo común. None si no hay intervalos suficientes. Con `corte`, nada publicado después del corte (el
    mercado debe construirse con el mismo corte: etf_en_clp(..., corte)).

    `tasa_por_intervalo(intervalos, serie)` calcula la tasa libre de cada intervalo; por defecto, la PDBC de Chile
    (tasa_libre_por_intervalo). H3-B2 la reutiliza con la EFFR de EE. UU. (capm_eeuu.py) sin cambiar este cálculo."""
    if corte is not None:
        corte = pd.Timestamp(corte)
        precio_accion, pdbc = precio_accion[precio_accion.index <= corte], pdbc[pdbc.index <= corte]
        mercado_clp = mercado_clp[mercado_clp.index <= corte]
    accion = precios_validos(precio_accion, volumen_accion)
    iv = intervalos_alineados(accion, mercado_clp, esp.frecuencia)
    if iv.empty:
        return None
    fin = iv["fin"].max()
    iv = iv[iv["fin"] > fin - pd.Timedelta(days=365 * esp.anios)]
    rf = (tasa_por_intervalo or tasa_libre_por_intervalo)(iv, pdbc)
    ok = rf.notna()
    iv, rf = iv[ok], rf[ok]
    if len(iv) < esp.minimo_de_intervalos:
        return None
    reg = mco((iv["r_i"] - rf).values, (iv["r_m"] - rf).values, iv["inicio"].min(), fin, esp.minimo_de_intervalos)
    if reg is None:
        return None
    from dataclasses import replace
    return replace(reg, media_exceso_i=float((iv["r_i"] - rf).mean()))


def treynor_pct(reg: Regresion | None, esp: Especificacion = PRINCIPAL) -> tuple[float | None, str]:
    """(Treynor en %, motivo). Exceso medio anualizado (× periodos, simple) de los mismos intervalos de la beta / β.
    None si β no es estimable, no es positiva o su IC 95 % incluye el cero: el cociente no sería interpretable."""
    if reg is None:
        return None, "beta no estimable"
    if reg.beta <= 0:
        return None, "beta negativa o cero"
    if reg.ic_beta[0] <= 0:
        return None, "beta no distinta de cero al 95 %"
    return reg.media_exceso_i * esp.periodos_por_anio * 100 / reg.beta, ""


def alfa_anual_pct(reg: Regresion | None, esp: Especificacion = PRINCIPAL) -> tuple[float, float] | None:
    """(α anualizada, su error estándar) en %, convención simple: α del intervalo × periodos por año."""
    if reg is None:
        return None
    return reg.alfa * esp.periodos_por_anio * 100, reg.ee_alfa * esp.periodos_por_anio * 100


def rentabilidad_historica_anual_pct(mercado_clp: pd.Series, anios: int = 2) -> tuple[float, pd.Timestamp, pd.Timestamp] | None:
    """Rentabilidad REALIZADA anualizada (geométrica, ACT/365) del ETF proxy en CLP en la ventana. Es histórica: no es
    una prima esperada y no entra al Ke."""
    s = mercado_clp.dropna().sort_index()
    if len(s) < 2:
        return None
    fin = s.index[-1]
    ventana = s[s.index >= fin - pd.Timedelta(days=365 * anios)]
    dias = (ventana.index[-1] - ventana.index[0]).days
    if len(ventana) < 2 or dias < 180:
        return None
    return ((ventana.iloc[-1] / ventana.iloc[0]) ** (365 / dias) - 1) * 100, ventana.index[0], fin


# ---------------------------------------------------------------------------
# Tasa libre de riesgo en pesos y Ke
# ---------------------------------------------------------------------------
def tasa_libre_clp(bcp10: pd.Series, prima: PrimaDamodaran = DAMODARAN) -> dict | None:
    """Rf_CLP = último BCP10 − spread soberano de la MISMA versión de Damodaran. Estimación aproximada."""
    s = bcp10.dropna().sort_index()
    if s.empty:
        return None
    return {"bcp10": float(s.iloc[-1]), "fecha": s.index[-1], "spread": prima.spread_soberano,
            "rf_clp": float(s.iloc[-1]) - prima.spread_soberano}


def ke(rf_clp: float | None, beta: float | None, prima: PrimaDamodaran = DAMODARAN) -> float | None:
    """Ke = Rf_CLP + β × ERP_Chile, en %. El CRP va dentro de ERP_Chile: no se suma aparte."""
    if rf_clp is None or beta is None or not math.isfinite(beta):
        return None
    return rf_clp + beta * prima.erp_chile


def version_superada(hoy, prima: PrimaDamodaran = DAMODARAN) -> bool:
    hoy = pd.Timestamp(hoy)
    limite = pd.Timestamp(prima.fecha_datos) + pd.DateOffset(months=MESES_DE_VIGENCIA_DAMODARAN)
    return hoy > limite


def beta_metodo_anterior(precio_accion: pd.Series, precio_ech_usd: pd.Series) -> float | None:
    """SOLO PARA COMPARAR (antes/después): la beta que calculaba la versión anterior (retornos diarios del último año
    de la acción en CLP contra ECH en USD, con pct_change sobre todas las filas)."""
    ra, rm = precio_accion.sort_index().pct_change(), precio_ech_usd.sort_index().pct_change()
    fin = precio_accion.index.max()
    desde = fin - pd.Timedelta(days=365)
    c = pd.concat([ra[ra.index >= desde], rm[rm.index >= desde]], axis=1, join="inner", keys=["a", "m"]).dropna()
    if len(c) < 30 or c["m"].var() <= 0:
        return None
    return float(c["m"].cov(c["a"]) / c["m"].var())


# ---------------------------------------------------------------------------
# Textos para la pantalla (tooltips y nota metodológica)
# ---------------------------------------------------------------------------
ROTULO_PROVISIONAL = ("Estimación provisional: β, Ke y α se miden contra el ETF ECH convertido a pesos, un proxy del "
                      "mercado chileno (MSCI Chile), no el IPSA oficial. No son valores definitivos.")


def texto_beta(reg: Regresion | None, esp: Especificacion = PRINCIPAL) -> str:
    if reg is None:
        return (f"<b>Beta no disponible</b>: menos de {esp.minimo_de_intervalos} semanas con precio válido de la acción, "
                "del ETF proxy en pesos y PDBC.")
    return (f"<b>Beta MCO = {fmt_cl(reg.beta, '.2f')}</b> (EE {fmt_cl(reg.ee_beta, '.2f')}; IC 95 % {fmt_cl(reg.ic_beta[0], '.2f')} a "
            f"{fmt_cl(reg.ic_beta[1], '.2f')}; R² {fmt_cl(reg.r2, '.2f')}; n = {reg.n} semanas). Blume: {fmt_cl(reg.beta_blume, '.2f')}.")


def texto_ke(ke_pct: float | None, rf_clp: float | None, beta: float | None, prima: PrimaDamodaran = DAMODARAN) -> str:
    if ke_pct is None or rf_clp is None or beta is None:
        return "<b>Ke no disponible</b>: falta la beta o la tasa libre de riesgo en pesos."
    b = f"({fmt_cl(beta, '.2f')})" if beta < 0 else f"{fmt_cl(beta, '.2f')}"
    return (f"<b>Ke CAPM = {fmt_cl(ke_pct, '.2f')}%</b> = {fmt_cl(rf_clp, '.2f')}% + {b} × {fmt_cl(prima.erp_chile, '.2f')}%. Rf en pesos aproximada + "
            "β × prima de Chile (Damodaran, julio 2026; el riesgo país ya está dentro).")


def texto_alfa(alfa: tuple[float, float] | None) -> str:
    if alfa is None:
        return "<b>Alfa no disponible</b>: falta la regresión de excesos de retorno."
    valor, ee = alfa
    significativa = abs(valor) > 1.96 * ee
    return (f"<b>Alfa de Jensen = {fmt_cl(valor, '+.2f')}% anual</b> (EE {fmt_cl(ee, '.2f')})<br>Intercepto de la regresión de excesos de "
            "retorno realizados en las mismas semanas, × 52 (sin capitalizar). "
            + ("Es distinto de cero al 95 %." if significativa else "No es distinto de cero al 95 %: puede ser ruido.")
            + " Describe el pasado; no predice.")


def texto_treynor(valor: float | None, motivo: str) -> str:
    if valor is None:
        return (f"<b>Treynor no interpretable</b> ({motivo}): con una beta así, dividir el exceso de retorno por la beta "
                "no mide desempeño.")
    return (f"<b>Treynor = {fmt_cl(valor, '+.2f')}%</b><br>Exceso de retorno anual medio (mismas semanas, en pesos y con la PDBC de "
            "cada semana que la beta) por unidad de riesgo no diversificable.")


URL_REGLAS_DE_USO = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/guide.html"
URL_USO_BLOG = "https://aswathdamodaran.blogspot.com/2026/01/data-update-1-for-2026-push-and-pull-of.html"


def atribucion_damodaran(prima: PrimaDamodaran = DAMODARAN) -> str:
    """Atribución común a los dos CAPM (Chile y EE. UU.): autor, versión, archivo, fechas, metodología y reglas de uso."""
    return (
        f"**Fuente de las primas:** Aswath Damodaran, NYU Stern — versión de julio de 2026 "
        f"([ctrypremJuly26.xlsx]({prima.url_datos})); fecha de referencia de los datos: {prima.fecha_datos:%d-%m-%Y}; "
        f"spreads corregidos el {prima.fecha_correccion:%d-%m-%Y}; consultado el {prima.fecha_consulta:%d-%m-%Y}. "
        f"Metodología ([blog del autor]({prima.url_metodologia})): prima madura = prima implícita del S&P 500 menos el "
        "spread soberano de EE. UU.; prima de riesgo país = spread soberano por clasificación × volatilidad relativa "
        f"acciones/bonos. Reglas de uso: [guía del sitio]({URL_REGLAS_DE_USO}) y [blog, «Usage»]({URL_USO_BLOG}): uso "
        "profesional o de investigación con atribución, sin reventa comercial; FRI es académico y no comercial y no "
        "redistribuye sus planillas."
    )


def nota_metodologica(insumos: dict, prima: PrimaDamodaran = DAMODARAN) -> str:
    t = insumos.get("tasa_libre_clp")
    rf = (f"BCP 10 años = {fmt_cl(t['bcp10'], '.2f')}% ({t['fecha']:%d-%m-%Y}) − spread soberano {fmt_cl(t['spread'], '.2f')} pp = "
          f"**{fmt_cl(t['rf_clp'], '.2f')}%**" if t else "no disponible (falta el BCP 10 años)")
    h = insumos.get("historica")
    historica = (f"Rentabilidad histórica realizada del ETF proxy en pesos entre el {h[1]:%d-%m-%Y} y el {h[2]:%d-%m-%Y}: "
                 f"{fmt_cl(h[0], '.2f')}% anual. Es lo que pasó, no la prima esperada: no entra al Ke."
                 if h else "Rentabilidad histórica del ETF proxy: no disponible.")
    return (
        "**Nota metodológica — CAPM en pesos (H3-B).** "
        "**Ke = Rf_CLP + β × ERP_Chile.** "
        f"**Rf_CLP** (estimación aproximada, no una corrección exacta): {rf}. El spread es el ESTIMADO POR "
        "CLASIFICACIÓN de Damodaran para A2, no un spread de mercado de Chile observado diariamente. "
        f"**ERP_Chile** = prima madura {fmt_cl(prima.erp_madura, '.2f')}% + riesgo país (CRP) {fmt_cl(prima.crp, '.2f')}% = "
        f"**{fmt_cl(prima.erp_chile, '.2f')}%** ({prima.version}; Chile {prima.calificacion}; spread soberano por clasificación "
        f"{fmt_cl(prima.spread_soberano, '.2f')} pp × volatilidad relativa {fmt_cl(prima.multiplicador, '.2f')}; datos al "
        f"{prima.fecha_datos:%d-%m-%Y}, spreads corregidos el {prima.fecha_correccion:%d-%m-%Y}). El riesgo país se "
        "cuenta una sola vez, dentro de la prima. BCP10 − UST10 ya no se usa como prima de riesgo país: mezcla "
        "monedas, inflación esperada y riesgo. "
        "**β**: MCO de excesos de retorno semanales (2 años, mínimo 52 semanas) sobre el ETF ECH × dólar observado, "
        "con la PDBC de cada semana como tasa libre (tasa anual equivalente base 360 del BCCh, capitalizada por los "
        "días del intervalo); precios congelados excluidos, sin rellenar. El precio de ECH del día d se convierte con el "
        "dólar observado de las OPERACIONES de d, que el BCCh PUBLICA el día hábil siguiente: es un promedio diario de "
        "la jornada cambiaria chilena, no un tipo al cierre de ECH (16:00 ET). Errores estándar convencionales de MCO "
        "(no robustos). "
        f"{historica} "
        f"**Contraste regulatorio** (no combinable): {CNE_CONTRASTE['texto']} "
        f"Contraste: [CNE]({CNE_CONTRASTE['url']}). {atribucion_damodaran(prima)}"
    )
