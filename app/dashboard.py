"""
Dashboard principal. Lee todo desde PostgreSQL (nunca llama a las
APIs directamente) para que cargue rápido sin importar quién lo abra.

Correr localmente con: streamlit run app/dashboard.py
"""

import io
import json
import math
import os
import random
import re
import sys
import time
from collections import Counter
from decimal import Decimal
from zoneinfo import ZoneInfo
from datetime import date, datetime, timedelta

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

# Después de sys.path.append: en Railway `streamlit run app/dashboard.py` solo agrega app/ a la ruta (incidente 09-12-2026).
from formato_numerico import a_chileno, fmt_cl  # Fase H: separadores chilenos en textos y plantillas de tabla

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from matplotlib.colors import LinearSegmentedColormap
from openpyxl import Workbook
from scipy import stats
from sqlalchemy import text
from models import get_engine, CuadraturaMesaDinero
from constants import (
    TICKERS_IPSA,
    TICKERS_IPSA_PRINCIPALES,
    TICKER_PROXY_IPSA,
    TICKERS_BENCHMARK,
    TICKERS_MAGNIFICAS,
    TICKERS_DOW_JONES,
    TICKERS_DOW_JONES_PRINCIPALES,
    TICKER_DOW_JONES,
    TICKERS_EEUU_ADICIONALES,
    TICKERS_RENTA_FIJA,
    TICKERS_ETFS_ACCIONES,
    TICKERS_LABORATORIO_50,
    TICKERS_LABORATORIO_AMPLIADO,
    SECTOR_POR_TICKER_LABORATORIO,
    EMPRESA_POR_TICKER_LABORATORIO,
    SECTORES_OBLIGATORIOS_LABORATORIO,
)
import portfolio_lab as lab
import estructura_tasas as et
import modelo_recesion as mr
from renta_fija_ui import render_renta_fija
import renta_fija_ui as rfui  # H3-01: spread 2s10s de la curva H.15 (rfui.pendiente_2s10s)
import formato_numerico
from renta_variable_ui import render_renta_variable
from fx_carry_ui import render_fx_carry
from commodities_ui import render_commodities
from derivados_ui import render_derivados
from catalogo_derivados import SUBYACENTES as SUBYACENTES_DERIVADOS
from constants import TICKERS_COMMODITIES, TICKER_PETROLEO_WTI
from catalogo_fx import NOMBRE_TASA_EEUU, PARES_FX
from defensa_topdown import verificar_prediccion as _verificar_prediccion
import diferencial_bcp_bcu as dif_bcp_bcu
import fri.interfaz as fri_ui  # interfaz FRI (FRI_INTERFAZ=fri); por defecto, la clásica
import calendarios_financieros as calf  # H3-D1: sesiones por calendario y umbral único de atraso
import politica_fuentes as pf  # M-Y1: sin autorización, no se leen ni se muestran datos de Yahoo Finance
import capm_chile  # H3-B: CAPM en pesos (Damodaran julio 2026, ECH en CLP como proxy)
import capm_eeuu  # H3-B2: CAPM en dólares (DGS10 + β × prima madura, SPY como proxy)
import reloj  # H3-D2: reloj centralizado (America/Santiago)
from market_data import (
    calcular_resumen_mercado,
    calcular_cambio_reciente,
    calcular_retornos_reales,
    calcular_capm_regresion,
    detectar_apagon_mercado,
    calcular_atribucion_ipsa,
    validar_atribucion_out_of_sample,
    INDICADORES_PREMERCADO,
)
from calendario_economico import proximos_eventos, cobertura_por_tipo, INDICADOR_POR_TIPO, CALENDARIO_VERIFICADO_AL
from catalogo_instrumentos import TICKERS_YAHOO_FASE_1
from trading_atr import (
    DENTRO,
    ERROR as ATR_ERROR,
    FACTOR_DIA_SOSPECHOSO,
    SIN_ATR,
    UMBRAL_INFLACION_MATERIAL,
    UMBRAL_INFLACION_PERCEPTIBLE,
    MULTIPLO_STOP_POR_DEFECTO,
    PERIODO_ATR,
    RUEDAS_PARA_DESACTUALIZADO,
    atr_de_rangos,
    stop_demasiado_cerca,
    stop_sugerido,
    stop_sugerido_para,
    stop_sugerido_redondeado,
    tramo_del_stop,
)
from trading_correlacion import (
    MINIMO_OBSERVACIONES,
    TICKERS_SIN_CONVENCION_COMUN,
    TOPE_DIRECCION_POR_DEFECTO,
    TOPE_GRUPO_POR_DEFECTO,
    UMBRAL_AGRUPACION,
    VENTANA_CORRELACION,
    agrupar_por_correlacion,
    evaluar_limites,
    matriz_correlacion,
    posiciones_desde_diario,
    resumen,
    riesgo_por_direccion,
)
from trading_fx import divisas_del_par, lotes_para_riesgo, valor_pip_clp
from trading_recuperacion import (
    RACHAS,
    recuperacion,
    tabla_de_rachas,
)
from trading_acceso import (
    MAX_INTENTOS,
    SEGUNDOS_BLOQUEO,
    VARIABLE_ENTORNO as VARIABLE_PASSWORD,
    estado_bloqueo,
    instrucciones_variable,
    password_configurada,
)
from trading_proceso import (
    AVISO_CHECKLIST,
    AVISO_POCAS,
    CALIDADES,
    PREGUNTAS_CHECKLIST,
    SIN_DATO,
    TENDENCIAS,
    aviso_antimartingala,
    cuadro_decision_resultado,
    riesgo_contra_lotes,
    estadisticas,
    estadisticas_por,
    evaluar_checklist,
    eventos_torneo_con_fecha,
    r_multiplo,
    veces_que_subio_despues_de_perder,
    valor_esperado_pips,
    validar_probabilidades,
)
from trading_reglas import (
    TOPE_RIESGO_POR_OPERACION_POR_DEFECTO,
    concentracion_por_categoria,
    limite_margen_por_subyacente,
    margen_por_subyacente,
    mayor_trade_sobre_ganancia,
    minimo_operaciones,
    operaciones_cortas,
    piso_de_equity,
    riesgo_por_operacion,
    riesgo_total_abierto,
    stops_hasta_el_piso,
)
from glosario import (
    nombre_completo,
    explicacion_rendimiento,
    explicacion_beta,
    explicacion_capm,
    explicacion_volatilidad,
    explicacion_sharpe,
    explicacion_treynor,
    explicacion_alfa,
    explicacion_atribucion,
    tooltip_html,
    TOOLTIP_CSS,
)

st.set_page_config(
    page_title="Financial Research Intelligence" if fri_ui.modo_configurado() in ("fri", "fri2") else "Mercado Económico Chileno",
    layout="wide",
)

# ?vista=labfin -> ver solo la pestaña Laboratorio Financiero (ver gate más abajo).
_SOLO_LABFIN = st.query_params.get("vista") == "labfin"
# Interfaz FRI: solo con FRI_INTERFAZ=fri (por defecto «clasica», sin ningún cambio). Ver fri/interfaz.py.
_MODO_FRI = fri_ui.modo_activo(st.query_params) and not _SOLO_LABFIN

# Paleta categórica de orden fijo (nunca se reasigna por índice de la
# selección), y diverging rojo-gris-verde para el heatmap de desempeño.
PALETA_CATEGORICA = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
CMAP_DIVERGENTE = LinearSegmentedColormap.from_list("rojo_verde", ["#d03b3b", "#f0efec", "#0ca30c"])
# Secuencial (una sola tonalidad, claro→oscuro) para magnitudes que no son "ganancia/pérdida", como volatilidad.
CMAP_SECUENCIAL = LinearSegmentedColormap.from_list("azul_secuencial", ["#fcfcfb", "#2a78d6"])
# Diverging azul-gris-rojo para la matriz de correlación (no es un juicio de valor bueno/malo, por eso no usa verde/rojo).
COLORSCALE_CORRELACION = [[0.0, "#e34948"], [0.5, "#f0efec"], [1.0, "#2a78d6"]]
# Histograma de retornos (barras) y curva normal superpuesta.
COLOR_HISTOGRAMA, COLOR_CURVA_NORMAL = "#2a78d6", "#e34948"
if _MODO_FRI and fri_ui.modo_configurado() == "fri2":   # FRI 2.0: degradados, correlación e histogramas con la paleta aprobada
    import fri2.estilos as _estilos_fri2
    CMAP_DIVERGENTE, CMAP_SECUENCIAL = _estilos_fri2.mapas_de_tabla()
    COLORSCALE_CORRELACION = _estilos_fri2.ESCALA_CORRELACION
    COLOR_HISTOGRAMA, COLOR_CURVA_NORMAL = _estilos_fri2.O300, _estilos_fri2.BLACK

# Métricas de riesgo: ventana de volatilidad (días hábiles) y de VaR (~2 años calendario).
VENTANA_VOLATILIDAD = 21
VENTANA_VAR = pd.DateOffset(years=2)

# Ajuste de VaR por liquidez: ventana para el monto transado diario promedio,
# y multiplicador heurístico aplicado al VaR del cuartil menos líquido.
VENTANA_LIQUIDEZ = pd.DateOffset(months=3)
MULTIPLICADOR_LIQUIDEZ = 1.3


# El crédito va en DOS lugares a propósito, y no es redundancia: en pantallas
# angostas (celular) Streamlit colapsa el sidebar fuera de la pantalla
# (medido: x=-300, ancho=0 a 390px), así que el crédito del sidebar queda
# escondido detrás del botón de menú y no se ve nunca. Bajo el título se ve
# siempre, en cualquier ancho.
AUTORA = "Belén Muñoz Garvizo"

if not _SOLO_LABFIN and not _MODO_FRI:
    st.title("Mercado Económico Chileno")
    st.caption(
        "Datos del Banco Central de Chile y Yahoo Finance, actualizados diariamente"
        f" · Creado por **{AUTORA}**"
    )

engine = get_engine()


def _hoy_normalizado() -> pd.Timestamp:
    """Fecha de hoy a medianoche, para pasarla COMO ARGUMENTO a las funciones
    cacheadas que dependen de "cuándo es hoy".

    Esas funciones están cacheadas con ttl=3600. Si calcularan la fecha
    adentro, quedaría congelada en la entrada del caché hasta una hora: el
    dashboard seguiría usando el "hoy" de ayer durante la primera hora
    después de medianoche. El síntoma más visible era el contador de la
    columna "Atraso" ("Precio congelado — N días hábiles"), que mostraba el N
    del día anterior.

    Al pasarla como argumento, la fecha forma parte de la clave del caché, así
    que el cambio de día invalida la entrada solo. Dentro del mismo día la
    clave no cambia, por lo que el caché sigue sirviendo igual que antes.
    """
    return reloj.hoy_santiago_ts()  # H3-D2: fecha de Santiago, igual en cualquier zona del servidor


@st.cache_data(ttl=3600)  # cachea 1 hora, para no golpear la BD en cada click
def cargar_series_macro():
    # Sin ORDER BY en el SQL a propósito: con ~30.000 filas, Postgres elegía
    # un sort que no entraba en work_mem y se derramaba a disco ("Sort
    # Method: external merge" en EXPLAIN ANALYZE) — medido en producción,
    # esto solo tardaba 14.4s. Se ordena en pandas después de traer los
    # datos (más rápido: ~0.8s totales) en vez de pedirle a Postgres que
    # ordene 30k+ filas en el propio SELECT.
    query = "SELECT nombre, fecha, valor FROM series_macro"
    df = pd.read_sql(query, engine).sort_values("fecha")
    # Descarta filas con valor NaN (dato no disponible, ej. una sesión de
    # Yahoo Finance incompleta al momento de descargar) para que ningún
    # cálculo aguas abajo tome silenciosamente NaN como "el último valor" —
    # así, el último valor real que queda es siempre uno válido, con su
    # fecha real (nunca la fecha de hoy con un dato viejo disfrazado).
    return pf.filtrar_series_macro(df.dropna(subset=["valor"]))   # M-Y1: sin las series que venían de Yahoo


@st.cache_data(ttl=3600)
def cargar_precios_acciones(tickers: tuple | None = None, fecha_inicio=None, fecha_fin=None):
    # Mismo motivo que cargar_series_macro: sin ORDER BY en el SQL. Acá el
    # impacto es mucho mayor por el tamaño de la tabla (~206.000 filas y
    # creciendo ~164/día) — medido en producción, el ORDER BY en Postgres
    # (con el sort derramado a disco) hacía que esta consulta tardara
    # 60-72 segundos, de forma consistente y repetible (no un cold-start
    # de Neon: se probó 3 veces seguidas en la misma conexión ya "tibia" y
    # dio 60-67s las tres veces). Sin el ORDER BY, ordenando en pandas
    # después, baja a ~3.4s -- una mejora de ~20x, verificada con el mismo
    # benchmark antes/después, no asumida.
    #
    # tickers/fecha_inicio/fecha_fin son opcionales -- sin ellos, trae la
    # tabla completa tal cual siempre lo hizo (compatible con todos los
    # call-sites existentes). Filtrar en SQL (en vez de traer todo y
    # filtrar en pandas) usa el índice ix_precios_acciones_ticker_fecha ya
    # existente -- medido con datos reales: 82.1% más rápido para el caso
    # típico del Laboratorio Financiero (50 tickers, 3 años) que traer las
    # ~206.000 filas completas para después descartar el 95%.
    # M-Y1: toda la tabla precios_acciones viene de Yahoo Finance. Sin autorización no se lee (ni entra a la caché).
    if not pf.yahoo_autorizado():
        return pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])
    if tickers is None and fecha_inicio is None and fecha_fin is None:
        query = "SELECT ticker, fecha, precio_cierre, volumen FROM precios_acciones"
        df = pd.read_sql(query, engine)
    else:
        condiciones = []
        params = {}
        if tickers is not None:
            condiciones.append("ticker = ANY(:tickers)")
            params["tickers"] = list(tickers)
        if fecha_inicio is not None:
            condiciones.append("fecha >= :fecha_inicio")
            params["fecha_inicio"] = fecha_inicio
        if fecha_fin is not None:
            condiciones.append("fecha <= :fecha_fin")
            params["fecha_fin"] = fecha_fin
        query = (
            "SELECT ticker, fecha, precio_cierre, volumen FROM precios_acciones WHERE "
            + " AND ".join(condiciones)
        )
        df = pd.read_sql(text(query), engine, params=params)
    df = df.sort_values("fecha")
    # Solo se descarta por precio_cierre NaN, no por volumen: varios
    # benchmarks/ETFs internacionales legítimamente no traen volumen.
    return df.dropna(subset=["precio_cierre"])


@st.cache_data(ttl=3600)
def cargar_ultima_actualizacion():
    query = "SELECT fuente, ultima_actualizacion FROM metadata_actualizacion"
    return pd.read_sql(query, engine)


@st.cache_data(ttl=3600)
def cargar_noticias():
    query = "SELECT fuente, titulo, link, fecha_publicacion FROM noticias ORDER BY fecha_publicacion DESC"
    return pd.read_sql(query, engine)


@st.cache_data(ttl=3600)
def cargar_brief_diario():
    # El más reciente disponible, no estrictamente "hoy": si el cron todavía no
    # corrió hoy (ej. antes de las 6 AM) es mejor mostrar el último brief real
    # que no mostrar nada.
    # `contenido_bilingue` (versión EN/ES + glosario para el PDF) puede no
    # existir todavía como columna si el ALTER TABLE en Railway aún no se
    # corrió: se pide aparte y se degrada a NULL en vez de romper el brief.
    base = "SELECT fecha, contenido, {extra}generado_en FROM brief_diario ORDER BY fecha DESC LIMIT 1"
    try:
        return pd.read_sql(base.format(extra="contenido_bilingue, "), engine)
    except Exception:
        df = pd.read_sql(base.format(extra=""), engine)
        df["contenido_bilingue"] = None
        return df


@st.cache_data(ttl=3600)
def cargar_briefs_historicos():
    """Ediciones del Brief Premercado que guardó el cron (una por fecha). Solo lectura, para Informes (historial y archivo)."""
    try:
        return pd.read_sql("SELECT fecha, contenido, contenido_bilingue, generado_en FROM brief_diario ORDER BY fecha DESC", engine)
    except Exception:   # base sin la columna contenido_bilingue: el historial muestra el texto
        return pd.read_sql("SELECT fecha, contenido, generado_en FROM brief_diario ORDER BY fecha DESC", engine)


@st.cache_data(ttl=3600)
def generar_pdf_brief_edicion(fecha_iso: str) -> bytes:
    """PDF de una edición del formato nuevo, con los indicadores disponibles AL DÍA de la edición (Informes → historial)."""
    import brief_pdf
    import daily_brief as _daily
    from sqlalchemy import text as _sql
    condicion = "fecha = CAST(:f AS DATE)" if engine.dialect.name == "postgresql" else "substr(fecha, 1, 10) = :f"
    fila = pd.read_sql(_sql(f"SELECT contenido_bilingue FROM brief_diario WHERE {condicion}"), engine, params={"f": fecha_iso})
    if fila.empty or not _daily.es_documento(fila.iloc[0]["contenido_bilingue"]):
        raise ValueError(f"La edición del {fecha_iso} no está en el formato nuevo.")
    doc = _daily.cargar(fila.iloc[0]["contenido_bilingue"])
    hasta = pd.Timestamp(fecha_iso)
    macro, precios = cargar_series_macro(), cargar_precios_acciones()
    macro = macro[pd.to_datetime(macro["fecha"]) <= hasta]
    precios = precios[pd.to_datetime(precios["fecha"]) <= hasta] if not precios.empty else precios
    return brief_pdf.generar(doc, calcular_resumen_mercado(macro, precios), proximos_eventos(hasta.date(), dias=7),
                             rfui.pendiente_2s10s(macro), dif_bcp_bcu.ultimas_observaciones(calcular_serie_inflacion_breakeven(macro)))


def calcular_cambios_periodo(serie: pd.Series) -> dict:
    """% de cambio 1D/1W/1M/YTD de una serie de precios ordenada por fecha,
    respecto al último valor disponible. Compartido entre el heatmap de
    "Acciones IPSA" y la tabla resumen de las 7 Magníficas en "Benchmark"."""
    if len(serie) < 2:
        return {"1D %": None, "1W %": None, "1M %": None, "YTD %": None}

    ultimo = serie.iloc[-1]
    fecha_ultima = serie.index[-1]

    def cambio_desde(dias_atras):
        objetivo = fecha_ultima - pd.Timedelta(days=dias_atras)
        previos = serie[serie.index <= objetivo]
        return (ultimo / previos.iloc[-1] - 1) * 100 if not previos.empty else None

    inicio_anio = serie[serie.index >= pd.Timestamp(fecha_ultima.year, 1, 1)]
    cambio_ytd = (ultimo / inicio_anio.iloc[0] - 1) * 100 if not inicio_anio.empty else None

    return {
        "1D %": cambio_desde(1),
        "1W %": cambio_desde(7),
        "1M %": cambio_desde(30),
        "YTD %": cambio_ytd,
    }


def calcular_spread_2s10s(df_macro: pd.DataFrame) -> dict | None:
    """Spread 2s10s (UST10Y - UST2Y) con marca de curva invertida si es negativo.

    H3-01: el Resumen y el Brief PDF ya NO usan esta función (usan rfui.pendiente_2s10s, de la curva H.15 en una fecha
    común). Queda solo para la Defensa Top-Down, cuya calculadora de costo de capital precarga su «ust10»: cambiarla
    altera ese modelo y requiere una autorización aparte. Mezcla ^TNX de Yahoo con el proxy de futuros 2YY=F, cada uno
    en su última fecha."""
    # Mismos strings "nombre" que scripts/actualizar_bcch.py usa al guardar la serie.
    ust10 = df_macro[df_macro["nombre"] == "Bono del Tesoro de EEUU a 10 años (UST10Y)"].sort_values("fecha")
    ust2 = df_macro[df_macro["nombre"] == "Bono del Tesoro de EEUU a 2 años (UST2Y, proxy 2YY=F)"].sort_values("fecha")
    if ust10.empty or ust2.empty:
        return None
    ust10_valor = float(ust10["valor"].iloc[-1])
    ust2_valor = float(ust2["valor"].iloc[-1])
    spread = ust10_valor - ust2_valor
    return {
        "ust10": ust10_valor,
        "ust2": ust2_valor,
        "spread": spread,
        "invertida": spread < 0,
        "fecha": ust10["fecha"].iloc[-1],
    }


TEXTO_2S10S_NO_DISPONIBLE = (
    "2s10s spread not available: there is no date with both the 2-year and the 10-year Treasury yields (H.15)."
)


def _texto_cifra_2s10s(spread: float) -> str:
    """El 2s10s en pp con 2 decimales. Si se lee 0.00 pero no es cero, se aclara su signo: la marca de curva invertida
    sigue al signo sin redondear, y la cifra no debe contradecirla (H3-A)."""
    texto = f"{formato_numerico.cifra(spread, 2, True)} pp"
    if spread != 0 and formato_numerico.cifra(spread, 2) == "0,00":
        if spread < 0:
            texto += " (slightly negative: the 10-year yield is just below the 2-year)"
        else:
            texto += " (slightly positive: the 10-year yield is just above the 2-year)"
    return texto


NOMBRE_BCP_10Y = "Bono BCCh en pesos (BCP) a 10 años - tasa mercado secundario"
NOMBRE_BCU_10Y = "Bono BCCh en UF (BCU) a 10 años - tasa mercado secundario"
# Nombre (y etiqueta visible en el selector de Indicadores macro) de la serie calculada; I-6b-2: antes «Inflación
# breakeven (...)». No se guarda en ninguna parte: se arma en cada carga.
NOMBRE_BREAKEVEN = dif_bcp_bcu.NOMBRE_SERIE

# H1: nombre visible en el selector de Indicadores macro para series cuya clave en la base es engañosa. Solo
# presentación: la opción, la selección y el filtrado siguen usando la clave original (format_func del selector).
ALIAS_SERIES_MACRO = {NOMBRE_TASA_EEUU: "Tasa efectiva de fondos federales de EE. UU."}


def calcular_serie_inflacion_breakeven(df_macro: pd.DataFrame) -> pd.Series:
    """Diferencial BCP − BCU a 10 años, en puntos porcentuales: tasa BCP nominal
    a 10 años − tasa BCU real a 10 años (I-6b-2: el nombre de la función se
    conserva). Es una aproximación a la compensación por inflación incorporada
    en las tasas de mercado, no la inflación esperada (ver
    diferencial_bcp_bcu.py). Serie indexada por fecha, alineada automáticamente
    (pandas) entre ambas series de origen; se descartan fechas donde falta
    una de las dos."""
    bcp = df_macro[df_macro["nombre"] == NOMBRE_BCP_10Y].sort_values("fecha").set_index("fecha")["valor"]
    bcu = df_macro[df_macro["nombre"] == NOMBRE_BCU_10Y].sort_values("fecha").set_index("fecha")["valor"]
    if bcp.empty or bcu.empty:
        return pd.Series(dtype=float)
    return (bcp - bcu).dropna()


@st.cache_data(ttl=3600)
def calcular_insumos_capm(df_macro: pd.DataFrame, df_acciones: pd.DataFrame) -> dict:
    """H3-B: insumos del CAPM en pesos (capm_chile.py). Rf_CLP = BCP10 − spread soberano (Damodaran, misma versión que
    la prima), el ETF proxy ECH convertido a CLP con el dólar observado por fecha de transacción, la PDBC histórica
    (excesos de retorno por intervalo) y la PDBC vigente (solo para Sharpe/Treynor, que no cambian de definición).
    Ya no se calcula BCP10 − UST10 como «prima de riesgo país» ni una prima de mercado histórica."""
    df_macro = df_macro.assign(fecha=pd.to_datetime(df_macro["fecha"]))

    def _serie(nombre):
        return df_macro[df_macro["nombre"] == nombre].sort_values("fecha").set_index("fecha")["valor"].astype(float)

    pdbc = _serie(capm_chile.NOMBRE_PDBC)
    df_acciones = df_acciones.assign(fecha=pd.to_datetime(df_acciones["fecha"]))
    ech = df_acciones[df_acciones["ticker"] == capm_chile.TICKER_ETF_PROXY].sort_values("fecha").set_index("fecha")
    mercado_clp = capm_chile.etf_en_clp(ech["precio_cierre"].astype(float), ech["volumen"], _serie(capm_chile.NOMBRE_OBSERVADO))
    return {
        "rf_cl": float(pdbc.iloc[-1]) if len(pdbc) else None,
        "tasa_libre_clp": capm_chile.tasa_libre_clp(_serie(capm_chile.NOMBRE_BCP10)),
        "pdbc": pdbc,
        "mercado_clp": mercado_clp,
        "ech_usd": ech["precio_cierre"].astype(float),
        "historica": capm_chile.rentabilidad_historica_anual_pct(mercado_clp, capm_chile.PRINCIPAL.anios),
    }


@st.cache_data(ttl=3600)
def calcular_insumos_capm_usd(df_macro: pd.DataFrame, df_acciones: pd.DataFrame) -> dict:
    """H3-B2: DGS10 (H.15), EFFR histórica (excesos ex post) y SPY sin precios congelados (capm_eeuu.py)."""
    df_macro = df_macro.assign(fecha=pd.to_datetime(df_macro["fecha"]))

    def _serie(nombre):
        return df_macro[df_macro["nombre"] == nombre].sort_values("fecha").set_index("fecha")["valor"].astype(float)

    df_acciones = df_acciones.assign(fecha=pd.to_datetime(df_acciones["fecha"]))
    spy = df_acciones[df_acciones["ticker"] == capm_eeuu.TICKER_MERCADO].sort_values("fecha").set_index("fecha")
    mercado = capm_eeuu.mercado_usd(spy["precio_cierre"].astype(float), spy["volumen"])
    return {
        "tasa": capm_eeuu.tasa_libre_usd(_serie(capm_eeuu.NOMBRE_DGS10)),
        "effr": _serie(capm_eeuu.NOMBRE_EFFR),
        "mercado": mercado,
        "dji": df_acciones[df_acciones["ticker"] == TICKER_DOW_JONES].sort_values("fecha").set_index("fecha")["precio_cierre"].astype(float),
        "historica": capm_chile.rentabilidad_historica_anual_pct(mercado, 2),
    }


@st.cache_data(ttl=3600)
def calcular_comparacion_betas_dow(df_acciones: pd.DataFrame, df_macro: pd.DataFrame) -> pd.DataFrame:
    """H3-B2: Beta MCO de cada acción del Dow Jones con la especificación principal, las alternativas y el método
    anterior (diaria 1 año contra ^DJI), para comparar antes/después. La última fila es la mediana."""
    insumos = calcular_insumos_capm_usd(df_macro, df_acciones)
    df_acciones = df_acciones.assign(fecha=pd.to_datetime(df_acciones["fecha"]))
    filas = []
    for ticker in TICKERS_DOW_JONES:
        datos = df_acciones[df_acciones["ticker"] == ticker].sort_values("fecha").set_index("fecha")
        if len(datos) < 2:
            continue
        precio = datos["precio_cierre"].astype(float)
        fila = {"Ticker": ticker, "Anterior (diaria 1 año, ^DJI)": capm_chile.beta_metodo_anterior(precio, insumos["dji"])}
        for esp in (capm_chile.PRINCIPAL,) + capm_chile.ALTERNATIVAS:
            reg = capm_eeuu.estimar(precio, datos["volumen"], insumos["mercado"], insumos["effr"], esp)
            fila[esp.nombre] = reg.beta if reg is not None else None
        filas.append(fila)
    tabla = pd.DataFrame(filas).set_index("Ticker").astype(float).round(3)
    if not tabla.empty:
        tabla.loc["Mediana"] = tabla.median(numeric_only=True).round(3)
    return tabla


@st.cache_data(ttl=3600)
def calcular_comparacion_betas_ipsa(df_acciones: pd.DataFrame, df_macro: pd.DataFrame) -> pd.DataFrame:
    """H3-B: Beta MCO de cada acción del IPSA con la especificación principal, las alternativas y el método anterior
    (diaria 1 año contra ECH en USD), para comparar antes/después. La última fila es la mediana."""
    insumos = calcular_insumos_capm(df_macro, df_acciones)
    df_acciones = df_acciones.assign(fecha=pd.to_datetime(df_acciones["fecha"]))
    filas = []
    for ticker in TICKERS_IPSA:
        datos = df_acciones[df_acciones["ticker"] == ticker].sort_values("fecha").set_index("fecha")
        if len(datos) < 2:
            continue
        precio = datos["precio_cierre"].astype(float)
        fila = {"Ticker": ticker.replace(".SN", ""),
                "Anterior (diaria 1 año, ECH USD)": capm_chile.beta_metodo_anterior(precio, insumos["ech_usd"])}
        for esp in (capm_chile.PRINCIPAL,) + capm_chile.ALTERNATIVAS:
            reg = capm_chile.estimar(precio, datos["volumen"], insumos["mercado_clp"], insumos["pdbc"], esp)
            fila[esp.nombre] = reg.beta if reg is not None else None
        filas.append(fila)
    tabla = pd.DataFrame(filas).set_index("Ticker").astype(float).round(3)
    if not tabla.empty:
        tabla.loc["Mediana"] = tabla.median(numeric_only=True).round(3)
    return tabla


def _mostrar_banner_apagon(df_precios: pd.DataFrame, tickers: list, nombre_universo: str) -> None:
    """Banner a nivel de pestaña (visualmente distinto del "Atraso" por
    fila del heatmap) que avisa cuando la fuente dejó de refrescar un tramo
    amplio del universo de acciones usado en esa pestaña — ver
    detectar_apagon_mercado para el criterio exacto. No hace nada si no
    detecta apagón, así que desaparece solo apenas la fuente se ponga al
    día, y se activaría solo ante un apagón futuro sin tocar código."""
    apagon = detectar_apagon_mercado(df_precios, tickers)
    if apagon is None:
        return
    # H3-D1: si el atraso se contó con un calendario no verificado (aproximación de lunes a viernes), no se afirma el
    # apagón: se advierte como posible.
    aproximado = apagon.get("aproximado", False)
    st.error(
        f"⚠️ **{'Posible apagón de datos' if aproximado else 'Apagón de datos detectado'}**: el "
        f"{fmt_cl(apagon['pct_afectado'] * 100, '.0f')}% de "
        f"{nombre_universo} no ha recibido precios nuevos de Yahoo Finance desde el "
        f"{apagon['fecha_apagon'].strftime('%Y-%m-%d')}. Esto afecta a un tramo amplio "
        "del mercado en esta fuente, no a acciones específicas — los cálculos de esta "
        "pestaña (retorno, volatilidad, Beta, correlación, optimización, etc.) usan el "
        "último dato real disponible antes del apagón."
        + (" Los días sin precio se contaron de lunes a viernes, porque el calendario de la bolsa todavía no está "
           "verificado: un feriado largo podría explicar parte del atraso." if aproximado else "")
    )


def _texto_atraso(atrasado: bool, dias_habiles_atraso: int, aproximado: bool = False) -> str:
    """Texto de la columna "Atraso" del heatmap: explícito sobre cuántos días
    hábiles lleva sin refrescarse el precio, en vez de un ícono booleano que
    no dice cuánto atraso hay. "Al día" (no "0 días") cuando no hay atraso,
    para no insinuar una cuenta que no se está mostrando. Con `aproximado`
    (H3-D1: el calendario de la bolsa no está verificado para ese tramo) el
    número se presenta como aproximado, no como una cuenta exacta."""
    if atrasado:
        return f"Precio congelado — {'unos ' if aproximado else ''}{dias_habiles_atraso} días hábiles{' (aprox.)' if aproximado else ''}"
    return "Al día"


def _color_gradiente_hex(cmap, valor, vmin, vmax) -> tuple[str, str] | None:
    """Replica a mano el color que Styler.background_gradient() calcularía
    para `valor` dentro de [vmin, vmax] con el colormap `cmap` — necesario
    porque st.dataframe() (el renderer real de la tabla) no soporta HTML
    dentro de las celdas, así que el heatmap con tooltips se arma como HTML
    propio en vez de con un Styler, y hay que reproducir el color a mano.

    Devuelve (color_fondo, color_texto): pandas Styler.background_gradient()
    elige automáticamente texto oscuro o claro según la luminancia del
    fondo (parámetro text_color_threshold) para que siga siendo legible en
    todo el gradiente, no solo en los extremos más saturados -- acá se
    replica ese cálculo a mano por el mismo motivo de arriba. Sin esto, un
    valor cercano al centro del gradiente (fondo casi blanco/beige) queda
    con texto claro fijo encima y se ve lavado/ilegible -- reportado en
    producción con la columna 1D % (variaciones chicas, fondo casi neutro)."""
    if pd.isna(valor) or vmax == vmin:
        return None
    fraccion = (valor - vmin) / (vmax - vmin)
    fraccion = min(max(fraccion, 0.0), 1.0)
    r, g, b, _a = cmap(fraccion)
    r255, g255, b255 = int(r * 255), int(g * 255), int(b * 255)
    luminancia = 0.299 * r255 + 0.587 * g255 + 0.114 * b255
    color_texto = "#1a1a1a" if luminancia > 150 else "#f5f5f5"
    return f"rgb({r255}, {g255}, {b255})", color_texto


def _armar_tooltip(bloques: list) -> str:
    """Une los bloques de un tooltip (nombre + explicaciones) con un
    separador visual, saltándose los que vinieron vacíos (ej.
    explicacion_atribucion() cuando no hay Beta disponible)."""
    return "<hr>".join(bloque for bloque in bloques if bloque)


def _renderizar_heatmap_con_tooltips(
    df_resumen: pd.DataFrame,
    columnas_pct: list,
    columnas_secuenciales: list,
    formato: dict,
    construir_tooltip,
) -> str:
    """Arma el heatmap de desempeño completo como una tabla HTML propia
    (en vez de un Styler + st.dataframe), para poder poner un tooltip con
    :hover en el nombre de cada ticker DENTRO de la misma tabla —
    st.dataframe no permite HTML arbitrario en las celdas, es justo lo que
    forzó a la versión anterior a mostrar los tooltips en una tabla aparte.

    Reproduce a mano el color de fondo que antes hacía
    Styler.background_gradient(): divergente compartido (-max_abs,
    +max_abs, calculado sobre TODAS las columnas de columnas_pct juntas)
    para columnas_pct, y secuencial POR COLUMNA (su propio min/max — mismo
    comportamiento por defecto de Styler cuando no se le pasa vmin/vmax)
    para columnas_secuenciales. Las filas atrasadas (`_atrasado_bool`)
    grisan texto y anulan el color de fondo, igual que antes.

    `construir_tooltip(ticker, fila)` arma el contenido HTML del tooltip
    para esa fila — lo decide quien llama, porque el IPSA y el Dow Jones
    quieren contenido distinto (el Dow Jones no conecta con el modelo de
    atribución del IPSA, que no le aplica)."""
    max_abs = df_resumen[columnas_pct].abs().max().max()
    max_abs = max_abs if pd.notna(max_abs) and max_abs > 0 else 1
    minmax_secuencial = {
        col: (df_resumen[col].min(), df_resumen[col].max()) for col in columnas_secuenciales
    }
    columnas_mostradas = [c for c in df_resumen.columns if not c.startswith("_")]  # H3-B: columnas internas

    filas_html = []
    for ticker, fila in df_resumen.iterrows():
        atrasado = bool(fila["_atrasado_bool"])
        estilo_texto = "color:#898781;" if atrasado else ""

        tooltip_contenido = construir_tooltip(ticker, fila)
        celda_ticker = tooltip_html(ticker, tooltip_contenido) if tooltip_contenido else ticker
        celdas = [f"<td style='padding:6px 10px; white-space:nowrap; {estilo_texto}'>{celda_ticker}</td>"]

        for columna in columnas_mostradas:
            valor = fila[columna]
            fondo = ""
            if not atrasado:
                resultado_color = None
                if columna in columnas_pct:
                    resultado_color = _color_gradiente_hex(CMAP_DIVERGENTE, valor, -max_abs, max_abs)
                elif columna in columnas_secuenciales:
                    vmin, vmax = minmax_secuencial[columna]
                    resultado_color = _color_gradiente_hex(CMAP_SECUENCIAL, valor, vmin, vmax)
                if resultado_color:
                    color_fondo, color_texto_celda = resultado_color
                    fondo = f"background-color:{color_fondo}; color:{color_texto_celda};"
            if columna in formato and pd.notna(valor):
                texto = a_chileno(formato[columna].format(valor))   # Fase H: mismas cifras que su tooltip
            elif pd.isna(valor):
                texto = "—"
            else:
                texto = str(valor)
            celdas.append(f"<td style='padding:6px 10px; white-space:nowrap; {estilo_texto}{fondo}'>{texto}</td>")

        filas_html.append(f"<tr>{''.join(celdas)}</tr>")

    encabezado = "".join(
        f"<th style='text-align:left; padding:6px 10px; border-bottom:1px solid #4a4a4a; white-space:nowrap;'>{c}</th>"
        for c in ["Ticker"] + columnas_mostradas
    )

    # Nota deliberada: NO se envuelve la tabla en un <div style="overflow-x:
    # auto"> (el patrón habitual para tablas anchas). Un div con overflow-x
    # distinto de "visible" fuerza a overflow-y a pasar a "auto" también
    # (regla del spec CSS: si un eje es "visible" y el otro no, el eje
    # "visible" se fuerza a "auto") — eso recorta verticalmente cualquier
    # tooltip position:absolute que intente sobresalir de esa fila,
    # confirmado con un screenshot real (el tooltip de AGUAS-A aparecía con
    # las primeras líneas cortadas). Sin el wrapper, la tabla puede empujar
    # el ancho de la página en vez de scrollear horizontalmente sola — un
    # trade-off aceptado a propósito para que los tooltips no se corten.
    return (
        TOOLTIP_CSS
        + "<table style='width:100%; border-collapse:collapse; font-size:0.88rem;'>"
        + f"<tr>{encabezado}</tr>"
        + "".join(filas_html)
        + "</table>"
    )


@st.cache_data(ttl=3600)
def calcular_resumen_ipsa(df_todas: pd.DataFrame, df_macro: pd.DataFrame, hoy: pd.Timestamp) -> pd.DataFrame:
    """% de cambio 1D/1W/1M/YTD, Beta (vs el proxy del IPSA), volatilidad y
    costo de capital CAPM (local y ajustado por riesgo país) para cada acción
    del IPSA."""
    # pd.read_sql devuelve la columna "fecha" (tipo DATE en Postgres) como
    # datetime.date en vez de Timestamp; se convierte para poder comparar
    # fechas e indexar por Timedelta más abajo.
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))

    proxy = (
        df_todas[df_todas["ticker"] == TICKER_PROXY_IPSA]
        .sort_values("fecha")
        .set_index("fecha")["precio_cierre"]
    )
    retornos_proxy = proxy.pct_change()

    capm_insumos = calcular_insumos_capm(df_macro, df_todas)
    rf_cl = capm_insumos["rf_cl"]                     # PDBC vigente: solo Sharpe y Treynor (definición sin cambios)
    tasa_clp = capm_insumos["tasa_libre_clp"]
    rf_clp = tasa_clp["rf_clp"] if tasa_clp else None

    filas = []
    for ticker in TICKERS_IPSA:
        serie = (
            df_todas[df_todas["ticker"] == ticker]
            .sort_values("fecha")
            .set_index("fecha")["precio_cierre"]
        )
        if len(serie) < 2:
            continue

        fecha_ultima = serie.index[-1]
        cambios = calcular_cambios_periodo(serie)

        # H3-B: β y α de Jensen = MCO de excesos de retorno SEMANALES de 2 años (misma moneda, CLP) sobre el ETF proxy
        # ECH convertido a pesos (capm_chile.py). Estimación provisional: ECH no es el IPSA oficial.
        datos_ticker = df_todas[df_todas["ticker"] == ticker].sort_values("fecha").set_index("fecha")
        regresion = capm_chile.estimar(
            datos_ticker["precio_cierre"].astype(float), datos_ticker["volumen"], capm_insumos["mercado_clp"], capm_insumos["pdbc"],
        )
        beta = regresion.beta if regresion is not None else None
        alfa_anual = capm_chile.alfa_anual_pct(regresion)

        # Ventana de un año de la versión anterior: SOLO para el retorno realizado de Sharpe y Treynor (sin cambios).
        un_anio_atras = fecha_ultima - pd.Timedelta(days=365)
        retornos_ticker = serie.pct_change()
        conjunto = pd.concat(
            [
                retornos_ticker[retornos_ticker.index >= un_anio_atras],
                retornos_proxy[retornos_proxy.index >= un_anio_atras],
            ],
            axis=1, join="inner", keys=["ticker", "mercado"],
        ).dropna()

        # Fecha del último dato "real": Yahoo Finance suele repetir el mismo
        # precio de cierre por varias semanas para tickers .SN antes de
        # refrescarlo, así que no basta con mirar la última fila descargada.
        cambia = serie.ne(serie.shift(1))
        cambia.iloc[0] = True  # el primer dato de la serie siempre cuenta como real
        ultima_fecha_real = serie.index[cambia][-1]

        # `hoy` llega como argumento (ver _hoy_normalizado): calcularlo acá lo
        # congelaría en el caché junto con el resto del resultado.
        # H3-D1: sesiones del calendario de la Bolsa de Santiago (aproximación de lunes a viernes mientras no esté
        # verificado) y el umbral único de atraso.
        conteo_atraso = calf.sesiones_entre(calf.calendario_de_instrumento(ticker), ultima_fecha_real, hoy)
        dias_habiles_atraso = conteo_atraso.sesiones
        atrasado = conteo_atraso.atrasado()

        # Volatilidad anualizada: rolling 21 días hábiles sobre retornos "reales"
        # únicamente (se excluyen los días de precio congelado — un retorno de 0%
        # por dato congelado no es volatilidad real cero, es ausencia de dato).
        retornos_reales_ticker = retornos_ticker[cambia].dropna()
        volatilidad_anualizada = (
            retornos_reales_ticker.tail(VENTANA_VOLATILIDAD).std() * (252 ** 0.5) * 100
            if len(retornos_reales_ticker) >= VENTANA_VOLATILIDAD
            else None
        )

        # H3-B: Ke = Rf_CLP + β × ERP_Chile (Damodaran). El riesgo país va una sola vez, dentro de ERP_Chile.
        ke_capm = capm_chile.ke(rf_clp, beta)

        retorno_real_1y = (
            ((1 + conjunto["ticker"]).prod() - 1) * 100
            if len(conjunto) >= 30
            else None
        )

        # Sharpe y Treynor: mismos ingredientes ya calculados arriba
        # (retorno realizado del último año, Rf, volatilidad, Beta), sin
        # ninguna consulta ni cálculo nuevo.
        exceso_retorno = (
            retorno_real_1y - rf_cl
            if retorno_real_1y is not None and rf_cl is not None
            else None
        )
        sharpe = (
            exceso_retorno / volatilidad_anualizada
            if exceso_retorno is not None and volatilidad_anualizada not in (None, 0)
            else None
        )
        # H3-B: Treynor con los MISMOS intervalos, moneda y tasa libre que la beta; «no interpretable» si la beta es
        # negativa, cercana a cero (IC 95 % incluye el 0) o no estimable.
        treynor, _motivo_treynor = capm_chile.treynor_pct(regresion)

        filas.append({
            "Ticker": ticker.replace(".SN", ""),
            "1D %": cambios["1D %"],
            "1W %": cambios["1W %"],
            "1M %": cambios["1M %"],
            "YTD %": cambios["YTD %"],
            "Beta MCO": beta,
            "Beta Blume": regresion.beta_blume if regresion is not None else None,
            "Volatilidad anualizada (%)": volatilidad_anualizada,
            "Ke CAPM (%)": ke_capm,
            "Sharpe": sharpe,
            "Treynor (%)": treynor,
            "Alfa Jensen (%, anual)": alfa_anual[0] if alfa_anual else None,
            "Última actualización": ultima_fecha_real.strftime("%Y-%m-%d"),
            "Atraso": _texto_atraso(atrasado, dias_habiles_atraso, conteo_atraso.aproximado),
            "_atrasado_bool": atrasado,
            "_regresion": regresion,
        })

    return pd.DataFrame(filas).set_index("Ticker")


@st.cache_data(ttl=3600)
def calcular_resumen_dow_jones(df_todas: pd.DataFrame, df_macro: pd.DataFrame, hoy: pd.Timestamp) -> pd.DataFrame:
    """% de cambio 1D/1W/1M/YTD, volatilidad, Sharpe y, desde H3-B2, el CAPM en dólares de cada acción del Dow Jones:
    β y α de Jensen por MCO de excesos de retorno semanales de 2 años sobre SPY (proxy explícito del mercado de
    EE. UU.), con la EFFR realizada por intervalo, y Ke_USD = DGS10 + β × prima madura (capm_eeuu.py)."""
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))

    datos_proxy = (
        df_todas[df_todas["ticker"] == TICKER_DOW_JONES]
        .sort_values("fecha")
        .set_index("fecha")
    )
    proxy = datos_proxy["precio_cierre"]
    retornos_proxy = proxy.pct_change()

    # Rf de corto plazo para EEUU: Effective Federal Funds Rate — el
    # análogo de EEUU al PDBC que se usa como Rf de corto plazo en el CAPM
    # del IPSA.
    tpm_eeuu = (
        df_macro[df_macro["nombre"] == "Tasa de política monetaria de EEUU (Effective Federal Funds Rate)"]
        .sort_values("fecha")["valor"]
    )
    rf_eeuu = float(tpm_eeuu.iloc[-1]) if len(tpm_eeuu) else None

    # H3-B2: insumos del CAPM en dólares (capm_eeuu.py). rf_eeuu (EFFR vigente) queda solo para Sharpe (sin cambios).
    insumos_usd = calcular_insumos_capm_usd(df_macro, df_todas)
    dgs10 = insumos_usd["tasa"]["dgs10"] if insumos_usd["tasa"] else None

    filas = []
    for ticker in TICKERS_DOW_JONES:
        serie = (
            df_todas[df_todas["ticker"] == ticker]
            .sort_values("fecha")
            .set_index("fecha")["precio_cierre"]
        )
        if len(serie) < 2:
            continue

        fecha_ultima = serie.index[-1]
        cambios = calcular_cambios_periodo(serie)

        un_anio_atras = fecha_ultima - pd.Timedelta(days=365)
        retornos_ticker = serie.pct_change()
        conjunto = pd.concat(
            [
                retornos_ticker[retornos_ticker.index >= un_anio_atras],
                retornos_proxy[retornos_proxy.index >= un_anio_atras],
            ],
            axis=1, join="inner", keys=["ticker", "mercado"],
        ).dropna()
        # H3-B2: β y α = MCO de excesos de retorno semanales de 2 años en USD sobre SPY (EFFR realizada por intervalo).
        # La ventana anterior («conjunto», diaria de 1 año contra ^DJI) queda solo para el retorno realizado de Sharpe.
        datos_ticker = df_todas[df_todas["ticker"] == ticker].sort_values("fecha").set_index("fecha")
        regresion = capm_eeuu.estimar(datos_ticker["precio_cierre"].astype(float), datos_ticker["volumen"],
                                      insumos_usd["mercado"], insumos_usd["effr"])
        beta = regresion.beta if regresion is not None else None
        alfa_anual = capm_chile.alfa_anual_pct(regresion)

        # Mismo criterio de "dato atrasado" que el IPSA (precio congelado,
        # no solo la última fila descargada).
        cambia = serie.ne(serie.shift(1))
        cambia.iloc[0] = True
        ultima_fecha_real = serie.index[cambia][-1]

        # `hoy` llega como argumento, igual que en calcular_resumen_ipsa.
        # H3-D1: estas acciones no tienen registrada su bolsa de listado (NYSE o Nasdaq): el conteo es una aproximación
        # de lunes a viernes rotulada, con el umbral único de atraso.
        conteo_atraso = calf.sesiones_entre(calf.calendario_de_instrumento(ticker), ultima_fecha_real, hoy)
        dias_habiles_atraso = conteo_atraso.sesiones
        atrasado = conteo_atraso.atrasado()

        retornos_reales_ticker = retornos_ticker[cambia].dropna()
        volatilidad_anualizada = (
            retornos_reales_ticker.tail(VENTANA_VOLATILIDAD).std() * (252 ** 0.5) * 100
            if len(retornos_reales_ticker) >= VENTANA_VOLATILIDAD
            else None
        )

        ke_usd = capm_eeuu.ke(dgs10, beta)          # H3-B2: Ke_USD = DGS10 + β × 4,20

        retorno_real_1y = (
            ((1 + conjunto["ticker"]).prod() - 1) * 100
            if len(conjunto) >= 30
            else None
        )

        # Sharpe y Treynor (ver misma nota en calcular_resumen_ipsa).
        exceso_retorno = (
            retorno_real_1y - rf_eeuu
            if retorno_real_1y is not None and rf_eeuu is not None
            else None
        )
        sharpe = (
            exceso_retorno / volatilidad_anualizada
            if exceso_retorno is not None and volatilidad_anualizada not in (None, 0)
            else None
        )
        # H3-B2: Treynor con los mismos intervalos, moneda y tasa que la beta; no interpretable si la beta no lo es.
        treynor, _motivo_treynor = capm_chile.treynor_pct(regresion)

        filas.append({
            "Ticker": ticker,
            "1D %": cambios["1D %"],
            "1W %": cambios["1W %"],
            "1M %": cambios["1M %"],
            "YTD %": cambios["YTD %"],
            "Beta MCO": beta,
            "Beta Blume": regresion.beta_blume if regresion is not None else None,
            "Volatilidad anualizada (%)": volatilidad_anualizada,
            "Ke CAPM USD (%)": ke_usd,
            "Sharpe": sharpe,
            "Treynor (%)": treynor,
            "Alfa Jensen (%, anual)": alfa_anual[0] if alfa_anual else None,
            "Última actualización": ultima_fecha_real.strftime("%Y-%m-%d"),
            "Atraso": _texto_atraso(atrasado, dias_habiles_atraso, conteo_atraso.aproximado),
            "_atrasado_bool": atrasado,
            "_regresion": regresion,
        })

    return pd.DataFrame(filas).set_index("Ticker")


def _p_valor_normal(t_stat: float) -> float:
    """p-valor a dos colas para un estadístico t, aproximando con la normal estándar."""
    return 2 * (1 - 0.5 * (1 + math.erf(abs(t_stat) / math.sqrt(2))))


def _escapar_markdown_matematico(texto: str) -> str:
    """Escapa "$" antes de mostrar texto externo/dinámico (titulares de
    noticias, resumen generado por IA) con st.markdown(). Streamlit
    interpreta cualquier par de "$" como delimitadores de fórmula LaTeX, así
    que un texto con dos signos de peso/dólar (ej. "US$/oz troy ... US$/barril")
    se renderiza como una fórmula ilegible en vez de texto normal."""
    return texto.replace("$", r"\$")


@st.cache_data(ttl=3600)
def calcular_cuartiles_liquidez(df_todas: pd.DataFrame, hoy: pd.Timestamp) -> pd.DataFrame:
    """Monto transado diario promedio (precio × volumen) de los últimos 3
    meses para las 30 acciones del IPSA, clasificado en cuartiles de liquidez."""
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))
    # `hoy` llega como argumento (ver _hoy_normalizado).
    fecha_corte = hoy - VENTANA_LIQUIDEZ

    filas = []
    for ticker in TICKERS_IPSA:
        datos = df_todas[(df_todas["ticker"] == ticker) & (df_todas["fecha"] >= fecha_corte)]
        if datos.empty:
            continue
        monto_diario = (datos["precio_cierre"] * datos["volumen"].fillna(0)).mean()
        filas.append({"Activo": ticker.replace(".SN", ""), "Monto transado diario promedio": monto_diario})

    df_liquidez = pd.DataFrame(filas).set_index("Activo")
    df_liquidez["Cuartil liquidez"] = pd.qcut(
        df_liquidez["Monto transado diario promedio"], 4,
        labels=["Q1 (menos líquido)", "Q2", "Q3", "Q4 (más líquido)"],
    )
    return df_liquidez


@st.cache_data(ttl=3600)
def calcular_var(df_todas: pd.DataFrame, hoy: pd.Timestamp) -> pd.DataFrame:
    """VaR histórico y paramétrico (95% y 99%) para las 5 acciones principales
    y un portafolio hipotético equiponderado, sobre los últimos ~2 años de
    retornos "reales" (excluyendo días de precio congelado). El VaR de cada
    acción individual se multiplica por MULTIPLICADOR_LIQUIDEZ si su liquidez
    (monto transado diario promedio de los últimos 3 meses, contra las 30
    acciones del IPSA) cae en el cuartil menos líquido — el portafolio no se
    ajusta, porque esa clasificación es por acción individual."""
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))
    # `hoy` llega como argumento (ver _hoy_normalizado).
    fecha_corte = hoy - VENTANA_VAR

    retornos_por_ticker = {}
    for ticker in TICKERS_IPSA_PRINCIPALES:
        datos = (
            df_todas[df_todas["ticker"] == ticker]
            .sort_values("fecha")
            .set_index("fecha")
        )
        datos = datos[datos.index >= fecha_corte]
        retornos_por_ticker[ticker.replace(".SN", "")] = calcular_retornos_reales(datos["precio_cierre"], datos["volumen"])

    df_retornos = pd.DataFrame(retornos_por_ticker)
    # Portafolio equiponderado: promedio simple de los 5 retornos, solo en fechas
    # donde los 5 tienen un retorno "real" ese día (skipna=False descarta la
    # fecha completa si a algún componente le falta el dato).
    df_retornos["Portafolio (equiponderado)"] = df_retornos.mean(axis=1, skipna=False)

    df_liquidez = calcular_cuartiles_liquidez(df_todas, hoy)

    filas = []
    for nombre in df_retornos.columns:
        r = df_retornos[nombre].dropna()
        if len(r) < 30:
            continue
        mu, sigma = r.mean(), r.std()

        es_menos_liquido = (
            nombre in df_liquidez.index
            and df_liquidez.loc[nombre, "Cuartil liquidez"] == "Q1 (menos líquido)"
        )
        multiplicador = MULTIPLICADOR_LIQUIDEZ if es_menos_liquido else 1.0

        filas.append({
            "Activo": nombre,
            "n": len(r),
            "Cuartil liquidez": df_liquidez.loc[nombre, "Cuartil liquidez"] if nombre in df_liquidez.index else "—",
            "VaR histórico 95% (%)": -np.percentile(r, 5) * 100 * multiplicador,
            "VaR paramétrico 95% (%)": -(mu + stats.norm.ppf(0.05) * sigma) * 100 * multiplicador,
            "VaR histórico 99% (%)": -np.percentile(r, 1) * 100 * multiplicador,
            "VaR paramétrico 99% (%)": -(mu + stats.norm.ppf(0.01) * sigma) * 100 * multiplicador,
        })

    return pd.DataFrame(filas).set_index("Activo")


@st.cache_data(ttl=3600)
def calcular_distribucion_retornos(df_todas: pd.DataFrame, hoy: pd.Timestamp) -> dict:
    """Retornos diarios "reales" (excluyendo días de precio congelado) de los
    últimos ~2 años para las 5 acciones principales, con skewness y kurtosis
    (exceso de Fisher, 0 = normal) — para contrastar visualmente con el
    supuesto de normalidad del VaR paramétrico."""
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))
    # `hoy` llega como argumento (ver _hoy_normalizado).
    fecha_corte = hoy - VENTANA_VAR

    resultado = {}
    for ticker in TICKERS_IPSA_PRINCIPALES:
        datos = (
            df_todas[df_todas["ticker"] == ticker]
            .sort_values("fecha")
            .set_index("fecha")
        )
        datos = datos[datos.index >= fecha_corte]
        r = calcular_retornos_reales(datos["precio_cierre"], datos["volumen"]).dropna()
        if len(r) < 30:
            continue
        resultado[ticker.replace(".SN", "")] = {
            "retornos": r,
            "skewness": float(stats.skew(r)),
            "kurtosis": float(stats.kurtosis(r)),
        }
    return resultado


@st.cache_data(ttl=3600)
def calcular_peor_escenario_historico(df_todas: pd.DataFrame) -> dict:
    """Peor retorno acumulado de 5 y 10 días hábiles del proxy del IPSA (ECH)
    DENTRO de los datos disponibles — no es el peor caso históricamente
    posible, solo el peor observado en esta muestra."""
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))
    datos_ech = (
        df_todas[df_todas["ticker"] == TICKER_PROXY_IPSA]
        .sort_values("fecha")
        .set_index("fecha")
    )
    retornos_reales = calcular_retornos_reales(datos_ech["precio_cierre"], datos_ech["volumen"]).dropna()

    peor_5d = None
    peor_10d = None
    if len(retornos_reales) >= 5:
        acumulado_5d = retornos_reales.rolling(5).apply(lambda x: (1 + x).prod() - 1, raw=True)
        peor_5d = float(acumulado_5d.min())
    if len(retornos_reales) >= 10:
        acumulado_10d = retornos_reales.rolling(10).apply(lambda x: (1 + x).prod() - 1, raw=True)
        peor_10d = float(acumulado_10d.min())

    return {"peor_5d": peor_5d, "peor_10d": peor_10d, "n_obs": len(retornos_reales)}


@st.cache_data(ttl=3600)
def calcular_matriz_correlacion_ipsa(df_todas: pd.DataFrame) -> pd.DataFrame:
    """Matriz de correlación de retornos diarios "reales" (sin días de precio
    congelado) entre las 30 acciones del IPSA."""
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))

    retornos_por_ticker = {}
    for ticker in TICKERS_IPSA:
        datos = (
            df_todas[df_todas["ticker"] == ticker]
            .sort_values("fecha")
            .set_index("fecha")
        )
        retornos_por_ticker[ticker.replace(".SN", "")] = calcular_retornos_reales(datos["precio_cierre"], datos["volumen"])

    # .corr() usa observaciones pairwise-completas: cada par de acciones se
    # correlaciona solo con las fechas donde ambas tienen un retorno real,
    # sin exigir que las 30 coincidan el mismo día.
    return pd.DataFrame(retornos_por_ticker).corr()


@st.cache_data(ttl=3600)
def calcular_resumen_magnificas(df_todas: pd.DataFrame) -> pd.DataFrame:
    """% de cambio 1D/1W/1M/YTD de las 7 Magníficas — versión simple del
    heatmap de "Acciones IPSA", sin Beta/VaR/CAPM."""
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))

    filas = []
    for ticker in TICKERS_MAGNIFICAS:
        serie = (
            df_todas[df_todas["ticker"] == ticker]
            .sort_values("fecha")
            .set_index("fecha")["precio_cierre"]
        )
        if len(serie) < 2:
            continue
        cambios = calcular_cambios_periodo(serie)
        filas.append({"Ticker": ticker, **cambios})

    return pd.DataFrame(filas).set_index("Ticker")


@st.cache_data(ttl=3600)
def calcular_retornos_mensuales_ipsa(df_todas: pd.DataFrame) -> pd.DataFrame:
    """Retornos mensuales "reales" para las 30 acciones del IPSA: se componen
    los retornos diarios reales (excluyendo días de precio congelado) dentro
    de cada mes calendario, así que un día congelado no aporta un 0% falso a
    ningún mes."""
    df_todas = df_todas.assign(fecha=pd.to_datetime(df_todas["fecha"]))

    retornos_por_ticker = {}
    for ticker in TICKERS_IPSA:
        datos = (
            df_todas[df_todas["ticker"] == ticker]
            .sort_values("fecha")
            .set_index("fecha")
        )
        retornos_reales = calcular_retornos_reales(datos["precio_cierre"], datos["volumen"]).dropna()
        if retornos_reales.empty:
            continue
        mensual = retornos_reales.groupby(retornos_reales.index.to_period("M")).apply(
            lambda x: (1 + x).prod() - 1
        )
        retornos_por_ticker[ticker.replace(".SN", "")] = mensual

    return pd.DataFrame(retornos_por_ticker)


# --- Laboratorio Financiero: helpers + render (se usa tanto en su
# pestaña como en la vista aislada ?vista=labfin) ---
OPCIONES_LABORATORIO = sorted(set(
    TICKERS_LABORATORIO_AMPLIADO + TICKERS_DOW_JONES + TICKERS_MAGNIFICAS + TICKERS_EEUU_ADICIONALES
))


def _muestra_aleatoria_lab(con_restriccion_sectorial: bool, n: int = 50) -> list[str]:
    """Arma una muestra aleatoria de `n` tickers para experimentar con distintas
    composiciones (ver qué tanto cambia la frontera/GMV según qué acciones se elijan).

    Sin restricción: sortea directo de TODO el universo del selector (incluye
    tickers sin sector conocido, como algunos del Dow Jones/Magníficas que no
    están en el universo del Laboratorio) -- la muestra más "libre" posible.

    Con restricción: primero garantiza 2 tickers al azar de cada sector
    obligatorio de la tarea (para que la selección siempre cumpla el mínimo),
    y rellena el resto al azar desde el universo con sector conocido -- nunca
    saca de TICKERS_DOW_JONES/MAGNIFICAS/EEUU_ADICIONALES porque esos tickers
    no siempre tienen sector mapeado en SECTOR_POR_TICKER_LABORATORIO.
    """
    if not con_restriccion_sectorial:
        return random.sample(OPCIONES_LABORATORIO, min(n, len(OPCIONES_LABORATORIO)))

    elegidos = []
    for sector in SECTORES_OBLIGATORIOS_LABORATORIO:
        candidatos_sector = [t for t in TICKERS_LABORATORIO_AMPLIADO if SECTOR_POR_TICKER_LABORATORIO.get(t) == sector]
        elegidos += random.sample(candidatos_sector, min(2, len(candidatos_sector)))
    restantes = [t for t in TICKERS_LABORATORIO_AMPLIADO if t not in elegidos]
    faltan = max(0, n - len(elegidos))
    elegidos += random.sample(restantes, min(faltan, len(restantes)))
    random.shuffle(elegidos)
    return elegidos


FECHA_FIN_TAREA = pd.Timestamp("2026-07-31")
NOMBRE_TREASURY_1Y = "Bono del Tesoro de EEUU a 1 año (Treasury Constant Maturity, H.15)"


# diagnosticar_cobertura() siempre calcula "sesiones teóricas" contra
# ^GSPC (ver portfolio_lab.py) sin importar qué tickers se le pidan -- si
# se prefiltra el DataFrame antes de pasarlo, ^GSPC tiene que quedar
# incluido explícitamente o esa cuenta se rompe (queda vacía).
TICKER_REFERENCIA_COBERTURA = "^GSPC"


def _filtrar_precios_lab(df_precios: pd.DataFrame, tickers, fecha_inicio, fecha_fin) -> pd.DataFrame:
    """Recorta df_precios (~200k+ filas de TODAS las acciones del sistema)
    a solo los tickers y la ventana de fechas que la función cacheada
    correspondiente realmente usa, ANTES de pasarlo -- así @st.cache_data
    hashea solo esa fracción en cada rerun, no el universo completo (ver
    diagnóstico de performance del Laboratorio Financiero: hashear ~200k
    filas en cada cambio de restricción es un costo que se paga incluso
    en un cache-hit)."""
    fecha_inicio_ts = pd.Timestamp(fecha_inicio)
    fecha_fin_ts = pd.Timestamp(fecha_fin)
    fecha = pd.to_datetime(df_precios["fecha"])
    return df_precios[df_precios["ticker"].isin(tickers) & (fecha >= fecha_inicio_ts) & (fecha <= fecha_fin_ts)]


@st.cache_data(ttl=3600)
def preparar_datos_lab_cacheado(df_precios: pd.DataFrame, tickers: tuple, fecha_inicio, fecha_fin) -> dict:
    return lab.preparar_datos_laboratorio(df_precios, list(tickers), fecha_inicio, fecha_fin)


@st.cache_data(ttl=3600)
def calcular_frontera_lab_cacheada(
    df_retornos: pd.DataFrame, rf: float, permitir_short: bool, limite_abs, restriccion_sectorial, usar_ingenua: bool,
) -> dict | None:
    cov_opt = None
    if usar_ingenua:
        cov_opt = lab.matriz_covarianza_diagonal(lab.matriz_covarianza_anual(df_retornos))
    return lab.calcular_frontera(
        df_retornos, rf, permitir_short=permitir_short, limite_abs=limite_abs,
        restriccion_sectorial=restriccion_sectorial, cov_optimizacion=cov_opt,
    )


@st.cache_data(ttl=3600)
def diagnosticar_cobertura_cacheado(df_precios: pd.DataFrame, tickers: tuple, fecha_inicio, fecha_fin) -> dict:
    return lab.diagnosticar_cobertura(df_precios, list(tickers), fecha_inicio, fecha_fin)


# --- Pregunta 2: Modelos de Estructura de Tasas ---
NOMBRE_A_PLAZO_TREASURY = {
    f"Bono del Tesoro de EEUU a {plazo} (Treasury Constant Maturity, H.15)": plazo
    for plazo in et.PLAZOS_ANIOS
}
ANIOS_TAREA_ESTRUCTURA_TASAS = tuple(range(2017, 2027))


def _filtrar_macro_por_nombre(df_macro: pd.DataFrame, nombres) -> pd.DataFrame:
    """Recorta df_macro (~30k filas de TODAS las series del BCCh) a solo
    las series pedidas, ANTES de pasarlo a una función @st.cache_data —
    mismo motivo que _filtrar_precios_lab."""
    return df_macro[df_macro["nombre"].isin(nombres)]


@st.cache_data(ttl=3600)
def _cargar_curva_treasury(df_macro: pd.DataFrame) -> pd.DataFrame:
    """Pivotea las 11 series de Treasury Constant Maturity (una fila por
    fecha, una columna por plazo) para poder ajustar Nelson-Siegel y
    Svensson. Mismas series que ya carga cargar_series_macro() — no hace
    ninguna consulta nueva a la BD."""
    # pd.read_sql devuelve "fecha" (columna DATE en Postgres) como
    # datetime.date, no Timestamp -- se convierte explícitamente para
    # poder comparar con pd.Timestamp(...) más abajo (mismo ajuste que
    # calcular_resumen_ipsa hace con df_todas al principio).
    df = df_macro[df_macro["nombre"].isin(NOMBRE_A_PLAZO_TREASURY)].assign(
        fecha=lambda d: pd.to_datetime(d["fecha"])
    ).copy()
    df["plazo"] = df["nombre"].map(NOMBRE_A_PLAZO_TREASURY)
    pivote = df.pivot_table(index="fecha", columns="plazo", values="valor")
    return pivote.reindex(columns=list(et.PLAZOS_ANIOS.keys()))


def _ultima_fecha_habil_junio(pivote: pd.DataFrame, anio: int):
    """Última fecha de junio de `anio` con curva completa (los 11 plazos
    sin NaN) — el "último día transado de junio" que pide el enunciado."""
    ventana = pivote[(pivote.index >= pd.Timestamp(anio, 6, 1)) & (pivote.index <= pd.Timestamp(anio, 6, 30))]
    ventana = ventana.dropna()
    return ventana.index[-1] if len(ventana) else None


@st.cache_data(ttl=3600)
def _ajustar_modelos_por_anio(pivote: pd.DataFrame, anios: tuple) -> pd.DataFrame:
    """Ajusta Nelson-Siegel y Svensson para el último día hábil de junio
    de cada año en `anios` — devuelve una fila por año con RMSE,
    parámetros de Nelson-Siegel, y las curvas ajustadas (para graficar)."""
    filas = []
    plazos = list(et.PLAZOS_ANIOS.values())
    for anio in anios:
        fecha = _ultima_fecha_habil_junio(pivote, anio)
        if fecha is None:
            continue
        tasas = pivote.loc[fecha].tolist()
        ns = et.ajustar_nelson_siegel(plazos, tasas)
        sv = et.ajustar_svensson(plazos, tasas)
        filas.append({
            "Año": anio,
            "Fecha": fecha.date(),
            "RMSE Nelson-Siegel": ns["rmse"],
            "RMSE Svensson": sv["rmse"],
            "Mejora Svensson (%)": (1 - sv["rmse"] / ns["rmse"]) * 100 if ns["rmse"] else None,
            "β0 (nivel)": ns["parametros"]["beta0"],
            "β1 (pendiente)": ns["parametros"]["beta1"],
            "β2 (curvatura)": ns["parametros"]["beta2"],
            "τ1": ns["parametros"]["tau1"],
            "_tasas_obs": tasas,
            "_ns_ajustado": ns["ajustado"].tolist(),
            "_sv_ajustado": sv["ajustado"].tolist(),
        })
    return pd.DataFrame(filas)


def _grafico_base_frontera() -> go.Figure:
    fig = go.Figure()
    fig.update_layout(xaxis_title="Volatilidad anualizada", yaxis_title="Retorno esperado anualizado", height=550)
    fig.update_xaxes(tickformat=".0%")
    fig.update_yaxes(tickformat=".0%")
    return fig


def _agregar_frontera_a_grafico(fig: go.Figure, resultado: dict, nombre: str, color: str, dash: str = "solid"):
    if resultado is None or not resultado["frontera"]:
        return
    vols, rets = zip(*sorted(resultado["frontera"]))
    fig.add_trace(go.Scatter(
        x=vols, y=rets, mode="lines", line=dict(color=color, width=3, dash=dash), name=nombre,
    ))
    fig.add_trace(go.Scatter(
        x=[resultado["vol_minvar"]], y=[resultado["ret_minvar"]], mode="markers",
        marker=dict(size=12, color=color, symbol="star", line=dict(width=1, color="black")),
        name=f"GMV — {nombre}", showlegend=False,
    ))


def _tabla_pesos(pesos: pd.Series, sector_por_ticker: dict, empresa_por_ticker: dict) -> pd.DataFrame:
    df = pesos.rename("Peso").to_frame()
    df["Empresa"] = [empresa_por_ticker.get(t, t) for t in df.index]
    df["Sector"] = [sector_por_ticker.get(t, "Otro") for t in df.index]
    df.index.name = "Ticker"
    return df.reset_index()[["Ticker", "Empresa", "Sector", "Peso"]].sort_values("Peso", ascending=False)


def render_laboratorio_financiero():
    st.header("Laboratorio Financiero — Frontera Media-Varianza + LMC + Desempeño")
    st.caption(
        "Pestaña independiente para reproducir y **experimentar** con la tarea de Frontera "
        "Media-Varianza (1A) y LMC/Desempeño (1B): cambia el universo, la ventana, las "
        "restricciones y la aversión al riesgo, y observa cómo cambian la frontera, el "
        "portafolio de tangencia y sus estadísticos. No modifica la pestaña "
        "\"Optimización de Portafolios\" existente."
    )

    st.session_state.setdefault("calcular_laboratorio", False)
    if st.button("📊 Cargar Laboratorio Financiero (calcula fronteras, CAPM, Sharpe/Treynor y más)"):
        st.session_state["calcular_laboratorio"] = True
    if not st.session_state["calcular_laboratorio"]:
        st.info(
            "Esta pestaña hace varios cálculos (optimización de fronteras, CAPM, "
            "Sharpe/Treynor, asignación óptima) que no corren automáticamente para "
            "no ralentizar el resto del dashboard. Aprieta el botón de arriba para cargarla."
        )
    else:
        try:
            # Universo completo del Laboratorio (127 tickers, para el banner
            # de apagón y para que el usuario pueda elegir cualquiera de
            # ellos) + ^GSPC (benchmark CAPM y "sesiones teóricas" de
            # diagnosticar_cobertura) -- sigue siendo una fracción del total
            # de tickers del sistema (~200+, incluye Dow Jones y otros).
            df_acciones_lab = cargar_precios_acciones(tickers=tuple(TICKERS_LABORATORIO_AMPLIADO) + ("^GSPC",))
            df_macro_lab = cargar_series_macro()
            _mostrar_banner_apagon(
                df_acciones_lab, TICKERS_LABORATORIO_AMPLIADO, "las acciones del universo del Laboratorio Financiero",
            )

            # ============================================================
            # 1-2. Universo de acciones
            # ============================================================
            st.subheader("1. Universo de acciones (S&P 500)")

            st.session_state.setdefault("lab_tickers", TICKERS_LABORATORIO_50)
            col_muestra1, col_muestra2, col_muestra3 = st.columns(3)
            with col_muestra1:
                if st.button("↺ Usar muestra recomendada de 50 acciones"):
                    st.session_state["lab_tickers"] = TICKERS_LABORATORIO_50
                    st.rerun()
            with col_muestra2:
                if st.button("🎲 Muestra aleatoria (con mínimo sectorial)"):
                    st.session_state["lab_tickers"] = _muestra_aleatoria_lab(con_restriccion_sectorial=True)
                    st.rerun()
            with col_muestra3:
                if st.button("🎲 Muestra aleatoria (sin restricción)"):
                    st.session_state["lab_tickers"] = _muestra_aleatoria_lab(con_restriccion_sectorial=False)
                    st.rerun()
            st.caption(
                "Las dos muestras aleatorias son para **experimentar**: comparar cómo cambia la "
                "frontera/GMV según qué acciones entran, no un requisito de la tarea. La de "
                "\"sin restricción\" puede no cumplir el mínimo de 2 por sector obligatorio — el "
                "aviso de sectores insuficientes de abajo te avisa si pasó."
            )

            tickers_lab = st.multiselect(
                "Acciones seleccionadas", OPCIONES_LABORATORIO, key="lab_tickers",
            )
            st.caption(f"Número de acciones seleccionadas: **{len(tickers_lab)}**")

            conteo_sectorial = lab.contar_por_sector(tickers_lab, SECTOR_POR_TICKER_LABORATORIO)
            cols_sectores = st.columns(len(SECTORES_OBLIGATORIOS_LABORATORIO))
            sectores_insuficientes = []
            for col, sector in zip(cols_sectores, SECTORES_OBLIGATORIOS_LABORATORIO):
                n_sector = conteo_sectorial.get(sector, 0)
                with col:
                    st.metric(sector, n_sector)
                if n_sector < 2:
                    sectores_insuficientes.append(sector)

            if sectores_insuficientes:
                st.warning(
                    "⚠️ La selección actual no cumple el requisito de al menos dos acciones de "
                    f"cada sector de la tarea (falta en: {', '.join(sectores_insuficientes)}). "
                    "El cálculo igual se ejecuta — esto es solo una advertencia."
                )

            if len(tickers_lab) < 2:
                st.error("Elige al menos 2 acciones para continuar.")
                st.stop()

            # ============================================================
            # 3. Ventana temporal
            # ============================================================
            st.subheader("2. Ventana temporal")
            col_v1, col_v2 = st.columns(2)
            with col_v1:
                anios_ventana = st.select_slider(
                    "Ventana histórica (años)", options=[1, 2, 3, 4, 5], value=3, key="lab_ventana_anios",
                )
            with col_v2:
                modo_fecha = st.radio(
                    "Fecha final", ["Modo Tarea (31-07-2026)", "Fecha personalizada"], key="lab_modo_fecha",
                )

            if modo_fecha == "Modo Tarea (31-07-2026)":
                fecha_fin_lab = FECHA_FIN_TAREA
            else:
                fecha_fin_lab = pd.Timestamp(st.date_input(
                    "Fecha final personalizada", value=FECHA_FIN_TAREA.date(), key="lab_fecha_fin_custom",
                ))
            fecha_inicio_lab = fecha_fin_lab - pd.DateOffset(years=anios_ventana)

            df_acciones_lab_filtrado = _filtrar_precios_lab(df_acciones_lab, tickers_lab, fecha_inicio_lab, fecha_fin_lab)
            datos_lab = preparar_datos_lab_cacheado(
                df_acciones_lab_filtrado, tuple(tickers_lab), fecha_inicio_lab, fecha_fin_lab,
            )

            if datos_lab["tickers_excluidos"]:
                lista_excl = ", ".join(f"{t} ({n} obs.)" for t, n in datos_lab["tickers_excluidos"])
                st.warning(f"⚠️ Excluidos por historia insuficiente (< 60 observaciones reales): {lista_excl}.")

            col_f1, col_f2, col_f3, col_f4 = st.columns(4)
            col_f1.metric("Fecha inicial", datos_lab["fecha_inicio"].strftime("%d-%m-%Y"))
            col_f2.metric("Fecha final", datos_lab["fecha_fin"].strftime("%d-%m-%Y"))
            col_f3.metric("Observaciones", fmt_cl(datos_lab['n_observaciones'], ','))
            col_f4.metric("Acciones usadas", len(datos_lab["tickers_validos"]))

            df_acciones_cobertura_filtrado = _filtrar_precios_lab(
                df_acciones_lab, list(datos_lab["tickers_validos"]) + [TICKER_REFERENCIA_COBERTURA],
                fecha_inicio_lab, fecha_fin_lab,
            )
            diagnostico_cobertura = diagnosticar_cobertura_cacheado(
                df_acciones_cobertura_filtrado, tuple(datos_lab["tickers_validos"]), fecha_inicio_lab, fecha_fin_lab,
            )
            sesiones_teoricas = diagnostico_cobertura["sesiones_teoricas"]
            n_perdidas = sesiones_teoricas - datos_lab["n_observaciones"]
            cobertura_pct = (datos_lab["n_observaciones"] / sesiones_teoricas * 100) if sesiones_teoricas else None

            col_cov1, col_cov2, col_cov3, col_cov4 = st.columns(4)
            col_cov1.metric("Sesiones teóricas (vía S&P 500)", fmt_cl(sesiones_teoricas, ','))
            col_cov2.metric("Observaciones comunes usadas", fmt_cl(datos_lab['n_observaciones'], ','))
            col_cov3.metric("Cobertura", f"{fmt_cl(cobertura_pct, '.1f')}%" if cobertura_pct is not None else "—")
            col_cov4.metric("Fechas perdidas", fmt_cl(n_perdidas, ','))

            with st.expander("¿Por qué se perdieron observaciones?"):
                st.caption(
                    "\"Sesiones teóricas\" son los días con retorno real del S&P 500 (`^GSPC`) dentro de "
                    "la ventana, que coincide con el calendario bursátil real. Una fecha se pierde de la "
                    "matriz final si **al menos una** de las acciones elegidas no tiene un retorno real ese "
                    "día, lo cual ocurre por dos motivos distintos: (1) no hay **ninguna fila de precio** en "
                    "la base para esa fecha (dato genuinamente ausente en la fuente), o (2) el precio de "
                    "cierre es idéntico al del día anterior **y** el volumen de ese día es 0 o repite "
                    "exactamente el volumen del día anterior (evidencia de que la fuente dejó de refrescar "
                    "el dato, no de un empate real de mercado). Un precio repetido con volumen propio y "
                    "distinto de cero **sí se conserva** como retorno de 0% real — una auditoría cruzada "
                    "contra una fuente independiente (Nasdaq.com) confirmó que ese tipo de empate suele ser "
                    "un movimiento real de mercado. Alinear las fechas exactamente así entre todas las "
                    "acciones sigue siendo necesario para que la matriz de covarianzas conjunta sea válida — "
                    "basta que una sola acción tenga un día problemático para que ese día se pierda también "
                    "para las demás."
                )
                if diagnostico_cobertura["tabla"].empty:
                    st.caption("Ninguna acción de la selección actual perdió observaciones dentro de la ventana.")
                else:
                    n_con_perdidas = len(diagnostico_cobertura["tabla"])
                    n_total = len(datos_lab["tickers_validos"])
                    st.caption(
                        f"{n_con_perdidas} de {n_total} acciones perdieron al menos un día (dato ausente o "
                        "precio congelado sin evidencia de trading) — la tabla lista todas ellas (no es un "
                        "top parcial), ordenadas de mayor a menor pérdida; las "
                        f"{n_total - n_con_perdidas} restantes tuvieron cobertura completa."
                    )
                    st.dataframe(diagnostico_cobertura["tabla"], use_container_width=True, hide_index=True)

            df_retornos_lab = datos_lab["df_retornos"]
            if len(df_retornos_lab.columns) < 2 or len(df_retornos_lab) < 30:
                st.error("No hay suficientes datos comunes para este universo/ventana. Ajusta la selección.")
                st.stop()

            # ============================================================
            # 4. Estadísticas de las acciones
            # ============================================================
            st.subheader("3. Retornos y estadísticos de las acciones")

            df_stats_lab = lab.estadisticas_activos(
                df_retornos_lab, SECTOR_POR_TICKER_LABORATORIO, EMPRESA_POR_TICKER_LABORATORIO,
            )
            st.dataframe(
                df_stats_lab.style.format({
                    "Retorno esperado": "{:+.2%}", "Volatilidad": "{:.2%}", "Varianza": "{:.4f}",
                }),
                use_container_width=True,
            )

            cov_anual_lab = lab.matriz_covarianza_anual(df_retornos_lab)
            with st.expander("Matriz de correlaciones (heatmap)"):
                corr_lab = df_retornos_lab.corr()
                fig_corr = go.Figure(data=go.Heatmap(
                    z=corr_lab.values, x=corr_lab.columns, y=corr_lab.columns,
                    colorscale=COLORSCALE_CORRELACION, zmin=-1, zmax=1,
                ))
                fig_corr.update_layout(height=650)
                st.plotly_chart(fig_corr, use_container_width=True)

            # ============================================================
            # Rf (se necesita desde acá para poder mostrar tangencia en cualquier frontera)
            # ============================================================
            rf_treasury_serie = (
                df_macro_lab[df_macro_lab["nombre"] == NOMBRE_TREASURY_1Y]
                .assign(fecha=lambda d: pd.to_datetime(d["fecha"]))
                .sort_values("fecha")
                .set_index("fecha")["valor"]
            ) / 100

            rf_modo = st.radio(
                "Tasa libre de riesgo", ["Modo Tarea: Treasury 1Y al 31-07-2026", "Modo experimental (Rf manual)"],
                key="lab_rf_modo",
            )
            if rf_modo == "Modo experimental (Rf manual)":
                rf_lab_pct = st.slider("Rf manual (% anual)", 0.0, 15.0, 4.08, step=0.05, key="lab_rf_manual")
                rf_lab = rf_lab_pct / 100
                fuente_rf_texto = "manual (modo experimental)"
            else:
                serie_hasta_fin = rf_treasury_serie[rf_treasury_serie.index <= fecha_fin_lab]
                if serie_hasta_fin.empty:
                    st.error("No hay datos de Treasury 1Y disponibles hasta la fecha elegida.")
                    st.stop()
                rf_lab = float(serie_hasta_fin.iloc[-1])
                fecha_rf_real = serie_hasta_fin.index[-1]
                fuente_rf_texto = f"Federal Reserve / H.15 (FRED, serie DGS1), observada el {fecha_rf_real.strftime('%d-%m-%Y')}"

            st.info(f"**Rf utilizado: {fmt_cl(rf_lab * 100, '.2f')}% anual** — Fuente: {fuente_rf_texto}.")
            if rf_modo == "Modo experimental (Rf manual)":
                st.caption(
                    "📌 **LMC/Sharpe/Treynor/x\\*** usan el Rf manual puntual de arriba; **CAPM** usa esa misma "
                    "Rf manual pero convertida a una serie diaria constante (÷252) — nunca la serie real de "
                    "Treasury 1Y en este modo."
                )
            else:
                st.caption(
                    "📌 **LMC/Sharpe/Treynor/x\\*** usan el Rf puntual del 31-07-2026 (arriba); **CAPM** usa la "
                    "serie diaria de Treasury 1Y (no un promedio) — mismo instrumento y misma serie, distinto "
                    "uso temporal (valor puntual vs. serie diaria), no dos tasas distintas."
                )

            # Rf que alimenta el CAPM: en Modo Tarea es la serie diaria real de
            # Treasury 1Y (la regresión trabaja con excesos de retorno diarios,
            # así que conserva la variación día a día de la tasa); en Modo
            # experimental es una Rf diaria CONSTANTE derivada de la Rf manual
            # (Rf manual ÷ 252 cada día) — nunca se mezcla la serie real con la
            # manual sin avisarlo. Las medidas ESTÁTICAS (M, LMC, Sharpe,
            # Treynor, x*) siempre usan el valor puntual rf_lab de arriba, nunca
            # un promedio de la serie.
            if rf_modo == "Modo experimental (Rf manual)":
                rf_serie_para_capm = pd.Series(
                    rf_lab, index=[fecha_inicio_lab - pd.Timedelta(days=5), fecha_fin_lab + pd.Timedelta(days=5)],
                )
                nota_capm_rf = (
                    f"En modo experimental, el CAPM usa una Rf diaria **constante** derivada de la Rf manual "
                    f"({fmt_cl(rf_lab*100, '.2f')}% anual ÷ 252 cada día) — no la serie real de Treasury 1Y."
                )
            else:
                rf_serie_para_capm = rf_treasury_serie
                nota_capm_rf = (
                    "El CAPM usa la **serie diaria** de Treasury 1Y (FRED, DGS1) alineada a cada fecha de la "
                    "regresión — no su promedio. Las medidas estáticas (M, LMC, Sharpe, Treynor, x*) usan en "
                    f"cambio el valor **puntual** del 31-07-2026 ({fmt_cl(rf_lab*100, '.2f')}%) mostrado arriba: es el "
                    "mismo instrumento y la misma serie (Treasury 1Y), con distinto **uso temporal** — "
                    "valor puntual de una fecha vs. serie diaria — no dos tasas distintas. La serie diaria "
                    "evita perder la variación de la tasa dentro de la regresión, y el valor puntual es "
                    "consistentemente el que pide la tarea para M/LMC/Sharpe/Treynor."
                )

            st.divider()
            st.markdown("## Parte 1A — Frontera Media-Varianza")

            # ============================================================
            # 5-9 y 21-22. Panel de restricciones ("jugar con los supuestos") + presets
            # ============================================================
            st.subheader("4. Restricciones — jugar con los supuestos")
            st.caption(
                "Estos controles arman la frontera que se grafica más abajo (sección 5). Usa "
                "los presets para saltar directo a cada punto de la tarea, o combina los "
                "controles libremente para experimentar."
            )

            DEFAULTS_LAB = {
                "lab_permitir_short": True, "lab_usar_limite": False, "lab_limite_abs": 0.10,
                "lab_usar_sector": False, "lab_sectores_elegidos": ["Energy", "Industrials"],
                "lab_peso_min_sector": 0.40, "lab_usar_ingenua": False,
            }
            for k, v in DEFAULTS_LAB.items():
                st.session_state.setdefault(k, v)

            PRESETS_LAB = {
                "Punto 2 — Base (short libre)": {
                    "lab_permitir_short": True, "lab_usar_limite": False, "lab_usar_sector": False, "lab_usar_ingenua": False,
                },
                "Punto 3 — Covarianzas ignoradas": {
                    "lab_permitir_short": True, "lab_usar_limite": False, "lab_usar_sector": False, "lab_usar_ingenua": True,
                },
                "Punto 4 — Límite ±10%": {
                    "lab_permitir_short": True, "lab_usar_limite": True, "lab_limite_abs": 0.10,
                    "lab_usar_sector": False, "lab_usar_ingenua": False,
                },
                "Punto 5 — Sin venta corta": {
                    "lab_permitir_short": False, "lab_usar_limite": False, "lab_usar_sector": False, "lab_usar_ingenua": False,
                },
                "Punto 6 — Sin corta + Energy/Industrials≥40%": {
                    "lab_permitir_short": False, "lab_usar_limite": False, "lab_usar_sector": True,
                    "lab_sectores_elegidos": ["Energy", "Industrials"], "lab_peso_min_sector": 0.40,
                    "lab_usar_ingenua": False,
                },
            }
            cols_presets = st.columns(len(PRESETS_LAB))
            for col, (nombre_preset, valores) in zip(cols_presets, PRESETS_LAB.items()):
                with col:
                    if st.button(nombre_preset, key=f"preset_{nombre_preset}"):
                        for k, v in valores.items():
                            st.session_state[k] = v
                        st.rerun()

            col_r1, col_r2 = st.columns(2)
            with col_r1:
                permitir_short_lab = st.checkbox("Permitir venta corta", key="lab_permitir_short")
                usar_limite_lab = st.checkbox("Límite absoluto por acción", key="lab_usar_limite")
                limite_abs_lab = None
                if usar_limite_lab:
                    limite_abs_lab = st.slider(
                        "Máximo |wi|", 0.05, 1.0, step=0.05, key="lab_limite_abs",
                    )
            with col_r2:
                usar_sector_lab = st.checkbox("Restricción sectorial", key="lab_usar_sector")
                restriccion_sectorial_lab = None
                if usar_sector_lab:
                    sectores_elegidos_lab = st.multiselect(
                        "Sector(es)", SECTORES_OBLIGATORIOS_LABORATORIO, key="lab_sectores_elegidos",
                    )
                    peso_min_sector_lab = st.slider(
                        "Peso mínimo conjunto", 0.0, 1.0, step=0.05, key="lab_peso_min_sector",
                    )
                    tickers_sector_lab = [
                        t for t in datos_lab["tickers_validos"]
                        if SECTOR_POR_TICKER_LABORATORIO.get(t) in sectores_elegidos_lab
                    ]
                    if tickers_sector_lab:
                        restriccion_sectorial_lab = (tuple(tickers_sector_lab), peso_min_sector_lab)
                usar_ingenua_lab = st.checkbox(
                    "Ignorar covarianzas al optimizar (Ω_diag)", key="lab_usar_ingenua",
                )

            resultado_actual = calcular_frontera_lab_cacheada(
                df_retornos_lab, rf_lab, permitir_short_lab, limite_abs_lab, restriccion_sectorial_lab, usar_ingenua_lab,
            )

            # ============================================================
            # 5. Resultado de la frontera actual
            # ============================================================
            st.subheader("5. Frontera resultante")

            if resultado_actual is None:
                st.error(
                    "No se pudo calcular la frontera con esta combinación de restricciones "
                    "(¿matriz de covarianza no invertible, o restricciones incompatibles entre sí?)."
                )
            else:
                if resultado_actual["regularizado"]:
                    st.caption(
                        "ℹ️ La matriz de covarianza estaba mal condicionada (activos casi "
                        "colineales) — se aplicó una regularización de Tikhonov ínfima "
                        "(1e-8 × traza(Ω)/n en la diagonal) para poder invertirla."
                    )

                fig_actual = _grafico_base_frontera()
                _agregar_frontera_a_grafico(fig_actual, resultado_actual, "Frontera actual", "#2a78d6")
                fig_actual.add_trace(go.Scatter(
                    x=df_stats_lab["Volatilidad"], y=df_stats_lab["Retorno esperado"],
                    mode="markers", marker=dict(size=7, color="#8a8a8a"), text=df_stats_lab.index,
                    name="Activos individuales",
                ))
                if resultado_actual.get("w_tangencia") is not None:
                    fig_actual.add_trace(go.Scatter(
                        x=[resultado_actual["vol_tangencia"]], y=[resultado_actual["ret_tangencia"]],
                        mode="markers", marker=dict(size=16, color="#e34948", symbol="star", line=dict(width=1, color="black")),
                        name="Tangencia (config. actual)",
                    ))
                st.plotly_chart(fig_actual, use_container_width=True)

                col_g1, col_g2, col_g3, col_g4 = st.columns(4)
                col_g1.metric("GMV — retorno", f"{fmt_cl(resultado_actual['ret_minvar']*100, '.2f')}%")
                col_g2.metric("GMV — volatilidad", f"{fmt_cl(resultado_actual['vol_minvar']*100, '.2f')}%")
                n_efectivo = 1 / float((resultado_actual["w_minvar"] ** 2).sum())
                col_g3.metric("N efectivo de posiciones (GMV)", f"{fmt_cl(n_efectivo, '.1f')}")
                col_g4.metric("Σwi (GMV, validación)", f"{fmt_cl(resultado_actual['w_minvar'].sum()*100, '.2f')}%")

                if usar_limite_lab:
                    st.caption(f"Concentración máxima observada: {fmt_cl(resultado_actual['w_minvar'].abs().max()*100, '.1f')}% (límite: {fmt_cl(limite_abs_lab*100, '.0f')}%).")
                if not permitir_short_lab:
                    st.caption(f"Peso mínimo/máximo en GMV: {fmt_cl(resultado_actual['w_minvar'].min()*100, '.2f')}% / {fmt_cl(resultado_actual['w_minvar'].max()*100, '.2f')}% (sin venta corta: no debería haber negativos).")
                if usar_sector_lab and restriccion_sectorial_lab is not None:
                    peso_sector_actual = resultado_actual["w_minvar"][list(restriccion_sectorial_lab[0])].sum()
                    cumple = "✅" if peso_sector_actual >= restriccion_sectorial_lab[1] - 1e-6 else "⚠️"
                    st.caption(f"{cumple} Peso conjunto de {', '.join(sectores_elegidos_lab)} en GMV: {fmt_cl(peso_sector_actual*100, '.2f')}% (mínimo exigido: {fmt_cl(restriccion_sectorial_lab[1]*100, '.0f')}%).")

                # --- "¿Qué estoy viendo?" — explicación basada en los resultados reales ---
                with st.expander("¿Qué estoy viendo?", expanded=False):
                    texto_explicacion = []
                    if usar_ingenua_lab:
                        frontera_base_cmp = calcular_frontera_lab_cacheada(df_retornos_lab, rf_lab, True, None, None, False)
                        if frontera_base_cmp is not None:
                            diff_vol = (resultado_actual["vol_minvar"] - frontera_base_cmp["vol_minvar"]) * 100
                            texto_explicacion.append(
                                f"Al **ignorar las covarianzas** (Ω_diag) para optimizar, la volatilidad real del GMV "
                                f"sube en **{fmt_cl(diff_vol, '+.2f')} puntos porcentuales** respecto a la frontera correcta "
                                f"({fmt_cl(resultado_actual['vol_minvar']*100, '.2f')}% vs. {fmt_cl(frontera_base_cmp['vol_minvar']*100, '.2f')}%). "
                                "Esto pasa porque la matriz diagonal no \"ve\" que ciertos activos se mueven juntos "
                                "(correlación positiva) o se compensan (correlación negativa) — el optimizador no puede "
                                "aprovechar esa información para diversificar de verdad, así que el resultado, evaluado "
                                "con el riesgo real, es peor."
                            )
                    elif usar_limite_lab:
                        texto_explicacion.append(
                            f"El límite de ±{fmt_cl(limite_abs_lab*100, '.0f')}% por acción reduce el conjunto factible: ya no se "
                            "puede concentrar el portafolio en pocas posiciones grandes (largas o cortas). El GMV con "
                            f"límite tiene {fmt_cl(n_efectivo, '.1f')} posiciones efectivas — compara con la frontera base (sin "
                            "límite) en la sección de comparación de abajo para ver cuánto cambia."
                        )
                    elif not permitir_short_lab and usar_sector_lab:
                        texto_explicacion.append(
                            "Sin venta corta, el conjunto factible ya es más chico (todos los pesos entre 0 y 1). "
                            "Agregar además un piso sectorial (Energy+Industrials ≥ mínimo exigido) lo reduce todavía "
                            "más: el optimizador ya no puede elegir libremente el mix de sectores que minimiza "
                            "varianza, tiene que aceptar una porción mínima de sectores que quizás no son los más "
                            "eficientes en términos de riesgo — por eso la volatilidad del GMV con esta restricción "
                            "suele ser mayor que sin ella."
                        )
                    elif not permitir_short_lab:
                        texto_explicacion.append(
                            "Prohibir la venta corta (wi ≥ 0) elimina todas las combinaciones de pesos negativos que "
                            "la frontera base sí permite — el conjunto factible se reduce, así que la volatilidad "
                            "mínima alcanzable con esta restricción nunca puede ser menor que la de la frontera base "
                            "(compáralas en la sección 7)."
                        )
                    else:
                        texto_explicacion.append(
                            "Esta es la frontera **base**: venta corta permitida, sin límites de concentración ni "
                            "restricciones sectoriales — el conjunto factible más grande posible, y por lo tanto la "
                            "frontera con menor volatilidad para cada nivel de retorno (referencia para comparar "
                            "todas las demás restricciones)."
                        )
                    st.markdown("\n\n".join(texto_explicacion))

                # ============================================================
                # 25. Selector de punto de la frontera
                # ============================================================
                st.subheader("6. Explorar un punto de la frontera")
                if resultado_actual["frontera"]:
                    rets_frontera = [r for _, r in resultado_actual["frontera"]]
                    retorno_objetivo = st.slider(
                        "Retorno objetivo", float(min(rets_frontera)), float(max(rets_frontera)),
                        value=float(resultado_actual["ret_minvar"]), format="%.4f", key="lab_retorno_objetivo",
                    )
                    idx_cercano = int(np.argmin([abs(r - retorno_objetivo) for r in rets_frontera]))
                    pesos_punto = resultado_actual["pesos_frontera"][idx_cercano]
                    vol_punto, ret_punto = resultado_actual["frontera"][idx_cercano]
                    sharpe_punto = (ret_punto - rf_lab) / vol_punto if vol_punto > 0 else None

                    col_p1, col_p2, col_p3 = st.columns(3)
                    col_p1.metric("Retorno del punto más cercano", f"{fmt_cl(ret_punto*100, '.2f')}%")
                    col_p2.metric("Volatilidad", f"{fmt_cl(vol_punto*100, '.2f')}%")
                    col_p3.metric("Sharpe", f"{fmt_cl(sharpe_punto, '.2f')}" if sharpe_punto is not None else "—")

                    resumen_sect_punto = lab.resumen_sectorial(pesos_punto, SECTOR_POR_TICKER_LABORATORIO)
                    st.caption(
                        "Exposición sectorial de este punto: " +
                        ", ".join(f"{s}: {fmt_cl(v*100, '.1f')}%" for s, v in resumen_sect_punto.sort_values(ascending=False).items())
                    )
                    with st.expander("Pesos de este punto de la frontera"):
                        st.dataframe(
                            _tabla_pesos(pesos_punto, SECTOR_POR_TICKER_LABORATORIO, EMPRESA_POR_TICKER_LABORATORIO)
                            .style.format({"Peso": "{:+.2%}"}),
                            use_container_width=True,
                        )
                else:
                    st.info("Esta configuración no generó puntos de frontera para explorar.")

            # ============================================================
            # 10. Comparación de todas las fronteras
            # ============================================================
            st.subheader("7. Comparación de restricciones")
            st.caption("Activa las fronteras que quieras superponer en un solo gráfico.")

            col_chk1, col_chk2, col_chk3, col_chk4, col_chk5 = st.columns(5)
            mostrar_base = col_chk1.checkbox("Frontera base", value=True, key="lab_cmp_base")
            mostrar_ingenua = col_chk2.checkbox("Frontera ingenua", key="lab_cmp_ingenua")
            mostrar_10 = col_chk3.checkbox("±10%", key="lab_cmp_10")
            mostrar_noshort = col_chk4.checkbox("Sin venta corta", key="lab_cmp_noshort")
            mostrar_sector = col_chk5.checkbox("Sin corta + sectorial ≥40%", key="lab_cmp_sector")

            fig_cmp = _grafico_base_frontera()
            tickers_ei_cmp = tuple(
                t for t in datos_lab["tickers_validos"]
                if SECTOR_POR_TICKER_LABORATORIO.get(t) in ("Energy", "Industrials")
            )

            if mostrar_base:
                _agregar_frontera_a_grafico(
                    fig_cmp, calcular_frontera_lab_cacheada(df_retornos_lab, rf_lab, True, None, None, False),
                    "Base", "#2a78d6",
                )
            if mostrar_ingenua:
                _agregar_frontera_a_grafico(
                    fig_cmp, calcular_frontera_lab_cacheada(df_retornos_lab, rf_lab, True, None, None, True),
                    "Ingenua (evaluada con Ω real)", "#eda100", dash="dot",
                )
            if mostrar_10:
                _agregar_frontera_a_grafico(
                    fig_cmp, calcular_frontera_lab_cacheada(df_retornos_lab, rf_lab, True, 0.10, None, False),
                    "±10%", "#1baf7a", dash="dash",
                )
            if mostrar_noshort:
                _agregar_frontera_a_grafico(
                    fig_cmp, calcular_frontera_lab_cacheada(df_retornos_lab, rf_lab, False, None, None, False),
                    "Sin venta corta", "#e34948", dash="dashdot",
                )
            if mostrar_sector and tickers_ei_cmp:
                _agregar_frontera_a_grafico(
                    fig_cmp,
                    calcular_frontera_lab_cacheada(df_retornos_lab, rf_lab, False, None, (tickers_ei_cmp, 0.40), False),
                    "Sin corta + Energy/Industrials≥40%", "#4a3aa7", dash="longdash",
                )
            st.plotly_chart(fig_cmp, use_container_width=True)
            st.caption(
                "Cada restricción reduce (nunca amplía) el conjunto factible respecto a la frontera "
                "base — por eso ninguna otra frontera puede quedar a la izquierda de la base (para el "
                "mismo retorno, siempre necesita igual o más volatilidad, es decir, queda a la derecha "
                "en el eje X)."
            )

            st.divider()
            st.markdown("## Parte 1B — LMC y Desempeño")
            st.caption(
                "Esta parte usa siempre la **frontera base** (venta corta permitida, sin otras "
                "restricciones) del punto 1A.2, independiente de la configuración elegida arriba en "
                "la sección 4 — así lo pide la tarea (1B.2)."
            )

            frontera_base_1b = calcular_frontera_lab_cacheada(df_retornos_lab, rf_lab, True, None, None, False)
            if frontera_base_1b is None or frontera_base_1b.get("w_tangencia") is None:
                st.error("No se pudo calcular el portafolio de tangencia M con la frontera base — revisa el universo elegido.")
            else:
                # ============================================================
                # 12. Portafolio de tangencia M
                # ============================================================
                st.subheader("8. Portafolio de tangencia M")
                w_M = frontera_base_1b["w_tangencia"]
                n_no_cero = int((w_M.abs() > 1e-4).sum())

                col_m1, col_m2, col_m3, col_m4 = st.columns(4)
                col_m1.metric("Retorno esperado anual", f"{fmt_cl(frontera_base_1b['ret_tangencia']*100, '.2f')}%")
                col_m2.metric("Volatilidad anual", f"{fmt_cl(frontera_base_1b['vol_tangencia']*100, '.2f')}%")
                col_m3.metric("Sharpe", f"{fmt_cl(frontera_base_1b['sharpe_tangencia'], '.2f')}")
                col_m4.metric("Activos con peso ≠ 0", n_no_cero)

                st.warning(
                    "⚠️ M es la solución **exacta y sin restricciones** (venta corta libre, sin "
                    "límites): con 50 activos correlacionados, esto típicamente produce pesos "
                    "extremos (posiciones largas y cortas muy grandes) y un Sharpe poco realista — "
                    "es la crítica clásica de Michaud (1989) al \"error-maximizador\" de Markowitz. "
                    "Es la solución que pide el punto 1B.2 de la tarea, no una recomendación de "
                    "inversión."
                )

                tabla_pesos_M = _tabla_pesos(w_M, SECTOR_POR_TICKER_LABORATORIO, EMPRESA_POR_TICKER_LABORATORIO)
                col_pw1, col_pw2 = st.columns(2)
                with col_pw1:
                    st.markdown("**Pesos positivos (top 10)**")
                    st.dataframe(
                        tabla_pesos_M[tabla_pesos_M["Peso"] > 0].head(10).style.format({"Peso": "{:+.2%}"}),
                        use_container_width=True,
                    )
                with col_pw2:
                    st.markdown("**Pesos negativos (top 10)**")
                    st.dataframe(
                        tabla_pesos_M[tabla_pesos_M["Peso"] < 0].sort_values("Peso").head(10).style.format({"Peso": "{:+.2%}"}),
                        use_container_width=True,
                    )
                fig_pesos_M = go.Figure(go.Bar(
                    x=tabla_pesos_M["Ticker"], y=tabla_pesos_M["Peso"],
                    marker_color=["#1baf7a" if p >= 0 else "#e34948" for p in tabla_pesos_M["Peso"]],
                ))
                fig_pesos_M.update_layout(yaxis_title="Peso", height=350)
                fig_pesos_M.update_yaxes(tickformat=".0%")
                st.plotly_chart(fig_pesos_M, use_container_width=True)
                st.caption(
                    f"Suma pesos positivos: {fmt_cl(tabla_pesos_M[tabla_pesos_M['Peso']>0]['Peso'].sum()*100, '+.1f')}% — "
                    f"Suma pesos negativos: {fmt_cl(tabla_pesos_M[tabla_pesos_M['Peso']<0]['Peso'].sum()*100, '+.1f')}% — "
                    f"Suma total: {fmt_cl(tabla_pesos_M['Peso'].sum()*100, '.2f')}% (validación: debe ser 100%)."
                )

                # ============================================================
                # 13. LMC
                # ============================================================
                st.subheader("9. Línea de Mercado de Capitales (LMC)")
                vol_max_lmc = max(
                    frontera_base_1b["vol_tangencia"],
                    max((v for v, _ in frontera_base_1b["frontera"]), default=frontera_base_1b["vol_tangencia"]),
                ) * 1.4
                xs_lmc, ys_lmc, pendiente_lmc = lab.linea_mercado_capitales(
                    rf_lab, frontera_base_1b["ret_tangencia"], frontera_base_1b["vol_tangencia"], vol_max_lmc,
                )
                fig_lmc = _grafico_base_frontera()
                _agregar_frontera_a_grafico(fig_lmc, frontera_base_1b, "Frontera base", "#2a78d6")
                fig_lmc.add_trace(go.Scatter(
                    x=xs_lmc, y=ys_lmc, mode="lines", line=dict(color="#eda100", width=2, dash="dash"), name="LMC",
                ))
                fig_lmc.add_trace(go.Scatter(
                    x=[0], y=[rf_lab], mode="markers", marker=dict(size=12, color="black"), name="Rf (σ=0)",
                ))
                fig_lmc.add_trace(go.Scatter(
                    x=[frontera_base_1b["vol_tangencia"]], y=[frontera_base_1b["ret_tangencia"]],
                    mode="markers", marker=dict(size=16, color="#e34948", symbol="star", line=dict(width=1, color="black")),
                    name="Portafolio M",
                ))
                st.plotly_chart(fig_lmc, use_container_width=True)

                interseccion_ok = abs(ys_lmc[0] - rf_lab) < 1e-9
                pasa_por_M = abs((rf_lab + pendiente_lmc * frontera_base_1b["vol_tangencia"]) - frontera_base_1b["ret_tangencia"]) < 1e-6
                col_l1, col_l2, col_l3 = st.columns(3)
                col_l1.metric("Pendiente LMC (= Sharpe de M)", f"{fmt_cl(pendiente_lmc, '.2f')}")
                col_l2.metric("Intercepta en Rf (σ=0)", "✅" if interseccion_ok else "⚠️")
                col_l3.metric("Pasa exactamente por M", "✅" if pasa_por_M else "⚠️")
                st.caption(f"E(Rc) = Rf + [(E(RM) − Rf)/σM] × σc = {fmt_cl(rf_lab*100, '.2f')}% + {fmt_cl(pendiente_lmc, '.2f')} × σc")

                # ============================================================
                # 14-15. CAPM y test t de Jensen
                # ============================================================
                st.subheader("10. CAPM: M vs. S&P 500")

                datos_sp500_lab = (
                    df_acciones_lab[df_acciones_lab["ticker"] == "^GSPC"]
                    .assign(fecha=lambda d: pd.to_datetime(d["fecha"]))
                    .sort_values("fecha")
                    .set_index("fecha")
                )
                retornos_M = lab.retornos_portafolio(df_retornos_lab, w_M)
                df_capm_lab = lab.preparar_regresion_capm(
                    retornos_M, datos_sp500_lab["precio_cierre"], datos_sp500_lab["volumen"], rf_serie_para_capm,
                )

                if len(df_capm_lab) < 30:
                    st.error("No hay suficientes observaciones comunes entre M, el S&P 500 y Rf para el CAPM.")
                else:
                    exceso_M_lab = df_capm_lab["portafolio"] - df_capm_lab["rf"]
                    exceso_mkt_lab = df_capm_lab["mercado"] - df_capm_lab["rf"]
                    reg_M = calcular_capm_regresion(exceso_M_lab, exceso_mkt_lab)
                    reg_auto_lab = calcular_capm_regresion(exceso_mkt_lab, exceso_mkt_lab)

                    st.caption(
                        f"Regresión sobre retornos diarios en exceso — {len(df_capm_lab)} observaciones "
                        f"comunes ({df_capm_lab.index.min().strftime('%d-%m-%Y')} a "
                        f"{df_capm_lab.index.max().strftime('%d-%m-%Y')})."
                    )
                    st.caption(f"ℹ️ {nota_capm_rf}")

                    col_c1, col_c2 = st.columns(2)
                    col_c1.metric("Alfa diario", f"{fmt_cl(reg_M['alfa']*100, '+.4f')}%")
                    col_c2.metric("Alfa anualizado", f"{fmt_cl(reg_M['alfa']*252*100, '+.2f')}%")
                    col_c3, col_c4 = st.columns(2)
                    col_c3.metric("Beta", f"{fmt_cl(reg_M['beta'], '.3f')}")
                    col_c4.metric("R²", f"{fmt_cl(reg_M['r2'], '.3f')}" if reg_M["r2"] is not None else "—")
                    col_c5, col_c6 = st.columns(2)
                    col_c5.metric("Error estándar de alfa (anual)", f"{fmt_cl(reg_M['se_alfa']*252*100, '.2f')}%")
                    col_c6.metric("IC 95% de alfa (anual)", f"[{fmt_cl(reg_M['ic_95'][0]*252*100, '+.2f')}%, {fmt_cl(reg_M['ic_95'][1]*252*100, '+.2f')}%]")

                    st.caption(
                        f"Validación interna — β(S&P 500 vs. sí mismo) = {fmt_cl(reg_auto_lab['beta'], '.4f')} (≈1) — "
                        f"α = {fmt_cl(reg_auto_lab['alfa']*252*100, '+.4f')}% (≈0)."
                    )

                    st.subheader("11. Test t de Jensen: H0: α = 0 vs. H1: α ≠ 0")
                    col_t1, col_t2, col_t3 = st.columns(3)
                    col_t1.metric("t = α̂ / SE(α̂)", f"{fmt_cl(reg_M['t_alfa'], '.2f')}")
                    col_t2.metric("Grados de libertad", fmt_cl(reg_M['gl'], ','))
                    col_t3.metric("p-value", f"{reg_M['p_valor']:.4g}")

                    if reg_M["p_valor"] < 0.05:
                        st.success(
                            "✅ Se rechaza H0 al 5%: existe evidencia estadística de que el alfa de "
                            "Jensen es distinto de cero."
                        )
                    else:
                        st.info(
                            "ℹ️ No se rechaza H0 al 5%: no existe evidencia estadística suficiente de "
                            "que el alfa de Jensen sea distinto de cero."
                        )

                    st.subheader("12. ¿Es esto consistente con eficiencia de mercado?")
                    alfa_anual_M = reg_M["alfa"] * 252
                    st.markdown(
                        f"El alfa de Jensen anualizado de M es **{fmt_cl(alfa_anual_M*100, '+.2f')}%** "
                        f"(p = {reg_M['p_valor']:.4g}), con β = {fmt_cl(reg_M['beta'], '.2f')} y R² = "
                        f"{fmt_cl(reg_M['r2'], '.2f')} respecto al S&P 500 — un R² bajo significa que la mayor "
                        "parte de la varianza de M no la explica el mercado (consistente con un "
                        "portafolio con posiciones largas y cortas grandes, poco parecido al índice)."
                    )
                    st.warning(
                        "⚠️ **Sesgo in-sample.** El desempeño de M es in-sample: los mismos retornos "
                        "utilizados para escoger los pesos óptimos (maximizar Sharpe dentro de esta "
                        "misma ventana) se utilizan después para evaluar α, Sharpe y Treynor. Esto "
                        "puede generar *data snooping* / *overfitting* y sobreestimar el desempeño "
                        "que M habría tenido fuera de muestra — "
                        f"{'especialmente relevante acá, dado que un alfa anualizado de ' + f'{fmt_cl(alfa_anual_M*100, '+.1f')}%' if abs(alfa_anual_M) > 0.15 else 'aunque en este caso el alfa no es extremo'} "
                        "es exactamente el tipo de resultado que la optimización in-sample tiende a "
                        "inflar."
                    )

                    # ============================================================
                    # 17-19. Sharpe y Treynor: M vs. S&P 500
                    # ============================================================
                    st.subheader("13. Sharpe y Treynor: M vs. S&P 500")

                    ret_anual_M = float(df_capm_lab["portafolio"].mean() * lab.N_RUEDAS_ANIO)
                    vol_anual_M = float(df_capm_lab["portafolio"].std() * (lab.N_RUEDAS_ANIO ** 0.5))
                    ret_anual_mkt = float(df_capm_lab["mercado"].mean() * lab.N_RUEDAS_ANIO)
                    vol_anual_mkt = float(df_capm_lab["mercado"].std() * (lab.N_RUEDAS_ANIO ** 0.5))
                    # Rf puntual (rf_lab, la misma de la tangencia M y la LMC) —
                    # NO el promedio de la serie diaria usada en el CAPM. Ver
                    # nota_capm_rf arriba: el CAPM necesita la serie diaria para
                    # los excesos de retorno, pero Sharpe/Treynor son medidas
                    # estáticas y deben usar la misma Rf puntual que el resto de
                    # la Parte 1B.
                    rf_anual_muestra = rf_lab

                    sharpe_M_lab, treynor_M_lab = lab.sharpe_treynor(ret_anual_M, vol_anual_M, rf_anual_muestra, reg_M["beta"])
                    sharpe_mkt_lab, treynor_mkt_lab = lab.sharpe_treynor(ret_anual_mkt, vol_anual_mkt, rf_anual_muestra, reg_auto_lab["beta"])
                    st.caption(f"Rf utilizada para Sharpe y Treynor: **{fmt_cl(rf_anual_muestra*100, '.2f')}%** (valor puntual, no el promedio de la serie diaria del CAPM).")

                    df_desempeno = pd.DataFrame([
                        {"Portafolio": "M", "Retorno": ret_anual_M, "Volatilidad": vol_anual_M, "Beta": reg_M["beta"],
                         "Sharpe": sharpe_M_lab, "Treynor": treynor_M_lab},
                        {"Portafolio": "S&P 500", "Retorno": ret_anual_mkt, "Volatilidad": vol_anual_mkt, "Beta": reg_auto_lab["beta"],
                         "Sharpe": sharpe_mkt_lab, "Treynor": treynor_mkt_lab},
                    ]).set_index("Portafolio")
                    st.dataframe(
                        df_desempeno.style.format({
                            "Retorno": "{:+.2%}", "Volatilidad": "{:.2%}", "Beta": "{:.2f}",
                            "Sharpe": "{:.2f}", "Treynor": "{:+.2%}",
                        }),
                        use_container_width=True,
                    )
                    ganador_sharpe_lab = "M" if sharpe_M_lab > sharpe_mkt_lab else "el S&P 500"
                    ganador_treynor_lab = "M" if treynor_M_lab > treynor_mkt_lab else "el S&P 500"
                    st.markdown(
                        f"**Sharpe** penaliza por **riesgo total (σ)**: {ganador_sharpe_lab} tiene mayor Sharpe "
                        f"(M: {fmt_cl(sharpe_M_lab, '.2f')} vs. S&P 500: {fmt_cl(sharpe_mkt_lab, '.2f')}). **Treynor** penaliza solo por "
                        f"**riesgo sistemático (β)**: {ganador_treynor_lab} tiene mayor Treynor "
                        f"(M: {fmt_cl(treynor_M_lab, '+.2%')} vs. S&P 500: {fmt_cl(treynor_mkt_lab, '+.2%')}). Si el ranking difiere entre "
                        "ambos, la diferencia viene del riesgo idiosincrático (diversificable) que Treynor ignora "
                        "y Sharpe sí penaliza."
                    )

                    # ============================================================
                    # 20. Asignación óptima según aversión al riesgo
                    # ============================================================
                    st.subheader("14. Asignación óptima según aversión al riesgo")
                    st.caption("x* = (E[RM] − Rf) / (c × σM²) — fracción del capital invertida en M; el resto en Rf.")

                    cols_c = st.columns(3)
                    for col, c_val in zip(cols_c, (2, 5, 10)):
                        x_c = lab.asignacion_optima(frontera_base_1b["ret_tangencia"], rf_lab, frontera_base_1b["vol_tangencia"], c_val)
                        with col:
                            st.metric(f"c = {c_val}", f"x* = {fmt_cl(x_c*100, '.1f')}% en M" if x_c is not None else "—")
                            if x_c is not None:
                                st.caption(f"{fmt_cl((1-x_c)*100, '.1f')}% en Rf")

                    c_slider = st.slider("Aversión al riesgo c", 1.0, 20.0, value=5.0, step=0.5, key="lab_c_aversion")
                    x_slider = lab.asignacion_optima(frontera_base_1b["ret_tangencia"], rf_lab, frontera_base_1b["vol_tangencia"], c_slider)

                    if x_slider is not None:
                        col_x1, col_x2 = st.columns(2)
                        col_x1.metric("% invertido en M", f"{fmt_cl(x_slider*100, '.1f')}%")
                        col_x2.metric("% invertido en Rf", f"{fmt_cl((1-x_slider)*100, '.1f')}%")

                        if x_slider < 0:
                            interpretacion_x = (
                                "**x\\* < 0**: posición contraria — el modelo sugiere ir corto en M y largo en Rf/"
                                "más de 100% en el activo libre de riesgo. Económicamente implica una aversión al "
                                "riesgo tan alta (o un M tan poco atractivo ajustado por riesgo) que ni siquiera "
                                "conviene una posición larga en M; en la práctica, un resultado así con este M "
                                "(no restringido) suele reflejar el mismo problema de sobreajuste in-sample "
                                "mencionado arriba, no una recomendación real."
                            )
                        elif x_slider < 1:
                            interpretacion_x = (
                                "**0 < x\\* < 1 (lending)**: se invierte una parte en M y el resto en el activo "
                                "libre de riesgo — la combinación clásica de un inversionista con aversión al "
                                "riesgo moderada/alta relativa al Sharpe de M."
                            )
                        elif abs(x_slider - 1) < 1e-6:
                            interpretacion_x = "**x\\* = 1**: 100% del capital en M, nada en Rf."
                        else:
                            interpretacion_x = (
                                "**x\\* > 1 (borrowing)**: se invierte más del 100% del capital en M, financiando "
                                "el exceso mediante endeudamiento a la tasa Rf — apalancamiento. Es coherente con "
                                "el modelo si el inversionista tiene baja aversión al riesgo (c chico) relativa al "
                                "Sharpe de M, pero asume que puede endeudarse exactamente a Rf, algo poco realista "
                                "en la práctica."
                            )
                        st.markdown(interpretacion_x)

                        fig_alloc = _grafico_base_frontera()
                        _agregar_frontera_a_grafico(fig_alloc, frontera_base_1b, "Frontera base", "#2a78d6")
                        fig_alloc.add_trace(go.Scatter(
                            x=xs_lmc, y=ys_lmc, mode="lines", line=dict(color="#eda100", width=2, dash="dash"), name="LMC",
                        ))
                        for c_val, color_c in zip((2, 5, 10), ("#1baf7a", "#e87ba4", "#4a3aa7")):
                            x_c = lab.asignacion_optima(frontera_base_1b["ret_tangencia"], rf_lab, frontera_base_1b["vol_tangencia"], c_val)
                            if x_c is not None:
                                vol_c = x_c * frontera_base_1b["vol_tangencia"]
                                ret_c = rf_lab + x_c * (frontera_base_1b["ret_tangencia"] - rf_lab)
                                fig_alloc.add_trace(go.Scatter(
                                    x=[vol_c], y=[ret_c], mode="markers",
                                    marker=dict(size=12, color=color_c, symbol="diamond"), name=f"c={c_val}",
                                ))
                        vol_slider_pt = x_slider * frontera_base_1b["vol_tangencia"]
                        ret_slider_pt = rf_lab + x_slider * (frontera_base_1b["ret_tangencia"] - rf_lab)
                        fig_alloc.add_trace(go.Scatter(
                            x=[vol_slider_pt], y=[ret_slider_pt], mode="markers",
                            marker=dict(size=14, color="black", symbol="x"), name=f"c={fmt_cl(c_slider, '.1f')} (slider)",
                        ))
                        st.plotly_chart(fig_alloc, use_container_width=True)

                    # ============================================================
                    # 27. Validaciones
                    # ============================================================
                    st.subheader("15. Validaciones")
                    validaciones = [
                        ("Σwi ≈ 1 (M)", abs(w_M.sum() - 1) < 1e-3),
                        ("LMC pasa por (0, Rf)", interseccion_ok),
                        ("LMC pasa por (σM, E(RM))", pasa_por_M),
                        ("β(S&P 500 vs. sí mismo) ≈ 1", abs(reg_auto_lab["beta"] - 1) < 0.01),
                        ("Observaciones suficientes para la regresión (≥30)", len(df_capm_lab) >= 30),
                        ("p-value coherente con t (|t| grande ⇒ p chico)", (reg_M["p_valor"] < 0.05) == (abs(reg_M["t_alfa"]) > 1.96)),
                    ]
                    cols_val = st.columns(3)
                    for i, (nombre_val, ok_val) in enumerate(validaciones):
                        with cols_val[i % 3]:
                            st.markdown(f"{'✅' if ok_val else '⚠️'} {nombre_val}")

                    # ============================================================
                    # 28. Exportar resultados
                    # ============================================================
                    st.subheader("16. Exportar resultados")
                    col_e1, col_e2, col_e3 = st.columns(3)
                    col_e1.download_button(
                        "📥 Estadísticas de acciones (CSV)", df_stats_lab.to_csv().encode("utf-8"),
                        "laboratorio_estadisticas.csv", "text/csv",
                    )
                    col_e1.download_button(
                        "📥 Matriz de covarianzas (CSV)", cov_anual_lab.to_csv().encode("utf-8"),
                        "laboratorio_covarianzas.csv", "text/csv",
                    )
                    if resultado_actual is not None and resultado_actual["frontera"]:
                        df_frontera_export = pd.DataFrame(resultado_actual["frontera"], columns=["Volatilidad", "Retorno"])
                        col_e2.download_button(
                            "📥 Puntos de la frontera actual (CSV)", df_frontera_export.to_csv(index=False).encode("utf-8"),
                            "laboratorio_frontera.csv", "text/csv",
                        )
                    col_e2.download_button(
                        "📥 Pesos de M (CSV)", tabla_pesos_M.to_csv(index=False).encode("utf-8"),
                        "laboratorio_pesos_M.csv", "text/csv",
                    )
                    df_capm_export = pd.DataFrame([{
                        "alfa_diario": reg_M["alfa"], "alfa_anual": reg_M["alfa"] * 252, "beta": reg_M["beta"],
                        "r2": reg_M["r2"], "se_alfa": reg_M["se_alfa"], "t_alfa": reg_M["t_alfa"],
                        "p_valor": reg_M["p_valor"], "ic_95_low": reg_M["ic_95"][0], "ic_95_high": reg_M["ic_95"][1],
                    }])
                    col_e3.download_button(
                        "📥 Resultados CAPM (CSV)", df_capm_export.to_csv(index=False).encode("utf-8"),
                        "laboratorio_capm.csv", "text/csv",
                    )
                    col_e3.download_button(
                        "📥 Sharpe/Treynor M vs. S&P 500 (CSV)", df_desempeno.to_csv().encode("utf-8"),
                        "laboratorio_sharpe_treynor.csv", "text/csv",
                    )

            st.divider()
            st.info(
                "**Nota metodológica.** Retornos diarios reales (un precio idéntico al día anterior "
                "se conserva como retorno de 0% válido solo si tiene volumen propio y distinto de "
                "cero ese día; si el volumen es 0 o repite el del día anterior, se excluye por "
                "tratarse de un corte de la fuente de datos, no de un empate real de mercado), "
                "covarianza y frontera anualizadas × 252 ruedas — sin mezclar frecuencias. La "
                "frontera \"base\" (venta corta libre, sin límites) se resuelve con la solución "
                "matricial cerrada de Markowitz/Merton; cualquier restricción de desigualdad "
                "(límite ±X%, sin venta corta, piso sectorial) se resuelve con SLSQP (QP no lineal "
                "convexo) porque la solución cerrada ya no aplica. Si Ω está mal condicionada se "
                "regulariza (ver aviso en la sección 5 cuando ocurre). El desempeño de M es "
                "**in-sample** — ver advertencia en la sección 12. Herramienta educativa para "
                "reproducir la tarea, no una recomendación de inversión."
            )

            # ============================================================
            # Pregunta 2: Modelos de Estructura de Tasas
            # ============================================================
            st.divider()
            st.header("Pregunta 2: Modelos de Estructura de Tasas")
            st.caption(
                "Ajusta Nelson-Siegel (1987) y Svensson (1994) sobre la curva de tasas del "
                "Tesoro de EEUU (Treasury Constant Maturity, H.15 de la Reserva Federal), el "
                "último día hábil de junio de cada año entre 2017 y 2026 (10 fechas, 20 curvas "
                "ajustadas — 10 de cada modelo), encontrando los parámetros óptimos GLOBALES en "
                "cada ajuste (múltiples puntos de partida para τ, no solo el primer mínimo que "
                "encuentre el optimizador). "
                "**Nota de fuente:** los datos vienen de FRED (Federal Reserve Bank of St. "
                "Louis) en vez del downloader interactivo de federalreserve.gov/datadownload — "
                "es la MISMA serie H.15 (Treasury Constant Maturity), publicada por el mismo "
                "Sistema de la Reserva Federal, vía un endpoint CSV público más simple de "
                "automatizar que la herramienta de descarga manual."
            )

            # Detrás de un botón a propósito: ajustar 20 curvas (10 años × 2
            # modelos, cada uno con múltiples reintentos del optimizador para
            # encontrar el óptimo global) es la parte más pesada de todo el
            # dashboard — no debería correr automáticamente cada vez que
            # alguien abre la pestaña, solo cuando alguien realmente lo pide.
            st.session_state.setdefault("calcular_estructura_tasas", False)
            if st.button("📈 Calcular curvas de tasas (Nelson-Siegel + Svensson)"):
                st.session_state["calcular_estructura_tasas"] = True

            if not st.session_state["calcular_estructura_tasas"]:
                st.info("Aprieta el botón de arriba para correr el ajuste (tarda unos segundos).")
            else:
                try:
                    df_macro_treasury = _filtrar_macro_por_nombre(df_macro_lab, NOMBRE_A_PLAZO_TREASURY)
                    pivote_treasury = _cargar_curva_treasury(df_macro_treasury)
                    tabla_modelos = _ajustar_modelos_por_anio(pivote_treasury, ANIOS_TAREA_ESTRUCTURA_TASAS)

                    if tabla_modelos.empty:
                        st.warning("Todavía no hay suficientes datos de Treasury Constant Maturity para ajustar los modelos.")
                    else:
                        plazos_anios_lista = list(et.PLAZOS_ANIOS.values())

                        st.subheader("1. Curva observada vs. ajustada, por año")
                        anio_elegido = st.selectbox(
                            "Año (último día hábil de junio)", tabla_modelos["Año"].tolist(),
                            index=len(tabla_modelos) - 1,
                        )
                        fila_elegida = tabla_modelos[tabla_modelos["Año"] == anio_elegido].iloc[0]

                        fig_curva = go.Figure()
                        fig_curva.add_trace(go.Scatter(
                            x=plazos_anios_lista, y=fila_elegida["_tasas_obs"], mode="markers",
                            name="Observado (FRED)", marker=dict(size=10, color="black"),
                        ))
                        fig_curva.add_trace(go.Scatter(
                            x=plazos_anios_lista, y=fila_elegida["_ns_ajustado"], mode="lines", name="Nelson-Siegel",
                        ))
                        fig_curva.add_trace(go.Scatter(
                            x=plazos_anios_lista, y=fila_elegida["_sv_ajustado"], mode="lines", name="Svensson",
                            line=dict(dash="dash"),
                        ))
                        fig_curva.update_layout(
                            title=f"Curva de tasas del Tesoro de EEUU — {fila_elegida['Fecha']}",
                            xaxis_title="Plazo (años)", yaxis_title="Tasa (%)", height=450,
                        )
                        st.plotly_chart(fig_curva, use_container_width=True)
                        st.caption(
                            f"RMSE Nelson-Siegel: **{fmt_cl(fila_elegida['RMSE Nelson-Siegel'], '.4f')} pp** — "
                            f"RMSE Svensson: **{fmt_cl(fila_elegida['RMSE Svensson'], '.4f')} pp**."
                        )

                        st.subheader("2. Comparación de ajuste entre modelos (RMSE)")
                        tabla_rmse = tabla_modelos[
                            ["Año", "Fecha", "RMSE Nelson-Siegel", "RMSE Svensson", "Mejora Svensson (%)"]
                        ]
                        st.dataframe(
                            tabla_rmse.style.format({
                                "RMSE Nelson-Siegel": "{:.4f}",
                                "RMSE Svensson": "{:.4f}",
                                "Mejora Svensson (%)": "{:+.1f}%",
                            }),
                            use_container_width=True, hide_index=True,
                        )
                        fila_mejor = tabla_rmse.loc[tabla_rmse["Mejora Svensson (%)"].idxmax()]
                        fila_peor = tabla_rmse.loc[tabla_rmse["Mejora Svensson (%)"].idxmin()]
                        st.caption(
                            f"Svensson mejora MÁS el ajuste en **{int(fila_mejor['Año'])}** "
                            f"({fmt_cl(fila_mejor['Mejora Svensson (%)'], '+.1f')}%) y MENOS en "
                            f"**{int(fila_peor['Año'])}** ({fmt_cl(fila_peor['Mejora Svensson (%)'], '+.1f')}%). "
                            "En general, el término extra de Svensson (un segundo parámetro de "
                            "curvatura con su propio τ) ayuda más cuando la curva tiene una forma "
                            "compleja — invertida o con más de una \"joroba\" — y menos cuando la "
                            "curva es suave y sube monótonamente. Cambia el año de la sección 1 para "
                            "ver la forma real de la curva en cada caso y confirmarlo vos mismo."
                        )

                        st.subheader("3. Evolución de los parámetros de Nelson-Siegel")
                        fig_params = go.Figure()
                        for columna, nombre_serie in [
                            ("β0 (nivel)", "β0 — nivel de largo plazo"),
                            ("β1 (pendiente)", "β1 — pendiente (corto − largo)"),
                            ("β2 (curvatura)", "β2 — curvatura"),
                        ]:
                            fig_params.add_trace(go.Scatter(
                                x=tabla_modelos["Año"], y=tabla_modelos[columna], mode="lines+markers", name=nombre_serie,
                            ))
                        fig_params.add_hline(y=0, line_dash="dot", line_color="gray")
                        fig_params.update_layout(xaxis_title="Año", yaxis_title="Valor del parámetro (pp)", height=450)
                        st.plotly_chart(fig_params, use_container_width=True)
                        st.caption(
                            "**β0 (nivel):** hacia dónde converge la tasa a plazos muy largos — el "
                            "\"piso\" de largo plazo de toda la curva. **β1 (pendiente):** aproximadamente "
                            "la tasa corta menos la larga — negativo cuando la curva sube (normal), "
                            "positivo cuando está invertida. **β2 (curvatura):** qué tan pronunciada es "
                            "la \"joroba\" en el tramo medio de la curva (plazos de 2-7 años)."
                        )

                        st.subheader("4. Datos objetivos para la Pregunta 3 (inversiones de la curva)")
                        st.caption(
                            "Esto calcula HECHOS de los datos — fechas y duración de cada inversión — "
                            "no es el análisis en sí. Conectalo vos con noticias y eventos económicos "
                            "reales de cada período para responder la Pregunta 3."
                        )
                        spread_10y2y = (pivote_treasury["10 años"] - pivote_treasury["2 años"]).dropna()
                        if len(spread_10y2y) < 2:
                            st.warning("Todavía no hay suficiente historia de 10 años y 2 años para calcular el spread.")
                        else:
                            fig_spread = go.Figure()
                            fig_spread.add_trace(go.Scatter(
                                x=spread_10y2y.index, y=spread_10y2y.values, mode="lines",
                                name="Spread 10 años − 2 años", line=dict(color="steelblue"),
                            ))
                            fig_spread.add_hline(y=0, line_dash="dash", line_color="red")
                            fig_spread.update_layout(
                                title="Spread 10Y-2Y del Tesoro de EEUU (negativo = curva invertida)",
                                xaxis_title="Fecha", yaxis_title="Spread (pp)", height=400,
                            )
                            st.plotly_chart(fig_spread, use_container_width=True)

                            invertida = spread_10y2y < 0
                            cambios = invertida.astype(int).diff().fillna(0)
                            inicios = spread_10y2y.index[cambios == 1].tolist()
                            if invertida.iloc[0]:
                                inicios = [spread_10y2y.index[0]] + inicios
                            finales = spread_10y2y.index[cambios == -1].tolist()
                            if invertida.iloc[-1]:
                                finales = finales + [spread_10y2y.index[-1]]
                            tramos_inversion = list(zip(inicios, finales))

                            if tramos_inversion:
                                st.write("**Períodos con curva invertida (spread 10Y-2Y negativo):**")
                                for inicio, fin in tramos_inversion:
                                    dias = (fin - inicio).days
                                    st.write(f"- {inicio.date()} a {fin.date()} ({dias} días corridos)")
                            else:
                                st.write("El spread 10Y-2Y no estuvo negativo en el período con datos disponible.")
                except Exception as e_estructura_tasas:
                    st.warning(f"No se pudo calcular la sección de estructura de tasas: {e_estructura_tasas}")

        except Exception as e:
            st.error(f"No se pudo calcular el laboratorio financiero: {e}")

# Vista aislada: ?vista=labfin renderiza SOLO el Laboratorio Financiero,
# sin sidebar ni el resto de pestañas. NO es autenticación: quitar el
# parámetro de la URL muestra el dashboard completo igual que siempre.
if _SOLO_LABFIN:
    render_laboratorio_financiero()
    st.stop()

# En la interfaz FRI, la barra lateral y la última actualización las dibuja fri_ui.navegar().
if not _MODO_FRI:
    # --- Sidebar: info de última actualización ---
    with st.sidebar:
        st.subheader("Última actualización")
        try:
            meta = cargar_ultima_actualizacion()
            for _, fila in meta.iterrows():
                st.text(f"{fila['fuente']}: {fila['ultima_actualizacion']}")
        except Exception:
            st.warning("Aún no hay datos cargados. Corre los scripts de actualización primero.")

        # Autoría, al pie del sidebar: visible en todas las secciones sin competir
        # con los datos. Va dentro de este bloque a propósito, porque la vista
        # aislada del Laboratorio Financiero (?vista=labfin) corta antes con
        # st.stop() y no debe mostrar sidebar — ver tests/test_labfin_view.py.
        st.divider()
        st.caption(f"Creado por **{AUTORA}**")

    # --- Barra de última actualización (visible arriba, antes de las pestañas) ---
    NOMBRES_FUENTE = {"bcch": "Banco Central de Chile", "yfinance": "Yahoo Finance"}
    try:
        meta = cargar_ultima_actualizacion()
        columnas_meta = st.columns(len(meta)) if len(meta) else []
        for col, (_, fila) in zip(columnas_meta, meta.iterrows()):
            with col:
                st.caption(
                    f"🔄 **{NOMBRES_FUENTE.get(fila['fuente'], fila['fuente'])}**: "
                    f"{fila['ultima_actualizacion'].strftime('%d-%m-%Y %H:%M')}"
                )
    except Exception:
        st.caption("Aún no hay datos cargados. Corre los scripts de actualización primero.")


# Selector de sección en vez de st.tabs(). Motivo medido, no estético:
# st.tabs() ejecuta el cuerpo de LAS 11 pestañas en cada rerun, aunque se vea
# una sola. Con varias sesiones abiertas y las cachés frías, todas compiten por
# los mismos locks de @st.cache_data y el render tardaba minutos o directamente
# no terminaba — se reprodujo con 4 sesiones simultáneas: las 4 quedaban
# colgadas mostrando solo la primera sección, con el servidor ocioso (los
# stacks mostraban los 4 hilos parados en el mismo punto). Con el selector,
# cada rerun ejecuta UNA sección.
# El costo: cambiar de sección pasa a tardar un rerun (~1s) en vez de ser
# instantáneo; a cambio, cualquier interacción deja de pagar las otras 10.
SECCIONES_TODAS = [
    "Brief Premercado", "Indicadores macro", "Acciones IPSA", "Atribución IPSA", "Acciones Dow Jones",
    "Riesgo", "Divisas", "Benchmark", "Laboratorio Financiero", "Modelo de Recesión EEUU", "Renta Fija", "Renta Variable y ETFs", "FX y Carry Trade", "Commodities", "Derivados",
    "Simulación Mesa de Dinero", "Defensa Top-Down",
]

# EL INTERRUPTOR. Estas tres salen del selector por decisión de la usuaria
# (20-10-2026). Su código sigue completo más abajo, intacto, y simplemente no
# se ejecuta: `_seccion` nunca va a valer ninguno de estos nombres, así que
# ningún `if _seccion == ...` entra. Lo único que corre de esas zonas son
# definiciones de funciones y constantes — ni una consulta a la base ni una
# llamada a la red, verificado antes de ocultarlas.
#
# PARA DEVOLVER UNA, sácala de esta tupla. No hay nada más que tocar: vuelve
# al selector en su posición original (el orden lo manda SECCIONES_TODAS) y
# las pruebas que la renderizan dejan de saltarse solas. Ver tests/_secciones.py.
SECCIONES_FUERA_DEL_SELECTOR = (
    "Divisas",
    "Simulación Mesa de Dinero",
    "Defensa Top-Down",
)
SECCIONES = [s for s in SECCIONES_TODAS if s not in SECCIONES_FUERA_DEL_SELECTOR]
if _MODO_FRI:
    # La interfaz FRI elige la sección por su menú y sus pestañas, y devuelve el mismo nombre de sección que usa el
    # resto del script (o None si la pestaña aún no tiene una sección existente): se ejecuta el mismo código de siempre.
    if fri_ui.modo_configurado() == "fri2":   # FRI 2.0: misma conexión con el dashboard, otra navegación e identidad visual
        import fri2.interfaz as fri2_ui
        _seccion = fri2_ui.navegar(cargar_ultima_actualizacion, AUTORA,
                                   cargadores={"macro": cargar_series_macro, "precios": cargar_precios_acciones,
                                               "briefs": cargar_briefs_historicos, "brief": cargar_brief_diario,
                                               "noticias": cargar_noticias,
                                               # se evalúan al hacer clic (las funciones se definen más abajo en este script)
                                               "pdf_brief": lambda: generar_pdf_brief_premercado(),
                                               "pdf_brief_fecha": lambda f: generar_pdf_brief_edicion(f)})
    else:
        _seccion = fri_ui.navegar(cargar_ultima_actualizacion, AUTORA,
                                  cargadores={"macro": cargar_series_macro, "precios": cargar_precios_acciones,
                                              "briefs": cargar_briefs_historicos})
else:
    if fri_ui.modo_configurado() in ("fri", "fri2"):   # solo con FRI_INTERFAZ=fri/fri2 y ?ui=clasica: enlace para volver
        st.sidebar.markdown('<a href="?ui=fri" target="_self">Volver a la interfaz FRI</a>', unsafe_allow_html=True)
    _seccion = st.segmented_control(
        "Sección", SECCIONES, default=SECCIONES[0], key="seccion_activa", label_visibility="collapsed",
    ) or SECCIONES[0]

# M-Y1: una sección que depende de datos de Yahoo no se ejecuta sin autorización (ni sus cálculos, ni sus gráficos,
# ni sus exportaciones): se muestra el aviso estándar y ningún bloque `if _seccion == ...` entra.
if not pf.seccion_disponible(_seccion):
    st.markdown(pf.html_no_disponible(f"Sección: {_seccion}."), unsafe_allow_html=True)
    _seccion = None

# --- Tab 0: Brief Premercado ---
ETIQUETA_EN_POR_ES = {
    "S&P 500": "S&P 500",
    "Dow Jones": "Dow Jones",
    "Nasdaq": "Nasdaq Composite",
    "VIX": "VIX (volatility index)",
    "Cobre": "Copper",
    "Petróleo WTI": "WTI Oil",
    "Bono UST 10 años": "UST 10Y Bond",
    "TPM EEUU": "US Effective Federal Funds Rate",   # H1: la serie es la tasa efectiva (DFF)
    "IPSA (proxy ECH)": "IPSA (ECH proxy)",
    "USD/CLP": "USD/CLP exchange rate",
    "UF": "UF (inflation-indexed unit)",
    "TPM Chile": "Chile Policy Rate",
    "IPC (inflación anual)": "CPI (annual inflation)",
    "Imacec": "Imacec (economic activity index)",
    "Tasa de desempleo": "Unemployment rate (seasonally adjusted)",
    "Tasa de desempleo (sin ajuste)": "Unemployment rate (raw)",
}

ORGANISMO_EN_POR_TIPO = {
    "RPM": "Central Bank of Chile", "IPoM": "Central Bank of Chile",
    "FOMC": "US Federal Reserve", "IPC": "INE Chile",
    "IMACEC": "Central Bank of Chile", "OPEP+": "OPEC+",
    "EMPLEO": "INE Chile", "EMPLEO EE.UU.": "US Bureau of Labor Statistics",
}
DESCRIPCION_EN_POR_TIPO = {
    "RPM": "Monetary Policy Meeting",
    "IPoM": "Monetary Policy Report (IPoM) publication",
    "FOMC": "FOMC Meeting (Fed rate decision)",
    "OPEP+": "OPEC+ ministerial meeting",
}


def _evento_en_ingles(evento) -> str:
    """Traduce la descripción de un evento del calendario económico (los
    datos en calendario_economico.py quedan en español porque también los
    lee el resto del código internamente — la traducción es solo para
    mostrarla en esta pestaña)."""
    if evento.tipo in ("IPC", "IMACEC"):
        periodo = evento.descripcion.split("(")[-1].rstrip(")")
        nombre = "CPI release" if evento.tipo == "IPC" else "Imacec release"
        return f"{nombre} ({periodo})"
    if evento.tipo == "EMPLEO":   # H3-D4
        return f"National employment release (moving quarter ending {evento.periodo})"
    if evento.tipo == "EMPLEO EE.UU.":
        return f"US Employment Situation ({evento.periodo}; 08:30 ET)"
    return DESCRIPCION_EN_POR_TIPO.get(evento.tipo, evento.descripcion)


_MESES_EN = [
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _texto_fecha_indicador(ind: dict) -> str:
    """Texto de fecha para un indicador de Key indicators. Para los mensuales
    (IPC, Imacec, desempleo) la fecha guardada es el PERÍODO que cubre el dato
    (siempre día 1), no la fecha de publicación — mostrar "as of 2026-08-01"
    daba impresión de estar desactualizado, así que se muestra el nombre del
    período ("August 2026"). Los diarios siguen con "as of YYYY-MM-DD"."""
    fecha = pd.Timestamp(ind["resultado"][2])
    if ind.get("cadencia") == "mensual":
        return f"{_MESES_EN[fecha.month]} {fecha.year}"
    return f"as of {fecha.strftime('%d-%m-%Y')}"   # revisión editorial 08-12-2026: fecha única dd-mm-aaaa


_MD_BOLD = re.compile(r"\*\*(.+?)\*\*")


def _md_a_reportlab(texto: str) -> str:
    """Convierte el subconjunto de markdown que realmente usa el brief
    diario (negrita **texto**) a las tags que entiende Paragraph de
    reportlab (<b>texto</b>) -- no es un parser de markdown general,
    solo cubre lo que scripts/generar_brief.py efectivamente produce."""
    texto = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _MD_BOLD.sub(r"<b>\1</b>", texto)


# Paleta del PDF: navy + dorado apagado (look "nota de research institucional"),
# separada del resto del dashboard (que usa otra paleta) porque un PDF impreso/
# descargado se juzga con otros códigos visuales (formal, quieto) que un dashboard
# interactivo en pantalla.
# Fase H: el Brief usa la identidad común de los PDF (informe_base): títulos en negro, acento naranja, grises de la paleta.
import informe_base as _ib_pdf  # noqa: E402
_PDF_NAVY = _ib_pdf.NEGRO
_PDF_GOLD = _ib_pdf.NARANJA
_PDF_INK = _ib_pdf.NEGRO
_PDF_MUTED = _ib_pdf.MUTED
_PDF_RULE = _ib_pdf.G200
_PDF_ROW_ALT = _ib_pdf.ROW_ALT
_PDF_POSITIVO = _ib_pdf.NEGRO   # Fase H: sin verde ni rojo; la dirección la da la flecha vertical
_PDF_NEGATIVO = _ib_pdf.NEGRO


@st.cache_data(ttl=3600)
def generar_pdf_brief_premercado() -> bytes:
    """Arma un PDF con el mismo contenido de la pestaña "Brief Premercado"
    (Key Indicators, calendario, resumen del día, titulares) -- reusa las
    mismas funciones/cachés que la pestaña, no vuelve a golpear la base con
    queries nuevas. Cacheado 1 hora, igual que el resto de los datos de esta
    pestaña.

    Estilo: tipografía serif (Times) para títulos + sans (Helvetica) para
    texto/datos, paleta navy+dorado, tablas sin grilla completa (solo líneas
    horizontales) -- imita el aspecto de una nota de research institucional
    en vez del look por defecto de reportlab (Helvetica genérico + tabla
    con grilla azul)."""
    import io
    from datetime import datetime

    # Edición en el formato nuevo (daily_brief.MARCA): PDF editorial de brief_pdf (español completo y luego inglés).
    # Las ediciones antiguas conservan el formato de más abajo.
    import daily_brief as _daily
    _doc = None
    try:
        _fila_db = cargar_brief_diario()
        if not _fila_db.empty and _daily.es_documento(_fila_db.iloc[0]["contenido_bilingue"]):
            _doc = _daily.cargar(_fila_db.iloc[0]["contenido_bilingue"])
    except Exception:  # noqa: BLE001 -- sin edición nueva legible, el PDF sigue con el formato anterior
        _doc = None
    if _doc:
        import brief_pdf
        _macro = cargar_series_macro()
        return brief_pdf.generar(
            _doc, calcular_resumen_mercado(_macro, cargar_precios_acciones()),
            proximos_eventos(pd.Timestamp(_doc["fecha"]).date(), dias=7),        # la agenda parte del día de la edición
            rfui.pendiente_2s10s(_macro), dif_bcp_bcu.ultimas_observaciones(calcular_serie_inflacion_breakeven(_macro)))

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
    )

    c_navy = colors.HexColor(_PDF_NAVY)
    c_gold = colors.HexColor(_PDF_GOLD)
    c_ink = colors.HexColor(_PDF_INK)
    c_muted = colors.HexColor(_PDF_MUTED)
    c_rule = colors.HexColor(_PDF_RULE)

    estilo_titulo = ParagraphStyle(
        "titulo", fontName=_ib_pdf.SERIF, fontSize=23, leading=27, textColor=c_navy, spaceAfter=1,
    )
    estilo_fecha = ParagraphStyle(
        "fecha", fontName="Helvetica", fontSize=10.5, leading=13, textColor=c_muted,
    )
    estilo_tagline = ParagraphStyle(
        "tagline", fontName="Helvetica-Oblique", fontSize=8.5, leading=11, textColor=c_muted, spaceBefore=5,
    )
    estilo_seccion = ParagraphStyle(
        "seccion", fontName=_ib_pdf.SERIF, fontSize=15, leading=18, textColor=c_navy, spaceBefore=16, spaceAfter=2,
    )
    estilo_subseccion = ParagraphStyle(
        "subseccion", fontName="Times-Bold", fontSize=10.5, leading=13, textColor=c_navy, spaceBefore=8, spaceAfter=3,
    )
    estilo_bullet = ParagraphStyle(
        "bullet", fontName="Helvetica", fontSize=9, leading=12.5, textColor=c_ink, spaceAfter=4,
    )
    estilo_italic = ParagraphStyle(
        "italic", fontName="Helvetica-Oblique", fontSize=8, leading=11, textColor=c_muted, spaceAfter=4,
    )

    def _agregar_titulo_seccion(story, texto):
        """Encabezado de sección + regla dorada debajo — separa secciones por
        estructura visual (línea), no solo por salto de línea/tamaño de fuente."""
        # Fase H: el título nunca queda solo al pie (salto condicional y unido a su regla y a lo que sigue)
        titulo = Paragraph(texto.upper(), estilo_seccion)
        regla = HRFlowable(width="100%", thickness=0.9, color=c_gold, spaceBefore=1, spaceAfter=7)
        titulo.keepWithNext = regla.keepWithNext = 1
        story.extend([_ib_pdf.CondPageBreak(3.2 * cm), titulo, regla])

    def _pie_pagina(canvas, doc):
        _ib_pdf.dibujar_rotulo_muestra(canvas)   # muestras locales: rótulo visible en cada página
        canvas.saveState()
        canvas.setStrokeColor(c_rule)
        canvas.setLineWidth(0.5)
        canvas.line(1.8 * cm, 1.5 * cm, letter[0] - 1.8 * cm, 1.5 * cm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(c_muted)
        canvas.drawString(1.8 * cm, 1.1 * cm, f"Generated {reloj.ahora_santiago().strftime('%d-%m-%Y %H:%M')} (Santiago time) — {_ib_pdf.MARCA}")
        canvas.drawRightString(letter[0] - 1.8 * cm, 1.1 * cm, f"Page {doc.page}")
        canvas.restoreState()

    hoy = reloj.hoy_santiago()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter, topMargin=1.8 * cm, bottomMargin=2.2 * cm,
        leftMargin=1.8 * cm, rightMargin=1.8 * cm,
    )
    story = [
        _ib_pdf.Logo(16), Spacer(1, 8),                      # Fase H: logotipo FRI. (identidad editorial común)
        Paragraph("Financial Market", estilo_titulo),
        Paragraph(f"{hoy.strftime('%d-%m-%Y')}", estilo_fecha),
        HRFlowable(width="100%", thickness=1.5, color=c_gold, spaceBefore=7, spaceAfter=4),
        Paragraph(
            "Prepared before the Santiago Stock Exchange opens — "
            f"{_ib_pdf.MARCA} · {_ib_pdf.FIRMA}",
            estilo_tagline,
        ),
        Spacer(1, 10),
    ]

    # --- Key indicators ---
    try:
        df_macro = cargar_series_macro()
        df_acciones = cargar_precios_acciones()
        indicadores = calcular_resumen_mercado(df_macro, df_acciones)

        _agregar_titulo_seccion(story, "Key Indicators")
        filas = [["Indicator", "Value", "Change", "As of"]]
        colores_delta = []  # (fila, color) — solo para las filas con dato real
        for ind in indicadores:
            etiqueta_en = ETIQUETA_EN_POR_ES.get(ind["etiqueta"], ind["etiqueta"])
            if ind["resultado"]:
                valor, cambio_pct, fecha, cambio_absoluto = ind["resultado"]
                unidad_en = ind["unidad"].replace("barril", "barrel")
                valor_texto = _ib_pdf.num(valor, 2) + (f" {unidad_en}" if unidad_en else "")
                fecha_texto = _texto_fecha_indicador(ind)
                if ind["badge_visible"]:
                    delta_num = cambio_absoluto if ind["unidad"] == "%" else cambio_pct
                    sufijo_delta = " pp" if ind["unidad"] == "%" else "%"
                    if ind["delta_sin_direccion"]:
                        delta_texto = f"— {_ib_pdf.num(0, 2)}{sufijo_delta}"          # sin signo
                        color_delta = _PDF_MUTED                     # gris, no verde/rojo
                    else:
                        # celda de texto simple: la flecha va con la fuente integrada FRI-Simbolos (abajo, en la columna 2)
                        delta_texto = f"{_ib_pdf.direccion(delta_num) if _ib_pdf.SIMBOLOS else ('+' if delta_num > 0 else '−')} {_ib_pdf.num(delta_num, 2, True)}{sufijo_delta}"
                        # menor_es_mejor (desempleo, VIX): un delta positivo es
                        # el empeoramiento -> rojo; negativo -> verde. Invertido
                        # respecto al resto (ver INDICADORES_PREMERCADO).
                        mejoro = delta_num < 0 if ind["menor_es_mejor"] else delta_num > 0
                        color_delta = _PDF_POSITIVO if mejoro else _PDF_NEGATIVO
                    filas.append([etiqueta_en, valor_texto, delta_texto, fecha_texto])
                    colores_delta.append((len(filas) - 1, color_delta))
                else:
                    # Serie diaria atrasada: badge oculto (ver Key indicators
                    # en la pestaña). Se deja la fecha vieja, que ya avisa.
                    filas.append([etiqueta_en, valor_texto, "—", fecha_texto])
            else:
                filas.append([etiqueta_en, "—", "—", "—"])

        comandos_tabla = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_ib_pdf.O100)),
            ("TEXTCOLOR", (0, 0), (-1, 0), c_navy),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("ALIGN", (0, 0), (0, -1), "LEFT"),
            ("LINEBELOW", (0, 0), (-1, 0), 1.1, c_gold),
            ("LINEBELOW", (0, 1), (-1, -2), 0.4, c_rule),
            ("LINEBELOW", (0, -1), (-1, -1), 0.4, c_rule),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor(_PDF_ROW_ALT)]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ]
        for fila_idx, color_hex in colores_delta:
            comandos_tabla.append(("TEXTCOLOR", (2, fila_idx), (2, fila_idx), colors.HexColor(color_hex)))
            comandos_tabla.append(("FONTNAME", (2, fila_idx), (2, fila_idx), "FRI-Simbolos" if _ib_pdf.SIMBOLOS else "Helvetica-Bold"))

        tabla = Table(filas, hAlign="LEFT", colWidths=[6.5 * cm, 3.2 * cm, 2.5 * cm, 2.8 * cm])
        tabla.setStyle(TableStyle(comandos_tabla))
        story.append(tabla)
        # H3-01: 2s10s de la curva H.15 (10 y 2 años en la misma fecha); si no hay fecha común, se dice.
        spread_2s10s = rfui.pendiente_2s10s(df_macro)
        story.append(Spacer(1, 8))
        if spread_2s10s:
            fecha_spread = pd.Timestamp(spread_2s10s["fecha"]).strftime("%d-%m-%Y")
            etiqueta = "Inverted curve" if spread_2s10s["invertida"] else "Normal curve"
            story.append(Paragraph(
                f"<b>{etiqueta}.</b> 2s10s spread (10-year − 2-year Treasury, H.15): "
                f"{_texto_cifra_2s10s(spread_2s10s['spread'])} as of {fecha_spread}.",
                estilo_bullet,
            ))
        else:
            story.append(Paragraph(TEXTO_2S10S_NO_DISPONIBLE, estilo_bullet))

        breakeven = calcular_serie_inflacion_breakeven(df_macro)
        parrafo_diferencial = dif_bcp_bcu.parrafo_brief(breakeven)   # I-6b-2: diferencial en pp, con su lectura
        if parrafo_diferencial:
            story.append(Paragraph(parrafo_diferencial, estilo_bullet))
    except Exception as e:
        story.append(Paragraph(f"Could not load key indicators: {e}", estilo_bullet))

    # --- Economic calendar ---
    _agregar_titulo_seccion(story, "Economic Calendar — Next 7 Days")
    try:
        eventos_semana = proximos_eventos(hoy, dias=7)
        if not eventos_semana:
            story.append(Paragraph("No events scheduled in the next 7 days.", estilo_bullet))
        else:
            items = []
            for evento in eventos_semana:
                indicador = INDICADOR_POR_TIPO[evento.tipo]
                if evento.fecha_inicio == evento.fecha_fin:
                    fecha_texto = evento.fecha_inicio.strftime("%d-%m-%Y")
                else:
                    fecha_texto = f"{evento.fecha_inicio.strftime('%d-%m-%Y')} to {evento.fecha_fin.strftime('%d-%m-%Y')}"
                if evento.hora:
                    fecha_texto += f" · {evento.hora} CLT"
                nota_estimado = "" if evento.confirmado else " (estimated date, not confirmed)"
                organismo = ORGANISMO_EN_POR_TIPO.get(evento.tipo, indicador["organismo"])
                items.append(ListItem(
                    Paragraph(
                        f"<b>{fecha_texto}</b> — [{indicador['etiqueta']}] {organismo}: "
                        f"{_evento_en_ingles(evento)}{nota_estimado}",
                        estilo_bullet,
                    ),
                    bulletColor=c_gold,
                ))
            story.append(ListFlowable(items, bulletType="bullet", leftIndent=12))
    except Exception as e:
        story.append(Paragraph(f"Could not load the economic calendar: {e}", estilo_bullet))

    # --- Today's summary (AI brief) ---
    _agregar_titulo_seccion(story, "Today's Summary")
    try:
        df_brief = cargar_brief_diario()
        if df_brief.empty:
            story.append(Paragraph("The daily summary hasn't been generated yet.", estilo_bullet))
        else:
            fila_brief = df_brief.iloc[0]
            story.append(Paragraph(
                f"Generated on {pd.Timestamp(fila_brief['generado_en']).strftime('%d-%m-%Y %H:%M')} "
                f"for {pd.Timestamp(fila_brief['fecha']).strftime('%d-%m-%Y')}.",
                estilo_italic,
            ))
            # El brief usa "## " para secciones (Global Overview, etc.), "### "
            # para subgrupos dentro de una sección (ej. Chile/Global dentro de
            # "Political & Geopolitical Events") y "- "/"* " para viñetas. Se
            # procesa LÍNEA POR LÍNEA, no por bloques separados por línea en
            # blanco: la IA no siempre deja una línea en blanco entre un "###"
            # y su primera viñeta, y con el enfoque por bloques ese "###" +
            # sus viñetas terminaban renderizados como un solo párrafo en
            # negrita (ver el bug de la sección geopolítica).
            #
            # Versión bilingüe: si existe `contenido_bilingue`, cada línea trae
            # el texto en inglés y su traducción al español separados por el
            # token <<<ES>>> (ver PROMPT_TRADUCCION_TEMPLATE). El español se
            # renderiza en itálica gris, y en las viñetas EN+ES van en el MISMO
            # ListItem (dos Paragraph apilados) para que la traducción nunca se
            # despegue del bullet. Termina con "## Glossary", que se arma como
            # tabla de 3 columnas con Paragraph en cada celda (word-wrap).
            bilingue = fila_brief["contenido_bilingue"]
            contenido_brief = bilingue if isinstance(bilingue, str) and bilingue.strip() else fila_brief["contenido"]

            def _partir_es(texto):
                """(inglés, español|None) a partir del token <<<ES>>>."""
                partes = re.split(r"<<<\s*ES\s*>>>", texto, maxsplit=1)
                if len(partes) == 2:
                    return partes[0].strip(), partes[1].strip()
                return texto.strip(), None

            buffer_vinetas = []   # lista de (en, es|None)
            buffer_parrafo = []
            filas_glosario = []   # lista de (termino, es, definicion)
            en_glosario = False

            def _emitir_vinetas(story=story, buf=buffer_vinetas):
                if buf:
                    items = []
                    for en, es in buf:
                        flowables = [Paragraph(_md_a_reportlab(en), estilo_bullet)]
                        if es:
                            flowables.append(Paragraph(_md_a_reportlab(es), estilo_italic))
                        items.append(ListItem(flowables, bulletColor=c_gold))
                    story.append(ListFlowable(items, bulletType="bullet", leftIndent=12))
                    buf.clear()

            def _emitir_parrafo(story=story, buf=buffer_parrafo):
                if buf:
                    en, es = _partir_es(" ".join(buf))
                    story.append(Paragraph(_md_a_reportlab(en), estilo_bullet))
                    if es:
                        story.append(Paragraph(_md_a_reportlab(es), estilo_italic))
                    buf.clear()

            for linea in str(contenido_brief).splitlines():
                linea = linea.strip()
                if not linea:
                    _emitir_vinetas()
                    _emitir_parrafo()
                    continue
                if linea.startswith("#"):
                    _emitir_vinetas()
                    _emitir_parrafo()
                    nivel = len(linea) - len(linea.lstrip("#"))
                    en_h, es_h = _partir_es(linea[nivel:].strip())
                    en_glosario = en_h.lower().startswith("glossary")
                    if nivel <= 2:
                        _agregar_titulo_seccion(story, en_h)
                    else:
                        story.append(Paragraph(_md_a_reportlab(en_h), estilo_subseccion))
                    if es_h:
                        story.append(Paragraph(_md_a_reportlab(es_h), estilo_italic))
                    continue
                if en_glosario:
                    entrada = linea[2:].strip() if linea[:2] in ("- ", "* ") else linea
                    partes = re.split(r"\s+[—–]\s+", entrada, maxsplit=2)
                    if len(partes) < 3 and "|" in entrada:
                        partes = [p.strip() for p in entrada.strip("|").split("|")]
                    if len(partes) >= 3:
                        filas_glosario.append((partes[0].strip(), partes[1].strip(), partes[2].strip()))
                    continue
                if linea[:2] in ("- ", "* "):
                    _emitir_parrafo()
                    buffer_vinetas.append(_partir_es(linea[2:].strip()))
                    continue
                # línea normal: ni encabezado ni viñeta
                _emitir_vinetas()
                buffer_parrafo.append(linea)

            _emitir_vinetas()
            _emitir_parrafo()
            if filas_glosario:
                filas_tabla = [["EN", "ES", "Definition"]]
                for termino, es_t, definicion in filas_glosario:
                    filas_tabla.append([
                        Paragraph(_md_a_reportlab(termino), estilo_bullet),
                        Paragraph(_md_a_reportlab(es_t), estilo_bullet),
                        Paragraph(_md_a_reportlab(definicion), estilo_italic),
                    ])
                tabla_glosario = Table(filas_tabla, colWidths=[4.6 * cm, 3.0 * cm, 8.2 * cm], hAlign="LEFT")
                tabla_glosario.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), c_navy),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                    ("LINEBELOW", (0, 0), (-1, 0), 1.0, c_navy),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.3, c_rule),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor(_PDF_ROW_ALT)]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]))
                story.append(tabla_glosario)
            story.append(Spacer(1, 4))
            story.append(HRFlowable(width="100%", thickness=0.4, color=c_rule, spaceBefore=2, spaceAfter=5))
            story.append(Paragraph(
                "Summary generated automatically by AI from public headlines — it may contain "
                "errors or inaccuracies, and does not constitute investment advice.",
                estilo_italic,
            ))
    except Exception as e:
        story.append(Paragraph(f"Could not load the daily summary: {e}", estilo_bullet))

    doc.build(story, onFirstPage=_pie_pagina, onLaterPages=_pie_pagina)
    return buffer.getvalue()


# --- Enriquecimiento de titulares: menciones de empresas + categoría ---
# Nombres de prensa comunes para las 30 acciones del IPSA (para detectar
# menciones en titulares) -- best-effort, no exhaustivo: cubre el nombre
# más usado en prensa chilena para cada ticker, no todas las variantes
# posibles. Puede haber falsos negativos (la empresa se nombra distinto),
# pero pocos falsos positivos porque el match exige palabra completa.
NOMBRES_PRENSA_IPSA = {
    "AGUAS-A.SN": ["Aguas Andinas"],
    "ANDINA-B.SN": ["Embotelladora Andina", "Coca-Cola Andina"],
    "BCI.SN": ["BCI", "Banco de Crédito e Inversiones"],
    "BSANTANDER.SN": ["Banco Santander", "Santander Chile"],
    "CAP.SN": ["CAP"],
    "CCU.SN": ["CCU", "Cervecerías Unidas"],
    "CENCOMALLS.SN": ["Cenco Malls", "Cencosud Shopping"],
    "CENCOSUD.SN": ["Cencosud"],
    "CHILE.SN": ["Banco de Chile"],
    "CMPC.SN": ["CMPC"],
    "COLBUN.SN": ["Colbún"],
    "CONCHATORO.SN": ["Concha y Toro"],
    "COPEC.SN": ["Copec"],
    "ECL.SN": ["Engie Chile", "Engie Energía"],
    "ENELAM.SN": ["Enel Américas"],
    "ENELCHILE.SN": ["Enel Chile"],
    "ENTEL.SN": ["Entel"],
    "FALABELLA.SN": ["Falabella"],
    "IAM.SN": ["Aguas Metropolitanas"],
    "ILC.SN": ["Inversiones La Construcción"],
    "ITAUCL.SN": ["Itaú Chile", "Itaú Corpbanca"],
    "LTM.SN": ["Latam Airlines", "LATAM"],
    "MALLPLAZA.SN": ["Mallplaza"],
    "PARAUCO.SN": ["Parque Arauco"],
    "QUINENCO.SN": ["Quiñenco"],
    "RIPLEY.SN": ["Ripley"],
    "SALFACORP.SN": ["Salfacorp", "SalfaCorp"],
    "SMU.SN": ["SMU", "Unimarc"],
    "SQM-B.SN": ["SQM", "Soquimich"],
    "VAPORES.SN": ["Vapores", "CSAV"],
}
# \b de regex trata "-" como límite de palabra, así que \bCAP\b hace match
# dentro de "Large-Cap"/"Small-Cap" (visto en un titular real de ETFs
# durante la verificación) -- se usa un lookaround que además excluye letra
# u "-" pegados al nombre, en vez de \b, para nombres cortos como "CAP" o
# "SMU" que son especialmente propensos a este falso positivo.
_MENCIONES_IPSA_REGEX = {
    ticker: re.compile(
        "|".join(rf"(?<![A-Za-zÀ-ÿ-]){re.escape(n)}(?![A-Za-zÀ-ÿ-])" for n in nombres),
        re.IGNORECASE,
    )
    for ticker, nombres in NOMBRES_PRENSA_IPSA.items()
}

_PALABRAS_MACRO = [
    "ipc", "imacec", "tpm", "inflación", "inflacion", "dólar", "dolar", "peso chileno",
    "cobre", "pib", "desempleo", "tasa de interés", "tasa de interes", "banco central",
    "fed", "federal reserve", "cpi", "unemployment", "interest rate", "treasury",
]
_PALABRAS_POLITICA = [
    "gobierno", "congreso", "presidente", "elección", "eleccion", "ministro", "senado",
    "sanciones", "guerra", "trump", "boric", "casa blanca", "white house", "opep",
]


def _detectar_menciones_ipsa(titulo: str) -> list[str]:
    """Tickers IPSA cuyo nombre de prensa aparece como palabra completa en
    el titular (heurística de texto simple, no NLP real -- ver nota en
    NOMBRES_PRENSA_IPSA)."""
    return [t for t, patron in _MENCIONES_IPSA_REGEX.items() if patron.search(titulo)]


def _categorizar_titular(titulo: str, menciones: list[str]) -> str:
    """Categoría heurística por palabras clave -- NO usa IA (a diferencia
    del resumen diario): rápida y gratis, pero puede clasificar mal un
    titular ambiguo. Se prioriza "Corporate" si hay una mención de empresa
    detectada, porque en la práctica esos titulares casi siempre son sobre
    esa empresa puntual más que sobre macro/política en general."""
    if menciones:
        return "Corporate"
    titulo_low = titulo.lower()
    if any(p in titulo_low for p in _PALABRAS_MACRO):
        return "Macro"
    if any(p in titulo_low for p in _PALABRAS_POLITICA):
        return "Political"
    return "General"


if _seccion == "Brief Premercado":
    st.caption(
        "This is the only tab shown in English — the rest of the dashboard is in "
        "Spanish. Meant to be read before the Santiago Stock Exchange opens, quickly, "
        "not for live analysis."
    )

    try:
        st.download_button(
            "📄 Download PDF",
            data=generar_pdf_brief_premercado(),
            file_name=f"financial_market_{reloj.hoy_santiago().isoformat()}.pdf",
            mime="application/pdf",
        )
    except Exception as e:
        st.caption(f"PDF export unavailable right now: {e}")

    st.subheader("Key indicators")

    try:
        df_macro = cargar_series_macro()
        df_acciones = cargar_precios_acciones()
        indicadores = calcular_resumen_mercado(df_macro, df_acciones)

        # En filas de a INDICADORES_POR_FILA (no todos en una sola fila): con
        # 11 indicadores y etiquetas largas (ej. "IPSA (ECH proxy)",
        # "Unemployment rate"), una sola fila de columnas angostas cortaba
        # tanto las etiquetas como los valores.
        INDICADORES_POR_FILA = 4
        for inicio in range(0, len(indicadores), INDICADORES_POR_FILA):
            grupo = indicadores[inicio:inicio + INDICADORES_POR_FILA]
            # Siempre INDICADORES_POR_FILA columnas (no len(grupo)): así la
            # última fila, aunque tenga menos elementos, usa columnas del
            # mismo ancho que las filas de arriba y queda alineada con ellas
            # en vez de repartir el ancho completo en menos columnas más anchas.
            columnas = st.columns(INDICADORES_POR_FILA)
            for col, ind in zip(columnas, grupo):
                with col:
                    etiqueta_en = ETIQUETA_EN_POR_ES.get(ind["etiqueta"], ind["etiqueta"])
                    unidad_en = ind["unidad"].replace("barril", "barrel")
                    if ind["resultado"]:
                        valor, cambio_pct, fecha, cambio_absoluto = ind["resultado"]
                        valor_texto = f"{fmt_cl(valor, ',.2f')}" + (f" {unidad_en}" if unidad_en else "")
                        nota_sin_cambio = False
                        if ind["badge_visible"] and not ind["delta_sin_direccion"]:
                            # Si el indicador ya es una tasa/porcentaje (ej. TPM,
                            # inflación anual), mostrar puntos porcentuales: el "%
                            # de cambio" de una tasa (ej. de 4,34% a 3,52% = -18,8%)
                            # es confuso, lo esperable es el cambio en pp (-0,82 pp).
                            valor_delta = cambio_absoluto if ind["unidad"] == "%" else cambio_pct
                            sufijo_delta = " pp" if ind["unidad"] == "%" else "%"
                            # Para desempleo / VIX un delta positivo es la MALA
                            # noticia: "inverse" hace que suba salga en rojo y
                            # baje en verde (al revés que S&P, cobre, IPSA...).
                            color_delta = "inverse" if ind["menor_es_mejor"] else "normal"
                            st.metric(etiqueta_en, valor_texto, f"{fmt_cl(valor_delta, '+.2f')}{sufijo_delta}", delta_color=color_delta)
                        else:
                            # Sin argumento delta: sin flecha ni color. Cubre
                            # dos casos -> serie diaria atrasada (el badge sería
                            # "no llegó dato", no "sin cambio"), y cambio que se
                            # muestra 0.00 (TPM Chile / UF sin moverse). Este
                            # último se anota como "no change" en el caption,
                            # visualmente distinto de un cambio real chico.
                            st.metric(etiqueta_en, valor_texto)
                            nota_sin_cambio = ind["badge_visible"] and ind["delta_sin_direccion"]
                        fecha_txt = _texto_fecha_indicador(ind)
                        st.caption(f"{fecha_txt} · no change" if nota_sin_cambio else fecha_txt)
                    else:
                        st.metric(etiqueta_en, "—")
                        st.caption("not enough data")

        # H3-01: 2s10s de la curva H.15 (10 y 2 años en la misma fecha), no ^TNX ni el proxy de futuros 2YY=F.
        spread_2s10s = rfui.pendiente_2s10s(df_macro)
        if spread_2s10s:
            fecha_spread = pd.Timestamp(spread_2s10s["fecha"]).strftime("%d-%m-%Y")
            texto_spread = (
                f"2s10s spread (10-year − 2-year Treasury, H.15): {_texto_cifra_2s10s(spread_2s10s['spread'])} "
                f"(10Y {fmt_cl(spread_2s10s['ust10'], '.2f')}% − 2Y {fmt_cl(spread_2s10s['ust2'], '.2f')}%) as of {fecha_spread}."
            )
            if spread_2s10s["invertida"]:
                st.error(f"🔻 **Inverted curve.** {texto_spread}")
            else:
                st.success(texto_spread)
        else:
            st.info(TEXTO_2S10S_NO_DISPONIBLE)
        st.caption(
            "Source: Federal Reserve H.15 via FRED, the same curve as the Fixed Income section. The «UST 10Y Bond» card "
            "above comes from Yahoo Finance (^TNX, latest market close), so its value and date can differ. "
            "An inverted curve (negative 2s10s spread) has historically been associated "
            "with a higher probability of a US recession over the following 12-24 months "
            "— it's a historical correlation, not a guaranteed prediction, and it has "
            "given false signals in the past."
        )

        breakeven = calcular_serie_inflacion_breakeven(df_macro)
        # I-6b-2: diferencial en pp, cambio sin color y con su fecha de comparación (ver diferencial_bcp_bcu.py).
        dif_bcp_bcu.mostrar_en_resumen(breakeven)

    except Exception as e:
        st.error(f"Could not load the international summary: {e}")

    st.divider()
    st.subheader("Economic calendar — next 7 days")

    try:
        hoy = reloj.hoy_santiago()  # H3-D2: «próximos 7 días» contados desde la fecha de Santiago
        eventos_semana = proximos_eventos(hoy, dias=7)

        if not eventos_semana:
            st.info("No events scheduled in the next 7 days.")
        else:
            for evento in eventos_semana:
                indicador = INDICADOR_POR_TIPO[evento.tipo]
                if evento.fecha_inicio == evento.fecha_fin:
                    fecha_texto = evento.fecha_inicio.strftime("%Y-%m-%d")
                else:
                    fecha_texto = (
                        f"{evento.fecha_inicio.strftime('%b %d')} to "
                        f"{evento.fecha_fin.strftime('%Y-%m-%d')}"
                    )
                if evento.hora:
                    fecha_texto += f" · {evento.hora} CLT"
                nota_estimado = "" if evento.confirmado else " *(estimated date, not explicitly confirmed)*"
                st.markdown(
                    f"<span style='background-color:{indicador['color']}; color:white; "
                    f"padding:2px 8px; border-radius:4px; font-weight:700; font-size:0.85em'>"
                    f"{indicador['etiqueta']}</span> &nbsp; **{fecha_texto}** — "
                    f"{ORGANISMO_EN_POR_TIPO.get(evento.tipo, indicador['organismo'])}: "
                    f"{_evento_en_ingles(evento)}{nota_estimado}",
                    unsafe_allow_html=True,
                )

        st.caption(
            # El alcance se calcula de los propios datos. Antes era una frase
            # fija ("the 2027 FOMC calendar is published in December 2026 —
            # update then") y quedó mintiendo apenas se cargó el FOMC 2027.
            f"Calendar verified as of {CALENDARIO_VERIFICADO_AL.strftime('%Y-%m-%d')}. "
            "Only dates published by the issuing body — nothing estimated. Loaded through: "
            + ", ".join(
                f"{tipo} {hasta.strftime('%b %Y')}"
                for tipo, hasta in sorted(
                    cobertura_por_tipo().items(), key=lambda kv: kv[1], reverse=True
                )
                if hasta >= hoy
            )
            + "."
        )
        st.caption(
            "OPEC+ meetings don't follow a fixed annual calendar (unlike central banks): "
            "since 2024 they've been confirmed only weeks in advance, so this calendar may "
            "not include meetings that haven't been announced yet."
        )

    except Exception as e:
        st.error(f"Could not load the economic calendar: {e}")

    st.divider()
    st.subheader("Today's summary")

    try:
        df_brief = cargar_brief_diario()

        if df_brief.empty:
            st.info(
                "The daily summary hasn't been generated yet. Run "
                "scripts/generar_brief.py (requires GEMINI_API_KEY) — it's generated "
                "once a day as part of the cron job, not on every visit."
            )
        else:
            fila_brief = df_brief.iloc[0]
            st.caption(
                f"Generated on {pd.Timestamp(fila_brief['generado_en']).strftime('%Y-%m-%d %H:%M')} "
                f"for {pd.Timestamp(fila_brief['fecha']).strftime('%Y-%m-%d')}."
            )
            st.markdown(_escapar_markdown_matematico(fila_brief["contenido"]))
            st.warning(
                "⚠️ Summary generated automatically by AI from public headlines — it may "
                "contain errors or inaccuracies, and does not constitute investment advice."
            )

    except Exception as e:
        st.error(f"Could not load the daily summary: {e}")

    st.divider()

    with st.expander("Relevant headlines (detail)"):
        try:
            df_noticias = cargar_noticias()

            if df_noticias.empty:
                st.info("No headlines downloaded yet. Run scripts/actualizar_noticias.py.")
            else:
                df_noticias = df_noticias.assign(fecha_publicacion=pd.to_datetime(df_noticias["fecha_publicacion"]))
                df_noticias["dia"] = df_noticias["fecha_publicacion"].dt.date
                df_noticias["menciones"] = df_noticias["titulo"].apply(_detectar_menciones_ipsa)
                df_noticias["categoria"] = [
                    _categorizar_titular(t, m) for t, m in zip(df_noticias["titulo"], df_noticias["menciones"])
                ]

                # --- Most mentioned IPSA tickers on the most recent day present ---
                dia_mas_reciente = df_noticias["dia"].max()
                menciones_hoy = [
                    t for lista in df_noticias.loc[df_noticias["dia"] == dia_mas_reciente, "menciones"] for t in lista
                ]
                if menciones_hoy:
                    conteo = Counter(menciones_hoy).most_common(5)
                    st.markdown(
                        f"**Most mentioned ({dia_mas_reciente.strftime('%Y-%m-%d')}):** "
                        + ", ".join(f"{t} ({n})" for t, n in conteo)
                    )
                    st.divider()

                col_busqueda, col_categoria = st.columns([2, 1])
                with col_busqueda:
                    busqueda = st.text_input(
                        "Search headlines", key="noticias_busqueda", placeholder="e.g. Codelco, inflation, copper",
                    )
                with col_categoria:
                    categorias_disponibles = ["Corporate", "Macro", "Political", "General"]
                    categorias_elegidas = st.multiselect(
                        "Category", categorias_disponibles, default=categorias_disponibles, key="noticias_categorias",
                    )

                df_filtrado = df_noticias[df_noticias["categoria"].isin(categorias_elegidas)]
                if busqueda:
                    df_filtrado = df_filtrado[df_filtrado["titulo"].str.contains(re.escape(busqueda), case=False, na=False)]

                if df_filtrado.empty:
                    st.info("No headlines match this filter.")
                else:
                    # Cambio % de cada ticker mencionado, calculado UNA vez por ticker
                    # (no por titular) -- varios titulares pueden mencionar la misma
                    # empresa, no tiene sentido recalcular la misma serie repetidas veces.
                    df_acciones_noticias = cargar_precios_acciones()
                    tickers_mencionados = sorted({t for lista in df_filtrado["menciones"] for t in lista})
                    cambios_por_ticker = {}
                    for ticker in tickers_mencionados:
                        serie = (
                            df_acciones_noticias[df_acciones_noticias["ticker"] == ticker]
                            .sort_values("fecha").set_index("fecha")["precio_cierre"]
                        )
                        cambios_por_ticker[ticker] = calcular_cambio_reciente(serie)

                    # df_filtrado ya viene ordenado desc por fecha_publicacion (ver cargar_noticias),
                    # así que agrupar sin volver a ordenar deja primero el día más reciente.
                    # Un st.markdown por DÍA, no uno por titular. Cada llamada a
                    # st.* es un mensaje por el WebSocket, y la cola de envío de
                    # Streamlit tiene un tope fijo de 500
                    # (WEBSOCKET_MAX_SEND_QUEUE_SIZE, no configurable). Con una
                    # línea por titular esta sección sola emitía miles de
                    # mensajes: la cola se desbordaba, Streamlit marcaba la
                    # conexión como cerrada (SessionClientDisconnectedError) y
                    # abortaba el render a mitad de camino -- sin cerrar el
                    # WebSocket, así que el navegador quedaba cargando para
                    # siempre. Empeoró con el tiempo porque la tabla `noticias`
                    # crece con cada corrida del cron.
                    for dia, grupo in df_filtrado.groupby("dia", sort=False):
                        lineas_dia = [f"**{dia.strftime('%Y-%m-%d')}**", ""]
                        for _, fila in grupo.iterrows():
                            hora = fila["fecha_publicacion"].strftime("%H:%M")
                            titulo_seguro = _escapar_markdown_matematico(fila["titulo"])
                            linea = f"- {hora} · *{fila['fuente']}* · `{fila['categoria']}` — [{titulo_seguro}]({fila['link']})"
                            for ticker in fila["menciones"]:
                                resultado = cambios_por_ticker.get(ticker)
                                if resultado:
                                    _, cambio_pct, _, _ = resultado
                                    flecha = "🔺" if cambio_pct >= 0 else "🔻"
                                    linea += f" {flecha} **{ticker}** {fmt_cl(cambio_pct, '+.2f')}%"
                            lineas_dia.append(linea)
                        st.markdown("\n".join(lineas_dia))

        except Exception as e:
            st.error(f"Could not load headlines: {e}")

    st.divider()
    st.caption(
        "**Methodology note.** The summary above is generated automatically once a day "
        "from the \"Key indicators\" above and the headlines in the detail section — it "
        "doesn't claim specific causality between a given news item and a price move. "
        "Headlines are shown in their original language (mostly Spanish for Chilean "
        "sources, English for Yahoo Finance) — they aren't translated, so the quoted "
        "headline matches exactly what each outlet published. \"La Tercera Pulso\" and "
        "\"Emol Economía\" don't have a working RSS feed of their own today, so their "
        "headlines come via a site-filtered Google News search instead — not the "
        "outlet's official feed. In the detail section, the company tag (e.g. \"🔺 "
        "FALABELLA.SN +1.2%\") and the category label (Corporate/Macro/Political/General) "
        "next to each headline are a simple keyword/text match against a fixed list of "
        "IPSA company names — not AI, and not exhaustive: a headline can mention a company "
        "using a name variant that isn't in the list and get no tag, or get miscategorized "
        "if it's ambiguous."
    )

# --- Tab 1: Series macro del BCCh ---
if _seccion == "Indicadores macro":
    try:
        df_macro = cargar_series_macro()

        # El diferencial BCP − BCU a 10 años no es una serie propia del BCCh: se
        # calcula (BCP - BCU) y se agrega como una serie más al selector, igual
        # que las que sí vienen directas de la base de datos.
        breakeven = calcular_serie_inflacion_breakeven(df_macro)
        if not breakeven.empty:
            df_breakeven = pd.DataFrame({
                "nombre": NOMBRE_BREAKEVEN,
                "fecha": breakeven.index,
                "valor": breakeven.values,
            })
            df_macro = pd.concat([df_macro, df_breakeven], ignore_index=True)

        # Los indicadores de "Importante" del Brief Premercado que vienen de
        # precios de acciones (S&P 500, Dow Jones, Petróleo WTI, IPSA) viven
        # en precios_acciones, no en series_macro — se agregan acá con el
        # mismo formato nombre/fecha/valor para que todos los indicadores de
        # esa sección también se puedan explorar en este selector.
        # Se piden SOLO los tickers que se van a usar (~6), no la tabla entera:
        # cargar_precios_acciones() sin argumentos trae las 211k filas de
        # precios_acciones, y el filtro por ticker dentro del loop volvía a
        # escanearlas en cada iteración. Con la columna `ticker` respaldada por
        # Arrow, cada comparación forzaba una conversión Arrow->numpy de toda la
        # columna; con varias sesiones concurrentes peleando por el GIL, el
        # render se frenaba en seco justo acá y nunca llegaba a las pestañas
        # siguientes (se reprodujo con 4 sesiones simultáneas y caché fría: los
        # 4 hilos de script parados en esta misma línea).
        claves_accion = tuple(
            clave for _etiqueta, tipo, clave, *_resto in INDICADORES_PREMERCADO if tipo == "accion"
        )
        df_acciones_indicadores = cargar_precios_acciones(tickers=claves_accion)
        # Un solo groupby en vez de un filtro por indicador, y un solo concat al
        # final en vez de uno por vuelta (concat dentro de un loop es cuadrático:
        # recopia el acumulado entero cada vez).
        por_ticker = dict(tuple(df_acciones_indicadores.groupby("ticker", sort=False)))
        series_accion = []
        for etiqueta, tipo, clave, _unidad, _cadencia, _menor in INDICADORES_PREMERCADO:
            if tipo != "accion":
                continue
            sub = por_ticker.get(clave)
            if sub is None or sub.empty:
                continue
            series_accion.append(
                sub.sort_values("fecha")[["fecha", "precio_cierre"]]
                .rename(columns={"precio_cierre": "valor"})
                .assign(nombre=etiqueta)[["nombre", "fecha", "valor"]]
            )
        if series_accion:
            df_macro = pd.concat([df_macro, *series_accion], ignore_index=True)

        series_disponibles = df_macro["nombre"].unique()
        serie_elegida = st.selectbox("Elige un indicador", series_disponibles,
                                     format_func=lambda nombre: ALIAS_SERIES_MACRO.get(nombre, nombre))

        df_filtrado = df_macro[df_macro["nombre"] == serie_elegida]

        fig = px.line(df_filtrado, x="fecha", y="valor", title=ALIAS_SERIES_MACRO.get(serie_elegida, serie_elegida))
        st.plotly_chart(fig, use_container_width=True)
        if serie_elegida == NOMBRE_BREAKEVEN:
            st.caption(dif_bcp_bcu.DESCRIPCION_SERIE)

        col1, col2 = st.columns(2)
        with col1:
            st.metric("Último valor", f"{fmt_cl(df_filtrado['valor'].iloc[-1], ',.2f')}")
        with col2:
            st.metric("Fecha", str(df_filtrado["fecha"].iloc[-1]))

    except Exception as e:
        st.error(f"No se pudieron cargar los datos macro: {e}")

# --- Tab 2: Precios de acciones ---
if _seccion == "Acciones IPSA":
    try:
        df_acciones = cargar_precios_acciones()
        _mostrar_banner_apagon(df_acciones, TICKERS_IPSA, "las acciones del IPSA")

        # Gráfico principal: las 30 acciones del IPSA están disponibles para elegir,
        # pero por defecto se muestran las mismas 5 destacadas de siempre.
        tickers_disponibles = TICKERS_IPSA
        tickers_elegidos = st.multiselect(
            "Elige acciones a comparar", tickers_disponibles, default=TICKERS_IPSA_PRINCIPALES
        )

        df_filtrado = df_acciones[df_acciones["ticker"].isin(tickers_elegidos)]

        normalizar = st.checkbox("Normalizar a base 100", value=True)

        if normalizar:
            df_filtrado = df_filtrado.copy()
            df_filtrado["precio_normalizado"] = df_filtrado.groupby("ticker")["precio_cierre"].transform(
                lambda serie: serie / serie.iloc[0] * 100
            )
            columna_precio = "precio_normalizado"
            titulo_precio = "Desempeño relativo (base 100)"
        else:
            columna_precio = "precio_cierre"
            titulo_precio = "Precio de cierre histórico"

        fig = px.line(
            df_filtrado, x="fecha", y=columna_precio, color="ticker",
            title=titulo_precio
        )
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("Volumen transado")
        fig_vol = px.bar(df_filtrado, x="fecha", y="volumen", color="ticker")
        st.plotly_chart(fig_vol, use_container_width=True)

        # --- Heatmap de desempeño: todas las acciones del IPSA ---
        st.subheader("Resumen de desempeño — todas las acciones del IPSA")

        df_macro = cargar_series_macro()
        df_resumen = calcular_resumen_ipsa(df_acciones, df_macro, _hoy_normalizado())
        capm_insumos = calcular_insumos_capm(df_macro, df_acciones)

        columnas_pct = ["1D %", "1W %", "1M %", "YTD %"]

        formato = {col: "{:+.2f}%" for col in columnas_pct}
        formato["Beta MCO"] = "{:.2f}"
        formato["Beta Blume"] = "{:.2f}"
        formato["Volatilidad anualizada (%)"] = "{:.2f}%"
        formato["Ke CAPM (%)"] = "{:.2f}%"
        formato["Sharpe"] = "{:.2f}"
        formato["Treynor (%)"] = "{:+.2f}%"
        formato["Alfa Jensen (%, anual)"] = "{:+.2f}%"
        rf_clp_ipsa = capm_insumos["tasa_libre_clp"]["rf_clp"] if capm_insumos["tasa_libre_clp"] else None

        def _tooltip_ipsa(ticker: str, fila: pd.Series) -> str:
            regresion = fila["_regresion"] if isinstance(fila["_regresion"], capm_chile.Regresion) else None
            beta = regresion.beta if regresion is not None else None
            return _armar_tooltip([
                f"<b>{nombre_completo(ticker)}</b>",
                explicacion_rendimiento(fila["1M %"] if pd.notna(fila["1M %"]) else None),
                capm_chile.texto_beta(regresion),
                capm_chile.texto_ke(fila["Ke CAPM (%)"] if pd.notna(fila["Ke CAPM (%)"]) else None, rf_clp_ipsa, beta),
                explicacion_volatilidad(
                    fila["Volatilidad anualizada (%)"] if pd.notna(fila["Volatilidad anualizada (%)"]) else None
                ),
                explicacion_sharpe(fila["Sharpe"] if pd.notna(fila["Sharpe"]) else None),
                capm_chile.texto_treynor(*capm_chile.treynor_pct(regresion)),
                capm_chile.texto_alfa(capm_chile.alfa_anual_pct(regresion)),
                explicacion_atribucion(beta),
            ])

        st.warning(capm_chile.ROTULO_PROVISIONAL)
        if capm_chile.version_superada(_hoy_normalizado()):
            st.warning(f"La versión de Damodaran usada ({capm_chile.DAMODARAN.version}) tiene más de "
                       f"{capm_chile.MESES_DE_VIGENCIA_DAMODARAN} meses: puede estar superada. Revisa la actualización vigente.")
        if _MODO_FRI and fri_ui.modo_configurado() == "fri2":   # FRI 2.0: misma tabla, agrupada, con vistas, buscador y orden
            import fri2.tabla_acciones as _tabla_acciones_fri2
            _tabla_acciones_fri2.mostrar(df_resumen, _tooltip_ipsa, nombre_completo)
        else:
            st.markdown(
                _renderizar_heatmap_con_tooltips(
                    df_resumen, columnas_pct,
                    ["Volatilidad anualizada (%)", "Sharpe", "Treynor (%)", "Alfa Jensen (%, anual)", "Ke CAPM (%)"],
                    formato, _tooltip_ipsa,
                ),
                unsafe_allow_html=True,
            )
        st.caption(
            "Volatilidad anualizada: rolling 21 días hábiles de retornos diarios × √252, "
            "excluyendo días de precio congelado (mismo criterio que \"Atraso\"). "
            "\"Beta MCO\": regresión de excesos de retorno SEMANALES de 2 años (en pesos) sobre el ETF ECH convertido a "
            "pesos con el dólar observado — un proxy del mercado chileno, no el IPSA oficial (el índice no tiene una serie "
            "diaria verificada en la base). \"Beta Blume\" = (2/3) × Beta MCO + (1/3): estimación complementaria, no "
            "reemplaza a la MCO. \"Ke CAPM\" = Rf en pesos + Beta MCO × prima de Chile (ver nota). "
            "La columna \"Atraso\" muestra \"Precio congelado — N días hábiles\" cuando Yahoo "
            "Finance no refrescó el precio de ese ticker hace más de 5 días hábiles (contados "
            "desde la última fecha con cambio real de precio) — el % de cambio mostrado no es "
            "confiable en ese caso. Mientras el calendario de la bolsa no esté verificado, los días "
            "hábiles se cuentan de lunes a viernes y el número se rotula como aproximado («aprox.»). "
            "\"Sharpe\" = (retorno realizado del último año − Rf) / volatilidad: retorno extra "
            "por unidad de riesgo TOTAL (Rf = PDBC 14 días vigente; sin cambios). \"Treynor\" = exceso de retorno "
            "anual medio de las MISMAS semanas de la beta (en pesos, PDBC de cada semana) / Beta MCO; vacío cuando "
            "no es interpretable (beta negativa, con IC 95 % que incluye el cero o no estimable). "
            "\"Alfa Jensen\": intercepto de la regresión de excesos de retorno realizados (mismas semanas, misma moneda, "
            "PDBC de cada semana), anualizado × 52 sin capitalizar; describe el pasado, no predice. "
            "Pasa el mouse sobre el nombre de cada ticker para ver el detalle de su regresión."
        )

        with st.expander("Estadísticas de la regresión (beta y alfa)"):
            filas_est = []
            for ticker, fila in df_resumen.iterrows():
                reg = fila["_regresion"] if isinstance(fila["_regresion"], capm_chile.Regresion) else None
                alfa = capm_chile.alfa_anual_pct(reg)
                filas_est.append({
                    "Ticker": ticker,
                    "n (semanas)": reg.n if reg else None,
                    "Desde": reg.inicio.strftime("%d-%m-%Y") if reg else "No disponible",
                    "Hasta": reg.fin.strftime("%d-%m-%Y") if reg else "No disponible",
                    "Beta MCO": round(reg.beta, 3) if reg else None,
                    "EE beta": round(reg.ee_beta, 3) if reg else None,
                    "IC 95 % beta": f"{fmt_cl(reg.ic_beta[0], '.2f')} a {fmt_cl(reg.ic_beta[1], '.2f')}" if reg else "No disponible",
                    "R²": round(reg.r2, 3) if reg else None,
                    "Beta Blume": round(reg.beta_blume, 3) if reg else None,
                    "Alfa anual (%)": round(alfa[0], 2) if alfa else None,
                    "EE alfa anual": round(alfa[1], 2) if alfa else None,
                })
            st.dataframe(pd.DataFrame(filas_est).set_index("Ticker"), use_container_width=True)
            st.caption("Intervalo de confianza del 95 % con t de Student (n − 2 grados de libertad) y errores estándar "
                       "clásicos de MCO. Celdas vacías: sin intervalos suficientes (no se rellenan precios).")

        with st.expander("Comparación de especificaciones y con el método anterior"):
            st.dataframe(calcular_comparacion_betas_ipsa(df_acciones, df_macro), use_container_width=True)
            st.caption("Cada columna es la Beta MCO de la misma acción con otra frecuencia u horizonte (excesos de retorno "
                       "en pesos contra ECH en pesos). «Anterior» reproduce el método reemplazado: retornos diarios de 1 "
                       "año de la acción en pesos contra ECH en dólares. Vacío = cobertura insuficiente.")

        st.info(capm_chile.nota_metodologica(capm_insumos))

    except Exception as e:
        st.error(f"No se pudieron cargar los precios de acciones: {e}")

# --- Tab 2a: Atribución multi-factor del IPSA (proxy ECH) ---
COLOR_POR_COMPONENTE_ATRIBUCION = {
    "Alfa (intercepto)": "#8a8a8a",
    "Cobre": "#eda100",
    "S&P 500": "#2a78d6",
    "USD/CLP": "#1baf7a",
    "Residual": "#eb6834",
}


@st.cache_data(ttl=3600)
def calcular_atribucion_ipsa_cacheada(df_acciones: pd.DataFrame, df_macro: pd.DataFrame) -> pd.DataFrame:
    return calcular_atribucion_ipsa(df_acciones, df_macro)


@st.cache_data(ttl=3600)
def validar_atribucion_out_of_sample_cacheada(df_acciones: pd.DataFrame, df_macro: pd.DataFrame) -> dict:
    return validar_atribucion_out_of_sample(df_acciones, df_macro)


if _seccion == "Atribución IPSA":
    st.subheader("Atribución del Movimiento de Hoy")
    st.caption(
        "Modelo de 3 factores: R_ECH = α + β_cobre·R_cobre + β_SP500·R_SP500 + "
        "β_USDCLP·R_USDCLP + ε, sobre el proxy ECH del IPSA (no un ticker `.SN`, "
        "así que no le afecta el apagón de Yahoo Finance documentado para el "
        "mercado chileno — verificado con datos reales antes de construir esto: "
        "ECH tiene precio y volumen frescos y distintos cada rueda). Los β se "
        "re-estiman cada día con los 120 días hábiles ANTERIORES (sin el día "
        "actual) — walk-forward, sin mirar el futuro."
    )

    try:
        # calcular_atribucion_ipsa_cacheada/validar_atribucion_out_of_sample_cacheada
        # solo usan ECH y ^GSPC de todo df_acciones (ver market_data.py) --
        # filtrar en la query evita traer los otros ~200 tickers del sistema.
        df_acciones_atrib = cargar_precios_acciones(tickers=("ECH", "^GSPC"))
        df_macro_atrib = cargar_series_macro()

        df_atribucion = calcular_atribucion_ipsa_cacheada(df_acciones_atrib, df_macro_atrib)

        if len(df_atribucion) == 0:
            st.warning("No hay suficiente historia común entre ECH, cobre, S&P 500 y USD/CLP todavía.")
        else:
            fila_hoy = df_atribucion.iloc[-1]
            fecha_hoy = df_atribucion.index[-1]

            col_m1, col_m2, col_m3 = st.columns(3)
            col_m1.metric("Retorno real de ECH", f"{fmt_cl(fila_hoy['retorno_ech'], '+.2%')}")
            col_m2.metric("Retorno predicho (3 factores)", f"{fmt_cl(fila_hoy['retorno_predicho'], '+.2%')}")
            col_m3.metric("Residual", f"{fmt_cl(fila_hoy['residual'], '+.2%')}")
            st.caption(f"Última sesión con datos: {fecha_hoy.strftime('%Y-%m-%d')}.")

            componentes = {
                "Alfa (intercepto)": fila_hoy["alfa"],
                "Cobre": fila_hoy["contrib_cobre"],
                "S&P 500": fila_hoy["contrib_sp500"],
                "USD/CLP": fila_hoy["contrib_usdclp"],
                "Residual": fila_hoy["residual"],
            }
            fig_atrib = go.Figure()
            for nombre, valor in componentes.items():
                fig_atrib.add_trace(go.Bar(
                    x=["Retorno de hoy"], y=[valor * 100], name=nombre,
                    marker_color=COLOR_POR_COMPONENTE_ATRIBUCION[nombre],
                ))
            fig_atrib.add_hline(
                y=fila_hoy["retorno_ech"] * 100, line_dash="dash", line_color="#2b2b2b",
                annotation_text=f"Retorno real total: {fmt_cl(fila_hoy['retorno_ech'], '+.2%')}",
            )
            fig_atrib.update_layout(
                barmode="relative", title="Descomposición del retorno de hoy (%)",
                yaxis_title="Contribución (%)",
            )
            st.plotly_chart(fig_atrib, use_container_width=True)
            st.caption(
                "Las barras apiladas suman exactamente el retorno real de ECH (línea "
                "punteada) — el residual no es un error de cálculo, es la definición "
                "de \"lo que estos 3 factores no explican\"."
            )

            if pd.notna(fila_hoy["z_residual"]) and abs(fila_hoy["z_residual"]) > 2:
                st.error(
                    "⚠️ **Movimiento local inusual, no explicado por factores globales.** "
                    f"El residual de hoy tiene z = {fmt_cl(fila_hoy['z_residual'], '+.2f')} contra la "
                    "distribución de los últimos 120 días hábiles — algo más allá de cobre, "
                    "S&P 500 o el tipo de cambio está moviendo el mercado chileno hoy."
                )

            st.subheader("Z-scores (vs. últimos 120 días hábiles)")
            df_z = pd.DataFrame({
                "Factor": ["Cobre", "S&P 500", "USD/CLP", "Residual"],
                "Retorno de hoy": [
                    fila_hoy["retorno_cobre"], fila_hoy["retorno_sp500"],
                    fila_hoy["retorno_usdclp"], fila_hoy["residual"],
                ],
                "Z-score": [
                    fila_hoy["z_cobre"], fila_hoy["z_sp500"],
                    fila_hoy["z_usdclp"], fila_hoy["z_residual"],
                ],
            }).set_index("Factor")
            st.dataframe(
                df_z.style.format({"Retorno de hoy": "{:+.2%}", "Z-score": "{:+.2f}"}),
                use_container_width=True,
            )
            st.caption(
                "Z-score = (valor de hoy − media de los 120 días hábiles anteriores) / "
                "desviación estándar de esos mismos 120 días — mismo criterio walk-forward "
                "que los β: la distribución de referencia nunca incluye el día que se está "
                "evaluando."
            )

            st.subheader("Historial del residual")
            fig_residual = px.line(
                df_atribucion.reset_index(), x="fecha", y="residual",
                title="Residual diario de la atribución (todo el histórico disponible)",
            )
            fig_residual.add_hline(y=0, line_color="#898781")
            fig_residual.update_yaxes(tickformat=".1%", title="Residual")
            st.plotly_chart(fig_residual, use_container_width=True)
            st.caption(
                "Picos hacia arriba o abajo son ruedas donde ECH se movió más de lo que "
                "cobre, S&P 500 y USD/CLP explican — no necesariamente \"solo lo local\", "
                "ver nota metodológica más abajo."
            )

            st.subheader("Validación out-of-sample")
            validacion = validar_atribucion_out_of_sample_cacheada(df_acciones_atrib, df_macro_atrib)
            if not validacion["suficientes_datos"]:
                st.warning("No hay suficiente historia para dividir en in-sample / out-of-sample todavía.")
            else:
                col_v1, col_v2, col_v3, col_v4 = st.columns(4)
                col_v1.metric("R² (out-of-sample)", f"{fmt_cl(validacion['r2_oos'], '.3f')}" if validacion["r2_oos"] is not None else "—")
                col_v2.metric(
                    "Correlación predicho vs. real",
                    f"{fmt_cl(validacion['correlacion_oos'], '.3f')}" if validacion["correlacion_oos"] is not None else "—",
                )
                col_v3.metric("Días in-sample", fmt_cl(validacion['n_in_sample'], ','))
                col_v4.metric("Días out-of-sample", fmt_cl(validacion['n_out_of_sample'], ','))
                st.caption(
                    f"Período out-of-sample: {validacion['fecha_inicio_oos']} a "
                    f"{validacion['fecha_fin_oos']}. Los β se estiman **una sola vez** con "
                    "el primer ~70% cronológico de los datos (in-sample) y se aplican sin "
                    "volver a ajustar sobre el 30% restante — el resultado se reporta tal "
                    "cual sale, sea alto o bajo: un R² o correlación bajos también son una "
                    "conclusión válida sobre qué tan bien generaliza este modelo de 3 "
                    "factores, no un motivo para ocultarlo."
                )

            st.info(
                "**Nota metodológica.** Modelo de 3 factores (cobre, S&P 500, USD/CLP) — "
                "no captura todo lo que mueve al IPSA, solo estos tres canales globales "
                "específicos. **Multicolinealidad posible:** cobre y S&P 500 suelen moverse "
                "juntos en episodios de apetito por riesgo global, lo que puede inflar el "
                "error estándar de sus β individuales y hacer inestable la atribución entre "
                "ambos en algunos períodos (la suma total sigue siendo válida aunque el "
                "reparto entre los dos sea ruidoso). **Ventana de 120 días hábiles:** es una "
                "elección con trade-off — una ventana más corta reacciona más rápido a "
                "cambios de régimen pero con β más ruidosos (menos observaciones); una más "
                "larga da β más estables pero más lentos para adaptarse. **El residual "
                "captura TODO lo que estos 3 factores específicos no explican** — no es "
                "necesariamente \"solo noticias locales\": incluye cualquier otro factor "
                "global no incluido en el modelo (ej. tasas de interés, otros commodities, "
                "flujos de fondos EM) además de eventos genuinamente locales."
            )

    except Exception as e:
        st.error(f"No se pudo calcular la atribución del IPSA: {e}")

# --- Tab 2b: Precios de acciones del Dow Jones ---
if _seccion == "Acciones Dow Jones":
    try:
        df_acciones = cargar_precios_acciones()

        tickers_disponibles_dow = TICKERS_DOW_JONES
        tickers_elegidos_dow = st.multiselect(
            "Elige acciones a comparar", tickers_disponibles_dow,
            default=TICKERS_DOW_JONES_PRINCIPALES, key="dow_multiselect",
        )

        df_filtrado_dow = df_acciones[df_acciones["ticker"].isin(tickers_elegidos_dow)]

        normalizar_dow = st.checkbox("Normalizar a base 100", value=True, key="dow_normalizar")

        if normalizar_dow:
            df_filtrado_dow = df_filtrado_dow.copy()
            df_filtrado_dow["precio_normalizado"] = df_filtrado_dow.groupby("ticker")["precio_cierre"].transform(
                lambda serie: serie / serie.iloc[0] * 100
            )
            columna_precio_dow = "precio_normalizado"
            titulo_precio_dow = "Desempeño relativo (base 100)"
        else:
            columna_precio_dow = "precio_cierre"
            titulo_precio_dow = "Precio de cierre histórico"

        fig_dow = px.line(
            df_filtrado_dow, x="fecha", y=columna_precio_dow, color="ticker",
            title=titulo_precio_dow
        )
        st.plotly_chart(fig_dow, use_container_width=True)

        st.subheader("Volumen transado")
        fig_vol_dow = px.bar(df_filtrado_dow, x="fecha", y="volumen", color="ticker")
        st.plotly_chart(fig_vol_dow, use_container_width=True)

        # --- Heatmap de desempeño: las 30 acciones del Dow Jones ---
        st.subheader("Resumen de desempeño — todas las acciones del Dow Jones")

        df_macro = cargar_series_macro()
        df_resumen_dow = calcular_resumen_dow_jones(df_acciones, df_macro, _hoy_normalizado())
        insumos_usd = calcular_insumos_capm_usd(df_macro, df_acciones)
        dgs10_dow = insumos_usd["tasa"]["dgs10"] if insumos_usd["tasa"] else None

        columnas_pct_dow = ["1D %", "1W %", "1M %", "YTD %"]

        formato_dow = {col: "{:+.2f}%" for col in columnas_pct_dow}
        formato_dow["Beta MCO"] = "{:.2f}"
        formato_dow["Beta Blume"] = "{:.2f}"
        formato_dow["Volatilidad anualizada (%)"] = "{:.2f}%"
        formato_dow["Ke CAPM USD (%)"] = "{:.2f}%"
        formato_dow["Sharpe"] = "{:.2f}"
        formato_dow["Treynor (%)"] = "{:+.2f}%"
        formato_dow["Alfa Jensen (%, anual)"] = "{:+.2f}%"

        def _tooltip_dow(ticker: str, fila: pd.Series) -> str:
            # Sin bloque de atribución: el modelo multi-factor es específico del mercado chileno.
            regresion = fila["_regresion"] if isinstance(fila["_regresion"], capm_chile.Regresion) else None
            beta = regresion.beta if regresion is not None else None
            return _armar_tooltip([
                f"<b>{nombre_completo(ticker)}</b>",
                explicacion_rendimiento(fila["1M %"] if pd.notna(fila["1M %"]) else None),
                capm_eeuu.texto_beta(regresion),
                capm_eeuu.texto_ke(fila["Ke CAPM USD (%)"] if pd.notna(fila["Ke CAPM USD (%)"]) else None, dgs10_dow, beta),
                explicacion_volatilidad(
                    fila["Volatilidad anualizada (%)"] if pd.notna(fila["Volatilidad anualizada (%)"]) else None
                ),
                explicacion_sharpe(fila["Sharpe"] if pd.notna(fila["Sharpe"]) else None),
                capm_eeuu.texto_treynor(*capm_chile.treynor_pct(regresion)),
                capm_chile.texto_alfa(capm_chile.alfa_anual_pct(regresion)),
            ])

        st.warning(capm_eeuu.ROTULO_PROXY)
        if _MODO_FRI and fri_ui.modo_configurado() == "fri2":   # FRI 2.0: misma tabla que Acciones IPSA (Ke en dólares)
            import fri2.tabla_acciones as _tabla_acciones_fri2
            _tabla_acciones_fri2.mostrar(df_resumen_dow, _tooltip_dow, nombre_completo,
                                         columna_ke=_tabla_acciones_fri2.KE_USD, clave="dow")
        else:
            st.markdown(
                _renderizar_heatmap_con_tooltips(
                    df_resumen_dow, columnas_pct_dow,
                    ["Volatilidad anualizada (%)", "Ke CAPM USD (%)", "Sharpe", "Treynor (%)", "Alfa Jensen (%, anual)"],
                    formato_dow, _tooltip_dow,
                ),
                unsafe_allow_html=True,
            )
        st.caption(
            "Volatilidad anualizada: rolling 21 días hábiles de retornos diarios × √252, "
            "excluyendo días de precio congelado (mismo criterio que \"Atraso\"). "
            "\"Beta MCO\": regresión de excesos de retorno SEMANALES de 2 años en USD sobre SPY (ETF del S&P 500, proxy "
            "explícito del mercado de EE. UU.; ya no el ^DJI), con la EFFR realizada de cada semana; las betas negativas "
            "se muestran. \"Beta Blume\" = (2/3) × Beta MCO + (1/3): complementaria. \"Ke CAPM USD\" = DGS10 (H.15) + "
            "Beta MCO × prima madura de Damodaran (ver nota). "
            "La columna \"Atraso\" muestra \"Precio congelado — N días hábiles\" cuando Yahoo "
            "Finance no refrescó el precio de ese ticker hace más de 5 días hábiles (contados "
            "desde la última fecha con cambio real de precio) — el % de cambio mostrado no es "
            "confiable en ese caso. Mientras el calendario de la bolsa no esté verificado, los días "
            "hábiles se cuentan de lunes a viernes y el número se rotula como aproximado («aprox.»). "
            "\"Sharpe\" = (retorno realizado del último año − Rf) / volatilidad, con Rf = EFFR vigente (sin cambios). "
            "\"Treynor\" = exceso de retorno anual medio de las MISMAS semanas de la beta / Beta MCO; vacío cuando no "
            "es interpretable (beta negativa, con IC 95 % que incluye el cero o no estimable). "
            "\"Alfa Jensen\": intercepto de la regresión de excesos realizados, × 52 sin capitalizar; describe el "
            "pasado, no predice. Pasa el mouse sobre cada ticker para ver el detalle de su regresión."
        )

        with st.expander("Estadísticas de la regresión (beta y alfa)"):
            filas_est = []
            for ticker, fila in df_resumen_dow.iterrows():
                reg = fila["_regresion"] if isinstance(fila["_regresion"], capm_chile.Regresion) else None
                alfa = capm_chile.alfa_anual_pct(reg)
                filas_est.append({
                    "Ticker": ticker,
                    "n (semanas)": reg.n if reg else None,
                    "Desde": reg.inicio.strftime("%d-%m-%Y") if reg else "No disponible",
                    "Hasta": reg.fin.strftime("%d-%m-%Y") if reg else "No disponible",
                    "Beta MCO": round(reg.beta, 3) if reg else None,
                    "EE beta": round(reg.ee_beta, 3) if reg else None,
                    "IC 95 % beta": f"{fmt_cl(reg.ic_beta[0], '.2f')} a {fmt_cl(reg.ic_beta[1], '.2f')}" if reg else "No disponible",
                    "R²": round(reg.r2, 3) if reg else None,
                    "Beta Blume": round(reg.beta_blume, 3) if reg else None,
                    "Alfa anual (%)": round(alfa[0], 2) if alfa else None,
                    "EE alfa anual": round(alfa[1], 2) if alfa else None,
                })
            st.dataframe(pd.DataFrame(filas_est).set_index("Ticker"), use_container_width=True)
            st.caption("Errores estándar convencionales de MCO (no robustos); intervalo del 95 % con t de Student (n − 2). "
                       "Mínimo 52 semanas; celdas vacías: cobertura insuficiente (no se rellenan precios).")

        with st.expander("Comparación de especificaciones y con el método anterior"):
            st.dataframe(calcular_comparacion_betas_dow(df_acciones, df_macro), use_container_width=True)
            st.caption("Beta MCO de la misma acción con otra frecuencia u horizonte (excesos en USD sobre SPY). «Anterior» "
                       "reproduce el método reemplazado: retornos diarios de 1 año contra el ^DJI.")

        st.info(capm_eeuu.nota_metodologica(insumos_usd["tasa"], insumos_usd["historica"]))

    except Exception as e:
        st.error(f"No se pudieron cargar los precios de acciones del Dow Jones: {e}")

# --- Tab 3: Riesgo ---
if _seccion == "Riesgo":
    try:
        df_acciones = cargar_precios_acciones()
        _mostrar_banner_apagon(df_acciones, TICKERS_IPSA, "las acciones del IPSA")

        st.subheader("Value at Risk (VaR)")
        st.caption(
            "Acciones principales y un portafolio hipotético equiponderado (20% cada una), "
            "sobre los últimos ~2 años de retornos diarios, excluyendo días de precio "
            "congelado (mismo criterio que \"Atraso\" en el heatmap). El VaR de las acciones "
            "en el cuartil de liquidez más bajo (contra las 30 del IPSA, ver nota abajo) se "
            "multiplica por 1,3× como ajuste heurístico por liquidez."
        )

        df_var = calcular_var(df_acciones, _hoy_normalizado())
        columnas_var_pct = [c for c in df_var.columns if c not in ("n", "Cuartil liquidez")]
        st.dataframe(
            df_var.style.format({col: "{:.2f}%" for col in columnas_var_pct}),
            use_container_width=True,
        )

        st.divider()
        st.subheader("Matriz de correlación — retornos diarios, 30 acciones del IPSA")

        matriz_corr = calcular_matriz_correlacion_ipsa(df_acciones)

        # La diagonal es siempre 1.0 (cada acción consigo misma) y no aporta
        # información; si se deja en la escala, domina el rango de color y
        # aplasta visualmente las correlaciones reales (típicamente 0.2-0.6
        # entre acciones individuales) cerca del punto medio gris. Se oculta
        # y la escala se ajusta al rango real de los datos, no al [-1, 1]
        # teórico.
        # ("mask" en vez de mutar .values directamente: el array que devuelve
        # una función @st.cache_data puede venir de solo lectura, y
        # np.fill_diagonal sobre esa vista lanza "underlying array is read-only".)
        mascara_diagonal = np.eye(len(matriz_corr), dtype=bool)
        matriz_display = matriz_corr.mask(mascara_diagonal)
        max_abs_offdiag = np.nanmax(np.abs(matriz_display.to_numpy()))
        max_abs_offdiag = max_abs_offdiag if pd.notna(max_abs_offdiag) and max_abs_offdiag > 0 else 1

        fig_corr = px.imshow(
            matriz_display,
            color_continuous_scale=COLORSCALE_CORRELACION,
            zmin=-max_abs_offdiag, zmax=max_abs_offdiag,
            aspect="auto",
        )
        fig_corr.update_layout(height=750)
        st.plotly_chart(fig_corr, use_container_width=True)
        st.caption(
            f"Escala de color ajustada al rango real de los datos (±{fmt_cl(max_abs_offdiag, '.2f')}), "
            "no al [-1, 1] teórico — así las correlaciones moderadas típicas entre acciones "
            "individuales no se ven aplastadas cerca de cero. La diagonal se deja en blanco "
            "porque es trivialmente 1.0 y no aporta información."
        )

        st.divider()
        st.subheader("Distribución de retornos diarios — 5 acciones principales")
        st.caption(
            "Histograma de retornos diarios reales (últimos ~2 años, excluyendo días de "
            "precio congelado) con la curva normal superpuesta (misma media y desviación "
            "estándar). La distancia visible entre el histograma y la curva es evidencia "
            "directa de las colas gordas que menciona la nota sobre el VaR paramétrico "
            "más abajo."
        )

        distribuciones = calcular_distribucion_retornos(df_acciones, _hoy_normalizado())
        if distribuciones:
            columnas_dist = st.columns(len(distribuciones))
            for col, (nombre, datos) in zip(columnas_dist, distribuciones.items()):
                with col:
                    r = datos["retornos"]
                    mu, sigma = r.mean(), r.std()
                    xs = np.linspace(r.min(), r.max(), 200)
                    normal_pdf = stats.norm.pdf(xs, mu, sigma)

                    fig_hist = go.Figure()
                    fig_hist.add_trace(go.Histogram(
                        x=r, histnorm="probability density", name="Real",
                        marker_color=COLOR_HISTOGRAMA, opacity=0.75,
                    ))
                    fig_hist.add_trace(go.Scatter(
                        x=xs, y=normal_pdf, mode="lines", name="Normal",
                        line=dict(color=COLOR_CURVA_NORMAL, width=2),
                    ))
                    fig_hist.update_layout(
                        title=nombre, showlegend=False, height=280,
                        margin=dict(l=10, r=10, t=30, b=10),
                    )
                    st.plotly_chart(fig_hist, use_container_width=True)
                    st.caption(f"Skewness: {fmt_cl(datos['skewness'], '+.2f')} | Kurtosis (exceso): {fmt_cl(datos['kurtosis'], '+.2f')}")
        else:
            st.info("No hay suficientes datos para calcular las distribuciones.")

        st.divider()
        st.info(
            "**Nota metodológica.** El **VaR histórico** asume que la distribución de "
            "retornos pasados representa razonablemente el riesgo futuro — supuesto no "
            "garantizado, sobre todo en episodios de crisis o cambios estructurales del "
            "mercado. El **VaR paramétrico** asume que los retornos siguen una "
            "distribución normal, lo que en la práctica suele **subestimar la "
            "probabilidad de eventos extremos** (los retornos reales suelen tener colas "
            "más gordas que la normal). Se muestran ambos lado a lado justamente para "
            "que la diferencia entre ellos sea visible: cuando el histórico supera "
            "claramente al paramétrico, es señal de colas gordas en los datos reales."
        )
        st.caption(
            "**Ajuste de VaR por liquidez.** El cuartil de liquidez se calcula sobre el "
            "monto transado diario promedio (precio × volumen) de los últimos 3 meses, "
            "de las 30 acciones del IPSA. El multiplicador de 1,3× para el cuartil menos "
            "líquido es una **aproximación heurística simplificada** — no un modelo "
            "riguroso de impacto de mercado ni de profundidad del libro de órdenes (order "
            "book), que requeriría datos de microestructura que este dashboard no tiene. "
            "Solo se aplica a las acciones individuales, no al portafolio."
        )

        def _mostrar_tabla_impacto(df_impacto: pd.DataFrame):
            max_abs_impacto = df_impacto["Impacto estimado (%)"].abs().max()
            max_abs_impacto = max_abs_impacto if pd.notna(max_abs_impacto) and max_abs_impacto > 0 else 1
            estilo_impacto = (
                df_impacto.style
                .background_gradient(cmap=CMAP_DIVERGENTE, subset=["Impacto estimado (%)"], vmin=-max_abs_impacto, vmax=max_abs_impacto)
                .format({"Beta": "{:.2f}", "Impacto estimado (%)": "{:+.2f}%"})
            )
            st.dataframe(estilo_impacto, use_container_width=True)

        df_macro_riesgo = cargar_series_macro()
        df_resumen_riesgo = calcular_resumen_ipsa(df_acciones, df_macro_riesgo, _hoy_normalizado())
        betas_todas = df_resumen_riesgo["Beta MCO"].dropna()     # H3-B renombró la columna
        tickers_principales_sin_sufijo = [t.replace(".SN", "") for t in TICKERS_IPSA_PRINCIPALES]
        beta_portafolio_5 = betas_todas.reindex(tickers_principales_sin_sufijo).dropna().mean()

        st.divider()
        st.subheader("Stress test paramétrico")
        st.caption(
            "Simula el impacto estimado de un shock hipotético al mercado chileno "
            "(proxy ECH) sobre cada acción del IPSA y sobre el portafolio equiponderado "
            "de las 5 principales, con un modelo de un solo factor: "
            "**impacto estimado = Beta × shock**. La Beta es la **Beta MCO** de «Acciones IPSA»: excesos semanales de 2 años "
            "contra ECH **convertido a pesos**. El shock se lee entonces como un movimiento de ECH en pesos; el peor escenario "
            "histórico de más abajo se mide en ECH en **dólares**, así que su traspaso a cada acción es solo aproximado."
        )

        shock_mercado = st.slider(
            "Shock hipotético al mercado (%, proxy ECH)", -30.0, 30.0, -10.0, step=1.0, key="stress_shock"
        )

        if pd.notna(beta_portafolio_5):
            col_beta_port, col_impacto_port = st.columns(2)
            col_beta_port.metric("Beta del portafolio (5 principales, equiponderado)", f"{fmt_cl(beta_portafolio_5, '.2f')}")
            col_impacto_port.metric(
                f"Impacto estimado del portafolio (shock {fmt_cl(shock_mercado, '+.0f')}%)",
                f"{fmt_cl(beta_portafolio_5 * shock_mercado, '+.2f')}%",
            )

        df_impacto_stress = betas_todas.to_frame(name="Beta")
        df_impacto_stress["Impacto estimado (%)"] = df_impacto_stress["Beta"] * shock_mercado
        df_impacto_stress = df_impacto_stress.sort_values("Impacto estimado (%)")
        _mostrar_tabla_impacto(df_impacto_stress)

        st.caption(
            "**Nota metodológica.** Este es un modelo de un solo factor (CAPM/Beta): "
            "asume que todo el movimiento de una acción ante un shock de mercado se "
            "explica por su Beta, **ignorando el riesgo idiosincrático** (noticias "
            "específicas de la empresa) y el **quiebre de correlaciones** típico en "
            "crisis reales (en una crisis real las correlaciones entre activos suelen "
            "subir hacia 1, y la volatilidad de todos los activos se dispara más allá de "
            "lo que el Beta histórico predice) — es una aproximación simplificada, no un "
            "modelo riguroso de riesgo de cola (tail risk)."
        )

        st.divider()
        st.subheader("Peor escenario histórico (dentro de los datos disponibles)")

        resultado_peor = calcular_peor_escenario_historico(df_acciones)
        st.warning(
            "⚠️ Esto es el **peor caso observado dentro de los datos disponibles** "
            "(desde que empezó la descarga), **no el peor caso históricamente posible** "
            "— no se citan ni asumen cifras externas de crisis pasadas (ej. 2008): un "
            "mercado real puede caer más de lo que ya cayó en esta muestra."
        )

        if resultado_peor["peor_5d"] is not None and resultado_peor["peor_10d"] is not None:
            col_5d, col_10d = st.columns(2)
            col_5d.metric("Peor retorno acumulado 5 días hábiles (ECH)", f"{fmt_cl(resultado_peor['peor_5d'] * 100, '+.2f')}%")
            col_10d.metric("Peor retorno acumulado 10 días hábiles (ECH)", f"{fmt_cl(resultado_peor['peor_10d'] * 100, '+.2f')}%")
            st.caption(f"Calculado sobre {resultado_peor['n_obs']} retornos diarios reales del proxy ECH.")

            if pd.notna(beta_portafolio_5):
                col_port_5d, col_port_10d = st.columns(2)
                col_port_5d.metric(
                    "Impacto estimado en el portafolio (shock 5 días)",
                    f"{fmt_cl(beta_portafolio_5 * resultado_peor['peor_5d'] * 100, '+.2f')}%",
                )
                col_port_10d.metric(
                    "Impacto estimado en el portafolio (shock 10 días)",
                    f"{fmt_cl(beta_portafolio_5 * resultado_peor['peor_10d'] * 100, '+.2f')}%",
                )

            col_tab5, col_tab10 = st.columns(2)
            with col_tab5:
                st.markdown("**Impacto estimado por acción — shock de 5 días**")
                df_impacto_5d = betas_todas.to_frame(name="Beta")
                df_impacto_5d["Impacto estimado (%)"] = df_impacto_5d["Beta"] * resultado_peor["peor_5d"] * 100
                df_impacto_5d = df_impacto_5d.sort_values("Impacto estimado (%)")
                _mostrar_tabla_impacto(df_impacto_5d)
            with col_tab10:
                st.markdown("**Impacto estimado por acción — shock de 10 días**")
                df_impacto_10d = betas_todas.to_frame(name="Beta")
                df_impacto_10d["Impacto estimado (%)"] = df_impacto_10d["Beta"] * resultado_peor["peor_10d"] * 100
                df_impacto_10d = df_impacto_10d.sort_values("Impacto estimado (%)")
                _mostrar_tabla_impacto(df_impacto_10d)
        else:
            st.info("No hay suficientes datos del proxy ECH para calcular el peor escenario histórico.")

    except Exception as e:
        st.error(f"No se pudieron calcular las métricas de riesgo: {e}")



# ===========================================================================
# DIVISAS — apoyo al Alpha Trading Challenge de XTB
# ===========================================================================
# Etapa 1: catálogo, calculador de tamaño de posición, diario y control de
# reglas. El panorama de divisas y las señales vienen en etapas siguientes.
#
# ESTE MÓDULO NO OPERA NI SE CONECTA A XTB. Es una herramienta de contexto y
# de control: las órdenes las pone el usuario a mano en la plataforma.

# La sesión de PostgreSQL corre en Etc/UTC (verificado con SHOW TimeZone),
# así que un datetime INGENUO insertado en una columna TIMESTAMPTZ se guarda
# como si fuera UTC. Una operación abierta a las 10:00 de Chile quedaba
# registrada a las 07:00: tres horas de error en el diario. Todas las fechas
# que entran o salen de la base pasan por acá.
TZ_CHILE = ZoneInfo("America/Santiago")


def _trd_ahora_chile():
    return datetime.now(TZ_CHILE)


def _trd_a_chile(momento):
    """Un instante de la base (aware, en UTC) mostrado en hora de Chile."""
    if momento is None or pd.isna(momento):
        return None
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=ZoneInfo("UTC"))
    return momento.astimezone(TZ_CHILE)


def _trd_hora_inicial():
    """Hora de Chile para INICIALIZAR los selectores del formulario.

    Dos cuidados, los dos por el mismo motivo. Se trunca al minuto y se
    calcula UNA sola vez por sesión, guardada en session_state, en lugar de
    llamar a now() en cada recarga.

    Si el `value` por defecto de un st.time_input cambia entre reruns (y
    llamando a now() cambia siempre, por los segundos), Streamlit puede
    tratarlo como un widget distinto y reemplazar lo que el usuario escribió
    por la hora actual justo al enviar el formulario. En un diario de
    operaciones eso significa registrar una hora falsa sin que nadie lo note,
    y la hora es lo que define la regla de los 2 minutos.
    """
    if "trd_hora_inicial" not in st.session_state:
        ahora = _trd_ahora_chile()
        st.session_state["trd_hora_inicial"] = ahora.replace(second=0, microsecond=0)
    return st.session_state["trd_hora_inicial"]


def _trd_poner_hora_ahora(clave_fecha: str, clave_hora: str) -> None:
    """Lleva los selectores de fecha y hora al instante actual de Chile.

    Hace falta porque la hora por defecto se fija UNA vez por sesión (para
    que el widget no cambie de identidad entre reruns y pise lo que el
    usuario escribió). El efecto secundario es que, con la página abierta
    varias horas, ese valor por defecto envejece: sin este botón se podría
    registrar una hora equivocada sin notarlo.
    """
    ahora = _trd_ahora_chile().replace(second=0, microsecond=0)
    st.session_state["trd_hora_inicial"] = ahora
    st.session_state[clave_fecha] = ahora.date()
    st.session_state[clave_hora] = ahora.time()


def _trd_aviso_hora(clave_fecha: str, clave_hora: str, sufijo: str) -> None:
    inicial = _trd_hora_inicial()
    columna_boton, columna_texto = st.columns([1, 5])
    columna_boton.button("🕐 Ahora", key=f"trd_ahora_{sufijo}",
                         on_click=_trd_poner_hora_ahora, args=(clave_fecha, clave_hora))
    columna_texto.caption(
        f"Hora por defecto: **{inicial:%H:%M}**, la de cuando abriste la página. "
        f"**Revísala** — si la pestaña lleva rato abierta, ya no es la hora actual."
    )


def _trd_desde_formulario(fecha, hora):
    """Lo que el usuario escribe es hora de Chile, y así se guarda."""
    return datetime.combine(fecha, hora).replace(tzinfo=TZ_CHILE)


TRD_PISO_EQUITY = Decimal("5000000")
TRD_CAPITAL_INICIAL = Decimal("10000000")


@st.cache_data(ttl=600, show_spinner=False)
def cargar_catalogo_trading(version: int = 0) -> pd.DataFrame:
    """Catálogo de instrumentos desde la tabla (no desde el módulo semilla):
    la tabla es la fuente de verdad porque el usuario edita márgenes y pips
    desde la UI."""
    return pd.read_sql(
        "SELECT nombre_xtb, categoria, elegible_torneo, ticker_yahoo, pip_tamano, "
        "margen_001_clp, valor_punto_clp, notas FROM trading_instrumentos "
        "ORDER BY categoria, nombre_xtb",
        engine,
    )


# Las columnas del diario, en un solo lugar: las usan el listado normal y la
# papelera, y tenerlas repetidas ya hizo que una consulta se quedara sin un
# campo que la otra sí traía.
COLUMNAS_DIARIO = (
    "id, instrumento, categoria, direccion, fecha_apertura, fecha_cierre, "
    "precio_entrada, precio_salida, stop, objetivo, lotes, margen_clp, riesgo_clp, "
    "resultado_clp, duracion_segundos, catalizador, condicion_invalidacion, tesis, "
    "notas, conviccion, tendencia_diario, evento_dia, calidad_decision, nota_post, "
    "evento_plan_id, eliminado_en, editado_en, atr_al_guardar"
)


@st.cache_data(ttl=60, show_spinner=False)
def cargar_operaciones_trading(version: int = 0) -> pd.DataFrame:
    """El diario SIN las eliminadas.

    El filtro va en el SQL y no en pandas a propósito: así ninguna vista
    puede olvidarse de aplicarlo. Las eliminadas se piden aparte, con
    cargar_eliminadas_trading, y solo las usa la papelera.
    """
    return pd.read_sql(
        f"SELECT {COLUMNAS_DIARIO} FROM trading_operaciones "
        f"WHERE eliminado_en IS NULL ORDER BY fecha_apertura DESC",
        engine,
    )


@st.cache_data(ttl=60, show_spinner=False)
def cargar_eliminadas_trading(version: int = 0) -> pd.DataFrame:
    """Solo las que están en la papelera. No entra en ninguna métrica."""
    return pd.read_sql(
        f"SELECT {COLUMNAS_DIARIO} FROM trading_operaciones "
        f"WHERE eliminado_en IS NOT NULL ORDER BY eliminado_en DESC",
        engine,
    )


@st.cache_data(ttl=60, show_spinner=False)
def cargar_estado_cuenta_trading(version: int = 0) -> pd.DataFrame:
    return pd.read_sql(
        "SELECT momento, equity_clp, margen_disponible_clp, nota "
        "FROM trading_estado_cuenta ORDER BY momento DESC",
        engine,
    )


@st.cache_data(ttl=3600, show_spinner=False)
def cargar_rangos_fx(hoy: date) -> pd.DataFrame:
    """Máximos, mínimos y cierres diarios de los pares, para el ATR.

    Sale de precios_fx_rango, que llena el cron con las ruedas CERRADAS. No
    se consulta Yahoo acá: la página no debe depender de una llamada de red.

    `hoy` entra como argumento para que la fecha forme parte de la clave de
    caché; si se leyera el reloj adentro, quedaría congelada durante el TTL.
    """
    return pd.read_sql(
        "SELECT ticker, fecha, maximo, minimo, cierre FROM precios_fx_rango "
        "ORDER BY ticker, fecha",
        engine,
    )


def _trd_atr(ticker, rangos: pd.DataFrame, pip_tamano, hoy: date):
    """El ATR de un par, o un resultado sin valor si no hay con qué."""
    if rangos.empty or ticker is None or (isinstance(ticker, float) and ticker != ticker):
        return atr_de_rangos(str(ticker), [], pip_tamano, hoy=hoy)
    propias = rangos[rangos["ticker"] == ticker]
    return atr_de_rangos(str(ticker), propias.to_dict("records"), pip_tamano, hoy=hoy)


@st.cache_data(ttl=3600, show_spinner=False)
def cargar_correlacion_fx(hoy: date):
    """(matriz, observaciones, fecha_del_ultimo_cierre) de los pares de la
    Fase 1, sobre los retornos diarios YA GUARDADOS en la base.

    `hoy` entra como argumento para que la fecha forme parte de la clave de
    caché. Si la función leyera el reloj adentro, la matriz quedaría
    congelada en la fecha de la primera carga durante todo el TTL.

    Se piden 150 días corridos para juntar las ~60 ruedas de la ventana: los
    fines de semana y los feriados no dejan cierre.
    """
    desde = hoy - timedelta(days=150)
    df = cargar_precios_acciones(tickers=tuple(TICKERS_YAHOO_FASE_1), fecha_inicio=desde)
    if df.empty:
        return pd.DataFrame(), pd.DataFrame(), None
    matriz, observaciones = matriz_correlacion(df)
    return matriz, observaciones, pd.to_datetime(df["fecha"]).max()


@st.cache_data(ttl=3600, show_spinner=False)
def cargar_cotizaciones_fx() -> dict:
    """Último cierre de cada par de la Fase 1, desde la BASE (no de Yahoo en
    vivo: la página no debe depender de una llamada de red en cada carga)."""
    df = cargar_precios_acciones(tickers=tuple(TICKERS_YAHOO_FASE_1))
    if df.empty:
        return {}
    ultimos = df.sort_values("fecha").groupby("ticker").tail(1)
    return {
        fila["ticker"]: (Decimal(str(fila["precio_cierre"])), fila["fecha"])
        for _, fila in ultimos.iterrows()
    }


def _trd_version() -> int:
    return st.session_state.get("trd_cache_version", 0)


def _trd_invalidar():
    st.session_state["trd_cache_version"] = _trd_version() + 1


def _trd_pinta(chequeo) -> None:
    """Un chequeo del panel de cumplimiento, en una sola llamada a st.*."""
    icono = {"verde": "🟢", "amarillo": "🟡", "rojo": "🔴", "sin_datos": "⚪"}[chequeo.estado]
    lineas = [f"{icono} **{chequeo.nombre}** — {chequeo.detalle}"]
    if chequeo.nota:
        lineas.append(f"&nbsp;&nbsp;*{chequeo.nota}*")
    st.markdown("  \n".join(lineas), unsafe_allow_html=True)
    if chequeo.desglose:
        with st.expander("ver el cálculo", expanded=False):
            st.markdown("\n".join(f"- {d}" for d in chequeo.desglose))




def _trd_fila_estadistica(etiqueta, est) -> dict:
    """Una fila de la tabla de estadísticas. Devuelve texto ya formateado:
    la tabla se dibuja de una sola vez con st.dataframe, no fila por fila."""
    def num(x, sufijo="", dec=2):
        return "—" if x is None else f"{x:.{dec}f}{sufijo}"
    return {
        "Grupo": etiqueta,
        "n": est.n,
        "con R": est.n_con_r,
        "Expectativa (R)": num(est.expectativa_r),
        "Aciertos": num(est.aciertos_pct, "%", 0),
        "R medio ganadoras": num(est.r_medio_ganadoras),
        "R medio perdedoras": num(est.r_medio_perdedoras),
        "Peor racha": est.peor_racha,
        "Aviso": est.aviso,
    }


def _trd_estadisticas_proceso(cerradas) -> None:
    """PARTE B — cómo se decide, no solo cuánto se ganó."""
    st.divider()
    st.markdown("### Estadísticas del proceso")
    st.caption(
        "Todo en múltiplos de **R**: cuántas veces el riesgo que arriesgaste. "
        "Una operación sin riesgo inicial cargado no tiene R y queda fuera de "
        "esos promedios, aunque sí se cuenta en *n*."
    )

    if cerradas.empty:
        st.info("Todavía no hay operaciones cerradas.")
        return

    ops = cerradas.to_dict("records")
    general = estadisticas(ops)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Expectativa (R)",
              "—" if general.expectativa_r is None else f"{fmt_cl(general.expectativa_r, '.2f')}")
    m2.metric("Aciertos",
              "—" if general.aciertos_pct is None else f"{fmt_cl(general.aciertos_pct, '.0f')}%")
    m3.metric("Peor racha de pérdidas", general.peor_racha)
    m4.metric("Operaciones cerradas", general.n)

    if general.aviso:
        st.warning(f"**{general.aviso.capitalize()}.** Con {general.n} operaciones, estos "
                   f"números dicen más sobre el azar que sobre tu proceso.")
    for d in general.desglose:
        st.caption(d)

    filas = [_trd_fila_estadistica("TODAS", general)]
    for campo, titulo, posibles in [
        ("tendencia_diario", "Tendencia", TENDENCIAS),
        ("conviccion", "Convicción", (1, 2, 3)),
        ("evento_dia", "Evento del día", None),
    ]:
        grupos = estadisticas_por(ops, campo, posibles)
        for clave, est in sorted(grupos.items(), key=lambda kv: str(kv[0])):
            if est.n == 0:
                continue
            filas.append(_trd_fila_estadistica(f"{titulo}: {clave}", est))

    # Una sola llamada para toda la tabla.
    st.dataframe(pd.DataFrame(filas), use_container_width=True, hide_index=True)

    # --- cuadro decisión x resultado
    st.markdown("#### Decisión y resultado")
    st.caption(
        "Con pocas operaciones el resultado es en buena parte azar. Lo que se "
        "puede controlar es la decisión, y por eso se miran separadas: una "
        "**mala decisión con buen resultado** es la casilla más peligrosa, "
        "porque enseña exactamente lo contrario de lo que conviene."
    )
    cuadro = cuadro_decision_resultado(ops)
    tabla = pd.DataFrame([
        {"": "Decisión buena",
         "Ganó": cuadro[("buena", "ganadora")], "Perdió": cuadro[("buena", "perdedora")]},
        {"": "Decisión mala",
         "Ganó": cuadro[("mala", "ganadora")], "Perdió": cuadro[("mala", "perdedora")]},
    ])
    st.dataframe(tabla, use_container_width=True, hide_index=True)
    if cuadro["sin_clasificar"]:
        st.caption(f"{cuadro['sin_clasificar']} operación(es) sin calidad evaluada o con "
                   f"resultado cero: no entran en el cuadro.")


def _trd_checklist_de(evento: str, fecha):
    """Respuestas guardadas de un evento, o None si todavía no se respondió."""
    try:
        with engine.connect() as conn:
            fila = conn.execute(text(
                "SELECT respuestas FROM evento_checklist WHERE evento = :e AND fecha = :f"
            ), {"e": evento, "f": fecha}).fetchone()
        return list(fila[0]) if fila else None
    except Exception:
        return None


def _trd_checklists_guardados() -> dict:
    """{etiqueta legible: id de evento_checklist} de los eventos ya respondidos.

    El id de ESTA tabla es el que guarda trading_operaciones.evento_plan_id:
    evento_checklist tiene una fila por evento, mientras que evento_planes
    tiene una por escenario.
    """
    try:
        with engine.connect() as conn:
            filas = conn.execute(text(
                "SELECT id, evento, fecha FROM evento_checklist ORDER BY fecha")).fetchall()
        return {
            f"{ev} — {_trd_a_chile(fe):%d-%m %H:%M}": int(i)
            for i, ev, fe in filas
        }
    except Exception:
        return {}


def _trd_planes_evento() -> None:
    """PARTE D — plan escrito ANTES de un dato grande."""
    st.divider()
    st.markdown("### Plan antes de un dato grande")
    st.caption(
        "Escribir los escenarios **antes** del dato evita decidir con el "
        "mercado moviéndose. Las fechas vienen de los calendarios oficiales y "
        "están **pendientes de verificar en el Calendar de XTB**."
    )

    eventos = eventos_torneo_con_fecha()
    etiquetas = {
        f"{n} — {f.astimezone(TZ_CHILE):%d-%m %H:%M} (hora de Chile)": (n, f, nota)
        for n, f, nota in eventos
    }
    elegido = st.selectbox("Evento", list(etiquetas), key="trd_plan_evento")
    nombre_ev, fecha_ev, nota_ev = etiquetas[elegido]
    st.caption(
        f"{fecha_ev:%d-%m %H:%M} en Nueva York · "
        f"{fecha_ev.astimezone(TZ_CHILE):%d-%m %H:%M} en Chile. {nota_ev}"
    )

    # ---- checklist
    st.markdown("#### ¿Conviene operar este evento?")
    # Las claves de las casillas llevan el nombre del evento: con una clave
    # fija, cambiar de evento mostraba las respuestas del anterior. Y si ya
    # respondiste este evento, se precargan desde evento_checklist.
    guardadas = _trd_checklist_de(nombre_ev, fecha_ev)
    if guardadas is not None:
        st.caption("Respuestas cargadas de la última vez que lo respondiste.")
    clave_ev = re.sub(r"[^a-z0-9]+", "_", nombre_ev.lower())
    respuestas = []
    for i, pregunta in enumerate(PREGUNTAS_CHECKLIST):
        previa = bool(guardadas[i]) if guardadas is not None else False
        respuestas.append(st.checkbox(pregunta, value=previa, key=f"trd_chk_{clave_ev}_{i}"))
    puede, noes = evaluar_checklist(respuestas)
    if not puede:
        st.warning(
            f"**{AVISO_CHECKLIST}.** Respondiste que no a: "
            + "; ".join(noes)
            + ". Es un aviso, no un bloqueo: la decisión es tuya."
        )
    else:
        st.success("Las seis respuestas están en sí.")

    if st.button("Guardar el checklist", key="trd_chk_guardar"):
        try:
            with engine.begin() as conn:
                conn.execute(text(
                    "INSERT INTO evento_checklist (evento, fecha, respuestas) "
                    "VALUES (:e,:f,:r) ON CONFLICT (evento, fecha) DO UPDATE SET "
                    "respuestas = EXCLUDED.respuestas, respondido_en = NOW()"
                ), {"e": nombre_ev, "f": fecha_ev, "r": respuestas})
            _trd_invalidar()
            st.success("Checklist guardado.")
        except Exception as e:
            st.error(f"No se pudo guardar: {e}")

    # ---- escenarios
    st.markdown("#### Escenarios")
    try:
        escenarios = pd.read_sql(
            "SELECT id, escenario, probabilidad, movimiento_pips, peor_caso_pips, "
            "tamano_max_lotes, nota FROM evento_planes WHERE evento = %(e)s "
            "AND fecha = %(f)s ORDER BY id",
            engine, params={"e": nombre_ev, "f": fecha_ev})
    except Exception as e:
        st.error(f"No se pudieron leer los escenarios: {e}")
        return

    with st.form("trd_form_escenario"):
        e1, e2, e3 = st.columns(3)
        nuevo_nombre = e1.text_input("Escenario", key="trd_esc_nombre")
        nueva_prob = e2.number_input("Probabilidad (%)", 0.0, 100.0, 25.0, 5.0,
                                     key="trd_esc_prob")
        # value=None para distinguir "no lo llené" de "es cero". Guardar 0
        # haría que el valor esperado se calcule como si ese escenario no
        # moviera el precio, que es una afirmación, no un dato faltante.
        nuevo_mov = e3.number_input("Movimiento esperado (pips)", value=None, step=5.0,
                                    key="trd_esc_mov", placeholder="sin completar")
        f1, f2 = st.columns(2)
        nuevo_peor = f1.number_input("Peor caso (pips)", value=None, step=5.0,
                                     key="trd_esc_peor", placeholder="sin completar")
        nuevo_max = f2.number_input("Tamaño máximo (lotes)", 0.0, 100.0, 0.0, 0.01,
                                    key="trd_esc_max")
        nueva_nota = st.text_input("Nota", key="trd_esc_nota")
        if st.form_submit_button("Agregar escenario"):
            if not nuevo_nombre.strip():
                st.error("El escenario necesita un nombre.")
            else:
                try:
                    with engine.begin() as conn:
                        conn.execute(text(
                            "INSERT INTO evento_planes (evento, fecha, escenario, "
                            "probabilidad, movimiento_pips, peor_caso_pips, "
                            "tamano_max_lotes, nota) VALUES (:e,:f,:es,:p,:m,:pc,:tm,:n)"
                        ), {"e": nombre_ev, "f": fecha_ev, "es": nuevo_nombre.strip(),
                            "p": nueva_prob,
                            "m": None if nuevo_mov is None else nuevo_mov,
                            "pc": None if nuevo_peor is None else nuevo_peor,
                            "tm": nuevo_max or None, "n": nueva_nota or None})
                    _trd_invalidar()
                    st.success("Escenario agregado.")
                    st.rerun()
                except Exception as e:
                    st.error(f"No se pudo guardar: {e}")

    if escenarios.empty:
        st.info("Todavía no cargaste escenarios para este evento.")
        return

    st.dataframe(escenarios.drop(columns=["id"]), use_container_width=True, hide_index=True)

    filas = escenarios.to_dict("records")
    valido, suma, mensaje = validar_probabilidades(filas)
    if valido:
        ve = valor_esperado_pips(filas)
        if ve is not None:
            st.success(f"Las probabilidades suman {fmt_cl(suma, '.1f')}%. "
                       f"**Valor esperado: {fmt_cl(ve, '+.1f')} pips.**")
        else:
            sin_mov = [f["escenario"] for f in filas if f.get("movimiento_pips") is None]
            st.warning(
                f"Las probabilidades suman {fmt_cl(suma, '.1f')}%, pero falta el movimiento "
                f"esperado en: {', '.join(sin_mov)}. Sin ese dato no se calcula el "
                f"valor esperado: completarlo con un cero diría que ese escenario no "
                f"mueve el precio, que es una afirmación y no un dato faltante."
            )
    else:
        st.error(f"**{mensaje}** El valor esperado no se calcula sobre probabilidades "
                 f"que no suman 100%: no significaría nada.")

    if st.button("Borrar los escenarios de este evento", key="trd_esc_borrar"):
        try:
            with engine.begin() as conn:
                conn.execute(text(
                    "DELETE FROM evento_planes WHERE evento = :e AND fecha = :f"),
                    {"e": nombre_ev, "f": fecha_ev})
            _trd_invalidar()
            st.rerun()
        except Exception as e:
            st.error(f"No se pudo borrar: {e}")


def _trd_revision_semanal(cerradas) -> None:
    """PARTE E — revisión de la semana y una sola meta para la siguiente."""
    st.divider()
    st.markdown("### Revisión semanal")

    if cerradas.empty:
        st.info("Todavía no hay operaciones cerradas para revisar.")
        return

    fechas = pd.to_datetime(cerradas["fecha_cierre"]).map(_trd_a_chile)
    lunes = fechas.map(lambda f: (f - pd.Timedelta(days=f.weekday())).date())
    semanas = sorted(set(lunes), reverse=True)
    if not semanas:
        st.info("No hay semanas con operaciones cerradas.")
        return

    semana = st.selectbox(
        "Semana a revisar", semanas, key="trd_rev_semana",
        format_func=lambda d: f"semana del {d:%d-%m-%Y} (lunes)")
    de_la_semana = cerradas[lunes.values == semana]
    ops = de_la_semana.to_dict("records")
    est = estadisticas(ops)

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Operaciones", est.n)
    r2.metric("Expectativa (R)",
              "—" if est.expectativa_r is None else f"{fmt_cl(est.expectativa_r, '.2f')}")
    resultados = de_la_semana["resultado_clp"].dropna().astype(float)
    r3.metric("Mayor ganadora", f"{fmt_cl(resultados.max(), ',.0f')}" if len(resultados) else "—")
    r4.metric("Mayor perdedora", f"{fmt_cl(resultados.min(), ',.0f')}" if len(resultados) else "—")

    conteo = de_la_semana["tendencia_diario"].value_counts(dropna=False).to_dict()
    partes = [f"{k if pd.notna(k) else 'sin anotar'}: {v}" for k, v in conteo.items()]
    st.caption("Respecto de la tendencia del diario — " + " · ".join(partes))
    if est.aviso:
        st.caption(f"*{est.aviso}*")

    st.markdown(
        f"**Meta para la semana del {semana + pd.Timedelta(days=7):%d-%m-%Y}.** "
        f"Una sola frase, medible. Se guarda contra la semana que estás revisando "
        f"(la del {semana:%d-%m}), y rige para la siguiente."
    )
    try:
        previa = pd.read_sql(
            "SELECT meta, nota FROM trading_revision_semanal WHERE semana_inicio = %(s)s",
            engine, params={"s": semana})
    except Exception:
        previa = pd.DataFrame()
    meta_actual = previa.iloc[0]["meta"] if not previa.empty else ""
    nota_actual = previa.iloc[0]["nota"] if not previa.empty else ""

    nueva_meta = st.text_input("Meta", value=meta_actual or "", key="trd_rev_meta")
    nueva_nota = st.text_area("Qué cambio concreto hago", value=nota_actual or "",
                              key="trd_rev_nota")
    if st.button("Guardar la revisión", key="trd_rev_guardar"):
        try:
            with engine.begin() as conn:
                conn.execute(text(
                    "INSERT INTO trading_revision_semanal (semana_inicio, meta, nota) "
                    "VALUES (:s,:m,:n) ON CONFLICT (semana_inicio) DO UPDATE SET "
                    "meta = EXCLUDED.meta, nota = EXCLUDED.nota, actualizado_en = NOW()"
                ), {"s": semana, "m": nueva_meta or None, "n": nueva_nota or None})
            _trd_invalidar()
            st.success("Revisión guardada.")
        except Exception as e:
            st.error(f"No se pudo guardar: {e}")


def _trd_bloque_atr(atr, instrumento, riesgo_clp, pip_guardado, cotizaciones,
                    hoy, tasa_manual) -> None:
    """ATR del par y stop sugerido como múltiplo del ATR.

    La cifra PRINCIPAL es la del rango del día; la del rango verdadero queda
    al lado, más chica, para comparar.

    ES PARA DIMENSIONAR EL STOP, NO UNA SEÑAL: no dice si comprar o vender,
    ni cuándo. Y es una REFERENCIA: no toca el campo "Distancia al stop", que
    sigue siendo el que tú escribas.
    """
    st.markdown(f"#### ATR de Wilder ({PERIODO_ATR}) — rango del día")

    if not atr.hay_atr:
        st.info(
            f"**{instrumento}: sin ATR.** {atr.motivo.capitalize()}. No se "
            f"muestra un número inventado: sin el dato no hay con qué "
            f"dimensionar el stop."
        )
        return

    # La principal va como métrica grande; la segunda cifra queda al lado y
    # más chica, porque es para comparar y no para dimensionar.
    c1, c2 = st.columns([1, 2])
    c1.metric(
        f"ATR del rango del día ({PERIODO_ATR})",
        f"{fmt_cl(atr.pips, ',.1f')} pips" if atr.pips is not None else f"{fmt_cl(atr.valor, '.6f')}",
        help="Máximo menos mínimo de cada rueda, suavizado al modo de Wilder. "
             "Medido contra xStation el 12-10-2026 se parece más a su ATR que "
             "la cifra del rango verdadero; eso no es decir que coincida.")

    verdadero = (f"{fmt_cl(atr.pips_rango_verdadero, ',.1f')} pips"
                 if atr.pips_rango_verdadero is not None
                 else (f"{fmt_cl(atr.valor_rango_verdadero, '.6f')}"
                       if atr.valor_rango_verdadero is not None else "—"))
    c2.caption(
        f"**Rango verdadero: {verdadero}** — la misma cuenta contando además "
        f"los saltos entre cierres, con el mismo suavizado de Wilder.  \n"
        f"En precio: **{fmt_cl(atr.valor, '.6f')}**"
        + (f" · {fmt_cl(atr.valor_rango_verdadero, '.6f')} con rango verdadero"
           if atr.valor_rango_verdadero is not None else "")
        + f"  \nSobre el precio: **{fmt_cl(atr.porcentaje, '.2f')}%** · último dato del par: "
          f"**{atr.ultima_fecha:%d-%m-%Y}**"
    )
    st.caption(
        "*El rango verdadero incluye saltos entre cierres; en divisas parte "
        "puede ser desfase de datos de Yahoo. Por eso la cifra principal es la "
        "del rango del día.*"
    )

    if atr.aviso_pips:
        st.caption(
            f"**{instrumento}:** {atr.aviso_pips}. El ATR en precio y en "
            f"porcentaje sí está; los pips no se calculan porque habría que "
            f"inventar el divisor."
        )
    if atr.desactualizado:
        st.warning(
            f"El último dato de {instrumento} es del "
            f"{atr.ultima_fecha:%d-%m-%Y}: **{atr.ruedas_sin_actualizar} ruedas "
            f"sin actualizar** (el aviso salta pasadas "
            f"{RUEDAS_PARA_DESACTUALIZADO}). El ATR que ves es de esa fecha."
        )
    # La caja amarilla sale SOLO cuando los días raros mueven el ATR de
    # verdad. Casi todos los pares tienen alguno, así que avisar por tenerlos
    # equivale a no avisar nunca: la caja aparecería siempre y se ignoraría.
    if atr.sospechosos_materiales:
        st.warning(
            f"**{atr.texto_sospechosos}.** Son días con un rango "
            f"mayor a {FACTOR_DIA_SOSPECHOSO} veces el mediano, en las "
            f"{atr.ruedas} ruedas del par. Pueden ser movimientos reales o "
            f"desfases de la fuente; en cualquier caso el stop que sale de este "
            f"ATR es más ancho de lo que pediría un par tranquilo."
        )
    elif atr.sospechosos:
        # Tres bandas: sobre el umbral material va la caja amarilla de arriba;
        # acá se distingue entre mover el ATR un poco y no moverlo. Decir "no
        # cambian" cuando mueven un 2% sería afirmar de más.
        perceptible = (atr.inflacion_sospechosos is not None
                       and atr.inflacion_sospechosos > UMBRAL_INFLACION_PERCEPTIBLE)
        st.caption(
            f"{atr.sospechosos} día(s) con rango mayor a "
            f"{FACTOR_DIA_SOSPECHOSO} veces el mediano, en {atr.ruedas} ruedas. "
            f"Mueven el ATR "
            + (f"{fmt_cl(atr.inflacion_sospechosos, '.1f')}%"
               if atr.inflacion_sospechosos is not None else "poco")
            + (", así que cambian poco el tamaño del stop." if perceptible
               else ", así que no cambian el tamaño del stop.")
        )
    if atr.huecos:
        st.caption(
            f"{atr.huecos} hueco(s) de más de 5 días entre ruedas guardadas. "
            f"El rango verdadero del día siguiente a un hueco queda inflado, "
            f"porque el cierre previo es de varios días antes."
        )

    # ----------------------------------------------------- el stop sugerido
    multiplo = st.number_input(
        "Múltiplo del ATR para el stop", 0.5, 5.0,
        float(MULTIPLO_STOP_POR_DEFECTO), 0.1, key="trd_atr_multiplo",
        help="1,5 por defecto, sobre el ATR del rango del día. Es una "
             "referencia de distancia, no un nivel: dice cuánto espacio dejarle "
             "al ruido normal del par, no dónde está el soporte.")
    stop_precio, stop_pips = stop_sugerido(atr, Decimal(str(multiplo)))
    if stop_pips is None:
        st.caption(
            f"Stop sugerido en precio: **±{fmt_cl(stop_precio, '.6f')}** desde la entrada. "
            f"En pips no se puede: {atr.aviso_pips}.")
        return

    partes = [
        f"**Stop sugerido: {fmt_cl(stop_pips, ',.0f')} pips** "
        f"({fmt_cl(multiplo, '.1f')} × ATR, ±{fmt_cl(stop_precio, '.6f')} desde el precio de entrada)."
    ]
    # Qué tamaño daría ESE stop con el riesgo elegido. No cambia el campo de
    # arriba: es una cuenta paralela para comparar.
    con_ese_stop = lotes_para_riesgo(instrumento, riesgo_clp, float(stop_pips),
                                     pip_guardado, cotizaciones, hoy, tasa_manual)
    if con_ese_stop.valor is not None:
        partes.append(
            f"Con ese stop y tu riesgo de {fmt_cl(riesgo_clp, ',.0f')} CLP serían "
            f"**{fmt_cl(con_ese_stop.valor, '.2f')} lotes**."
        )
    partes.append(
        "*No cambia el campo \"Distancia al stop\": ese sigue siendo el que "
        "escribas tú. Esto es solo para dimensionar.*"
    )
    st.markdown(" ".join(partes))


def _trd_aviso_stop_ruido(instrumento, direccion, entrada, stop, atr,
                          clave: str, pip_tamano=None) -> None:
    """Dónde cae el stop respecto del movimiento típico del par.

    VA FUERA DEL st.form a propósito: dentro de un formulario Streamlit no
    re-ejecuta hasta enviar, así que el aviso no se actualizaría mientras se
    escribe. Acá cambia en vivo con cada tecla.

    AVISA Y SUGIERE, NO BLOQUEA ni dice si entrar: solo mide cuánto espacio
    le estás dejando al ruido normal del par.
    """
    if not atr.hay_atr:
        st.caption(
            f"**{instrumento}: sin ATR disponible.** No se puede decir si el "
            f"stop queda dentro o fuera del ruido del día."
        )
        return

    resultado = tramo_del_stop(entrada, stop, atr.valor, direccion)

    if resultado.tramo == ATR_ERROR:
        st.error(f"**Revisa el stop.** {resultado.texto}")
    elif resultado.tramo == SIN_ATR:
        st.caption("Escribe la entrada y el stop para ver si queda dentro del "
                   "ruido del día.")
    else:
        en_pips = ""
        if atr.pips is not None and resultado.distancia is not None:
            pips = resultado.distancia / (atr.valor / atr.pips)
            en_pips = f" · {fmt_cl(pips, ',.0f')} pips"
        detalle = (f"**{resultado.texto}.** El stop está a "
                   f"**{fmt_cl(resultado.ratio, '.2f')} ATR** de la entrada{en_pips}, con un "
                   f"ATR de {fmt_cl(atr.pips, ',.1f')} pips."
                   if atr.pips is not None else
                   f"**{resultado.texto}.** El stop está a "
                   f"**{fmt_cl(resultado.ratio, '.2f')} ATR** de la entrada.")
        if resultado.tramo == DENTRO:
            st.warning(detalle)
        else:
            st.caption(detalle)

    # El stop sugerido se muestra SIEMPRE que haya ATR y entrada, aunque el
    # stop escrito esté mal: es justamente cuando más sirve.
    #
    # YA REDONDEADO a los decimales del instrumento y alejando de la entrada.
    # Se muestra el mismo número que carga el botón: si la pantalla mostrara
    # el valor exacto y el botón cargara otro, el aviso cambiaría de tramo
    # después de usar la propia sugerencia.
    sugerido = stop_sugerido_redondeado(entrada, direccion, atr.valor, pip_tamano)
    if sugerido is None:
        return
    col_txt, col_btn = st.columns([4, 1])
    col_txt.markdown(
        f"Stop sugerido a 1,5 × ATR: **{sugerido}** "
        f"({'debajo' if direccion == 'compra' else 'encima'} de la entrada). "
        f"Es una distancia de referencia, no un nivel del gráfico."
    )
    # El valor se escribe en un CALLBACK, no en el cuerpo: Streamlit no deja
    # modificar la clave de un widget después de haberlo creado, y el campo
    # del stop ya existe cuando se llega hasta acá. El callback corre antes
    # de la re-ejecución, cuando el widget todavía no se instanció.
    def _usar_sugerido(destino=clave, valor=float(sugerido)):
        st.session_state[destino] = valor

    col_btn.button("Usar stop sugerido", key=f"trd_usar_stop_{clave}",
                   on_click=_usar_sugerido)


def _trd_ejecutar_por_id(sentencia, parametros, exito: str) -> bool:
    """Corre una sentencia que debe afectar EXACTAMENTE una fila.

    Si afecta cero o más de una, revierte y avisa. Una operación de edición o
    de borrado que toca un número de filas distinto del esperado es un error
    del que hay que enterarse, no algo que se deja pasar: con cero, la pantalla
    diría que guardó algo que no guardó.

    Siempre por id y con parámetros, nunca con el SQL armado a mano.
    """
    try:
        with engine.begin() as conn:
            filas = conn.execute(text(sentencia), parametros).rowcount
            if filas != 1:
                # El rollback lo hace el context manager al salir por excepción.
                raise RuntimeError(
                    f"la sentencia afectó {filas} filas y debía afectar 1")
    except Exception as e:
        st.error(f"**No se pudo completar.** {e}. No se cambió nada.")
        return False
    _trd_invalidar()
    st.success(exito)
    return True


def _trd_resumen_operacion(fila) -> str:
    """Una línea con lo que identifica a la operación, para confirmar."""
    def _n(v, formato="{:,.5f}"):
        return "—" if v is None or pd.isna(v) else formato.format(float(v))
    return (f"**#{int(fila['id'])} · {fila['instrumento']} · {fila['direccion']}** · "
            f"entrada {_n(fila['precio_entrada'])} · stop {_n(fila['stop'])} · "
            f"{_n(fila['lotes'], '{:,.2f}')} lotes · "
            f"riesgo {_n(fila['riesgo_clp'], '{:,.0f}')} CLP")


def _trd_eliminar_y_editar(operaciones, catalogo, cotizaciones, hoy) -> None:
    """Botones de Editar y Eliminar por fila, con confirmación para eliminar.

    ELIMINAR NO BORRA: marca eliminado_en. La fila deja de aparecer en el
    listado, en las métricas y en el riesgo abierto, pero sigue en la base y
    se puede restaurar desde la papelera.
    """
    if operaciones.empty:
        return
    st.markdown("##### Corregir o eliminar")
    st.caption(
        "Eliminar manda la operación a la papelera: deja de contar en todo, "
        "pero no se borra y se puede restaurar. Editar corrige los valores."
    )

    pendiente = st.session_state.get("trd_confirmar_eliminar")
    for _, fila in operaciones.iterrows():
        id_op = int(fila["id"])
        col_txt, col_ed, col_el = st.columns([6, 1, 1])
        marca_edicion = ""
        if fila.get("editado_en") is not None and pd.notna(fila.get("editado_en")):
            marca_edicion = f" · editada {_trd_a_chile(fila['editado_en']):%d-%m %H:%M}"
        col_txt.markdown(_trd_resumen_operacion(fila) + marca_edicion)
        if col_ed.button("Editar", key=f"trd_editar_{id_op}"):
            st.session_state["trd_editando"] = id_op
            st.session_state.pop("trd_confirmar_eliminar", None)
            st.rerun()
        if col_el.button("Eliminar", key=f"trd_eliminar_{id_op}"):
            st.session_state["trd_confirmar_eliminar"] = id_op
            st.session_state.pop("trd_editando", None)
            st.rerun()

    # ------------------------------------------- la segunda confirmación
    if pendiente is not None:
        fila = operaciones[operaciones["id"] == pendiente]
        if fila.empty:
            st.session_state.pop("trd_confirmar_eliminar", None)
        else:
            f = fila.iloc[0]
            st.warning(
                f"**¿Eliminar esta operación?**\n\n{_trd_resumen_operacion(f)}\n\n"
                f"Va a la papelera: deja de contar en el listado, en las "
                f"métricas y en el riesgo abierto. No se borra de la base y "
                f"puedes restaurarla."
            )
            c_si, c_no = st.columns(2)
            if c_si.button("Sí, eliminar", key="trd_eliminar_confirmar"):
                if _trd_ejecutar_por_id(
                        "UPDATE trading_operaciones SET eliminado_en = :ahora "
                        "WHERE id = :id AND eliminado_en IS NULL",
                        {"ahora": _trd_ahora_chile(), "id": int(pendiente)},
                        f"Operación #{int(pendiente)} enviada a la papelera."):
                    st.session_state.pop("trd_confirmar_eliminar", None)
                    st.rerun()
            if c_no.button("No, cancelar", key="trd_eliminar_cancelar"):
                st.session_state.pop("trd_confirmar_eliminar", None)
                st.rerun()

    # ------------------------------------------------- el formulario de editar
    editando = st.session_state.get("trd_editando")
    if editando is not None:
        fila = operaciones[operaciones["id"] == editando]
        if fila.empty:
            st.session_state.pop("trd_editando", None)
        else:
            _trd_formulario_editar(fila.iloc[0], catalogo, cotizaciones, hoy)


def _trd_formulario_editar(fila, catalogo, cotizaciones, hoy) -> None:
    """Formulario precargado con los valores actuales de la operación."""
    id_op = int(fila["id"])
    nombres = sorted(catalogo["nombre_xtb"].tolist())

    def _f(col, por_defecto=0.0):
        v = fila.get(col)
        return por_defecto if v is None or pd.isna(v) else float(v)

    st.markdown(f"##### Editando la operación #{id_op}")
    with st.form(f"trd_form_editar_{id_op}"):
        e1, e2, e3 = st.columns(3)
        e_inst = e1.selectbox(
            "Instrumento", nombres,
            index=nombres.index(fila["instrumento"]) if fila["instrumento"] in nombres else 0,
            key=f"trd_ed_inst_{id_op}")
        e_dir = e2.selectbox(
            "Dirección", ["compra", "venta"],
            index=0 if fila["direccion"] == "compra" else 1,
            key=f"trd_ed_dir_{id_op}")
        e_lotes = e3.number_input("Lotes", 0.01, 1000.0, _f("lotes", 0.01), 0.01,
                                  key=f"trd_ed_lotes_{id_op}")

        g1, g2, g3, g4 = st.columns(4)
        e_entrada = g1.number_input("Precio de entrada", 0.0, step=0.00001,
                                    format="%.5f", value=_f("precio_entrada"),
                                    key=f"trd_ed_entrada_{id_op}")
        e_stop = g2.number_input("Stop", 0.0, step=0.00001, format="%.5f",
                                 value=_f("stop"), key=f"trd_ed_stop_{id_op}")
        e_margen = g3.number_input("Margen usado (CLP)", 0.0, step=1000.0,
                                   value=_f("margen_clp"), key=f"trd_ed_margen_{id_op}")
        e_riesgo = g4.number_input("Riesgo si salta el stop (CLP)", 0.0, step=1000.0,
                                   value=_f("riesgo_clp"), key=f"trd_ed_riesgo_{id_op}")

        cerrada = fila.get("fecha_cierre") is not None and pd.notna(fila.get("fecha_cierre"))
        e_salida = e_resultado = None
        if cerrada:
            st.caption("Esta operación está cerrada: también puedes corregir el "
                       "cierre. Para cerrar una abierta, usa el flujo de cierre.")
            h1, h2 = st.columns(2)
            e_salida = h1.number_input("Precio de salida", 0.0, step=0.00001,
                                       format="%.5f", value=_f("precio_salida"),
                                       key=f"trd_ed_salida_{id_op}")
            e_resultado = h2.number_input("Resultado (CLP)", step=1000.0,
                                          value=_f("resultado_clp"),
                                          key=f"trd_ed_resultado_{id_op}")
        e_notas = st.text_area("Notas", value=fila.get("notas") or "",
                               key=f"trd_ed_notas_{id_op}")
        # El ATR guardado es el del DÍA en que se registró. Por defecto se
        # respeta: recalcularlo con el de hoy borraría el dato que sirve para
        # saber después si el stop estaba apretado en ese momento.
        atr_viejo = fila.get("atr_al_guardar")
        tiene_atr = atr_viejo is not None and pd.notna(atr_viejo)
        e_recalcular = st.checkbox(
            f"Recalcular el ATR guardado "
            + (f"(ahora hay {fmt_cl(float(atr_viejo), '.6f')})" if tiene_atr
               else "(esta operación no tiene ATR guardado)"),
            key=f"trd_ed_recalc_{id_op}",
            help="Por defecto se mantiene el ATR del día en que registraste la "
                 "operación. Marca esto solo si ese valor estaba mal: el ATR "
                 "de hoy no es el que tenías entonces.")
        st.caption(
            "Si cambias el instrumento, los lotes NO se reajustan solos: "
            "dentro de un formulario Streamlit no re-ejecuta hasta enviar. El "
            "aviso de abajo compara el riesgo con los lotes y lo cubre."
        )

        guardar = st.form_submit_button("Guardar cambios")
        cancelar = st.form_submit_button("Cancelar")

    if cancelar:
        st.session_state.pop("trd_editando", None)
        st.rerun()

    if guardar:
        # Mismo aviso no bloqueante que al crear.
        aviso = None
        if e_riesgo > 0 and e_stop > 0 and e_entrada > 0:
            fila_v = catalogo[catalogo["nombre_xtb"] == e_inst]
            pip_v = fila_v.iloc[0]["pip_tamano"] if not fila_v.empty else None
            if pip_v is not None and pd.notna(pip_v) and float(pip_v) > 0:
                pip_val = valor_pip_clp(e_inst, 1, pip_v, cotizaciones, hoy)
                if pip_val.valor is not None:
                    comparacion = riesgo_contra_lotes(
                        Decimal(str(e_riesgo)), e_lotes,
                        abs(Decimal(str(e_entrada)) - Decimal(str(e_stop)))
                        / Decimal(str(pip_v)),
                        pip_val.valor)
                    if comparacion.cuadra is False:
                        aviso = comparacion.texto

        atr_campo = None
        if e_recalcular:
            fila_e = catalogo[catalogo["nombre_xtb"] == e_inst]
            if not fila_e.empty:
                atr_e = _trd_atr(fila_e.iloc[0]["ticker_yahoo"],
                                 cargar_rangos_fx(hoy),
                                 fila_e.iloc[0]["pip_tamano"], hoy)
                atr_campo = atr_e.valor if atr_e.hay_atr else None

        campos = {
            "id": id_op, "inst": e_inst, "dir": e_dir,
            "lo": Decimal(str(e_lotes)),
            "pe": Decimal(str(e_entrada)) if e_entrada > 0 else None,
            "st": Decimal(str(e_stop)) if e_stop > 0 else None,
            "ma": Decimal(str(e_margen)) if e_margen > 0 else None,
            "ri": Decimal(str(e_riesgo)) if e_riesgo > 0 else None,
            "no": e_notas or None,
            "ahora": _trd_ahora_chile(),
        }
        sentencia = (
            "UPDATE trading_operaciones SET instrumento = :inst, direccion = :dir, "
            "lotes = :lo, precio_entrada = :pe, stop = :st, margen_clp = :ma, "
            "riesgo_clp = :ri, notas = :no, editado_en = :ahora "
        )
        if e_recalcular:
            sentencia += ", atr_al_guardar = :atr "
            campos["atr"] = atr_campo
        if cerrada:
            sentencia += ", precio_salida = :ps, resultado_clp = :re "
            campos["ps"] = Decimal(str(e_salida)) if e_salida else None
            campos["re"] = Decimal(str(e_resultado)) if e_resultado else None
        sentencia += "WHERE id = :id AND eliminado_en IS NULL"

        if _trd_ejecutar_por_id(sentencia, campos,
                                f"Operación #{id_op} actualizada."):
            if aviso:
                st.session_state["trd_aviso_lotes"] = aviso
            st.session_state.pop("trd_editando", None)
            st.rerun()


def _trd_papelera(version) -> None:
    """Las operaciones eliminadas, con botón para restaurar."""
    eliminadas = cargar_eliminadas_trading(version)
    if eliminadas.empty:
        return
    with st.expander(f"Papelera ({len(eliminadas)})", expanded=False):
        st.caption(
            "Estas operaciones no cuentan en el listado, en las estadísticas "
            "ni en el riesgo abierto. Siguen guardadas: restaurarlas las "
            "devuelve a todo."
        )
        for _, fila in eliminadas.iterrows():
            id_op = int(fila["id"])
            c_txt, c_btn = st.columns([6, 1])
            cuando = (f" · eliminada {_trd_a_chile(fila['eliminado_en']):%d-%m %H:%M}"
                      if pd.notna(fila["eliminado_en"]) else "")
            c_txt.markdown(_trd_resumen_operacion(fila) + cuando)
            if c_btn.button("Restaurar", key=f"trd_restaurar_{id_op}"):
                if _trd_ejecutar_por_id(
                        "UPDATE trading_operaciones SET eliminado_en = NULL "
                        "WHERE id = :id AND eliminado_en IS NOT NULL",
                        {"id": id_op},
                        f"Operación #{id_op} restaurada."):
                    st.rerun()


def _trd_tabla_atr(catalogo, rangos, hoy) -> None:
    """Tabla de solo lectura con el ATR de los pares que tienen datos.

    Usa LAS MISMAS funciones que el calculador (_trd_atr y stop_sugerido), no
    recalcula nada por su cuenta: si alguna vez cambia la definición del ATR,
    cambia en los dos lugares a la vez.

    ES PARA DIMENSIONAR EL STOP. No ordena por "oportunidad" ni sugiere qué
    operar: ordena por cuánto se mueve cada par, que es lo que decide el
    tamaño del stop.
    """
    if catalogo.empty or rangos.empty:
        return
    solo_fx = catalogo[catalogo["categoria"] == "divisas"]
    if solo_fx.empty:
        return

    # El múltiplo es el que esté puesto arriba, en el calculador.
    multiplo = Decimal(str(st.session_state.get(
        "trd_atr_multiplo", float(MULTIPLO_STOP_POR_DEFECTO))))

    filas = []
    for _, fila in solo_fx.iterrows():
        ticker = fila["ticker_yahoo"]
        if ticker is None or pd.isna(ticker):
            continue
        atr = _trd_atr(ticker, rangos, fila["pip_tamano"], hoy)
        if not atr.hay_atr:
            continue
        _precio_stop, stop_pips = stop_sugerido(atr, multiplo)

        marcas = []
        if atr.sospechosos_materiales:
            marcas.append(f"⚠ {atr.texto_sospechosos}")
        if atr.desactualizado:
            marcas.append(f"⏳ {atr.ruedas_sin_actualizar} ruedas sin actualizar")

        filas.append({
            "Par": fila["nombre_xtb"],
            # En pips si el catálogo tiene el tamaño del pip; si no, en precio.
            # Nunca un número de pips inventado.
            "ATR del rango del día": (f"{fmt_cl(atr.pips, ',.1f')} pips" if atr.pips is not None
                                      else f"{fmt_cl(atr.valor, '.6f')} (sin pips)"),
            "% del precio": f"{fmt_cl(atr.porcentaje, '.2f')}%",
            f"Stop {fmt_cl(multiplo, '.1f')}× ATR": (f"{fmt_cl(stop_pips, ',.0f')} pips"
                                          if stop_pips is not None else "sin pips"),
            "Último dato": f"{atr.ultima_fecha:%d-%m-%Y}",
            "Marcas": " · ".join(marcas),
            "_orden": float(atr.porcentaje),
        })

    if not filas:
        return

    st.markdown("#### Cuánto se mueve cada par")
    tabla = pd.DataFrame(filas).sort_values("_orden", ascending=False)
    st.dataframe(tabla.drop(columns="_orden"), hide_index=True,
                 use_container_width=True)
    st.caption(
        f"Ordenada por el ATR como porcentaje del precio, de mayor a menor: "
        f"arriba están los pares que más se mueven, que son los que piden un "
        f"stop más ancho en pips. El stop usa el múltiplo que tengas puesto "
        f"arriba ({fmt_cl(multiplo, '.1f')}×). Es para dimensionar el stop: no dice qué "
        f"par operar ni en qué dirección. Los pares sin tamaño de pip en el "
        f"catálogo muestran el ATR en precio. En Marcas solo aparecen los pares "
        f"cuyos días de rango anormal mueven el ATR más de "
        f"{fmt_cl(float(UMBRAL_INFLACION_MATERIAL), '.0f')}%: tener alguno es normal, lo "
        f"que importa es que cambie el número."
    )


def _trd_stops_cerca_del_atr(abiertas, catalogo, rangos, hoy) -> None:
    """Avisa de las posiciones abiertas con el stop a menos de 1 ATR.

    Un stop dentro del movimiento normal de una rueda lo más probable es que
    salte por ruido y no porque la tesis se haya roto. Avisa; no cierra ni
    modifica nada.
    """
    if abiertas is None or abiertas.empty or catalogo.empty:
        return
    ticker_de = dict(zip(catalogo["nombre_xtb"], catalogo["ticker_yahoo"]))
    pip_de = dict(zip(catalogo["nombre_xtb"], catalogo["pip_tamano"]))

    cercanos, sin_atr = [], []
    for _, fila in abiertas.iterrows():
        instrumento = fila.get("instrumento")
        if fila.get("stop") is None or pd.isna(fila.get("stop")):
            continue
        ticker = ticker_de.get(instrumento)
        if ticker is None or pd.isna(ticker):
            continue
        atr = _trd_atr(ticker, rangos, pip_de.get(instrumento), hoy)
        if not atr.hay_atr:
            sin_atr.append(str(instrumento))
            continue
        cerca, en_atr = stop_demasiado_cerca(fila.get("precio_entrada"),
                                             fila.get("stop"), atr)
        if cerca:
            cercanos.append(
                f"- **{instrumento}**: el stop está a **{fmt_cl(en_atr, '.2f')} ATR** (rango "
                f"del día) de la "
                f"entrada ({fmt_cl(abs(Decimal(str(fila['precio_entrada'])) - Decimal(str(fila['stop']))), '.6f')} "
                f"contra un ATR de {fmt_cl(atr.valor, '.6f')})"
            )

    if cercanos:
        st.warning(
            "**Stop dentro del movimiento normal del par.**\n\n"
            + "\n".join(cercanos)
            + "\n\nUn stop a menos de 1 ATR de la entrada lo más probable es que "
              "salte por ruido y no porque la tesis se haya roto. Es un aviso: "
              "no cierra ni modifica nada."
        )
    if sin_atr:
        st.caption(
            f"Sin ATR para comprobar el stop de: {', '.join(sorted(set(sin_atr)))}."
        )


def _trd_aviso_antimartingala(riesgo_clp, operaciones) -> None:
    """Avisa si el tamaño que estás eligiendo es mayor que el de la operación
    anterior Y esa anterior fue una pérdida.

    AVISA, NO BLOQUEA. No impide calcular, ni registrar, ni cerrar nada: la
    decisión es tuya. Lo único que hace es poner el patrón a la vista en el
    momento en que se está por repetir.
    """
    registros = operaciones.to_dict("records") if not operaciones.empty else []
    chequeo = aviso_antimartingala(riesgo_clp, registros)

    if chequeo.nivel == SIN_DATO:
        st.caption(chequeo.texto)
        return

    if chequeo.avisa:
        st.warning(
            chequeo.texto +
            "\n\nEs un aviso, no un bloqueo: si tienes una razón para subir el "
            "tamaño, súbelo. Lo que no conviene es subirlo *porque* perdiste."
        )

    veces, comparables = veces_que_subio_despues_de_perder(registros)
    if not comparables:
        return
    if veces:
        st.caption(
            f"En tu diario ya pasó **{veces}** de {comparables} veces que se pudo "
            f"revisar: una operación que arriesgó más que la anterior, después de "
            f"que la anterior perdiera."
        )
    elif not chequeo.avisa:
        st.caption(
            f"En tu diario no pasó ninguna vez en las {comparables} comparaciones "
            f"que se pudieron hacer."
        )


def _trd_tabla_recuperacion(riesgo_clp, capital_clp) -> None:
    """Cuánto hay que ganar para volver, al lado del riesgo calculado.

    Es una REFERENCIA para dimensionar, no una señal ni un bloqueo: no
    recomienda abrir ni cerrar nada.
    """
    actual = recuperacion(riesgo_clp, capital_clp)
    if actual is None:
        # Sin pérdida o sin capital no hay nada que mostrar.
        return

    st.markdown("#### Si esta operación sale mal")
    if not actual.se_puede:
        st.warning(
            f"**Esta pérdida no se recupera con una sola operación:** {actual.motivo}."
        )
        return

    fraccion = Decimal(str(riesgo_clp)) / Decimal(str(capital_clp))
    filas = [("Esta operación", actual)]
    filas += [(f"{n} pérdidas seguidas", r)
              for n, r in tabla_de_rachas(fraccion, capital_clp)]

    lineas = [
        f"Perder **{fmt_cl(actual.perdida_clp, ',.0f')} CLP** te deja en "
        f"{fmt_cl(actual.capital_restante_clp, ',.0f')}. Para volver a "
        f"{fmt_cl(Decimal(str(capital_clp)), ',.0f')} tienes que ganar "
        f"**{fmt_cl(actual.ganancia_fraccion * 100, '.2f')}%** sobre lo que te quede: son los "
        f"mismos pesos que perdiste, pero pesan más sobre un capital más chico.",
        "",
        "| Escenario | Pierdes | Te queda | Tienes que ganar |",
        "|---|---|---|---|",
    ]
    for etiqueta, r in filas:
        lineas.append(
            f"| {etiqueta} | {fmt_cl(r.perdida_clp, ',.0f')} CLP "
            f"({fmt_cl(r.perdida_fraccion * 100, '.2f')}%) | {fmt_cl(r.capital_restante_clp, ',.0f')} CLP | "
            f"**{fmt_cl(r.ganancia_fraccion * 100, '.2f')}%** |"
        )
    # Un solo st.markdown: cada llamada a st.* es un mensaje en la cola del
    # WebSocket, y esa cola tiene un tope de 500 por cliente.
    st.markdown("\n".join(lineas))
    st.caption(
        f"Perder y recuperar no son simétricos, y la brecha se abre rápido: perder "
        f"un 20% exige ganar un 25%, y perder un 50% exige ganar un 100%. Las rachas "
        f"de {' y '.join(str(n) for n in RACHAS)} suponen que vuelves a calcular el "
        f"tamaño sobre el capital que te queda, que es lo que hace este calculador; "
        f"por eso las pérdidas componen y no se suman. Es una referencia para "
        f"dimensionar, no una señal."
    )


def _trd_riesgo_agrupado(abiertas, catalogo, equity_actual, hoy) -> None:
    """Riesgo agrupado por correlación, con topes por grupo y por dirección.

    AVISA, NO BLOQUEA: igual que el resto de la pestaña, esto es un espejo.
    Ningún tope impide registrar nada.
    """
    st.markdown("#### Correlación y riesgo agrupado")
    st.caption(
        f"Dos posiciones muy correlacionadas no son dos apuestas: son la misma "
        f"apuesta puesta dos veces. El control de arriba suma el riesgo por "
        f"instrumento y no ve eso. Correlación de los retornos diarios de los "
        f"últimos {VENTANA_CORRELACION} cierres guardados."
    )

    matriz, observaciones, ultimo_cierre = cargar_correlacion_fx(hoy)

    c1, c2, c3 = st.columns(3)
    umbral = c1.slider("Umbral de correlación", 0.50, 0.95, UMBRAL_AGRUPACION, 0.05,
                       key="trd_corr_umbral",
                       help="Dos posiciones se agrupan cuando la correlación, en valor "
                            "absoluto, SUPERA este número. Justo en el umbral no agrupa.")
    base = equity_actual if equity_actual is not None else TRD_CAPITAL_INICIAL
    pct_grupo = c2.number_input(
        "Tope por grupo (% del capital)", 0.5, 20.0,
        float(TOPE_GRUPO_POR_DEFECTO * 100), 0.5, key="trd_corr_tope_grupo")
    pct_dir = c3.number_input(
        "Tope por dirección (% del capital)", 0.5, 30.0,
        float(TOPE_DIRECCION_POR_DEFECTO * 100), 0.5, key="trd_corr_tope_dir",
        help="Por debajo del tope de riesgo total abierto (3%): si fuera mayor, "
             "no se podría gatillar nunca, porque el riesgo de un lado del "
             "mercado nunca supera al total.")
    tope_grupo = base * Decimal(str(pct_grupo)) / Decimal(100)
    tope_dir = base * Decimal(str(pct_dir)) / Decimal(100)

    if ultimo_cierre is None:
        st.info(
            "**Todavía no hay precios de los pares en la base.** La correlación se "
            "calcula desde los cierres que guarda el cron, no desde una llamada en "
            "vivo a Yahoo."
        )
        return
    # Más de 4 días corridos sin cierre nuevo ya no se explica por un fin de
    # semana largo (viernes a martes con el lunes feriado son 4), así que a
    # partir de ahí es el cron el que falló.
    dias_viejo = (hoy - ultimo_cierre.date()).days
    if dias_viejo > 4:
        st.warning(
            f"El último cierre guardado de los pares es del {ultimo_cierre:%d-%m-%Y}, "
            f"hace {dias_viejo} días. La correlación que se muestra es de esa fecha, "
            f"no de hoy."
        )

    mapa = (dict(zip(catalogo["nombre_xtb"], catalogo["ticker_yahoo"]))
            if not catalogo.empty else {})
    posiciones, afuera = posiciones_desde_diario(abiertas, mapa)

    if not posiciones:
        st.info(
            "**Sin posiciones abiertas con riesgo cargado.** El riesgo agrupado "
            "aparece acá cuando haya al menos una. La matriz de abajo se puede "
            "mirar antes de abrir nada."
        )
    else:
        grupos = agrupar_por_correlacion(posiciones, matriz, umbral)
        bruto, mayor, racimos = resumen(grupos)
        por_direccion = riesgo_por_direccion(posiciones)

        m1, m2, m3 = st.columns(3)
        m1.metric("Riesgo total abierto", f"{fmt_cl(bruto, ',.0f')} CLP",
                  help="La suma de los riesgos, tratando cada posición como "
                       "independiente. Es el mismo número del control de arriba.")
        m2.metric("Riesgo agrupado estimado", f"{fmt_cl(mayor, ',.0f')} CLP",
                  help="El grupo más grande: la apuesta más grande que está "
                       "corriendo en los hechos. Sale de raíz(r' C r), la misma "
                       "fórmula del riesgo de una cartera, con los riesgos "
                       "firmados por la dirección.")
        m3.metric("Compras / ventas",
                  f"{fmt_cl(por_direccion['compra'], ',.0f')} / {fmt_cl(por_direccion['venta'], ',.0f')}")

        if racimos:
            lineas = [
                "**Estas posiciones se comportan como una sola apuesta.** El riesgo "
                "agrupado suma las que van en el mismo sentido y compensa las que van "
                "en sentidos contrarios, pero la compensación es PARCIAL: solo una "
                "correlación de exactamente -1 cubre del todo."
            ]
            for g in racimos:
                tickers = ", ".join(sorted({p["instrumento"] for p in g.posiciones}))
                lineas.append(
                    f"- **{tickers}** → riesgo agrupado estimado "
                    f"**{fmt_cl(g.riesgo_agrupado, ',.0f')} CLP** "
                    f"(bruto, sin compensar: {fmt_cl(g.riesgo_bruto, ',.0f')})"
                )
                lineas.extend(f"    - {d}" for d in g.detalle)
            # La linea en blanco corta la lista: sin ella, Markdown pega esta
            # nota al final del ultimo punto en vez de dejarla aparte.
            lineas.append("")
            lineas.append(
                "*Estimado con la correlación de los últimos 60 días; si el mercado "
                "cambia, la cobertura puede ser menor.*"
            )
            # Un solo st.markdown: cada llamada a st.* es un mensaje en la cola
            # del WebSocket, y esa cola tiene un tope de 500 por cliente.
            st.markdown("\n".join(lineas))
        else:
            st.success(
                f"Ninguna pareja de posiciones abiertas supera una correlación de "
                f"{fmt_cl(umbral, '.2f')}. Cada una es, por ahora, una apuesta distinta."
            )

        alertas = evaluar_limites(grupos, posiciones, tope_grupo, tope_dir)
        for nivel, pintar in (("rojo", st.error), ("amarillo", st.warning)):
            textos = [a.texto for a in alertas if a.nivel == nivel]
            if textos:
                pintar("\n\n".join(f"- {t}" for t in textos))
        if alertas:
            st.caption(
                "Los topes son tuyos y editables. Esto avisa: no impide registrar "
                "ni cerrar nada."
            )

    if afuera:
        st.caption(
            f"Quedaron fuera del cálculo {len(afuera)} posición(es) sin ticker en el "
            f"catálogo o sin riesgo cargado: {', '.join(str(x) for x in afuera)}. El "
            f"riesgo agrupado de arriba NO las incluye."
        )

    sin_convencion = [p["instrumento"] for p in posiciones
                      if p["ticker"] in TICKERS_SIN_CONVENCION_COMUN]
    if sin_convencion:
        st.warning(
            f"**{', '.join(sin_convencion)} cuenta en el riesgo total y por dirección, "
            f"pero no se agrupa con ningún par.** La serie del índice dólar que guarda "
            f"el cron no comparte convención de fecha con la de los pares, así que "
            f"correlacionarla mezclaría dos días distintos. Si abres una posición en el "
            f"índice a la vez que una en EURUSD, el panel no va a ver que son casi la "
            f"misma apuesta al revés: eso tienes que mirarlo tú."
        )

    titulo_matriz = (f"Ver la matriz de correlación ({len(matriz)} pares)"
                     if not matriz.empty else "Ver la matriz de correlación")
    with st.expander(titulo_matriz, expanded=False):
        if matriz.empty:
            st.info(
                f"Todavía no hay suficientes cierres guardados. Hacen falta al menos "
                f"{MINIMO_OBSERVACIONES} retornos en común por pareja."
            )
        else:
            corta = matriz.copy()
            corta.index = [str(t).replace("=X", "") for t in corta.index]
            corta.columns = [str(t).replace("=X", "") for t in corta.columns]
            fig = px.imshow(corta, text_auto=".2f", aspect="auto",
                            color_continuous_scale="RdBu_r", zmin=-1, zmax=1)
            fig.update_layout(height=520, margin=dict(t=20, b=20),
                              coloraxis_colorbar=dict(title="corr"))
            st.plotly_chart(fig, use_container_width=True)
            vacias = int(matriz.isna().sum().sum())
            fuera_diagonal = [observaciones.loc[a, b] for a in observaciones.index
                              for b in observaciones.columns if a != b]
            rango_obs = (f"{int(min(fuera_diagonal))} a {int(max(fuera_diagonal))}"
                         if fuera_diagonal else "sin datos")
            st.caption(
                f"Rojo = se mueven juntos; azul = se mueven al revés. Medido sobre "
                f"{rango_obs} ruedas en común según la pareja. Las casillas vacías "
                f"son parejas sin datos suficientes ({vacias} de {matriz.size}): con "
                f"menos de {MINIMO_OBSERVACIONES} retornos en común, o con una serie "
                f"de precio plano, la correlación queda indefinida y acá se deja en "
                f"blanco en vez de mostrarla como 0."
            )
            st.caption(
                "**El índice dólar (USDIDX) no está en la matriz.** Su serie no "
                "comparte convención de fecha con la de los pares: medido sobre los "
                "datos guardados, una canasta DXY reconstruida desde los propios "
                "pares calza con el índice en desfase de una rueda (+0,94) y no en la "
                "misma fila (+0,04). Correlacionarlo igual daba -0,05 contra EURUSD, "
                "que se leería como 'no tienen relación' cuando el euro pesa más de "
                "la mitad del índice. No se corrige desplazando la serie: alinear "
                "datos a partir de un ajuste de correlación es una suposición."
            )


# Las tres secciones privadas comparten ESTA llave de sesión: quien se
# autentica en una abre las tres, que es lo pedido. El nombre empieza con
# "trd" por herencia de cuando la puerta era solo de Divisas; se conserva a
# propósito, porque es la llave que ya usan las pruebas y renombrarla no
# cambiaría nada para quien la usa.
CLAVE_DESBLOQUEO = "trd_desbloqueado"

# Qué muestra cada sección privada, para el aviso de la puerta. Va acá y no
# dentro de cada bloque para que las tres digan lo mismo con la misma forma.
PRIVADO_DIVISAS = "muestra el diario de operaciones, el equity y los planes"
PRIVADO_MESA = ("muestra tu cuadratura de posición de liquidez y tu planilla "
                "de riesgo-retorno")
PRIVADO_DEFENSA = ("muestra tus respuestas, tu tesis de inversión y tus "
                   "predicciones")


def _puerta_de_acceso(prefijo: str, que_muestra: str) -> bool:
    """True si las secciones privadas están desbloqueadas en esta sesión.

    Se llama ANTES de cualquier consulta a la base. Eso importa más de lo que
    parece: los cargadores están cacheados con @st.cache_data y esa caché es
    del PROCESO, compartida entre visitantes. Si se consultara primero y se
    protegiera después, el diario quedaría en memoria del servidor igual.

    `prefijo` solo separa las llaves de los widgets por sección ("trd", "md",
    "dtd"). No separa el desbloqueo: ese es uno solo, CLAVE_DESBLOQUEO.
    """
    import trading_acceso

    if st.session_state.get(CLAVE_DESBLOQUEO):
        col_a, col_b = st.columns([5, 1])
        col_a.caption("Pestaña desbloqueada en esta sesión.")
        if col_b.button("Cerrar sesión", key=f"{prefijo}_cerrar_sesion"):
            st.session_state[CLAVE_DESBLOQUEO] = False
            st.rerun()
        return True

    if not password_configurada():
        # Falla CERRADA: sin la variable configurada la pestaña no se abre.
        st.error(
            f"**Esta pestaña no está disponible.** Falta configurar la variable de "
            f"entorno `{VARIABLE_PASSWORD}` en el servidor. Mientras no exista, la "
            f"sección no se muestra: no se abre sin contraseña."
        )
        st.caption(instrucciones_variable())
        return False

    st.info(
        f"Esta sección es privada: {que_muestra}. El resto del dashboard sigue "
        f"siendo público."
    )
    bloqueado, restante = estado_bloqueo()
    if bloqueado:
        st.error(
            f"Demasiados intentos fallidos. Espera {restante} segundos antes de "
            f"volver a probar. El límite es de {MAX_INTENTOS} intentos seguidos y "
            f"el bloqueo dura {SEGUNDOS_BLOQUEO} segundos."
        )
        return False

    with st.form(f"{prefijo}_form_acceso"):
        intento = st.text_input("Contraseña", type="password",
                                key=f"{prefijo}_password")
        if st.form_submit_button("Entrar"):
            acerto, motivo = trading_acceso.verificar(intento)
            if acerto:
                st.session_state[CLAVE_DESBLOQUEO] = True
                st.rerun()
            else:
                # Pausa corta: encarece probar contraseñas de a una sin
                # molestar a quien simplemente se equivocó al tipear.
                time.sleep(trading_acceso.PAUSA_TRAS_FALLO)
                st.error(motivo)
    return False


def _trd_puerta_de_acceso() -> bool:
    """La puerta de Divisas. Mismas llaves de widget que antes de compartirla
    con las otras dos secciones, para no mover nada de esta pestaña."""
    return _puerta_de_acceso("trd", PRIVADO_DIVISAS)


def render_divisas():
    st.subheader("Divisas — apoyo al Alpha Trading Challenge")

    # LA PUERTA VA ACÁ: antes del caption descriptivo y, sobre todo, antes de
    # las cuatro consultas de más abajo.
    if not _trd_puerta_de_acceso():
        return

    st.caption(
        "Herramienta de contexto y control. **No opera, no se conecta a XTB y no "
        "genera órdenes**: las decisiones y las órdenes son tuyas, en la plataforma. "
        "Tampoco da recomendaciones de inversión."
    )

    version = _trd_version()
    try:
        catalogo = cargar_catalogo_trading(version)
        operaciones = cargar_operaciones_trading(version)
        estado_cuenta = cargar_estado_cuenta_trading(version)
        cotizaciones = cargar_cotizaciones_fx()
    except Exception as e:
        st.error(f"No se pudo leer el módulo de trading: {e}")
        return

    hoy = _hoy_normalizado().date()
    equity_actual = (
        Decimal(str(estado_cuenta.iloc[0]["equity_clp"])) if not estado_cuenta.empty else None
    )

    # ---------------------------------------------------------------- cuenta
    st.markdown("### Estado de la cuenta")
    with st.expander("Registrar el equity que ves en XTB", expanded=equity_actual is None):
        st.caption(
            "El equity se ingresa a mano porque el dashboard no se conecta a XTB. "
            "Cada registro queda guardado con su fecha y arma la curva de equity."
        )
        col_a, col_b = st.columns(2)
        nuevo_equity = col_a.number_input(
            "Equity actual (CLP)", min_value=0.0, step=10000.0,
            value=float(equity_actual) if equity_actual is not None else float(TRD_CAPITAL_INICIAL),
            key="trd_equity_input",
        )
        nuevo_margen = col_b.number_input(
            "Margen disponible (CLP, opcional)", min_value=0.0, step=10000.0, value=0.0,
            key="trd_margen_input",
        )
        nota_equity = st.text_input("Nota (opcional)", key="trd_nota_equity")
        if st.button("Guardar lectura de equity", key="trd_guardar_equity"):
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("INSERT INTO trading_estado_cuenta "
                             "(equity_clp, margen_disponible_clp, nota) "
                             "VALUES (:e, :m, :n)"),
                        {"e": nuevo_equity,
                         "m": nuevo_margen if nuevo_margen > 0 else None,
                         "n": nota_equity or None},
                    )
                _trd_invalidar()
                st.success("Equity registrado.")
                st.rerun()
            except Exception as e:
                st.error(f"No se pudo guardar: {e}")

    if equity_actual is None:
        st.warning(
            "Todavía no registraste el equity. Varios controles no pueden evaluarse "
            "sin ese dato y van a aparecer en gris."
        )
    else:
        desde = estado_cuenta.iloc[0]["momento"]
        st.caption(f"Último equity registrado: **{fmt_cl(equity_actual, ',.0f')} CLP** ({desde:%d-%m-%Y %H:%M}).")

    # ----------------------------------------------------------- calculador
    st.divider()
    st.markdown("### Calculador de tamaño de posición")

    solo_fx = catalogo[catalogo["categoria"] == "divisas"]
    nombres_fx = sorted(solo_fx["nombre_xtb"].tolist())
    col1, col2, col3, col4 = st.columns(4)
    instrumento = col1.selectbox("Par", nombres_fx,
                                 index=nombres_fx.index("EURUSD") if "EURUSD" in nombres_fx else 0,
                                 key="trd_calc_par")
    pct_riesgo = col2.number_input("Riesgo por operación (% del capital)", 0.1, 10.0, 1.0, 0.1,
                                   key="trd_calc_pct")
    stop_pips = col3.number_input("Distancia al stop (pips)", 1.0, 1000.0, 30.0, 1.0,
                                  key="trd_calc_stop")
    # El límite vive acá, pegado al riesgo, y el formulario del diario lo lee
    # de session_state: así hay un solo número y no dos que se contradigan.
    pct_tope_op = col4.number_input(
        "Límite por operación (% del capital)", 0.1, 10.0,
        float(TOPE_RIESGO_POR_OPERACION_POR_DEFECTO * 100), 0.1,
        key="trd_tope_operacion_pct",
        help="Tuyo y editable. No sale del reglamento del torneo: XTB no exige "
             "un máximo por operación. Avisa, no impide nada.")

    fila_cat = solo_fx[solo_fx["nombre_xtb"] == instrumento].iloc[0]
    pip_guardado = fila_cat["pip_tamano"]

    base_riesgo = equity_actual if equity_actual is not None else TRD_CAPITAL_INICIAL
    riesgo_clp = base_riesgo * Decimal(str(pct_riesgo)) / Decimal(100)

    usar_manual = st.checkbox("Ingresar la tasa de conversión a mano (la que ves en XTB)",
                              key="trd_calc_manual")
    tasa_manual = None
    if usar_manual:
        par_divisas = divisas_del_par(instrumento)
        cotiza = par_divisas[1] if par_divisas else "?"
        valor_manual = st.number_input(f"Tasa {cotiza}/CLP", min_value=0.0, step=0.01,
                                       value=0.0, key="trd_calc_tasa_manual")
        tasa_manual = Decimal(str(valor_manual)) if valor_manual > 0 else None

    resultado = lotes_para_riesgo(instrumento, riesgo_clp, stop_pips, pip_guardado,
                                  cotizaciones, hoy, tasa_manual)
    # La sugerencia viaja al formulario del diario, que está más abajo, para
    # que el campo Lotes no arranque siempre en 0,01. Que los tres campos
    # (lotes, riesgo, margen) fueran independientes ya dejó una fila con 0,01
    # lotes y el riesgo de 0,12.
    if resultado.valor is not None:
        st.session_state["trd_lotes_sugeridos"] = float(resultado.valor)
        st.session_state["trd_par_sugerido"] = instrumento
    if resultado.valor is None:
        st.error(f"**No se puede calcular.** {resultado.motivo}")
    else:
        pip = valor_pip_clp(instrumento, 1, pip_guardado, cotizaciones, hoy, tasa_manual)
        col_r1, col_r2, col_r3 = st.columns(3)
        col_r1.metric("Lotes", f"{fmt_cl(resultado.valor, '.2f')}")
        col_r2.metric("Riesgo", f"{fmt_cl(riesgo_clp, ',.0f')} CLP")
        col_r3.metric("Valor del pip (1 lote)", f"{fmt_cl(pip.valor, ',.0f')} CLP")

        margen_001 = fila_cat["margen_001_clp"]
        if pd.notna(margen_001) and margen_001 is not None:
            margen_est = Decimal(str(margen_001)) * resultado.valor / Decimal("0.01")
            limite, pasos_limite = limite_margen_por_subyacente(equity_actual)
            pct_lim = margen_est / limite * 100 if limite > 0 else Decimal(0)
            nivel = "🔴" if pct_lim >= 100 else ("🟡" if pct_lim >= 67 else "🟢")
            st.markdown(
                f"{nivel} **Margen estimado: {fmt_cl(margen_est, ',.0f')} CLP** "
                f"({fmt_cl(pct_lim, '.0f')}% del límite de {fmt_cl(limite, ',.0f')} por subyacente). "
                f"Escalado linealmente desde el margen por 0,01 lotes del ticket."
            )
        else:
            st.info(
                f"**Margen: pendiente.** No hay margen cargado para {instrumento}. "
                f"Abre el ticket en XTB, mira el margen de 0,01 lotes y cárgalo en el "
                f"catálogo. No se estima con una fórmula de apalancamiento supuesta."
            )

        with st.expander("Ver la cuenta completa", expanded=False):
            st.markdown("\n".join(f"- {p}" for p in resultado.pasos))
        for aviso in resultado.avisos:
            st.warning(aviso)

    # Va FUERA del else: el riesgo en pesos sale del porcentaje y del capital,
    # así que la tabla sirve igual aunque el cálculo de lotes se haya negado
    # por falta del tamaño del pip.
    _trd_pinta(riesgo_por_operacion(
        riesgo_clp, equity_actual, Decimal(str(pct_tope_op)) / Decimal(100)))

    rangos_fx = cargar_rangos_fx(hoy)
    atr_par = _trd_atr(fila_cat["ticker_yahoo"], rangos_fx, pip_guardado, hoy)
    _trd_bloque_atr(atr_par, instrumento, riesgo_clp, pip_guardado, cotizaciones,
                    hoy, tasa_manual)
    _trd_tabla_atr(catalogo, rangos_fx, hoy)

    _trd_tabla_recuperacion(riesgo_clp, base_riesgo)
    _trd_aviso_antimartingala(riesgo_clp, operaciones)

    # -------------------------------------------------------------- diario
    st.divider()
    st.markdown("### Diario de operaciones")

    # Aviso de la operación que se acaba de registrar: se evalúa contra el
    # mismo límite del calculador. Nunca impidió guardarla; ya está guardada.
    aviso_lotes_pendiente = st.session_state.pop("trd_aviso_lotes", None)
    if aviso_lotes_pendiente:
        st.warning(
            f"**El riesgo que guardaste no cuadra con los lotes.** "
            f"{aviso_lotes_pendiente}\n\nLa operación quedó guardada con lo que "
            f"escribiste: esto es un aviso, no un bloqueo. Si los lotes están "
            f"mal, corrígelos desde XTB y vuelve a registrarla; si el riesgo "
            f"está mal, el panel de riesgo va a sumar un número que esta "
            f"posición no arriesga."
        )

    pendiente = st.session_state.pop("trd_aviso_riesgo_guardado", None)
    if pendiente is not None:
        riesgo_guardado_aviso, instrumento_guardado = pendiente
        chequeo_guardado = riesgo_por_operacion(
            riesgo_guardado_aviso, equity_actual,
            Decimal(str(st.session_state.get(
                "trd_tope_operacion_pct",
                float(TOPE_RIESGO_POR_OPERACION_POR_DEFECTO * 100)))) / Decimal(100))
        if chequeo_guardado.estado in ("rojo", "amarillo"):
            icono = "🔴" if chequeo_guardado.estado == "rojo" else "🟡"
            pintar = st.error if chequeo_guardado.estado == "rojo" else st.warning
            pintar(
                f"{icono} **La operación que acabas de registrar en "
                f"{instrumento_guardado} {'supera' if chequeo_guardado.estado == 'rojo' else 'roza'} "
                f"tu límite por operación.** {chequeo_guardado.detalle}. "
                f"{chequeo_guardado.nota}"
            )

    # --- El aviso del stop va ACÁ, fuera del formulario, para que se
    # actualice mientras se escribe. Los campos de entrada y stop viven
    # dentro del form, así que el aviso usa sus propias casillas y el
    # formulario las lee al guardar.
    with st.expander("¿El stop queda fuera del ruido?", expanded=True):
        v1, v2, v3, v4 = st.columns(4)
        v_inst = v1.selectbox("Par", nombres_fx,
                              index=nombres_fx.index(instrumento)
                              if instrumento in nombres_fx else 0,
                              key="trd_ruido_par")
        v_dir = v2.selectbox("Dirección", ["compra", "venta"], key="trd_ruido_dir")
        v_entrada = v3.number_input("Entrada", 0.0, step=0.00001, format="%.5f",
                                    key="trd_ruido_entrada")
        v_stop = v4.number_input("Stop", 0.0, step=0.00001, format="%.5f",
                                 key="trd_ruido_stop")
        fila_r = solo_fx[solo_fx["nombre_xtb"] == v_inst]
        atr_ruido = _trd_atr(
            fila_r.iloc[0]["ticker_yahoo"] if not fila_r.empty else None,
            rangos_fx,
            fila_r.iloc[0]["pip_tamano"] if not fila_r.empty else None, hoy)
        _trd_aviso_stop_ruido(v_inst, v_dir,
                              Decimal(str(v_entrada)) if v_entrada > 0 else None,
                              Decimal(str(v_stop)) if v_stop > 0 else None,
                              atr_ruido, "trd_ruido_stop",
                              fila_r.iloc[0]["pip_tamano"] if not fila_r.empty
                              else None)

    with st.expander("Registrar una operación", expanded=operaciones.empty):
        nombres_todos = sorted(catalogo["nombre_xtb"].tolist())
        # El botón va FUERA del st.form: Streamlit solo admite submit buttons
        # dentro de un formulario.
        _trd_aviso_hora("trd_op_fecha_ap", "trd_op_hora_ap", "registro")
        with st.form("trd_form_operacion"):
            f1, f2, f3 = st.columns(3)
            # Arranca en el par del calculador, no en el primero alfabético:
            # si no, la sugerencia de lotes de más abajo no aplicaría nunca,
            # porque el instrumento por defecto sería otro.
            par_calc = st.session_state.get("trd_par_sugerido")
            d_inst = f1.selectbox(
                "Instrumento", nombres_todos,
                index=nombres_todos.index(par_calc) if par_calc in nombres_todos else 0,
                key="trd_op_inst")
            d_dir = f2.selectbox("Dirección", ["compra", "venta"], key="trd_op_dir")
            # Parte con lo que sugirió el calculador para ESE par, no en el
            # mínimo del widget. Si el instrumento elegido en el diario es
            # otro, vuelve a 0,01: la sugerencia no aplica.
            sugeridos = st.session_state.get("trd_lotes_sugeridos")
            mismo_par = st.session_state.get("trd_par_sugerido") == d_inst
            d_lotes = f3.number_input(
                "Lotes", 0.01, 1000.0,
                round(sugeridos, 2) if (sugeridos and mismo_par) else 0.01, 0.01,
                key="trd_op_lotes",
                help="Arranca con lo que sugirió el calculador para este par. "
                     "Cámbialo por los lotes que de verdad abriste en XTB.")

            g1, g2, g3, g4 = st.columns(4)
            d_entrada = g1.number_input("Precio de entrada", 0.0, step=0.00001, format="%.5f",
                                        key="trd_op_entrada")
            d_stop = g2.number_input("Stop", 0.0, step=0.00001, format="%.5f", key="trd_op_stop")
            d_obj = g3.number_input("Objetivo", 0.0, step=0.00001, format="%.5f", key="trd_op_obj")
            d_margen = g4.number_input("Margen usado (CLP)", 0.0, step=1000.0, key="trd_op_margen")

            ahora_cl = _trd_hora_inicial()
            h1, h2 = st.columns(2)
            d_fecha_ap = h1.date_input("Fecha de apertura (hora de Chile)",
                                       value=ahora_cl.date(), key="trd_op_fecha_ap")
            d_hora_ap = h2.time_input("Hora de apertura (Chile)", value=ahora_cl.time(),
                                      key="trd_op_hora_ap")

            # El riesgo se CALCULA y se GUARDA: el panel suma riesgo_clp de las
            # posiciones abiertas, y una fila sin ese dato dejaba el control
            # pintado de verde por falta de información.
            d_riesgo = st.number_input(
                "Riesgo si salta el stop (CLP) — déjalo en 0 para que lo calcule",
                0.0, step=1000.0, key="trd_op_riesgo",
                help="En 0 se calcula desde la entrada, el stop, los lotes y el valor del "
                     "pip. Escríbelo a mano si XTB te muestra otro número.")
            d_notas = st.text_area("Notas", key="trd_op_notas")
            st.caption(
                "**Fuera de divisas** (índices, materias primas, cripto) el riesgo y el "
                "margen se escriben a mano: el cálculo automático de pips solo aplica a "
                "pares de divisas. El **margen hay que copiarlo del ticket de XTB** — no "
                "se estima con una fórmula de apalancamiento supuesta."
            )

            d_cerrada = st.checkbox("La operación ya está cerrada", key="trd_op_cerrada")
            i1, i2, i3, i4 = st.columns(4)
            d_fecha_ci = i1.date_input("Fecha de cierre", value=ahora_cl.date(),
                                       key="trd_op_fecha_ci")
            d_hora_ci = i2.time_input("Hora de cierre", value=ahora_cl.time(),
                                      key="trd_op_hora_ci")
            d_salida = i3.number_input("Precio de salida", 0.0, step=0.00001, format="%.5f",
                                       key="trd_op_salida")
            d_resultado = i4.number_input("Resultado (CLP)", step=1000.0, key="trd_op_resultado")

            # --- Proceso: lo que se anota AL ABRIR, para poder medir después
            # si las operaciones a favor de la tendencia o las de convicción
            # alta funcionan mejor. Son opcionales; sin ellas la operación se
            # guarda igual, solo que no entra en esos cortes.
            p1, p2, p3 = st.columns(3)
            # Por defecto "(sin anotar)": antes quedaba fijo en 2 y el diario se
            # llenaba de una convicción que nadie eligió, justo el dato con el
            # que después se cortan las estadísticas.
            d_conviccion = p1.select_slider(
                "Convicción", options=["(sin anotar)", 1, 2, 3], value="(sin anotar)",
                key="trd_op_conviccion",
                help="1 = baja, 3 = alta. Se anota al abrir, no después.")
            d_tendencia = p2.selectbox(
                "Tendencia del gráfico diario", ["(sin anotar)"] + list(TENDENCIAS),
                key="trd_op_tendencia",
                help="Si la operación va a favor, en contra o es neutral respecto "
                     "de la tendencia del diario en el momento de entrar.")
            nombres_eventos = ["ninguno"] + [n for n, _f, _nota in eventos_torneo_con_fecha()] + ["otro"]
            d_evento = p3.selectbox("Evento del día", nombres_eventos, key="trd_op_evento")

            # Ligar la operación a un plan ya escrito. Apunta a
            # evento_checklist.id (una fila por evento), sin clave foránea y
            # opcional: si todavía no respondiste el checklist de ese evento,
            # la operación se guarda igual.
            planes_guardados = _trd_checklists_guardados()
            opciones_plan = ["(sin ligar)"] + list(planes_guardados.keys())
            d_plan = st.selectbox(
                "Ligar a un plan de evento (opcional)", opciones_plan, key="trd_op_plan",
                help="Solo aparecen los eventos cuyo checklist ya guardaste.")

            d_catalizador = st.text_input("Catalizador", key="trd_op_cat")
            d_invalida = st.text_input("Condición de invalidación", key="trd_op_inval")
            d_tesis = st.text_area("Tesis", key="trd_op_tesis",
                                   help="Lo que escribas aquí es lo que sirve para los premios "
                                        "semanales de análisis y aprendizaje.")

            if st.form_submit_button("Guardar operación"):
                cat_inst = catalogo[catalogo["nombre_xtb"] == d_inst]
                categoria = cat_inst.iloc[0]["categoria"] if not cat_inst.empty else "divisas"
                apertura = _trd_desde_formulario(d_fecha_ap, d_hora_ap)
                cierre = _trd_desde_formulario(d_fecha_ci, d_hora_ci) if d_cerrada else None

                riesgo_guardado = Decimal(str(d_riesgo)) if d_riesgo > 0 else None
                detalle_riesgo = []
                aviso_lotes = None
                fila_atr = catalogo[catalogo["nombre_xtb"] == d_inst]
                atr_al_guardar = None
                if not fila_atr.empty:
                    atr_op = _trd_atr(fila_atr.iloc[0]["ticker_yahoo"], rangos_fx,
                                      fila_atr.iloc[0]["pip_tamano"], hoy)
                    atr_al_guardar = atr_op.valor if atr_op.hay_atr else None
                if riesgo_guardado is not None and d_stop > 0 and d_entrada > 0:
                    # El riesgo escrito se guarda tal cual, así que si no
                    # concuerda con los lotes el panel de riesgo suma un
                    # número que esa posición no arriesga. Avisa, no impide.
                    fila_v = catalogo[catalogo["nombre_xtb"] == d_inst]
                    pip_v = fila_v.iloc[0]["pip_tamano"] if not fila_v.empty else None
                    if pip_v is not None and pd.notna(pip_v) and float(pip_v) > 0:
                        pip_val = valor_pip_clp(d_inst, 1, pip_v, cotizaciones, hoy)
                        if pip_val.valor is not None:
                            comparacion = riesgo_contra_lotes(
                                riesgo_guardado, d_lotes,
                                abs(Decimal(str(d_entrada)) - Decimal(str(d_stop)))
                                / Decimal(str(pip_v)),
                                pip_val.valor)
                            if comparacion.cuadra is False:
                                aviso_lotes = comparacion.texto
                if riesgo_guardado is None and d_stop > 0 and d_entrada > 0:
                    fila_i = catalogo[catalogo["nombre_xtb"] == d_inst]
                    pip_i = fila_i.iloc[0]["pip_tamano"] if not fila_i.empty else None
                    pip_calc = valor_pip_clp(d_inst, 1, pip_i, cotizaciones, hoy)
                    if pip_calc.valor is not None:
                        distancia = abs(Decimal(str(d_entrada)) - Decimal(str(d_stop)))
                        pips = distancia / Decimal(str(pip_i))
                        riesgo_guardado = pips * pip_calc.valor * Decimal(str(d_lotes))
                        detalle_riesgo = [
                            f"distancia al stop: |{d_entrada} - {d_stop}| = {fmt_cl(pips, '.1f')} pips",
                            f"{fmt_cl(pips, '.1f')} pips x {fmt_cl(pip_calc.valor, ',.0f')} CLP/pip x {d_lotes} "
                            f"lotes = {fmt_cl(riesgo_guardado, ',.0f')} CLP",
                        ]

                # Validación de los campos de proceso ANTES de tocar la base:
                # la base también los valida con CHECK, pero un error de
                # restricción es un mensaje ilegible para quien está cargando.
                tendencia_guardar = None if d_tendencia == "(sin anotar)" else d_tendencia
                plan_ligado = planes_guardados.get(d_plan)
                conviccion_guardar = None if d_conviccion == "(sin anotar)" else int(d_conviccion)
                errores_proceso = []
                if conviccion_guardar is not None and conviccion_guardar not in (1, 2, 3):
                    errores_proceso.append("La convicción tiene que ser 1, 2 o 3.")
                if tendencia_guardar is not None and tendencia_guardar not in TENDENCIAS:
                    errores_proceso.append(
                        f"Tendencia inválida: {tendencia_guardar!r}. Las opciones son "
                        f"{', '.join(TENDENCIAS)}.")

                if errores_proceso:
                    for e in errores_proceso:
                        st.error(e)
                elif d_entrada <= 0:
                    st.error("El precio de entrada tiene que ser mayor que cero.")
                elif d_cerrada and d_salida <= 0:
                    st.error("Una operación cerrada necesita precio de salida.")
                elif cierre is not None and cierre < apertura:
                    st.error("El cierre no puede ser anterior a la apertura.")
                else:
                    try:
                        with engine.begin() as conn:
                            conn.execute(text(
                                "INSERT INTO trading_operaciones (instrumento, categoria, "
                                "direccion, fecha_apertura, fecha_cierre, precio_entrada, "
                                "precio_salida, stop, objetivo, lotes, margen_clp, riesgo_clp, "
                                "resultado_clp, catalizador, condicion_invalidacion, tesis, notas, "
                                "conviccion, tendencia_diario, evento_dia, evento_plan_id, "
                                "atr_al_guardar) "
                                "VALUES (:i,:c,:d,:fa,:fc,:pe,:ps,:st,:ob,:lo,:ma,:ri,:re,:ca,:iv,:te,:no,"
                                ":cv,:td,:ev,:pl,:atr)"
                            ), {
                                "i": d_inst, "c": categoria, "d": d_dir,
                                "fa": apertura, "fc": cierre, "pe": d_entrada,
                                "ps": d_salida if d_cerrada else None,
                                "st": d_stop or None, "ob": d_obj or None, "lo": d_lotes,
                                "ma": d_margen or None, "ri": riesgo_guardado,
                                "re": d_resultado if d_cerrada else None,
                                "ca": d_catalizador or None, "iv": d_invalida or None,
                                "te": d_tesis or None, "no": d_notas or None,
                                "cv": conviccion_guardar, "td": tendencia_guardar,
                                "ev": None if d_evento == "ninguno" else d_evento,
                                "pl": plan_ligado,
                                # El ATR del par EN ESTE MOMENTO. Se guarda
                                # porque el de mañana ya será otro, y sin él
                                # no se puede saber después qué parte de las
                                # operaciones tuvo el stop apretado.
                                "atr": atr_al_guardar,
                            })
                        _trd_invalidar()
                        # El st.rerun() de más abajo borra cualquier cosa que
                        # se dibuje acá, así que el aviso viaja por
                        # session_state y se pinta arriba del diario.
                        st.session_state["trd_aviso_riesgo_guardado"] = (
                            riesgo_guardado, d_inst)
                        if aviso_lotes:
                            st.session_state["trd_aviso_lotes"] = aviso_lotes
                        if detalle_riesgo:
                            st.success("Operación registrada. Riesgo calculado así:\n\n"
                                       + "\n".join("- " + x for x in detalle_riesgo))
                        else:
                            st.success("Operación registrada.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"No se pudo guardar: {e}")

    _trd_eliminar_y_editar(operaciones, catalogo, cotizaciones, hoy)
    _trd_papelera(version)

    abiertas_lista = (operaciones[operaciones["fecha_cierre"].isna()]
                      if not operaciones.empty else pd.DataFrame())
    _trd_stops_cerca_del_atr(abiertas_lista, catalogo, cargar_rangos_fx(hoy), hoy)
    if not abiertas_lista.empty:
        with st.expander(f"Cerrar una operación ({len(abiertas_lista)} abiertas)", expanded=False):
            etiquetas = {
                f"#{int(f['id'])} · {f['instrumento']} · {f['direccion']} · "
                f"{f['lotes']} lotes · abierta "
                f"{_trd_a_chile(f['fecha_apertura']):%d-%m %H:%M}": int(f["id"])
                for _, f in abiertas_lista.iterrows()
            }
            elegida = st.selectbox("Posición abierta", list(etiquetas.keys()),
                                   key="trd_cerrar_cual")
            ahora_cl = _trd_hora_inicial()
            _trd_aviso_hora("trd_cerrar_fecha", "trd_cerrar_hora", "cierre")
            c1, c2, c3, c4 = st.columns(4)
            cf = c1.date_input("Fecha de cierre (Chile)", value=ahora_cl.date(),
                               key="trd_cerrar_fecha")
            ch = c2.time_input("Hora de cierre (Chile)", value=ahora_cl.time(),
                               key="trd_cerrar_hora")
            cp = c3.number_input("Precio de salida", 0.0, step=0.00001, format="%.5f",
                                 key="trd_cerrar_precio")
            cr = c4.number_input("Resultado (CLP)", step=1000.0, key="trd_cerrar_resultado")

            # --- Lo que se evalúa AL CERRAR: la calidad de la DECISIÓN, que es
            # distinta del resultado. Con pocas operaciones el resultado es en
            # buena parte azar, así que premiarse por un buen resultado de una
            # decisión mala es la forma más rápida de aprender lo contrario de
            # lo que conviene.
            st.caption(
                "**¿La decisión fue buena?** Responde mirando el proceso, no el "
                "resultado: ¿el tamaño era adecuado?, ¿tenía tesis y evidencia?, "
                "¿seguí mi plan?"
            )
            cq = st.radio("Calidad de la decisión", ["(sin evaluar)"] + list(CALIDADES),
                          horizontal=True, key="trd_cerrar_calidad")
            cn = st.text_area("Nota al cerrar (qué aprendí)", key="trd_cerrar_nota")

            if st.button("Cerrar la operación", key="trd_cerrar_btn"):
                id_op = etiquetas[elegida]
                momento = _trd_desde_formulario(cf, ch)
                fila = abiertas_lista[abiertas_lista["id"] == id_op].iloc[0]
                apertura = _trd_a_chile(fila["fecha_apertura"])
                calidad_guardar = None if cq == "(sin evaluar)" else cq
                if calidad_guardar is not None and calidad_guardar not in CALIDADES:
                    st.error(f"Calidad inválida: {calidad_guardar!r}.")
                elif cp <= 0:
                    st.error("Una operación cerrada necesita precio de salida.")
                elif apertura is not None and momento < apertura:
                    st.error(
                        f"El cierre ({momento:%d-%m %H:%M}) no puede ser anterior a la "
                        f"apertura ({apertura:%d-%m %H:%M}).")
                else:
                    try:
                        with engine.begin() as conn:
                            conn.execute(text(
                                "UPDATE trading_operaciones SET fecha_cierre=:fc, "
                                "precio_salida=:ps, resultado_clp=:re, "
                                "calidad_decision=:cq, nota_post=:cn WHERE id=:id"
                            ), {"fc": momento, "ps": cp, "re": cr, "id": id_op,
                                "cq": None if cq == "(sin evaluar)" else cq,
                                "cn": cn or None})
                        _trd_invalidar()
                        st.success(f"Operación #{id_op} cerrada.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"No se pudo cerrar: {e}")

    if operaciones.empty:
        st.info("Todavía no hay operaciones registradas.")
    else:
        abiertas = operaciones[operaciones["fecha_cierre"].isna()]
        cerradas = operaciones[operaciones["fecha_cierre"].notna()]
        st.caption(f"{len(operaciones)} operaciones · {len(abiertas)} abiertas · {len(cerradas)} cerradas")
        # UNA sola llamada para toda la tabla: cada st.* es un mensaje por el
        # WebSocket y la cola tiene un tope fijo de 500 (ver el incidente de
        # los titulares en el Brief).
        # Las fechas vienen de la base en UTC: se muestran en hora de Chile,
        # que es la que la usuaria escribió al registrarlas.
        vista = operaciones.drop(columns=["id"]).copy()
        for col in ("fecha_apertura", "fecha_cierre"):
            vista[col] = vista[col].map(_trd_a_chile)
        # El R se DERIVA, no se guarda: es resultado_clp / riesgo_clp, y
        # guardarlo dejaría dos fuentes que se desincronizan si después se
        # corrige el riesgo de una operación.
        vista.insert(0, "R", [
            r_multiplo(f["resultado_clp"], f["riesgo_clp"])
            for _, f in operaciones.iterrows()
        ])
        vista["R"] = vista["R"].map(lambda x: None if x is None else round(float(x), 2))
        st.caption("Las fechas y horas se muestran en hora de Chile.")
        st.dataframe(vista, use_container_width=True, hide_index=True)
        st.download_button(
            "Descargar el diario en CSV",
            vista.to_csv(index=False).encode("utf-8"),
            file_name=f"diario_trading_{hoy:%Y%m%d}.csv",
            mime="text/csv",
        )

    cerradas_proceso = (operaciones[operaciones["fecha_cierre"].notna()]
                        if not operaciones.empty else pd.DataFrame())
    _trd_estadisticas_proceso(cerradas_proceso)
    _trd_planes_evento()
    _trd_revision_semanal(cerradas_proceso)

    # --------------------------------------------------- panel de reglas
    st.divider()
    st.markdown("### Control de reglas del torneo")
    st.warning(
        "**Esto es un espejo de lo que registraste a mano, no un guardián.** Refleja "
        "solo las operaciones cargadas en el diario, con el retraso con que las hayas "
        "cargado. En particular, **el piso de 5.000.000 CLP lo controla XTB en tiempo "
        "real sobre tu cuenta** y puede dispararse sin que este panel se entere."
    )

    cerradas = operaciones[operaciones["fecha_cierre"].notna()] if not operaciones.empty else pd.DataFrame()
    abiertas = operaciones[operaciones["fecha_cierre"].isna()] if not operaciones.empty else pd.DataFrame()
    n_cortas = int((cerradas["duracion_segundos"] < 120).sum()) if not cerradas.empty else 0
    resultados = cerradas["resultado_clp"].dropna().tolist() if not cerradas.empty else []
    margenes = (abiertas.dropna(subset=["margen_clp"]).groupby("instrumento")["margen_clp"].sum().to_dict()
                if not abiertas.empty else {})
    por_categoria = (abiertas.dropna(subset=["margen_clp"]).groupby("categoria")["margen_clp"].sum().to_dict()
                     if not abiertas.empty else {})
    riesgos = abiertas["riesgo_clp"].dropna().tolist() if not abiertas.empty else []
    # Cuántas posiciones abiertas NO tienen el dato cargado. Con una sola que
    # falte, el chequeo correspondiente pasa a gris en vez de verde: sumar
    # solo lo que sí se cargó y pintarlo de verde sería afirmar que la regla
    # se cumple sin haber mirado todo.
    sin_margen = int(abiertas["margen_clp"].isna().sum()) if not abiertas.empty else 0
    sin_riesgo = int(abiertas["riesgo_clp"].isna().sum()) if not abiertas.empty else 0

    for chequeo in [
        minimo_operaciones(len(cerradas)),
        operaciones_cortas(n_cortas),
        piso_de_equity(equity_actual),
        mayor_trade_sobre_ganancia(resultados),
        margen_por_subyacente(margenes, equity_actual, sin_dato=sin_margen),
        riesgo_total_abierto(riesgos, equity_actual, sin_dato=sin_riesgo),
        stops_hasta_el_piso(equity_actual, riesgo_clp),
        concentracion_por_categoria(por_categoria),
    ]:
        _trd_pinta(chequeo)

    _trd_riesgo_agrupado(abiertas, catalogo, equity_actual, hoy)

    if not cerradas.empty and cerradas["resultado_clp"].notna().any():
        st.markdown("#### Desempeño")
        res = cerradas["resultado_clp"].dropna().astype(float)
        ganadoras = (res > 0).sum()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Resultado neto", f"{fmt_cl(res.sum(), ',.0f')} CLP")
        m2.metric("Tasa de acierto", f"{fmt_cl(ganadoras / len(res) * 100, '.0f')}%")
        m3.metric("Ganancia media", f"{fmt_cl(res[res > 0].mean(), ',.0f')} CLP" if ganadoras else "—")
        m4.metric("Pérdida media", f"{fmt_cl(res[res < 0].mean(), ',.0f')} CLP" if (res < 0).any() else "—")

    if not estado_cuenta.empty and len(estado_cuenta) > 1:
        st.markdown("#### Curva de equity")
        curva = estado_cuenta.sort_values("momento")
        fig_eq = px.line(curva, x="momento", y="equity_clp", markers=True)
        fig_eq.add_hline(y=float(TRD_PISO_EQUITY), line_dash="dash", line_color="red",
                         annotation_text="piso de descalificación")
        fig_eq.update_layout(height=320, margin=dict(t=20, b=20))
        st.plotly_chart(fig_eq, use_container_width=True)


if _seccion == "Divisas":
    render_divisas()


# --- Tab 4: Benchmark (incluye 7 Magníficas) ---
if _seccion == "Benchmark":
    st.subheader("Benchmark internacional")
    try:
        df_bench = cargar_precios_acciones()
        df_bench = df_bench[df_bench["ticker"].isin(TICKERS_BENCHMARK.keys())].copy()
        df_bench["nombre"] = df_bench["ticker"].map(TICKERS_BENCHMARK)

        df_bench["indice_normalizado"] = df_bench.groupby("ticker")["precio_cierre"].transform(
            lambda serie: serie / serie.iloc[0] * 100
        )

        fig = px.line(
            df_bench, x="fecha", y="indice_normalizado", color="nombre",
            title="IPSA vs benchmarks internacionales — base 100",
            color_discrete_sequence=PALETA_CATEGORICA,
            category_orders={"nombre": list(TICKERS_BENCHMARK.values())},
        )
        st.plotly_chart(fig, use_container_width=True)
        st.caption(
            "El IPSA se representa mediante el ETF ECH (iShares MSCI Chile), "
            "ya que el índice no tiene ticker propio en Yahoo Finance."
        )

    except Exception as e:
        st.error(f"No se pudieron cargar los datos de benchmark: {e}")

    st.divider()
    st.subheader("7 Magníficas")
    try:
        df_siete = cargar_precios_acciones()
        df_siete = df_siete[df_siete["ticker"].isin(TICKERS_MAGNIFICAS)].copy()

        df_siete["precio_normalizado"] = df_siete.groupby("ticker")["precio_cierre"].transform(
            lambda serie: serie / serie.iloc[0] * 100
        )

        fig_siete = px.line(
            df_siete, x="fecha", y="precio_normalizado", color="ticker",
            title="7 Magníficas — desempeño normalizado (base 100)",
            color_discrete_sequence=PALETA_CATEGORICA,
            category_orders={"ticker": TICKERS_MAGNIFICAS},
        )
        st.plotly_chart(fig_siete, use_container_width=True)

        df_resumen_magnificas = calcular_resumen_magnificas(df_siete)
        columnas_pct_magnificas = ["1D %", "1W %", "1M %", "YTD %"]
        max_abs_magnificas = df_resumen_magnificas[columnas_pct_magnificas].abs().max().max()
        max_abs_magnificas = max_abs_magnificas if pd.notna(max_abs_magnificas) and max_abs_magnificas > 0 else 1

        estilo_magnificas = (
            df_resumen_magnificas.style
            .background_gradient(cmap=CMAP_DIVERGENTE, subset=columnas_pct_magnificas, vmin=-max_abs_magnificas, vmax=max_abs_magnificas)
            .format({col: "{:+.2f}%" for col in columnas_pct_magnificas}, na_rep="—")
        )
        st.dataframe(estilo_magnificas, use_container_width=True)

    except Exception as e:
        st.error(f"No se pudieron cargar los datos de las 7 Magníficas: {e}")


# --- Tab 10: Laboratorio Financiero ---
if _seccion == "Laboratorio Financiero":
    render_laboratorio_financiero()

# --- Renta Fija: valorización, duración, crédito y curva (lógica en renta_fija.py, pantalla en renta_fija_ui.py) ---
if _seccion == "Renta Fija":
    try:
        _df_macro_renta_fija = cargar_series_macro()
    except Exception as e:
        # Si la base no responde, la parte didáctica igual funciona: los paneles con datos reales dicen que no hay datos.
        st.warning(f"No se pudieron cargar los datos de mercado: {e}")
        _df_macro_renta_fija = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    try:
        _df_precios_renta_fija = cargar_precios_acciones(tuple(TICKERS_RENTA_FIJA) + ("^GSPC",))
    except Exception as e:
        st.warning(f"No se pudieron cargar los precios de los ETFs de bonos: {e}")
        _df_precios_renta_fija = pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])
    render_renta_fija(_df_macro_renta_fija, _df_precios_renta_fija)

# --- Renta Variable y ETFs: mercados, sectores, países, correlaciones (lógica en renta_variable.py, pantalla en renta_variable_ui.py) ---
if _seccion == "Renta Variable y ETFs":
    try:
        _df_macro_renta_variable = cargar_series_macro()
    except Exception as e:
        # Sin macro solo se pierde la tasa libre de riesgo del Sharpe: el resto de la pantalla igual se dibuja.
        st.warning(f"No se pudieron cargar los datos de mercado: {e}")
        _df_macro_renta_variable = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    try:
        # Los ETFs de bonos se suman para poder compararlos con los de acciones en el paso de correlaciones.
        _df_precios_renta_variable = cargar_precios_acciones(
            tuple(TICKERS_ETFS_ACCIONES) + tuple(TICKERS_RENTA_FIJA) + ("^GSPC", TICKER_DOW_JONES)
        )
    except Exception as e:
        st.warning(f"No se pudieron cargar los precios de los ETFs de acciones: {e}")
        _df_precios_renta_variable = pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])
    render_renta_variable(_df_macro_renta_variable, _df_precios_renta_variable)

# --- FX y Carry Trade: divisas, tasas de varios países, carry y Chile (lógica en fx_carry.py, pantalla en fx_carry_ui.py) ---
if _seccion == "FX y Carry Trade":
    try:
        _df_macro_fx = cargar_series_macro()
    except Exception as e:
        # Sin macro se pierde el carry y el paso de Chile, pero la tabla de divisas igual se dibuja.
        st.warning(f"No se pudieron cargar los datos de mercado: {e}")
        _df_macro_fx = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    try:
        _df_precios_fx = cargar_precios_acciones(tuple(PARES_FX))
    except Exception as e:
        st.warning(f"No se pudieron cargar los precios de las divisas: {e}")
        _df_precios_fx = pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])
    render_fx_carry(_df_macro_fx, _df_precios_fx)

# --- Commodities: futuros de energía, metales y agrícolas, y el cobre contra el Banco Central de Chile
# (lógica reutilizada de renta_variable.py, pantalla en commodities_ui.py) ---
if _seccion == "Commodities":
    try:
        _df_macro_commodities = cargar_series_macro()
    except Exception as e:
        # Sin macro se pierde la comparación del cobre con el Banco Central, pero la tabla de futuros igual se dibuja.
        st.warning(f"No se pudieron cargar los datos de mercado: {e}")
        _df_macro_commodities = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    try:
        _df_precios_commodities = cargar_precios_acciones(tuple(TICKERS_COMMODITIES) + (TICKER_PETROLEO_WTI, "SPY"))
    except Exception as e:
        st.warning(f"No se pudieron cargar los precios de los commodities: {e}")
        _df_precios_commodities = pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])
    render_commodities(_df_macro_commodities, _df_precios_commodities)

# --- Derivados: cadena de opciones EN VIVO (lógica en black_scholes.py, pantalla en derivados_ui.py). A diferencia
# de las demás secciones, esta no depende de datos recién bajados por el cron de precios de hoy: solo necesita el
# historial ya guardado (para la volatilidad realizada) y la curva de tasas (para Black-Scholes). ---
if _seccion == "Derivados":
    try:
        _df_macro_derivados = cargar_series_macro()
    except Exception as e:
        st.warning(f"No se pudieron cargar los datos de mercado: {e}")
        _df_macro_derivados = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    try:
        _df_precios_derivados = cargar_precios_acciones(tuple(SUBYACENTES_DERIVADOS))
    except Exception as e:
        st.warning(f"No se pudieron cargar los precios de los subyacentes: {e}")
        _df_precios_derivados = pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])
    render_derivados(_df_macro_derivados, _df_precios_derivados)

# --- Tab 8: Modelo de Recesión EEUU ---
@st.cache_data(ttl=3600)
def comparar_modelos_recesion_cacheado(df_series_macro: pd.DataFrame) -> dict:
    # mr.comparar_modelos() no depende de ninguna selección del usuario
    # (solo de df_series_macro, que ya viene cacheada) -- sin este cache,
    # reajustaba 3 modelos Probit desde cero en CADA rerun del dashboard,
    # sin importar qué pestaña estuviera mirando el usuario.
    return mr.comparar_modelos(df_series_macro)


def _preparar_series_macro_recesion(df_series_macro: pd.DataFrame) -> pd.DataFrame:
    # Prefiltra a solo las 4 series que mr.comparar_modelos() realmente usa
    # (UNRATE, ICSA, BAA10Y, NFCI), ANTES de pasarlo a la función cacheada
    # de arriba -- mismo motivo que _filtrar_macro_por_nombre en la
    # sección de estructura de tasas: sin esto, @st.cache_data tendría que
    # hashear las ~30.000 filas completas de series_macro en cada rerun
    # (incluso en un cache-hit) solo para confirmar que la clave no cambió.
    return _filtrar_macro_por_nombre(df_series_macro, mr.SERIES_FRED_RECESION.values())


if _seccion == "Modelo de Recesión EEUU":
    st.header("Modelo de Recesión EEUU (Probit)")
    st.caption(
        "Extiende un modelo Probit de recesión de EEUU (predictores originales: "
        "crecimiento del PIB rezagado (g_lag) y pendiente de la curva de tasas "
        "rezagada (p_lag), estimados sobre datos trimestrales desde 1962) agregando "
        "4 variables de FRED — tasa de desempleo (UNRATE), solicitudes iniciales de "
        "seguro de desempleo (ICSA), spread de bonos corporativos Baa vs Treasury "
        "10 años (BAA10Y) y el índice de condiciones financieras de Chicago Fed "
        "(NFCI) — para ver si mejoran la sensibilidad del modelo original (32.14% "
        "con corte 0.5, es decir: solo detectaba 1 de cada 3 recesiones reales)."
    )
    try:
        df_series_macro = cargar_series_macro()
        modelos = comparar_modelos_recesion_cacheado(_preparar_series_macro_recesion(df_series_macro))
        _motivo = mr.motivo_historia_insuficiente(modelos)
        if _motivo:
            raise mr.HistoriaInsuficiente(_motivo)
        m_original = modelos["original"]
        m_restringido = modelos["original_restringido"]
        m_extendido = modelos["extendido"]

        st.subheader("1. Comparación de modelos")
        st.caption(
            "El modelo extendido solo cubre 1986-2026 (BAA10Y no existe antes en "
            "FRED), así que compararlo directo contra el original en su muestra "
            "completa (1962-2026) mezclaría dos efectos: si la mejora viene de las "
            "variables nuevas, o si el subperíodo 1986-2026 simplemente tiene "
            "recesiones más fáciles de predecir. Por eso se agrega una tercera fila: "
            "el modelo original, pero restringido a las mismas observaciones exactas "
            "que usa el extendido — así la fila 2 vs 3 aísla el efecto real de las "
            "variables nuevas, con el período fijo."
        )

        tabla_comparacion = pd.DataFrame([
            {
                "Modelo": "1. Original — muestra completa",
                "Período": f"{m_original['fecha_min'].date()} a {m_original['fecha_max'].date()}",
                "N": m_original["n_obs"],
                "Sensibilidad": m_original["sensibilidad"],
                "Especificidad": m_original["especificidad"],
                "Precisión global": m_original["precision_global"],
            },
            {
                "Modelo": "2. Original — restringido a 1986+",
                "Período": f"{m_restringido['fecha_min'].date()} a {m_restringido['fecha_max'].date()}",
                "N": m_restringido["n_obs"],
                "Sensibilidad": m_restringido["sensibilidad"],
                "Especificidad": m_restringido["especificidad"],
                "Precisión global": m_restringido["precision_global"],
            },
            {
                "Modelo": "3. Extendido (+FRED) — 1986+",
                "Período": f"{m_extendido['fecha_min'].date()} a {m_extendido['fecha_max'].date()}",
                "N": m_extendido["n_obs"],
                "Sensibilidad": m_extendido["sensibilidad"],
                "Especificidad": m_extendido["especificidad"],
                "Precisión global": m_extendido["precision_global"],
            },
        ]).set_index("Modelo")
        st.dataframe(
            tabla_comparacion.style.format({
                "Sensibilidad": "{:.1%}", "Especificidad": "{:.1%}", "Precisión global": "{:.1%}",
            }),
            use_container_width=True,
        )

        st.info(
            f"**Comparación justa (fila 2 vs 3, mismo período 1986-2026):** la "
            f"sensibilidad del modelo original CAE a {fmt_cl(m_restringido['sensibilidad'], '.1%')} "
            "en este subperíodo — no detecta ninguna de las 12 recesiones-trimestre "
            "de esa ventana usando solo g_lag y p_lag. Las 4 variables de FRED la "
            f"suben a {fmt_cl(m_extendido['sensibilidad'], '.1%')}. La mejora real atribuible a "
            "las variables nuevas es mucho mayor de lo que sugería comparar "
            f"directamente 1 vs 3 ({fmt_cl(m_original['sensibilidad'], '.1%')} → "
            f"{fmt_cl(m_extendido['sensibilidad'], '.1%')}).\n\n"
            f"**Comparación de período (fila 1 vs 2, mismos predictores):** la "
            "sensibilidad del modelo original NO mejora por estar en un subperíodo "
            f"más fácil — al contrario, cae de {fmt_cl(m_original['sensibilidad'], '.1%')} a "
            f"{fmt_cl(m_restringido['sensibilidad'], '.1%')}. Esto descarta la hipótesis de que "
            "1986-2026 sea un período 'más fácil': las recesiones recientes (2001, "
            "2008-09, 2020) son en realidad más difíciles de anticipar con solo "
            "crecimiento del PIB y pendiente de la curva rezagados que las recesiones "
            "de los 70s y 80s."
        )

        st.markdown("**¿El modelo original (1986+) retiene algo de señal con un corte más bajo que 0.5?**")
        desglose_episodios = mr.desglose_por_episodio(m_restringido)
        st.dataframe(
            desglose_episodios.style.format({"Probabilidad máxima alcanzada": "{:.4f}"}),
            use_container_width=True,
        )
        corte_optimo = mr.corte_optimo_por_precision(m_restringido)
        st.caption(
            "El modelo original re-estimado en 1986-2026 retiene una señal débil "
            "para 2008-09 (probabilidad máxima 0.32) pero ninguna señal útil para "
            "1990-91, 2001 o 2020. Usando el mismo criterio objetivo de corte óptimo "
            "(maximización de precisión global) aplicado al modelo original completo, "
            f"el corte resultante para este modelo restringido es {fmt_cl(corte_optimo['corte'], '.2f')} "
            f"— punto en el cual la sensibilidad es {fmt_cl(corte_optimo['sensibilidad'], '.0%')}. Esto "
            "confirma que la pérdida de poder predictivo del modelo de dos variables "
            "en el período moderno es real, y no un artefacto de la elección del "
            "punto de corte."
        )

        st.subheader("2. Coeficientes, errores estándar y p-values")
        tab_coef_1, tab_coef_2 = st.tabs(["Modelo original", "Modelo extendido"])
        with tab_coef_1:
            tabla_original = m_original["resultado"].summary2().tables[1]
            st.dataframe(tabla_original.style.format("{:.4f}"), use_container_width=True)
        with tab_coef_2:
            tabla_extendido = m_extendido["resultado"].summary2().tables[1]

            def _resaltar_no_significativo(fila):
                es_no_sig = fila["P>|z|"] > 0.05
                return ["background-color: rgba(220, 80, 60, 0.18)" if es_no_sig else "" for _ in fila]

            st.table(tabla_extendido.style.format("{:.4f}").apply(_resaltar_no_significativo, axis=1))
            st.caption(
                "En rojo: variables con p-value > 0.05 (no significativas al 5%). "
                "icsa_lag y baa10y_lag no resultan significativas en este modelo; "
                "unrate_lag y nfci_lag sí. statsmodels además advierte de posible "
                "quasi-separación (una fracción de las observaciones se predice de "
                "forma perfecta) — esperable con solo 9 recesiones en 161 trimestres "
                "y 6 predictores, así que conviene no sobreinterpretar la magnitud "
                "exacta de cada coeficiente, aunque el resultado general (mejora en "
                "sensibilidad) se mantiene."
            )

        st.subheader("3. Matrices de confusión (corte 0.5)")
        col_c, col_d, col_e = st.columns(3)
        with col_c:
            st.markdown("**1. Original, completo**")
            st.dataframe(m_original["matriz"], use_container_width=True)
        with col_d:
            st.markdown("**2. Original, 1986+**")
            st.dataframe(m_restringido["matriz"], use_container_width=True)
        with col_e:
            st.markdown("**3. Extendido, 1986+**")
            st.dataframe(m_extendido["matriz"], use_container_width=True)

        st.subheader("4. Probabilidad de recesión predicha en el tiempo")
        fig_prob = go.Figure()
        recesiones_real = m_extendido["y_real"]
        fechas_real = m_extendido["fechas"]
        en_recesion = recesiones_real == 1
        cambios = en_recesion.astype(int).diff().fillna(0)
        inicios = fechas_real[cambios == 1].tolist()
        if en_recesion.iloc[0]:
            inicios = [fechas_real.iloc[0]] + inicios
        finales = fechas_real[cambios == -1].tolist()
        if en_recesion.iloc[-1]:
            finales = finales + [fechas_real.iloc[-1]]
        for inicio, fin in zip(inicios, finales):
            fig_prob.add_vrect(x0=inicio, x1=fin, fillcolor="red", opacity=0.12, line_width=0)

        fig_prob.add_trace(go.Scatter(
            x=m_original["fechas"], y=m_original["prob_predicha"], mode="lines",
            name="1. Original, completo", line=dict(color="lightsteelblue", dash="dot"),
        ))
        fig_prob.add_trace(go.Scatter(
            x=m_restringido["fechas"], y=m_restringido["prob_predicha"], mode="lines",
            name="2. Original, 1986+", line=dict(color="steelblue"),
        ))
        fig_prob.add_trace(go.Scatter(
            x=m_extendido["fechas"], y=m_extendido["prob_predicha"], mode="lines",
            name="3. Extendido, 1986+", line=dict(color="darkorange"),
        ))
        fig_prob.add_hline(y=0.5, line_dash="dash", line_color="gray", annotation_text="Corte 0.5")
        fig_prob.update_layout(
            xaxis_title="Fecha", yaxis_title="Probabilidad de recesión predicha", height=450,
            legend=dict(orientation="h", y=1.1),
        )
        st.plotly_chart(fig_prob, use_container_width=True)
        st.caption(
            "Franjas rojas: trimestres con recesión real (R=1) según el modelo "
            "extendido. Comparar la línea celeste oscura (2. original, 1986+) contra "
            "la naranja (3. extendido, 1986+) dentro de las franjas rojas es la "
            "comparación justa: la naranja sube por encima del corte 0.5 en más "
            "recesiones reales que la celeste oscura, que casi no reacciona — "
            "consistente con la sensibilidad de 0% del modelo original en este "
            "subperíodo."
        )

    except mr.HistoriaInsuficiente as e:
        st.warning(f"El modelo de recesión necesita una historia más larga de las series de FRED: {e}. No se muestran resultados parciales.")
    except Exception as e:
        st.error(f"No se pudo calcular el modelo de recesión: {e}")

# --- Defensa Top-Down: enunciado real de la Tarea de Inversiones ---
# "Análisis Top-Down y Defensa de Inversión" (FEN U. de Chile, prof. Cristian
# Sandoval). Texto de las 16 preguntas de sensibilidad de mercado transcrito
# EXACTO del PDF: los equipos rivales revisan el informe con IA y una
# respuesta que no calce con el enunciado se castiga en la defensa cruzada.
# NO resumir ni parafrasear.
DEFENSA_TOPDOWN_ENTREGA = "lunes 2 de noviembre de 2026, 23:59"

_SIN_DECIDIR = "— sin decidir —"

PREGUNTAS_DEFENSA_TOPDOWN = [
    {
        "id": "q1", "n": 1, "capa": "MACRO",
        "titulo": "Ciclo global — IFMO & ECO", "funciones": "IFMO, ECO, GC3D",
        "escenario": "Desde IFMO y el calendario ECO se constata que el output gap mundial ha pasado de −0,5 % a +1,5 % en solo dos trimestres.",
        "partes": [
            "(a) ¿En qué fase del ciclo se ubica la economía global y qué riesgos implica para la política monetaria?",
            "(b) Identifica dos variables líderes (GC3D) que anticipen una posible reversión del ciclo y explica cómo afectarían los ingresos o márgenes de tu empresa objetivo.",
        ],
        "decision": {"tipo": "selectbox", "label": "Fase del ciclo global",
                     "opciones": [_SIN_DECIDIR, "Recession", "Recovery", "Expansion", "Slowdown"]},
    },
    {
        "id": "q2", "n": 2, "capa": "MACRO",
        "titulo": "Curva de rendimientos — BTMM", "funciones": "BTMM",
        "escenario": "La curva de rendimientos del mercado donde opera tu empresa (consulta BTMM para la moneda relevante) se invierte −40 pb en el tramo 2–10 años.",
        "partes": [
            "(a) Explica las implicancias macro para la economía donde tu empresa genera sus principales ingresos.",
            "(b) ¿Cómo afecta esto el costo de financiamiento de tu empresa y qué ajustes harías a tu tesis (duración de la posición, cobertura de divisa, horizonte)?",
        ],
        "decision": {"tipo": "radio", "label": "Ajuste a la tesis por la curva invertida",
                     "opciones": [_SIN_DECIDIR, "Sin cambio", "Acorto duración de la posición",
                                  "Agrego cobertura de divisa", "Recorto el horizonte"]},
    },
    {
        "id": "q3", "n": 3, "capa": "MACRO",
        "titulo": "Expectativas de inflación — ECFC", "funciones": "ECFC, IMAP",
        "escenario": "Los pronósticos ECFC muestran un alza de +80 pb en la inflación 12 m para EE.UU. y la Eurozona.",
        "partes": [
            "(a) Calcula el impacto aproximado en la equity-risk-premium y en la tasa de descuento de tu empresa.",
            "(b) ¿Qué sectores de IMAP tenderían a compresión de múltiplos primero? ¿El sector de tu empresa está entre ellos?",
        ],
        "decision": {"tipo": "radio", "label": "¿El sector de tu empresa está entre los primeros en comprimir múltiplos?",
                     "opciones": [_SIN_DECIDIR, "Sí, está entre los primeros", "No", "Incierto"]},
    },
    {
        "id": "q4", "n": 4, "capa": "MACRO",
        "titulo": "Tasas implícitas — WIRP & FF1 Comdty", "funciones": "WIRP, FF1 Comdty, WACC",
        "escenario": "El mercado de futuros de Fed Funds (FF1 Comdty) y la función WIRP descuentan +75 pb de subidas en los próximos 6 meses.",
        "partes": [
            "(a) Traslada este movimiento al WACC de tu empresa objetivo usando la función WACC.",
            "(b) Estima cuánto debería ajustarse el valor presente de los flujos de caja en tu modelo DCF y si el upside de tu tesis se mantiene.",
        ],
        "decision": {"tipo": "radio", "label": "¿El upside de la tesis se mantiene con +75 pb en el WACC?",
                     "opciones": [_SIN_DECIDIR, "Se mantiene", "Se reduce pero sigue", "Se pierde"]},
    },
    {
        "id": "q5", "n": 5, "capa": "SECTORIAL",
        "titulo": "Pulso de actividad — IMAP & BI", "funciones": "IMAP, BI",
        "escenario": "El indicador líder de actividad relevante para tu sector (PMI manufacturero, servicios, u otro según IMAP) sube 7 puntos, alcanzando máximos de 3 años.",
        "partes": [
            "(a) Usando IMAP y BI (Bloomberg Intelligence) de tu sector, presenta qué subsectores se benefician más de este impulso. ¿Dónde se ubica tu empresa?",
            "(b) ¿Este escenario fortalece o debilita tu tesis? Cuantifica el posible impacto en ventas o márgenes de tu empresa.",
        ],
        "decision": {"tipo": "radio", "label": "El PMI al alza, para tu tesis:",
                     "opciones": [_SIN_DECIDIR, "La fortalece", "La debilita", "Neutral"]},
    },
    {
        "id": "q6", "n": 6, "capa": "SECTORIAL",
        "titulo": "Flujos sectoriales", "funciones": "",
        "escenario": "Identificas que el sector de tu empresa muestra salidas netas significativas (USD 2 bn en la última semana), mientras sectores defensivos reciben entradas.",
        "partes": [
            "(a) ¿Es señal de rotación defensiva estructural o simple profit-taking? ¿Qué indicadores adicionales revisarías en Bloomberg para confirmar?",
            "(b) ¿Mantienes, reduces o aumentas tu posición en tu empresa? Ajusta táctica y horizonte en consecuencia.",
        ],
        "decision": {"tipo": "radio", "label": "Posición ante las salidas de flujo del sector",
                     "opciones": [_SIN_DECIDIR, "Mantener", "Reducir", "Aumentar"]},
    },
    {
        "id": "q7", "n": 7, "capa": "SECTORIAL",
        "titulo": "Condiciones financieras — BFCIUS Index", "funciones": "BFCIUS Index, IMAP",
        "escenario": "El índice de condiciones financieras (BFCIUS Index o buscar “Financial Conditions” en tu región) se deteriora a niveles típicos previos a compresión de múltiplos.",
        "partes": [
            "(a) Usando IMAP, identifica si el sector de tu empresa es vulnerable a un choque de liquidez. ¿Por qué?",
            "(b) Tu empresa, ¿es growth o value? ¿Cómo ajustarías el tamaño de tu posición y tu stop-loss ante este escenario?",
        ],
        "decision": {"tipo": "compuesto", "campos": [
            {"tipo": "radio", "clave": "posicion", "label": "Posición ante el deterioro de condiciones financieras",
             "opciones": [_SIN_DECIDIR, "Mantener", "Reducir", "Aumentar"]},
            {"tipo": "radio", "clave": "estilo", "label": "¿Tu empresa es growth o value?",
             "opciones": [_SIN_DECIDIR, "Growth", "Value"]},
        ]},
    },
    {
        "id": "q8", "n": 8, "capa": "SECTORIAL",
        "titulo": "Riesgo crédito — CRPR & BI CREDIT", "funciones": "CRPR, BI CREDIT, MOVE Index, VIX Index",
        "escenario": "El spread de crédito de bonos comparables al rating de tu empresa (consulta CRPR para el rating y BI CREDIT para spreads del sector) se amplía +120 pb en solo una semana.",
        "partes": [
            "(a) Relaciona este movimiento con la tolerancia al riesgo del mercado (MOVE Index y VIX Index). ¿Qué señala sobre el apetito por activos como tu empresa?",
            "(b) ¿Cómo afecta esto la valoración de tu empresa y su capacidad de refinanciamiento? ¿Ajustas tu tesis?",
        ],
        "decision": {"tipo": "radio", "label": "¿Ajustas la tesis por el +120 pb de spread?",
                     "opciones": [_SIN_DECIDIR, "Sin cambio", "Reduzco tamaño", "Salgo"]},
    },
    {
        "id": "q9", "n": 9, "capa": "FUNDAMENTAL",
        "titulo": "Prima de valoración — RV & ANR", "funciones": "RV, ANR",
        "escenario": "Tu empresa cotiza a P/E 14× vs. 11× su sector (ver RV); los analistas (ANR) revisan EPS +12 %.",
        "partes": [
            "(a) Usa el ratio PEG y las revisiones de ANR para decidir si la prima de valoración es sostenible.",
            "(b) Define entry point y stop-loss basados en tu conclusión.",
        ],
        "decision": {"tipo": "compuesto", "campos": [
            {"tipo": "number", "clave": "entry", "label": "Entry point (precio)", "value": 0.0, "step": 1.0},
            {"tipo": "number", "clave": "stop_loss", "label": "Stop-loss (precio)", "value": 0.0, "step": 1.0},
        ]},
    },
    {
        "id": "q10", "n": 10, "capa": "FUNDAMENTAL",
        "titulo": "Cadena de suministro — SPLC", "funciones": "SPLC",
        "escenario": "La función SPLC de tu empresa muestra que el 30 % del coste de insumos proviene de un país en tensión geopolítica.",
        "partes": [
            "(a) Evalúa el efecto en márgenes EBIT de tu empresa bajo dos escenarios de disrupción (0 % y 15 % de sobre-coste).",
            "(b) Propón coberturas operativas o financieras realistas para mitigar este riesgo.",
        ],
        "decision": {"tipo": "radio", "label": "Cobertura ante el 30 % de insumos expuesto",
                     "opciones": [_SIN_DECIDIR, "Operativa (diversificar proveedores)",
                                  "Financiera (hedge FX/commodity)", "Ambas", "Ninguna por ahora"]},
    },
    {
        "id": "q11", "n": 11, "capa": "FUNDAMENTAL",
        "titulo": "Calificación crediticia — CRPR", "funciones": "CRPR",
        "escenario": "Moody’s coloca la deuda de tu empresa en review for downgrade.",
        "partes": [
            "(a) Determina el impacto en su costo de deuda y en el WACC.",
            "(b) ¿Sigue siendo atractiva frente a sus comparables RV?",
        ],
        "decision": {"tipo": "radio", "label": "¿Sigue atractiva frente a comparables tras el review?",
                     "opciones": [_SIN_DECIDIR, "Sí", "No", "Depende del outcome"]},
    },
    {
        "id": "q12", "n": 12, "capa": "FUNDAMENTAL",
        "titulo": "Sensibilidad DCF — FA & WACC", "funciones": "FA, WACC",
        "escenario": "Un alza de 50 pb en la tasa libre de riesgo eleva el WACC de tu empresa al 10 %.",
        "partes": [
            "(a) Recalcula el valor fundamental usando FA (Financial Analysis) o tu modelo DCF con el nuevo descuento.",
            "(b) ¿El upside/drawdown resultante justifica mantener la tesis de inversión?",
        ],
        "decision": {"tipo": "radio", "label": "Con WACC 10 %, el upside/drawdown resultante:",
                     "opciones": [_SIN_DECIDIR, "Justifica mantener", "No lo justifica: salgo", "Reduzco"]},
    },
    {
        "id": "q13", "n": 13, "capa": "TÉCNICO",
        "titulo": "Break-out direccional — GP & RSI", "funciones": "GP, RSI, ATR",
        "escenario": "El precio rompe la media móvil de 200 días y sube +8 %.",
        "partes": [
            "(a) Muestra la señal en GP con RSI; ¿sobrecompra inminente?",
            "(b) Ajusta tu take-profit y trailing stop con lógica de ATR.",
        ],
        "decision": {"tipo": "compuesto", "campos": [
            {"tipo": "number", "clave": "take_profit", "label": "Take-profit (precio)", "value": 0.0, "step": 1.0},
            {"tipo": "number", "clave": "trailing_stop", "label": "Trailing stop (% de ATR o precio)", "value": 0.0, "step": 0.5},
        ]},
    },
    {
        "id": "q14", "n": 14, "capa": "TÉCNICO",
        "titulo": "Compresión de volatilidad — BOLL", "funciones": "BOLL",
        "escenario": "Las Bandas de Bollinger se estrechan al mínimo de 12 meses.",
        "partes": [
            "(a) Explica el concepto de “Bollinger Squeeze” y su expectativa estadística.",
            "(b) Define un trade de ruptura (direccional o neutro) con objetivos claros.",
        ],
        "decision": {"tipo": "radio", "label": "Trade de ruptura ante el squeeze",
                     "opciones": [_SIN_DECIDIR, "Direccional alcista", "Direccional bajista", "Neutro (straddle/strangle)"]},
    },
    {
        "id": "q15", "n": 15, "capa": "TÉCNICO",
        "titulo": "Volatilidad implícita — OMON", "funciones": "OMON",
        "escenario": "La volatilidad implícita ATM a 3 meses de tu empresa (consulta OMON — Option Monitor) sube de 22 % a 35 % en 48 h.",
        "partes": [
            "(a) Interpreta la señal de mercado implícita sobre riesgo de evento para tu empresa.",
            "(b) ¿Prefieres opción cubierta, delta-hedging o compra de wings? Justifica en función de tu tesis.",
        ],
        "decision": {"tipo": "radio", "label": "Estrategia de opciones ante el salto de volatilidad implícita",
                     "opciones": [_SIN_DECIDIR, "Opción cubierta", "Delta-hedging", "Compra de wings"]},
    },
    {
        "id": "q16", "n": 16, "capa": "TÉCNICO",
        "titulo": "Interés corto — SI & TECH", "funciones": "SI, TECH, MACD",
        "escenario": "El interés corto (SI) de tu empresa está en máximo de 3 años, con un short interest ratio elevado.",
        "partes": [
            "(a) Discute el riesgo de short squeeze vs. corrección técnica y cómo impactaría el precio de tu acción.",
            "(b) Relaciona tu conclusión con un cruce MACD o señal TECH de tu empresa para definir si ajustas el timing de entrada/salida.",
        ],
        "decision": {"tipo": "compuesto", "campos": [
            {"tipo": "slider", "clave": "prob_squeeze", "label": "Probabilidad subjetiva de short squeeze",
             "min": 0, "max": 100, "value": 50, "sufijo": " %"},
            {"tipo": "radio", "clave": "timing", "label": "Ajuste al timing de entrada/salida",
             "opciones": [_SIN_DECIDIR, "Adelanto la entrada", "Mantengo el plan", "Espero confirmación de MACD"]},
        ]},
    },
]

DEFENSA_TOPDOWN_CATALIZADORES = [
    ("cat_1", "Próximo vencimiento de patente relevante (producto, fecha, % de ingresos en riesgo)"),
    ("cat_2", "Próxima decisión regulatoria pendiente (FDA/EMA/otro, fecha estimada, producto)"),
    ("cat_3", "Próximo readout de ensayo clínico relevante (fase, indicación, fecha estimada)"),
    ("cat_4", "Exposición a biosimilares/genéricos (si aplica)"),
]

# Modelo Gemini para el "Reto de la defensa cruzada" — el mismo que usa
# scripts/generar_brief.py para el brief diario.
_MODELO_GEMINI_DEFENSA = "gemini-3.6-flash"


@st.cache_data(ttl=1800)
def _defensa_topdown_datos_reales() -> dict:
    """Datos reales del dashboard para la capa MACRO de la Defensa Top-Down.
    Solo lo que EXISTE de verdad para mercado EEUU/global: VIX, el spread
    2s10s de Treasuries, la Effective Federal Funds Rate y la probabilidad
    del modelo Probit de recesión. Para lo que el dashboard NO tiene
    (expectativas de inflación ECFC, trayectoria implícita WIRP, sector
    salud global, técnico de un papel puntual) se devuelve None y la UI
    manda al usuario a Bloomberg, sin inventar una referencia."""
    datos: dict = {}
    try:
        df_acc = cargar_precios_acciones(tickers=("^VIX",))
        vix = df_acc[df_acc["ticker"] == "^VIX"].sort_values("fecha").set_index("fecha")["precio_cierre"]
        r = calcular_cambio_reciente(vix)
        if r is not None:
            datos["vix"] = {"valor": r[0], "fecha": pd.Timestamp(r[2]).strftime("%Y-%m-%d")}
    except Exception:
        pass

    try:
        df_macro = cargar_series_macro()
        spread = calcular_spread_2s10s(df_macro)
        if spread:
            datos["spread_2s10s"] = spread
        ffr = df_macro[df_macro["nombre"] == "Tasa de política monetaria de EEUU (Effective Federal Funds Rate)"]
        ffr = ffr.sort_values("fecha").set_index("fecha")["valor"]
        rf = calcular_cambio_reciente(ffr)
        if rf is not None:
            datos["fed_funds"] = {"valor": rf[0], "fecha": pd.Timestamp(rf[2]).strftime("%Y-%m-%d")}
    except Exception:
        pass

    try:
        df_series_macro = cargar_series_macro()
        modelos = comparar_modelos_recesion_cacheado(_preparar_series_macro_recesion(df_series_macro))
        ext = modelos["extendido"]
        prob = float(ext["prob_predicha"].iloc[-1])
        fecha_prob = pd.Timestamp(ext["fechas"].iloc[-1])
        datos["recesion"] = {"prob": prob, "trimestre": f"{fecha_prob.year}-T{(fecha_prob.month - 1) // 3 + 1}"}
    except Exception:
        pass

    return datos


@st.cache_data(ttl=1800)
def _defensa_topdown_series_12m(hoy: pd.Timestamp) -> dict:
    """Trayectoria de los últimos 12 meses (no un número congelado) de las
    referencias MACRO que SÍ existen en el dashboard: VIX (precios_acciones,
    misma fuente que el resto del dashboard), spread 2s10s y Effective
    Federal Funds Rate (series_macro), más la probabilidad del modelo Probit
    de recesión (serie trimestral, se muestran los últimos 8 trimestres).
    Devuelve un dict de DataFrames {fecha, valor}; una clave falta si su
    serie no está disponible."""
    # `hoy` llega como argumento (ver _hoy_normalizado).
    corte = hoy - pd.DateOffset(months=12)
    out: dict = {}
    try:
        dfa = cargar_precios_acciones(tickers=("^VIX",))
        vix = (dfa[dfa["ticker"] == "^VIX"][["fecha", "precio_cierre"]]
               .rename(columns={"precio_cierre": "valor"}))
        vix["fecha"] = pd.to_datetime(vix["fecha"])
        vix = vix[vix["fecha"] >= corte].sort_values("fecha")
        if not vix.empty:
            out["vix"] = vix
    except Exception:
        pass
    try:
        dfm = cargar_series_macro()
        dfm = dfm.copy()
        dfm["fecha"] = pd.to_datetime(dfm["fecha"])
        u10 = dfm[dfm["nombre"] == "Bono del Tesoro de EEUU a 10 años (UST10Y)"][["fecha", "valor"]]
        u2 = dfm[dfm["nombre"] == "Bono del Tesoro de EEUU a 2 años (UST2Y, proxy 2YY=F)"][["fecha", "valor"]]
        if not u10.empty and not u2.empty:
            sp = u10.merge(u2, on="fecha", suffixes=("_10", "_2"))
            sp["valor"] = sp["valor_10"] - sp["valor_2"]
            sp = sp[sp["fecha"] >= corte][["fecha", "valor"]].sort_values("fecha")
            if not sp.empty:
                out["spread_2s10s"] = sp
        ffr = dfm[dfm["nombre"] == "Tasa de política monetaria de EEUU (Effective Federal Funds Rate)"][["fecha", "valor"]]
        ffr = ffr[ffr["fecha"] >= corte].sort_values("fecha")
        if not ffr.empty:
            out["fed_funds"] = ffr
    except Exception:
        pass
    try:
        modelos = comparar_modelos_recesion_cacheado(_preparar_series_macro_recesion(cargar_series_macro()))
        ext = modelos["extendido"]
        rec = pd.DataFrame({
            "fecha": pd.to_datetime(pd.Series(ext["fechas"]).reset_index(drop=True)),
            "valor": pd.Series(ext["prob_predicha"]).reset_index(drop=True) * 100,
        }).tail(8)
        if not rec.empty:
            out["recesion"] = rec
    except Exception:
        pass
    return out


def _fig_defensa_topdown(df: pd.DataFrame, titulo: str, unidad: str, linea_cero: bool = False):
    """Línea simple de trayectoria para una referencia MACRO."""
    fig = px.line(df, x="fecha", y="valor", title=titulo, markers=len(df) <= 12)
    fig.update_layout(
        height=240, margin=dict(l=10, r=10, t=34, b=10),
        xaxis_title=None, yaxis_title=unidad, showlegend=False,
    )
    if linea_cero:
        fig.add_hline(y=0, line_dash="dash", line_color="gray")
    return fig


@st.cache_data(ttl=3600, show_spinner=False)
def _precio_yf_serie(ticker: str, meses: int = 12):
    """Serie de cierre diario de un ticker global vía Yahoo Finance (misma
    fuente que el cron de acciones del dashboard). DataFrame {fecha, valor}
    o None si Yahoo no devolvió datos confiables."""
    if not pf.yahoo_autorizado():   # M-Y1: sin consultas en vivo a Yahoo
        return None
    ticker = (ticker or "").strip()
    if not ticker:
        return None
    try:
        import yfinance as yf
        # timeout explícito y corto: esta pestaña corre en cada rerun (es de
        # nivel superior, sin botón de carga), así que una llamada a Yahoo que
        # se cuelga congelaría toda la app hasta el timeout. 6 s es suficiente
        # para una respuesta normal y acota el peor caso; el cron usa 30 s
        # porque ahí no hay un usuario esperando.
        hist = yf.Ticker(ticker).history(period=f"{max(meses, 1)}mo", auto_adjust=True, timeout=6)
        if hist is None or hist.empty or "Close" not in hist:
            return None
        df = hist.reset_index()[["Date", "Close"]].rename(columns={"Date": "fecha", "Close": "valor"})
        df["fecha"] = pd.to_datetime(df["fecha"]).dt.tz_localize(None)
        df = df.dropna(subset=["valor"])
        return df if len(df) >= 5 else None
    except Exception:
        return None


@st.cache_data(ttl=3600, show_spinner=False)
def _precio_yf_actual(ticker: str):
    """(precio de cierre más reciente, fecha) de un ticker vía Yahoo Finance,
    o None si no hay datos confiables. Se usa para el precio_base al REGISTRAR
    una predicción (no para verificarla — eso usa _precio_yf_en_fecha)."""
    if not pf.yahoo_autorizado():   # M-Y1: sin consultas en vivo a Yahoo
        return None
    df = _precio_yf_serie(ticker, meses=1)
    if df is None or df.empty:
        return None
    fila = df.sort_values("fecha").iloc[-1]
    return float(fila["valor"]), pd.Timestamp(fila["fecha"]).strftime("%Y-%m-%d")


@st.cache_data(ttl=86400, show_spinner=False)
def _precio_yf_en_fecha(ticker: str, fecha_objetivo_iso: str):
    """Cierre HISTÓRICO del ticker en `fecha_objetivo` (o el día hábil previo
    más cercano, hasta 6 días atrás) vía Yahoo Finance. Devuelve
    (precio, fecha_efectiva_iso) o None. Es lo que se usa para RESOLVER una
    predicción vencida: el precio del día objetivo, congelado — no el de hoy.
    Cache de 1 día: un precio histórico ya no cambia."""
    if not pf.yahoo_autorizado():   # M-Y1: sin consultas en vivo a Yahoo
        return None
    ticker = (ticker or "").strip()
    if not ticker:
        return None
    obj = pd.Timestamp(fecha_objetivo_iso).normalize()
    try:
        import yfinance as yf
        hist = yf.Ticker(ticker).history(
            start=(obj - pd.Timedelta(days=8)).strftime("%Y-%m-%d"),
            end=(obj + pd.Timedelta(days=2)).strftime("%Y-%m-%d"),
            auto_adjust=True,
            timeout=6,  # ver nota en _precio_yf_serie
        )
        if hist is None or hist.empty or "Close" not in hist:
            return None
        s = hist["Close"].dropna()
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
        s = s[s.index <= obj]
        if s.empty or (obj - s.index[-1]).days > 6:
            return None
        return float(s.iloc[-1]), s.index[-1].strftime("%Y-%m-%d")
    except Exception:
        return None


def _resolver_prediccion(pred: dict) -> dict:
    """Devuelve el veredicto de una predicción. Si ya está resuelta en la BD
    (`estado_resuelto` no nulo), devuelve ESE resultado congelado sin
    recalcular. Si venció y todavía no se resolvió, calcula contra el precio
    histórico de la fecha objetivo, lo escribe UNA vez en la BD y lo devuelve.
    Si no venció, devuelve 'pendiente' (transitorio, no se guarda)."""
    if pred.get("estado_resuelto"):
        return {
            "estado": pred["estado_resuelto"],
            "detalle": pred.get("detalle_resuelto") or "",
            "error_pp": float(pred["error_pp"]) if pred.get("error_pp") is not None else None,
            "congelado": True,
        }

    hecha = pd.Timestamp(pred["fecha_hecha"])
    objetivo = hecha + pd.Timedelta(days=int(pred["horizonte_dias"]))
    if pd.Timestamp.now() < objetivo:
        r = _verificar_prediccion(pred, None)  # devuelve "pendiente"
        r["congelado"] = False
        return r

    px = _precio_yf_en_fecha(pred["ticker"], objetivo.strftime("%Y-%m-%d"))
    r = _verificar_prediccion(pred, px[0] if px else None, hoy=pd.Timestamp.now())
    r["congelado"] = False
    if r["estado"] != "sin_datos" and pred.get("id") is not None:
        try:
            with engine.begin() as _c:
                _c.execute(
                    text(
                        "UPDATE defensa_topdown_predicciones SET "
                        "precio_verificacion = :pv, fecha_verificacion = :fv, "
                        "estado_resuelto = :er, detalle_resuelto = :dr, error_pp = :ep, "
                        "verificado_en = :ve WHERE id = :id AND estado_resuelto IS NULL"
                    ),
                    {
                        "pv": px[0], "fv": pd.Timestamp(px[1]),
                        "er": r["estado"], "dr": r["detalle"], "ep": r.get("error_pp"),
                        "ve": datetime.now(), "id": int(pred["id"]),
                    },
                )
            r["congelado"] = True
        except Exception:
            pass  # se muestra el resultado igual, solo que no quedó persistido este render
    return r


# Íconos por estado de una predicción verificable (calibración, no solo dirección).
# "sin_resolver": venció el plazo pero todavía no se comparó contra Yahoo (esa
# comparación solo se hace bajo el botón "Resolver predicciones vencidas", no
# automáticamente en cada rerun).
_DTD_ICONO_PRED = {
    "acierto": "✅", "mal_calibrado": "🟡", "fallo": "❌",
    "pendiente": "⏳", "sin_datos": "⚠️", "sin_resolver": "🔍",
}


def _dtd_pred_estado_sin_yahoo(pred: dict) -> dict:
    """Veredicto de una predicción SIN tocar la red. Igual que
    _resolver_prediccion pero, cuando el plazo venció y todavía no hay
    resultado congelado, devuelve 'sin_resolver' en vez de ir a Yahoo Finance.
    Así el loop de las 16 preguntas y el comparador no pegan a Yahoo en cada
    rerun (lo hace solo el botón 'Resolver predicciones vencidas')."""
    if pred.get("estado_resuelto"):
        return {
            "estado": pred["estado_resuelto"],
            "detalle": pred.get("detalle_resuelto") or "",
            "error_pp": float(pred["error_pp"]) if pred.get("error_pp") is not None else None,
            "congelado": True,
        }
    hecha = pd.Timestamp(pred["fecha_hecha"])
    objetivo = hecha + pd.Timedelta(days=int(pred["horizonte_dias"]))
    if pd.Timestamp.now() < objetivo:
        r = _verificar_prediccion(pred, None)  # "pendiente"
        r["congelado"] = False
        return r
    return {
        "estado": "sin_resolver", "error_pp": None, "congelado": False,
        "detalle": (f"venció el {objetivo.strftime('%Y-%m-%d')} — pulsa "
                    "«🔄 Resolver predicciones vencidas» para compararla contra Yahoo Finance"),
    }


def _dtd_resolver_vencidas(tickers) -> tuple[int, int]:
    """Resuelve (contra Yahoo Finance, una vez, congelando en la BD) todas las
    predicciones vencidas y sin resolver de los `tickers` dados. Es el ÚNICO
    punto del módulo que llama a Yahoo para verificar predicciones, y solo
    corre bajo su botón. Devuelve (n_resueltas, n_sin_datos)."""
    tks = sorted({(t or "").strip() for t in tickers if t and t.strip()})
    if not tks:
        return 0, 0
    _frames = []
    for _tk in tks:
        try:
            _frames.append(pd.read_sql(
                text(
                    "SELECT id, ticker, pregunta_id, texto, tipo, valor_objetivo, horizonte_dias, "
                    "precio_base, fecha_hecha, estado_resuelto, detalle_resuelto, error_pp "
                    "FROM defensa_topdown_predicciones WHERE ticker = :tk"
                ),
                engine, params={"tk": _tk},
            ))
        except Exception:
            pass
    if not _frames:
        return 0, 0
    df = pd.concat(_frames, ignore_index=True)
    n_ok = n_fail = 0
    for _, _p in df.iterrows():
        if _p.get("estado_resuelto"):
            continue
        _row = _p.to_dict()
        _venc = pd.Timestamp(_row["fecha_hecha"]) + pd.Timedelta(days=int(_row["horizonte_dias"]))
        if pd.Timestamp.now() < _venc:
            continue
        _res = _resolver_prediccion(_row)  # hace la llamada a Yahoo + el UPDATE
        if _res["estado"] == "sin_datos":
            n_fail += 1
        else:
            n_ok += 1
    return n_ok, n_fail


def _defensa_topdown_borrador_sintesis(ticker: str, respuestas: list[dict], catalizadores: list[dict],
                                       predicciones: list[dict]):
    """Pide a Gemini un borrador del Resumen Ejecutivo para un ticker, usando
    ÚNICAMENTE lo que el usuario ya escribió (respuestas + catalizadores +
    predicciones). No debe agregar datos ni opiniones de mercado nuevas.
    Devuelve (texto, error)."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None, "No hay GEMINI_API_KEY configurada en este entorno."
    try:
        from google import genai
    except Exception as e:
        return None, f"No se pudo cargar el cliente de Gemini ({e})."

    bloques = []
    for r in respuestas:
        _dec = r.get("decision") or r.get("decision_valor")
        _nota = r.get("nota")
        _trozos = [x for x in (f"decisión: {_dec}" if _dec else None, f"nota: {_nota}" if _nota else None) if x]
        if _trozos:
            bloques.append(f"[{r['pregunta_id']}] " + " · ".join(_trozos))
    cat_txt = "\n".join(f"- {c['label']}: {c['valor']}" for c in catalizadores if c.get("valor"))
    pred_txt = "\n".join(
        f"- [{p['pregunta_id']}] {p.get('texto') or ''} (registrada {pd.Timestamp(p['fecha_hecha']).strftime('%Y-%m-%d')})"
        for p in predicciones
    )
    material = (
        f"TICKER: {ticker}\n\n"
        "DECISIONES DEL EQUIPO EN LAS 16 PREGUNTAS (solo lo que eligieron/anotaron):\n"
        + ("\n".join(bloques) if bloques else "(sin decisiones tomadas)")
        + "\n\nCALENDARIO DE CATALIZADORES:\n" + (cat_txt or "(vacío)")
        + "\n\nPREDICCIONES VERIFICABLES REGISTRADAS:\n" + (pred_txt or "(ninguna)")
    )
    prompt = (
        "Redacta un BORRADOR del Resumen Ejecutivo de una tesis de inversión para el ticker "
        "indicado, con esta estructura: tesis, dirección (largo/corto), horizonte, rentabilidad "
        "esperada y catalizadores. Usa ÚNICAMENTE la información que el equipo ya escribió abajo "
        "— NO agregues datos de mercado, cifras, ni opiniones nuevas que no estén en ese "
        "material; si algo falta, dilo explícitamente (\"el equipo aún no definió el horizonte\", "
        "etc.). No afirmes cuál es \"la mejor\" inversión ni des una recomendación. Máximo ~180 "
        "palabras.\n\n" + material
    )
    try:
        cliente = genai.Client(api_key=api_key)
        respuesta = cliente.models.generate_content(model=_MODELO_GEMINI_DEFENSA, contents=prompt)
        texto = getattr(respuesta, "text", None)
        if not texto or not texto.strip():
            return None, "Gemini no devolvió texto (posible filtro de seguridad). Reintenta."
        return texto.strip(), None
    except Exception as e:
        return None, f"No se pudo generar el borrador ({type(e).__name__}: {e})."


@st.cache_data(ttl=45, show_spinner=False)
def _dtd_datos_ticker(ticker: str, cache_version: int) -> dict:
    """Predicciones + último snapshot de respuestas de un ticker, en UNA sola
    ida a la BD. Cacheado (ttl 45 s): el loop de 16 preguntas y el comparador
    filtran en memoria en vez de hacer decenas de round-trips a Railway en
    CADA rerun del script (medido: ~14 s de esos round-trips por rerun con
    el módulo activo). `cache_version` es un contador en session_state que se
    incrementa al registrar una predicción o guardar el borrador, para que el
    dato nuevo aparezca de inmediato sin esperar a que venza el ttl."""
    tk = (ticker or "").strip()
    out = {"predicciones": pd.DataFrame(), "respuestas": pd.DataFrame()}
    if not tk:
        return out
    try:
        out["predicciones"] = pd.read_sql(
            text(
                "SELECT id, ticker, pregunta_id, texto, tipo, valor_objetivo, horizonte_dias, "
                "precio_base, fecha_hecha, estado_resuelto, detalle_resuelto, error_pp "
                "FROM defensa_topdown_predicciones WHERE ticker = :tk ORDER BY fecha_hecha DESC"
            ),
            engine, params={"tk": tk},
        )
    except Exception:
        pass
    try:
        out["respuestas"] = pd.read_sql(
            text(
                "SELECT pregunta_id, decision_valor, nota, fecha "
                "FROM defensa_topdown_respuestas WHERE ticker = :tk "
                "AND fecha = (SELECT MAX(fecha) FROM defensa_topdown_respuestas WHERE ticker = :tk)"
            ),
            engine, params={"tk": tk},
        )
    except Exception:
        pass
    return out


def _dtd_bump_cache():
    """Invalida la caché de _dtd_datos_ticker: se llama tras registrar una
    predicción o guardar las decisiones para que el cambio se vea sin esperar
    al ttl."""
    st.session_state["dtd_cache_version"] = st.session_state.get("dtd_cache_version", 0) + 1


def _dtd_slider_format(sufijo: str) -> str:
    """Format string de un st.slider numérico: "%d" + el sufijo, con los "%"
    literales del sufijo escapados a "%%" (el sufijo legible " %" quedaría como
    "%d %", y un "%" suelto seguido de espacio no es un placeholder válido en el
    formateador del front de Streamlit y rompe el widget en el navegador)."""
    return "%d" + sufijo.replace("%", "%%")


def _dtd_render_decision(pregunta: dict):
    """Renderiza el widget de decisión de una pregunta (según pregunta["decision"])
    y devuelve (valor_serializado, valor_raw). Serializado = string para
    radio/selectbox/slider simple, JSON para las compuestas (q7, q9, q13, q16)."""
    spec = pregunta["decision"]
    qid = pregunta["id"]
    if spec["tipo"] in ("selectbox", "radio"):
        fn = st.selectbox if spec["tipo"] == "selectbox" else st.radio
        v = fn(spec["label"], spec["opciones"], key=f"dtd_dec_{qid}")
        return v, v
    if spec["tipo"] == "slider":
        v = st.slider(spec["label"], spec["min"], spec["max"], spec.get("value", spec["min"]),
                      key=f"dtd_dec_{qid}", format=_dtd_slider_format(spec.get("sufijo", "")))
        return str(v), v
    if spec["tipo"] == "compuesto":
        out = {}
        for campo in spec["campos"]:
            k = f"dtd_dec_{qid}__{campo['clave']}"
            ct = campo["tipo"]
            if ct in ("radio", "selectbox"):
                f = st.selectbox if ct == "selectbox" else st.radio
                out[campo["clave"]] = f(
                    campo["label"], campo["opciones"], key=k,
                    horizontal=(ct == "radio" and len(campo["opciones"]) <= 4),
                )
            elif ct == "number":
                out[campo["clave"]] = st.number_input(
                    campo["label"], value=float(campo.get("value", 0.0)),
                    step=float(campo.get("step", 1.0)), key=k,
                )
            elif ct == "slider":
                out[campo["clave"]] = st.slider(
                    campo["label"], campo["min"], campo["max"], campo.get("value", campo["min"]),
                    key=k, format=_dtd_slider_format(campo.get("sufijo", "")),
                )
        return json.dumps(out, ensure_ascii=False), out
    return "", None


def _dtd_decision_legible(pregunta: dict, valor) -> str:
    """String legible de una decisión para el reto adversarial y el export."""
    if not valor:
        return "(sin decidir)"
    spec = pregunta["decision"]
    if spec["tipo"] == "compuesto":
        try:
            d = json.loads(valor)
        except Exception:
            return str(valor)
        partes = []
        for campo in spec["campos"]:
            v = d.get(campo["clave"])
            if v in (None, "", _SIN_DECIDIR):
                continue
            suf = campo.get("sufijo", "") if campo["tipo"] == "slider" else ""
            partes.append(f"{campo['label']}: {v}{suf}")
        return " · ".join(partes) or "(sin decidir)"
    if spec["tipo"] == "slider":
        return f"{valor}{spec.get('sufijo', '')}"
    return "(sin decidir)" if valor == _SIN_DECIDIR else str(valor)


def _dtd_decision_tomada(valor) -> bool:
    """True si la decisión no está en su estado por defecto (sin decidir / 0)."""
    if not valor:
        return False
    try:
        d = json.loads(valor)
        if isinstance(d, dict):
            for v in d.values():
                if isinstance(v, bool):
                    continue
                if isinstance(v, (int, float)) and v != 0:
                    return True
                if isinstance(v, str) and v not in ("", _SIN_DECIDIR):
                    return True
            return False
    except (ValueError, TypeError):
        pass
    return str(valor) not in ("", _SIN_DECIDIR, "0", "0.0")


def _dtd_decision_serializar(pregunta: dict) -> str:
    """Lee el valor actual del widget de decisión desde session_state y lo
    serializa (string simple, o JSON para las compuestas) para guardarlo."""
    spec = pregunta["decision"]
    qid = pregunta["id"]
    if spec["tipo"] == "compuesto":
        out = {c["clave"]: st.session_state.get(f"dtd_dec_{qid}__{c['clave']}") for c in spec["campos"]}
        return json.dumps(out, ensure_ascii=False, default=str)
    v = st.session_state.get(f"dtd_dec_{qid}")
    return "" if v is None else str(v)


def _dtd_reto_cruzado_decision(pregunta: dict, ticker: str, decision_legible: str, nota: str):
    """Reto adversarial de Gemini a partir de la DECISIÓN estructurada + la
    nota corta (ya no depende de párrafos largos). Devuelve (texto, error)."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None, "No hay GEMINI_API_KEY configurada en este entorno."
    try:
        from google import genai
    except Exception as e:
        return None, f"No se pudo cargar el cliente de Gemini ({e})."
    prompt = (
        "Actúas como el EQUIPO RIVAL en el seminario de defensa cruzada de una Tarea de "
        "Inversiones (análisis top-down). Tu objetivo NO es dar feedback ni decir si está "
        "\"bien\" o \"mal\": es encontrar los puntos débiles de esta decisión para hacerlos "
        "valer en voz alta y bajarle la nota al otro equipo.\n\n"
        f"Empresa analizada: {ticker.strip() or '(no especificada)'}\n\n"
        f"Pregunta de sensibilidad de mercado [{pregunta['capa']}] {pregunta['n']}. {pregunta['titulo']}\n"
        f"Escenario: {pregunta['escenario']}\n" + "\n".join(pregunta["partes"]) + "\n\n"
        f"Decisión del equipo: {decision_legible}\n"
        f"Nota del equipo: {nota.strip() or '(sin nota)'}\n\n"
        "Entrega 1 o 2 objeciones CONCRETAS: por qué esa decisión no se sostiene con lo que "
        "muestra la función Bloomberg citada, supuestos no justificados, contradicciones con "
        "otras capas del análisis, o un escenario en el que la decisión sale cara. Directo y "
        "adversarial, como en una defensa real. Máximo ~110 palabras. No propongas mejoras."
    )
    try:
        cliente = genai.Client(api_key=api_key)
        respuesta = cliente.models.generate_content(model=_MODELO_GEMINI_DEFENSA, contents=prompt)
        texto = getattr(respuesta, "text", None)
        if not texto or not texto.strip():
            return None, "Gemini no devolvió texto (posible filtro de seguridad). Reintenta."
        return texto.strip(), None
    except Exception as e:
        return None, f"No se pudo generar el reto ({type(e).__name__}: {e})."


# Orden de las secciones del export, según la "Estructura mínima del Informe"
# del PDF de la tarea.
_DTD_EXPORT_SECCIONES = [
    ("2. Análisis Macroeconómico", ["q1", "q2", "q3", "q4"]),
    ("3. Análisis Sectorial", ["q5", "q6", "q7", "q8"]),
    ("4. Análisis Fundamental", ["q9", "q10", "q11", "q12"]),
    ("5. Análisis Técnico", ["q13", "q14", "q15", "q16"]),
]


def _dtd_comparador(_series12m, _dtd_cv):
    """Comparador de decisión: 2-3 tickers candidatos lado a lado. Se llama dentro de un expander en render_defensa_topdown()."""
    st.caption(
        "Exploración PREVIA para elegir entre candidatos: no reemplaza el ticker "
        "oficial de arriba. Compara lado a lado la trayectoria de precio, las "
        "decisiones ya tomadas y las predicciones verificables de cada uno. "
        "El contexto macro es el mismo para todos, así que se muestra una sola vez."
    )

    _cmp_cols = st.columns(3)
    _cmp_tickers = [
        _cmp_cols[i].text_input(f"Candidato {i + 1}", key=f"dtd_cmp_{i + 1}", placeholder="ticker")
        for i in range(3)
    ]
    _cmp_tickers = [t.strip() for t in _cmp_tickers if t and t.strip()]

    if _cmp_tickers:
        with st.expander("Contexto macro (común a todos los candidatos)", expanded=False):
            if "vix" in _series12m:
                st.plotly_chart(_fig_defensa_topdown(_series12m["vix"], "VIX — 12 meses", "índice"), use_container_width=True)
            if "spread_2s10s" in _series12m:
                st.plotly_chart(_fig_defensa_topdown(_series12m["spread_2s10s"], "Spread 2s10s — 12 meses", "pp", linea_cero=True), use_container_width=True)
            if "recesion" in _series12m:
                st.plotly_chart(_fig_defensa_topdown(_series12m["recesion"], "Prob. recesión EEUU (Probit) — 8 trimestres", "%"), use_container_width=True)
            if not any(k in _series12m for k in ("vix", "spread_2s10s", "recesion")):
                st.caption("No hay series macro disponibles en este momento.")

        st.info(
            "**Este puntaje no decide por ustedes** — organiza lo que ya deberían estar "
            "verificando en Bloomberg antes de comprometerse con un ticker. Cada columna se "
            "puntúa por separado; no hay ranking automático entre candidatos."
        )

        # Ítems del mini-checklist de preparación (clave, etiqueta). El primero
        # se pre-marca solo si ese ticker ya tiene catalizadores registrados.
        _PREP_ITEMS = [
            ("cat", "Tiene catalizador con fecha en los próximos 6 meses"),
            ("fa", "FA con historial limpio (verificado en Bloomberg)"),
            ("anr", "Cobertura de analistas suficiente (ANR)"),
            ("omon", "Opciones listadas (OMON)"),
            ("si", "Dato de interés corto disponible (SI)"),
            ("dir", "Puedo argumentar una dirección clara (largo/corto)"),
        ]

        _cols = st.columns(len(_cmp_tickers))
        for _col, _tk in zip(_cols, _cmp_tickers):
            with _col:
                st.markdown(f"### {_tk}")
                _ksafe = re.sub(r"\W+", "_", _tk) or "x"
                _serie = _precio_yf_serie(_tk, meses=12)
                if _serie is None:
                    st.warning("Yahoo Finance no devolvió datos confiables para este ticker.")
                else:
                    st.plotly_chart(
                        _fig_defensa_topdown(_serie, "Precio — 12 meses (Yahoo Finance)", "precio"),
                        use_container_width=True,
                    )

                # UNA lectura cacheada por candidato (predicciones + respuestas),
                # misma que el ticker oficial — nada de queries por columna en
                # cada rerun.
                _dc = _dtd_datos_ticker(_tk, _dtd_cv)
                _dfr = _dc["respuestas"]
                _dfp = _dc["predicciones"]

                # --- Mini-checklist de preparación (recálculo en vivo, sin botón) ---
                _cat_premarca = (
                    not _dfr.empty
                    and _dfr[
                        _dfr["pregunta_id"].isin(("cat_1", "cat_2", "cat_3", "cat_4"))
                        & _dfr["nota"].astype("string").str.strip().fillna("").ne("")
                    ].shape[0] > 0
                )

                _prep_val = {}
                for _pk, _plabel in _PREP_ITEMS:
                    _prep_val[_pk] = st.checkbox(
                        _plabel,
                        value=(_cat_premarca if _pk == "cat" else False),
                        key=f"dtd_prep_{_ksafe}_{_pk}",
                    )
                if _cat_premarca:
                    st.caption(
                        f"☑ 1er ítem pre-marcado: hay catalizadores registrados para **{_tk}** — "
                        "verifica que la fecha caiga dentro de 6 meses."
                    )
                if _prep_val["dir"]:
                    st.text_input(
                        "¿Por qué? (opcional)", key=f"dtd_prep_{_ksafe}_dir_txt",
                        placeholder="largo/corto y el motivo en una línea",
                    )
                st.metric("Puntaje de preparación", f"{sum(1 for _v in _prep_val.values() if _v)}/6")

                _qids = {p["id"] for p in PREGUNTAS_DEFENSA_TOPDOWN}
                _tomadas = sum(
                    1 for _, _row in _dfr.iterrows()
                    if _row['pregunta_id'] in _qids
                    and _dtd_decision_tomada(_row.get('decision_valor'))
                )
                st.markdown(f"**Decisiones tomadas:** {_tomadas}/16")
                if not _dfr.empty:
                    with st.expander("ver decisiones"):
                        st.dataframe(_dfr, hide_index=True, use_container_width=True)

                if _dfp.empty:
                    st.markdown("**Predicciones:** ninguna registrada.")
                else:
                    _lineas = []
                    for _, _p in _dfp.iterrows():
                        _res = _dtd_pred_estado_sin_yahoo(_p.to_dict())
                        _icono = _DTD_ICONO_PRED[_res["estado"]]
                        _lineas.append(f"{_icono} {_p['texto'] or _p['tipo']} — {_res['detalle']}")
                    st.markdown("**Predicciones:**\n\n" + "\n\n".join(_lineas))

        if st.button("🧭 Borrador de síntesis", key="dtd_cmp_sintesis"):
            _q_by_id = {p["id"]: p for p in PREGUNTAS_DEFENSA_TOPDOWN}
            for _tk in _cmp_tickers:
                try:
                    _r = pd.read_sql(
                        text(
                            "SELECT pregunta_id, decision_valor, nota "
                            "FROM defensa_topdown_respuestas WHERE ticker = :tk "
                            "AND fecha = (SELECT MAX(fecha) FROM defensa_topdown_respuestas WHERE ticker = :tk) "
                            "ORDER BY pregunta_id"
                        ),
                        engine, params={"tk": _tk},
                    )
                except Exception:
                    _r = pd.DataFrame()
                _qids = {p["id"] for p in PREGUNTAS_DEFENSA_TOPDOWN}
                _cids = {c[0] for c in DEFENSA_TOPDOWN_CATALIZADORES}
                _cat_label = dict(DEFENSA_TOPDOWN_CATALIZADORES)
                _resp = [
                    {"pregunta_id": row["pregunta_id"],
                     "decision": _dtd_decision_legible(_q_by_id[row["pregunta_id"]], row["decision_valor"]),
                     "nota": row["nota"]}
                    for _, row in _r.iterrows() if row["pregunta_id"] in _qids
                ]
                _cat = [
                    {"label": _cat_label[row["pregunta_id"]], "valor": row["nota"]}
                    for _, row in _r.iterrows() if row["pregunta_id"] in _cids and row["nota"]
                ]
                try:
                    _pr = pd.read_sql(
                        text("SELECT pregunta_id, texto, fecha_hecha FROM defensa_topdown_predicciones WHERE ticker = :tk"),
                        engine, params={"tk": _tk},
                    )
                    _preds = [row.to_dict() for _, row in _pr.iterrows()]
                except Exception:
                    _preds = []
                with st.spinner(f"Redactando borrador para {_tk}…"):
                    _txt, _err = _defensa_topdown_borrador_sintesis(_tk, _resp, _cat, _preds)
                st.markdown(f"#### Borrador — {_tk}")
                if _err:
                    st.error(_err)
                else:
                    st.info(
                        "📝 **Borrador para que el equipo edite y decida — no es una "
                        "recomendación de inversión.** Redactado solo con lo que el equipo "
                        "ya ingresó; no compara ni dice cuál candidato es \"el mejor\"."
                    )
                    st.markdown(_txt)


def _dtd_calculadoras(_datos_reales):
    """Las 3 calculadoras dinámicas. Se llama dentro de un expander."""
    with st.container(border=True):
        st.markdown("#### Calculadora 1 — Costo de capital unificado")
        st.caption("Preguntas 2, 3, 4, 8, 11 y 12. Mueve los sliders: recalcula en vivo.")
        _rf_def = 4.0
        try:
            _u10 = _datos_reales.get("spread_2s10s", {}).get("ust10")
            if _u10:
                _rf_def = round(float(_u10), 2)
        except Exception:
            pass
        _b1, _b2, _b3, _b4 = st.columns(4)
        _rf = _b1.number_input("Rf actual (%)", value=_rf_def, step=0.1, key="dtd_cc_rf",
                               help="Precargado con el UST 10Y real del dashboard cuando está disponible.")
        _beta = _b2.number_input("Beta de la empresa", value=1.10, step=0.05, key="dtd_cc_beta")
        _erp = _b3.number_input("ERP base (%)", value=4.5, step=0.1, key="dtd_cc_erp")
        _spread = _b4.number_input("Spread de crédito actual (%)", value=1.5, step=0.1, key="dtd_cc_spread")
        _b5, _b6, _b7, _b8 = st.columns(4)
        _wd = _b5.number_input("Peso deuda D/(D+E)", value=0.35, min_value=0.0, max_value=1.0, step=0.05, key="dtd_cc_wd")
        _tax = _b6.number_input("Tasa de impuesto (%)", value=21.0, step=1.0, key="dtd_cc_tax")
        _flujo = _b7.number_input("Flujo / valor base", value=100.0, step=1.0, key="dtd_cc_flujo")
        _g = _b8.number_input("Crecimiento terminal g (%)", value=2.5, step=0.1, key="dtd_cc_g")

        _s1, _s2 = st.columns(2)
        _sh_erp = _s1.slider("Shock de ERP (pp) — pregunta 3", -3.0, 5.0, 0.0, 0.1, key="dtd_cc_sh_erp")
        _sh_rf = _s2.slider("Shock a Rf vía Fed Funds/WIRP (pp) — pregunta 4", -2.0, 3.0, 0.0, 0.05, key="dtd_cc_sh_rf")
        _s3, _s4 = st.columns(2)
        _sh_spread = _s3.slider("Shock al spread de crédito (pp) — preguntas 8 y 11", -1.0, 4.0, 0.0, 0.05, key="dtd_cc_sh_spread")
        _sh_wacc = _s4.slider("Shock directo al WACC (pp) — pregunta 12", -3.0, 5.0, 0.0, 0.1, key="dtd_cc_sh_wacc")
        st.caption(
            "Pregunta 11 (Moody's *review for downgrade*): un escalón de rating suele valer "
            "~50-100 pb de spread — modelalo moviendo el slider de spread, no como un input aparte."
        )

        _ke = (_rf + _sh_rf) + _beta * (_erp + _sh_erp)
        _kd_pre = (_rf + _sh_rf) + (_spread + _sh_spread)
        _kd_post = _kd_pre * (1 - _tax / 100)
        _wacc = (1 - _wd) * _ke + _wd * _kd_post + _sh_wacc

        _m1, _m2, _m3, _m4 = st.columns(4)
        _m1.metric("Costo de equity (CAPM)", f"{fmt_cl(_ke, '.2f')} %")
        _m2.metric("Costo de deuda (después de imp.)", f"{fmt_cl(_kd_post, '.2f')} %")
        _m3.metric("WACC ponderado", f"{fmt_cl(_wacc, '.2f')} %")
        _valor = None
        if _wacc <= _g:
            _m4.metric("Valor implícito", "—")
            st.warning(
                f"WACC ({fmt_cl(_wacc, '.2f')} %) ≤ g ({fmt_cl(_g, '.2f')} %): el modelo de crecimiento perpetuo "
                "no aplica (denominador ≤ 0). Baja el shock o revisa g."
            )
        else:
            _valor = _flujo * (1 + _g / 100) / ((_wacc - _g) / 100)
            _m4.metric("Valor implícito (crec. perpetuo)", f"{fmt_cl(_valor, ',.1f')}")

        _xs = np.linspace(_g + 0.25, max(_wacc + 4, 20.0), 160)
        _ys = _flujo * (1 + _g / 100) / ((_xs - _g) / 100)
        _figcc = px.line(x=_xs, y=_ys, labels={"x": "WACC (%)", "y": "Valor implícito"})
        _figcc.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=10), showlegend=False)
        if _valor is not None:
            _figcc.add_scatter(x=[_wacc], y=[_valor], mode="markers",
                               marker=dict(size=12, color="crimson"), name="actual")
        st.plotly_chart(_figcc, use_container_width=True)

    with st.container(border=True):
        st.markdown("#### Calculadora 2 — PEG / sostenibilidad de la prima")
        st.caption("Pregunta 9. Recalcula en vivo.")
        _p1, _p2, _p3 = st.columns(3)
        _pe_emp = _p1.number_input("P/E de la empresa", value=14.0, step=0.5, key="dtd_peg_pe")
        _pe_sec = _p2.number_input("P/E del sector", value=11.0, step=0.5, key="dtd_peg_pesec")
        _g_eps0 = _p3.number_input("Crecimiento de EPS (%)", value=12.0, step=0.5, key="dtd_peg_g")
        _g_eps = st.slider("Ajustar el supuesto de crecimiento de EPS (%) — testea la revisión de consenso de +12 %",
                           0.0, 40.0, float(_g_eps0), 0.5, key="dtd_peg_slider")
        _peg = _pe_emp / _g_eps if _g_eps > 0 else None
        _prima = (_pe_emp / _pe_sec - 1) * 100 if _pe_sec else None
        _pq1, _pq2 = st.columns(2)
        _pq1.metric("PEG resultante", f"{fmt_cl(_peg, '.2f')}" if _peg is not None else "—")
        if _prima is not None:
            _pq2.metric("Prima de P/E vs. sector", f"{fmt_cl(_prima, '+.0f')} %")
        st.caption(
            "PEG < 1 es una **heurística común, no una regla absoluta**, para juzgar si una prima "
            "de valoración está justificada por el crecimiento esperado. Mueve el slider para ver "
            "a qué crecimiento de EPS el PEG cruza 1."
        )

    with st.container(border=True):
        st.markdown("#### Calculadora 3 — Sensibilidad de márgenes (cadena de suministro)")
        st.caption("Pregunta 10. Recalcula en vivo.")
        _r1, _r2, _r3 = st.columns(3)
        _margen0 = _r1.number_input("Margen EBIT actual (%)", value=18.0, step=0.5, key="dtd_mg_margen")
        _exp = _r2.number_input("% de costos expuesto al país en tensión", value=30.0,
                                min_value=0.0, max_value=100.0, step=1.0, key="dtd_mg_exp")
        _ebit0 = _r3.number_input("EBIT actual", value=100.0, step=1.0, key="dtd_mg_ebit")
        _sobre = st.slider("% de sobrecosto sobre los insumos expuestos (escenarios del enunciado: 0 % y 15 %)",
                           0.0, 30.0, 0.0, 1.0, key="dtd_mg_slider")
        if _margen0 > 0:
            _ventas = _ebit0 / (_margen0 / 100)
            _costos = _ventas - _ebit0
            _costos_exp = _costos * _exp / 100
            _delta = _costos_exp * _sobre / 100
            _ebit_new = _ebit0 - _delta
            _margen_new = _ebit_new / _ventas * 100
            _cambio = (_ebit_new / _ebit0 - 1) * 100 if _ebit0 else 0.0
            _g1, _g2, _g3 = st.columns(3)
            _g1.metric("Nuevo margen EBIT", f"{fmt_cl(_margen_new, '.1f')} %", f"{fmt_cl(_margen_new - _margen0, '+.1f')} pp")
            _g2.metric("Nuevo EBIT", f"{fmt_cl(_ebit_new, ',.1f')}", f"{fmt_cl(-_delta, '+,.1f')}")
            _g3.metric("Cambio en EBIT", f"{fmt_cl(_cambio, '+.1f')} %")
            _xs3 = np.linspace(0, 30, 61)
            _margen_curve = (_ebit0 - _costos_exp * _xs3 / 100) / _ventas * 100
            _figmg = px.line(x=_xs3, y=_margen_curve, labels={"x": "% de sobrecosto", "y": "Margen EBIT (%)"})
            _figmg.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=10), showlegend=False)
            for _xv in (0, 15):
                _figmg.add_vline(x=_xv, line_dash="dot", line_color="gray")
            _figmg.add_scatter(x=[_sobre], y=[_margen_new], mode="markers",
                               marker=dict(size=12, color="crimson"), name="actual")
            st.plotly_chart(_figmg, use_container_width=True)
        else:
            st.info("Ingresa un margen EBIT > 0 para calcular.")


def render_defensa_topdown():
    """Módulo Defensa Top-Down: las 16 preguntas de sensibilidad de mercado
    de la Tarea de Inversiones (FEN U. de Chile) como widgets de DECISIÓN
    (radio / selectbox / number_input / slider) + una nota corta opcional por
    pregunta — ya no son 3 campos de texto largo. Vive en su propia pestaña
    de nivel superior (sin botón de carga).

    Orden por defecto: ticker (siempre visible) -> calendario de catalizadores
    (visible) -> comparador de decisión (expander) -> las 4 capas, cada una en
    un expander cerrado -> calculadoras (expander) -> guardar / exportar.

    Costo por rerun: las lecturas a la BD van por _dtd_datos_ticker(),
    cacheado. MEJORA FUTURA OPCIONAL: @st.fragment aislaría las interacciones
    INTERNAS (sliders, checkboxes) del rerun de las otras pestañas — NO el
    caso cross-tab (un rerun completo re-ejecuta los fragments igual)."""
    dtd_ticker = st.text_input(
        "¿Qué empresa/ticker eligió tu equipo?",
        key="dtd_ticker",
        placeholder="ej. NVO US Equity, AZN LN Equity, RHHBY ...",
    )

    # Recuperar el último snapshot guardado (una sola vez por sesión) y volcarlo
    # a session_state ANTES de instanciar los widgets.
    if "dtd_borrador_cargado" not in st.session_state:
        try:
            _df_prev = pd.read_sql(
                text(
                    "SELECT pregunta_id, ticker, decision_valor, nota "
                    "FROM defensa_topdown_respuestas "
                    "WHERE fecha = (SELECT MAX(fecha) FROM defensa_topdown_respuestas)"
                ),
                engine,
            )
            _spec_by_id = {p["id"]: p["decision"] for p in PREGUNTAS_DEFENSA_TOPDOWN}
            for _, _r in _df_prev.iterrows():
                _qid = _r["pregunta_id"]
                _nk = f"dtd_nota_{_qid}"
                if _nk not in st.session_state and pd.notna(_r["nota"]):
                    st.session_state[_nk] = _r["nota"]
                _dv = _r["decision_valor"]
                if _qid not in _spec_by_id or pd.isna(_dv):
                    continue
                _spec = _spec_by_id[_qid]
                if _spec["tipo"] == "compuesto":
                    try:
                        _d = json.loads(_dv)
                    except Exception:
                        _d = {}
                    for _campo in _spec["campos"]:
                        _k = f"dtd_dec_{_qid}__{_campo['clave']}"
                        if _k in st.session_state or _campo["clave"] not in _d:
                            continue
                        _v = _d[_campo["clave"]]
                        if _campo["tipo"] == "number":
                            try:
                                _v = float(_v)
                            except Exception:
                                _v = 0.0
                        elif _campo["tipo"] == "slider":
                            try:
                                _v = int(float(_v))
                            except Exception:
                                _v = _campo.get("value", _campo["min"])
                        st.session_state[_k] = _v
                else:
                    _k = f"dtd_dec_{_qid}"
                    if _k in st.session_state:
                        continue
                    if _spec["tipo"] == "slider":
                        try:
                            st.session_state[_k] = int(float(_dv))
                        except Exception:
                            st.session_state[_k] = _spec.get("value", _spec["min"])
                    else:
                        st.session_state[_k] = _dv
            if not _df_prev.empty and "dtd_ticker" not in st.session_state:
                _tk = _df_prev.iloc[0]["ticker"]
                if pd.notna(_tk):
                    st.session_state["dtd_ticker"] = _tk
        except Exception:
            pass  # tabla aún no migrada en esta BD: se trabaja sin snapshot previo
        st.session_state["dtd_borrador_cargado"] = True

    # Mini-gate del único camino que pega a Yahoo Finance automáticamente: la
    # verificación de predicciones vencidas. En cada rerun el módulo solo
    # MUESTRA el estado (sin red); comparar contra Yahoo y congelar el
    # resultado se hace acá, bajo demanda, para que un Yahoo lento no cuelgue
    # la pestaña (que ahora es de nivel superior y corre en cada rerun).
    _dtd_tks_pred = [dtd_ticker] + [st.session_state.get(f"dtd_cmp_{_i}") for _i in (1, 2, 3)]
    if any((_t or "").strip() for _t in _dtd_tks_pred):
        if st.button("🔄 Resolver predicciones vencidas", key="dtd_resolver_vencidas"):
            with st.spinner("Comparando contra Yahoo Finance…"):
                _n_ok, _n_fail = _dtd_resolver_vencidas(_dtd_tks_pred)
            _dtd_bump_cache()
            if _n_ok or _n_fail:
                _msg = f"{_n_ok} predicción(es) resuelta(s) y congelada(s)."
                if _n_fail:
                    _msg += f" {_n_fail} sin datos de Yahoo Finance ahora — reintenta más tarde."
                st.success(_msg)
            else:
                st.info("No hay predicciones vencidas pendientes de resolver.")

    with st.container(border=True):
        st.markdown("**📅 Calendario de catalizadores**")
        st.caption(
            "Específico de farmacéuticas: los catalizadores son eventos discretos con "
            "fecha (patente, decisión regulatoria, readout de fase 3). Los llenas tú "
            "investigando — el sistema no los autocompleta."
        )
        for _cid, _label in DEFENSA_TOPDOWN_CATALIZADORES:
            st.text_area(_label, key=f"dtd_nota_{_cid}", height=70)
        st.info(
            "Esto alimenta directo el criterio de **'Originalidad / Catalizadores' "
            "(10% de la nota)** — sé lo más específico posible."
        )

    _datos_reales = _defensa_topdown_datos_reales()
    _series12m = _defensa_topdown_series_12m(_hoy_normalizado())
    _dtd_cv = st.session_state.get("dtd_cache_version", 0)

    with st.expander("⚖️ ¿Aún no decidiste el ticker? — Comparador de decisión", expanded=False):
        _dtd_comparador(_series12m, _dtd_cv)

    def _dtd_referencia_macro(qid):
        """Trayectoria de 12 meses (no un número congelado) para las
        preguntas MACRO que tienen dato real. Devuelve True si dibujó algo."""
        if qid == "q1":
            dibujo = False
            if "vix" in _series12m:
                st.plotly_chart(
                    _fig_defensa_topdown(_series12m["vix"], "VIX — últimos 12 meses (Yahoo Finance)", "índice"),
                    use_container_width=True,
                )
                dibujo = True
            if "recesion" in _series12m:
                st.plotly_chart(
                    _fig_defensa_topdown(_series12m["recesion"], "Probabilidad de recesión EEUU (Probit extendido) — últimos 8 trimestres", "%"),
                    use_container_width=True,
                )
                dibujo = True
            if dibujo:
                st.caption(
                    "El dashboard no tiene el output gap mundial de IFMO; estas son sus "
                    "referencias de ciclo/estrés. Trayectoria, no una foto de un día."
                )
            return dibujo
        if qid == "q2" and "spread_2s10s" in _series12m:
            st.plotly_chart(
                _fig_defensa_topdown(_series12m["spread_2s10s"], "Spread 2s10s (UST10Y − UST2Y) — últimos 12 meses", "pp", linea_cero=True),
                use_container_width=True,
            )
            st.caption("Bajo cero = curva invertida. El escenario del enunciado plantea −40 pb adicionales en 2–10 años.")
            return True
        if qid == "q4" and "fed_funds" in _series12m:
            st.plotly_chart(
                _fig_defensa_topdown(_series12m["fed_funds"], "Effective Federal Funds Rate — últimos 12 meses", "%"),
                use_container_width=True,
            )
            st.caption(
                "El dashboard NO tiene la trayectoria implícita de futuros (WIRP / FF1 Comdty) — "
                "para los +75 pb descontados a 6 meses ve a Bloomberg."
            )
            return True
        return False

    _enlace_calc = {
        "q2": "🧮 No tiene slider propio: la curva invertida pasa por el **costo de "
              "financiamiento** (mismo mecanismo de las preguntas 3/4/8). Explóralo en la "
              "**Calculadora 1 — Costo de capital** (expander más abajo).",
        "q3": "🧮 Cuantifícalo con el slider **Shock de ERP** de la Calculadora 1 (abajo).",
        "q4": "🧮 Cuantifícalo con el slider **Shock a Rf (Fed Funds/WIRP)** de la Calculadora 1 (abajo).",
        "q8": "🧮 Cuantifícalo con el slider **Shock al spread de crédito** de la Calculadora 1 (abajo).",
        "q9": "🧮 Testea si la prima se sostiene con la **Calculadora 2 — PEG** (abajo).",
        "q10": "🧮 Corre los escenarios 0 % / 15 % de sobrecosto con la **Calculadora 3 — Márgenes** (abajo).",
        "q11": "🧮 Modela el downgrade como un salto del slider **Shock al spread** de la Calculadora 1 (abajo).",
        "q12": "🧮 Usa el slider **Shock directo al WACC** de la Calculadora 1 (abajo).",
    }

    for _capa in ("MACRO", "SECTORIAL", "FUNDAMENTAL", "TÉCNICO"):
        with st.expander(f"Capa {_capa}", expanded=False):
            for _pregunta in [p for p in PREGUNTAS_DEFENSA_TOPDOWN if p["capa"] == _capa]:
                with st.container(border=True):
                    st.markdown(f"**{_pregunta['n']}. [{_pregunta['capa']}] {_pregunta['titulo']}**")
                    st.markdown(f"_{_pregunta['escenario']}_")
                    for _parte in _pregunta["partes"]:
                        st.markdown(_parte)
                    _fn = _pregunta["funciones"] or "el enunciado no cita una función específica"
                    st.caption(f"📟 Función Bloomberg: **{_fn}**")
                    if _pregunta["id"] in _enlace_calc:
                        st.caption(_enlace_calc[_pregunta["id"]])

                    if not _dtd_referencia_macro(_pregunta["id"]):
                        if _pregunta["capa"] == "MACRO":
                            _aviso = (
                                "El dashboard no tiene expectativas de inflación de EE.UU./Eurozona "
                                "(ECFC). El diferencial BCP − BCU que sí calcula es de Chile, "
                                "otro mercado — no la uses acá. Ve a Bloomberg ECFC e IMAP."
                            )
                        elif _pregunta["capa"] == "TÉCNICO":
                            _aviso = (
                                f"Ve a la terminal Bloomberg, corre **{_pregunta['funciones']}**, y "
                                "anota lo que encuentres — el dashboard no tiene datos técnicos de un "
                                "papel puntual."
                            )
                        else:  # SECTORIAL / FUNDAMENTAL
                            _fnb = _pregunta["funciones"] or "IMAP / GRR / datos de fund flows"
                            _aviso = (
                                "El dashboard no tiene un indicador para esto: no hay datos de sector "
                                "salud/farma global, y los archivos de VaR/Beta que existen son de "
                                "acciones chilenas del IPSA (Aguas Andinas, SQM, CCU). Ve a Bloomberg "
                                f"(**{_fnb}**) y anótalo abajo."
                            )
                        st.info(f"📟 {_aviso}")

                    st.markdown("**Tu decisión:**")
                    _dec_ser, _dec_raw = _dtd_render_decision(_pregunta)
                    _nota = st.text_input(
                        "Nota rápida (1-2 líneas)", key=f"dtd_nota_{_pregunta['id']}",
                        placeholder="opcional — el porqué en una línea",
                    )

                    _pred_all = _dtd_datos_ticker(dtd_ticker, _dtd_cv)["predicciones"]
                    with st.expander("🎯 Predicción verificable (opcional)"):
                        st.caption(
                            "Una afirmación falsable con plazo. Al vencer, se compara UNA sola vez "
                            "contra el precio del ticker EN la fecha objetivo (histórico de Yahoo "
                            "Finance, no el de hoy) y el resultado queda congelado. Veredicto de "
                            "calibración: ✅ dentro de ±3 pp · 🟡 dirección correcta, magnitud lejos · "
                            "❌ dirección equivocada."
                        )
                        _pc1, _pc2, _pc3 = st.columns([2, 1, 1])
                        _pred_texto = _pc1.text_input("Predicción", key=f"dtd_{_pregunta['id']}_pred_txt",
                                                      placeholder="ej. +5% en 3 semanas / target 120")
                        _pred_tipo = _pc2.selectbox("Tipo", ["% de variación", "precio objetivo"],
                                                    key=f"dtd_{_pregunta['id']}_pred_tipo")
                        _pred_valor = _pc3.number_input("Valor", value=0.0, step=0.5,
                                                        key=f"dtd_{_pregunta['id']}_pred_val")
                        _pred_horiz = st.number_input("Horizonte (días)", min_value=1, value=21, step=1,
                                                      key=f"dtd_{_pregunta['id']}_pred_dias")
                        if st.button("Registrar predicción", key=f"dtd_{_pregunta['id']}_pred_btn"):
                            _tk = (dtd_ticker or "").strip()
                            if not _tk:
                                st.warning("Primero indica el ticker de tu equipo arriba.")
                            elif _pred_valor == 0.0:
                                st.warning("El valor de la predicción no puede ser 0.")
                            else:
                                _pb = _precio_yf_actual(_tk)
                                if _pb is None:
                                    st.warning(
                                        f"Yahoo Finance no devolvió un precio confiable para «{_tk}». "
                                        "Se registra igual, pero sin precio base no se podrá verificar un % de variación."
                                    )
                                try:
                                    with engine.begin() as _conn:
                                        _conn.execute(
                                            text(
                                                "INSERT INTO defensa_topdown_predicciones "
                                                "(pregunta_id, ticker, texto, tipo, valor_objetivo, horizonte_dias, precio_base, fecha_hecha) "
                                                "VALUES (:pregunta_id, :ticker, :texto, :tipo, :valor_objetivo, :horizonte_dias, :precio_base, :fecha_hecha)"
                                            ),
                                            {
                                                "pregunta_id": _pregunta["id"], "ticker": _tk,
                                                "texto": _pred_texto or None,
                                                "tipo": "pct" if _pred_tipo == "% de variación" else "target",
                                                "valor_objetivo": float(_pred_valor),
                                                "horizonte_dias": int(_pred_horiz),
                                                "precio_base": _pb[0] if _pb else None,
                                                "fecha_hecha": datetime.now(),
                                            },
                                        )
                                    _dtd_bump_cache()
                                    _pred_all = _dtd_datos_ticker(dtd_ticker, st.session_state["dtd_cache_version"])["predicciones"]
                                    st.success("Predicción registrada.")
                                except Exception as e:
                                    st.error(f"No se pudo registrar (¿falta correr scripts/crear_tabla_defensa_topdown.py?): {e}")

                        _dfp = (
                            _pred_all[_pred_all["pregunta_id"] == _pregunta["id"]]
                            if not _pred_all.empty else pd.DataFrame()
                        )
                        for _, _p in _dfp.iterrows():
                            _res = _dtd_pred_estado_sin_yahoo(_p.to_dict())
                            _icono = _DTD_ICONO_PRED[_res["estado"]]
                            _sello = " · resultado congelado" if _res.get("congelado") else ""
                            st.markdown(
                                f"{_icono} **{_p['texto'] or _p['tipo']}** "
                                f"(registrada {pd.Timestamp(_p['fecha_hecha']).strftime('%Y-%m-%d')}) — "
                                f"{_res['detalle']}{_sello}"
                            )

                    if st.button("🥊 Reto de la defensa cruzada", key=f"dtd_{_pregunta['id']}_reto"):
                        _dec_leg = _dtd_decision_legible(_pregunta, _dec_ser)
                        if _dec_leg == "(sin decidir)" and not (_nota or "").strip():
                            st.warning("Toma una decisión (o deja una nota) antes de pedir el reto.")
                        else:
                            with st.spinner("El equipo rival está buscando huecos en tu decisión…"):
                                _txt, _err = _dtd_reto_cruzado_decision(_pregunta, dtd_ticker, _dec_leg, _nota)
                            if _err:
                                st.session_state.pop(f"dtd_{_pregunta['id']}_reto_txt", None)
                                st.error(_err)
                            else:
                                st.session_state[f"dtd_{_pregunta['id']}_reto_txt"] = _txt
                    _reto_txt = st.session_state.get(f"dtd_{_pregunta['id']}_reto_txt")
                    if _reto_txt:
                        st.markdown("**🥊 Objeciones del equipo rival:**")
                        st.markdown(_reto_txt)

    with st.expander("🧮 Calculadoras dinámicas — costo de capital · PEG · márgenes", expanded=False):
        st.caption(
            "Cubren las preguntas con una fórmula real detrás (2, 3, 4, 8, 9, 10, 11, 12). "
            "Las sectoriales 5-7 y las técnicas 13-16 se quedan narrativas a propósito."
        )
        _dtd_calculadoras(_datos_reales)

    _cta1, _cta2 = st.columns(2)
    if _cta1.button("💾 Guardar decisiones", key="dtd_guardar", type="primary"):
        try:
            _ahora = datetime.now()
            _filas = []
            for _pregunta in PREGUNTAS_DEFENSA_TOPDOWN:
                _filas.append({
                    "pregunta_id": _pregunta["id"],
                    "ticker": (dtd_ticker or "").strip() or None,
                    "decision_valor": _dtd_decision_serializar(_pregunta) or None,
                    "nota": st.session_state.get(f"dtd_nota_{_pregunta['id']}") or None,
                    "fecha": _ahora,
                })
            for _cid, _label in DEFENSA_TOPDOWN_CATALIZADORES:
                _filas.append({
                    "pregunta_id": _cid,
                    "ticker": (dtd_ticker or "").strip() or None,
                    "decision_valor": None,
                    "nota": st.session_state.get(f"dtd_nota_{_cid}") or None,
                    "fecha": _ahora,
                })
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO defensa_topdown_respuestas "
                        "(pregunta_id, ticker, decision_valor, nota, fecha) "
                        "VALUES (:pregunta_id, :ticker, :decision_valor, :nota, :fecha)"
                    ),
                    _filas,
                )
            _dtd_bump_cache()
            st.success(f"Decisiones guardadas ({_ahora.strftime('%Y-%m-%d %H:%M')}).")
        except Exception as e:
            st.error(f"No se pudo guardar (¿falta correr scripts/crear_tabla_defensa_topdown.py?): {e}")

    # ---- Exportar resumen de decisiones ----
    _tk_txt = (dtd_ticker or "").strip()
    _q_by_id = {p["id"]: p for p in PREGUNTAS_DEFENSA_TOPDOWN}
    _cat_label = dict(DEFENSA_TOPDOWN_CATALIZADORES)
    _rows = [{"Sección": "1. Resumen Ejecutivo", "Ítem": "Ticker del equipo",
              "Decisión / valor clave": _tk_txt or "(sin definir)", "Nota rápida": ""}]
    for _cid, _clabel in DEFENSA_TOPDOWN_CATALIZADORES:
        _rows.append({"Sección": "1. Resumen Ejecutivo", "Ítem": _clabel,
                      "Decisión / valor clave": st.session_state.get(f"dtd_nota_{_cid}") or "", "Nota rápida": ""})
    for _sec, _qids in _DTD_EXPORT_SECCIONES:
        for _qid in _qids:
            _p = _q_by_id[_qid]
            _rows.append({
                "Sección": _sec,
                "Ítem": f"{_p['n']}. {_p['titulo']}",
                "Decisión / valor clave": _dtd_decision_legible(_p, _dtd_decision_serializar(_p)),
                "Nota rápida": st.session_state.get(f"dtd_nota_{_qid}") or "",
            })
    _rows.append({"Sección": "6. Estrategia y Gestión de Riesgo", "Ítem": "Entry / Stop-loss (Q9)",
                  "Decisión / valor clave": _dtd_decision_legible(_q_by_id["q9"], _dtd_decision_serializar(_q_by_id["q9"])),
                  "Nota rápida": st.session_state.get("dtd_nota_q9") or ""})
    _rows.append({"Sección": "6. Estrategia y Gestión de Riesgo", "Ítem": "Take-profit / Trailing stop (Q13)",
                  "Decisión / valor clave": _dtd_decision_legible(_q_by_id["q13"], _dtd_decision_serializar(_q_by_id["q13"])),
                  "Nota rápida": st.session_state.get("dtd_nota_q13") or ""})
    _rows.append({"Sección": "7. Conclusión", "Ítem": "— a redactar por el equipo en Word —",
                  "Decisión / valor clave": "", "Nota rápida": ""})
    _df_export = pd.DataFrame(_rows, columns=["Sección", "Ítem", "Decisión / valor clave", "Nota rápida"])

    with st.expander("📋 Exportar resumen de decisiones", expanded=False):
        st.caption(
            "El esqueleto que llevas a Word, en el orden de la Estructura mínima del "
            "Informe del PDF — no son párrafos redactados, son tus decisiones y notas."
        )
        st.dataframe(_df_export, hide_index=True, use_container_width=True)
        _cta2.download_button(
            "📋 Exportar resumen (CSV)",
            _df_export.to_csv(index=False),
            file_name=f"defensa_topdown_resumen_{date.today().isoformat()}.csv",
            mime="text/csv",
            key="dtd_export_csv",
        )


# --- Tab 9: Simulación Mesa de Dinero ---
if _seccion == "Simulación Mesa de Dinero":
    st.header("🏦 Simulación Mesa de Dinero")

    # LA PUERTA VA ACÁ, antes del caption y de cualquier consulta. Acá se
    # corta con st.stop() y no con `return` como en Divisas porque esta
    # sección no es una función: es código al nivel del módulo. st.stop() es
    # seguro en este punto — el sidebar y la autoría ya se dibujaron más
    # arriba, y después de las secciones no queda nada por ejecutar.
    if not _puerta_de_acceso("md", PRIVADO_MESA):
        st.stop()

    st.caption(
        "Plantilla de práctica para la rutina diaria de un analista de tesorería: "
        "indicadores del día, cuadratura de posición de liquidez y una planilla "
        "de riesgo-retorno de portafolio."
    )
    st.info(
        "📟 Tengo acceso a la plataforma Bloomberg — cada sección incluye las "
        "funciones (mnemónicos) de la guía ENFIN4350 que usaría en ese paso, "
        "para practicar con datos en vivo de la terminal además de los números "
        "de este dashboard."
    )

    FUNCIONES_BLOOMBERG_PRACTICA = [
        ("FRNT", "Escribe FRNT y anota un titular que NO sea de Chile ni de EEUU."),
        ("TOP", "Escribe TOP y anota cuál es el factor dominante del día."),
        ("NI", "Escribe NI CHILE y anota 2 titulares locales."),
        ("DAYB", "Escribe DAYB y anota si hay un dato de alto impacto programado para HOY."),
        ("WEI", "Escribe WEI y anota si el día es risk-on o risk-off (mayoría verde o roja)."),
        ("GMM", "Escribe GMM y anota el nivel de un commodity distinto al cobre."),
        ("FXC", "Escribe FXC y anota un cruce de monedas distinto a USD/CLP."),
        ("BTMM", "Escribe BTMM, busca Chile y anota la tasa de referencia."),
        ("GC", "Escribe GC y anota si la curva CLP está empinada, plana o invertida."),
        ("CRVF", "Escribe CRVF y localiza la curva soberana de Chile."),
        ("WIRP", "Escribe WIRP y anota la probabilidad de movimiento de TPM en la próxima RPM."),
        ("YAS", "Escribe YAS sobre un bono chileno y anota su spread."),
        ("WB", "Escribe WB y compara la tasa de Chile con la de otro país."),
        ("BETA", "Escribe BETA sobre una acción del IPSA y anota el resultado."),
        ("PRTU", "Escribe PRTU y arma un portafolio de prueba con 2 posiciones."),
        ("PORT", "Escribe PORT sobre el portafolio que armaste en PRTU."),
        ("VIX", "Escribe VIX Index y anota el nivel actual."),
        ("HVG", "Escribe HVG sobre una acción y anota su volatilidad histórica."),
        ("HS", "Escribe HS entre dos activos y anota la correlación."),
    ]

    with st.container(border=True):
        st.markdown("**🎯 Tu registro de práctica en la Terminal Bloomberg**")
        st.caption(
            "Cada fila es una tarea concreta, no solo una referencia — hazla de "
            "verdad en la terminal y recién ahí márcala. Se reinicia si recargas "
            "la página: es para ver tu propio avance en esta sesión, no queda "
            "guardado."
        )

        total_funciones = len(FUNCIONES_BLOOMBERG_PRACTICA)
        practicados = sum(
            1 for mnemonico, _ in FUNCIONES_BLOOMBERG_PRACTICA
            if st.session_state.get(f"md_bb_check_{mnemonico}")
        )
        st.progress(
            practicados / total_funciones,
            text=f"{practicados}/{total_funciones} comandos practicados",
        )

        if st.button("🎲 Dame un comando para practicar ahora", key="md_bb_siguiente"):
            pendientes = [
                mnemonico for mnemonico, _ in FUNCIONES_BLOOMBERG_PRACTICA
                if not st.session_state.get(f"md_bb_check_{mnemonico}")
            ]
            st.session_state["md_bb_sugerido"] = random.choice(pendientes) if pendientes else None

        sugerido = st.session_state.get("md_bb_sugerido")
        if sugerido and not st.session_state.get(f"md_bb_check_{sugerido}"):
            tarea_sugerida = dict(FUNCIONES_BLOOMBERG_PRACTICA)[sugerido]
            st.info(f"**{sugerido}** — {tarea_sugerida}")
        elif practicados == total_funciones:
            st.success("✅ Practicaste los 19 comandos de la lista en esta sesión.")

        with st.expander("Ver / marcar todos los comandos"):
            for mnemonico, tarea in FUNCIONES_BLOOMBERG_PRACTICA:
                st.checkbox(f"**{mnemonico}** — {tarea}", key=f"md_bb_check_{mnemonico}")

        st.text_area(
            "Notas / hallazgos de hoy (opcional — pega lo que vayas encontrando)",
            key="md_bb_notas",
            placeholder="Ej: NI CHILE -> Banco Central advierte sobre...",
        )

    def _tabla_bloomberg(filas):
        """Renderiza una tabla compacta de mnemónicos Bloomberg de referencia
        para la sección correspondiente (ver Guia_Bloomberg_ENFIN4350)."""
        st.dataframe(
            pd.DataFrame(filas, columns=["Mnemónico", "Función", "Uso en esta sección"]),
            hide_index=True,
            use_container_width=True,
        )

    st.subheader("1. Indicadores del día")
    st.caption("Cópialos desde las pestañas de este mismo dashboard.")
    col1, col2, col3, col4, col5, col6 = st.columns(6)
    with col1:
        st.number_input("USD/CLP", value=0.0, step=0.01, key="md_usdclp")
    with col2:
        st.number_input("UF (CLP)", value=0.0, step=0.01, key="md_uf")
    with col3:
        st.number_input("TPM Chile (%)", value=0.0, step=0.01, key="md_tpm")
    with col4:
        st.number_input("S&P 500", value=0.0, step=0.01, key="md_sp500")
    with col5:
        st.number_input("VIX", value=0.0, step=0.01, key="md_vix")
    with col6:
        st.number_input("Cobre (US$/lb)", value=0.0, step=0.01, key="md_cobre")

    st.text_area(
        "Brief del día (4-5 líneas: qué se movió, cuánto y por qué)",
        key="md_brief",
        placeholder="Ej: USD/CLP subió 0.6% tras datos de inflación en EEUU sobre lo esperado...",
    )

    with st.expander("📟 Funciones Bloomberg de referencia — color de mercado y contexto macro"):
        _tabla_bloomberg([
            ("FRNT", "Titulares financieros globales en tiempo real", "Detectar catalizadores antes de escribir el brief"),
            ("TOP", "Noticias destacadas filtrables por región/sector", "Identificar el factor dominante del día"),
            ("NI", "Noticias por categoría (ej. NI FED, NI CHILE)", "Seguir de forma focalizada un driver de tu tesis"),
            ("DAYB", "Resumen de eventos económicos del día", "Planificación táctica antes de datos de alto impacto"),
            ("WEI", "Panel de principales índices bursátiles del mundo", "Lectura rápida de risk-on / risk-off"),
            ("GMM", "Tablero macro global en tiempo real", "Vista única de divisas, tasas, commodities y acciones"),
            ("FXC", "Matriz de tipos de cambio cruzados", "Consultar USD/CLP y otros cruces relevantes"),
        ])

    st.divider()
    st.subheader("2. Cuadratura de posición de liquidez")

    col_a, col_b = st.columns(2)
    with col_a:
        l_inicial = st.number_input("Saldo inicial (apertura)", value=1_250_000_000, step=1_000_000, key="md_l_inicial")
        l_depositos = st.number_input("+ Depósitos recibidos", value=340_500_000, step=1_000_000, key="md_l_depositos")
        l_retiros = st.number_input("– Retiros / giros procesados", value=285_200_000, step=1_000_000, key="md_l_retiros")
        l_transfrec = st.number_input("+ Transferencias interbancarias recibidas", value=95_000_000, step=1_000_000, key="md_l_transfrec")
    with col_b:
        l_transfenv = st.number_input("– Transferencias interbancarias enviadas", value=128_750_000, step=1_000_000, key="md_l_transfenv")
        l_pago = st.number_input("– Pago de obligaciones / vencimientos", value=42_300_000, step=1_000_000, key="md_l_pago")
        l_venc = st.number_input("+ Vencimiento de inversiones propias", value=150_000_000, step=1_000_000, key="md_l_venc")
        l_coloc = st.number_input("– Colocación de excedentes (repo / DAP interbancario)", value=180_000_000, step=1_000_000, key="md_l_coloc")

    saldo_esperado = l_inicial + l_depositos - l_retiros + l_transfrec - l_transfenv - l_pago + l_venc - l_coloc

    l_informado = st.number_input("Saldo informado por el sistema", value=1_200_100_000, step=1_000_000, key="md_l_informado")
    diferencia = l_informado - saldo_esperado

    col_res1, col_res2, col_res3 = st.columns(3)
    col_res1.metric("Saldo esperado (calculado)", f"${fmt_cl(saldo_esperado, ',.0f')}".replace(",", "."))
    col_res2.metric("Saldo informado", f"${fmt_cl(l_informado, ',.0f')}".replace(",", "."))
    with col_res3:
        if abs(diferencia) < 1:
            st.success("✅ Cuadra")
        else:
            st.error(f"⚠️ No cuadra: ${fmt_cl(abs(diferencia), ',.0f')}".replace(",", "."))

    st.markdown("**Encaje / reserva técnica**")
    col_e1, col_e2, col_e3 = st.columns(3)
    with col_e1:
        e_base = st.number_input("Depósitos sujetos a encaje (CLP)", value=1_590_500_000, step=1_000_000, key="md_e_base")
    with col_e2:
        e_tasa = st.number_input("Tasa de encaje exigida (%)", value=9.0, step=0.1, key="md_e_tasa")
    with col_e3:
        e_disp = st.number_input("Encaje disponible (CLP)", value=150_000_000, step=1_000_000, key="md_e_disp")

    e_requerido = e_base * (e_tasa / 100)
    e_resultado = e_disp - e_requerido

    col_e4, col_e5 = st.columns(2)
    col_e4.metric("Encaje requerido", f"${fmt_cl(e_requerido, ',.0f')}".replace(",", "."))
    with col_e5:
        if e_resultado >= 0:
            st.success(f"Excedente de ${fmt_cl(e_resultado, ',.0f')}".replace(",", "."))
        else:
            st.error(f"Déficit de encaje: ${fmt_cl(abs(e_resultado), ',.0f')}".replace(",", "."))

    with st.expander("📟 Funciones Bloomberg de referencia — tasas y mercado monetario"):
        _tabla_bloomberg([
            ("BTMM", "Tasas de mercado monetario y bonos soberanos por país", "Evaluar el régimen de tasas que afecta el costo de fondeo"),
            ("GC", "Curvas de rendimiento soberanas o de swaps", "Ver dónde calza el plazo de tus colocaciones de excedentes"),
            ("WIRP", "Probabilidades implícitas de movimientos de la TPM", "Anticipar cambios en el costo de fondeo de mañana"),
            ("YAS", "Rendimiento y spread de un bono individual", "Valorar un DAP o instrumento concreto usado en la cuadratura"),
            ("WB", "Panel de bonos soberanos del mundo por plazo", "Comparar tasas de referencia para colocar excedentes"),
        ])

    st.divider()
    st.subheader("3. Planilla de riesgo-retorno del portafolio")

    if "md_portafolio" not in st.session_state:
        st.session_state["md_portafolio"] = pd.DataFrame([
            {"Activo": "SQM-B", "Peso %": 20.0, "Retorno % anual": 12.5, "Vol % anual": 34.0},
            {"Activo": "COPEC", "Peso %": 15.0, "Retorno % anual": 9.0, "Vol % anual": 22.0},
            {"Activo": "ECH (proxy IPSA)", "Peso %": 30.0, "Retorno % anual": 8.5, "Vol % anual": 19.0},
            {"Activo": "S&P 500", "Peso %": 35.0, "Retorno % anual": 14.0, "Vol % anual": 16.5},
        ])

    df_portafolio = st.data_editor(
        st.session_state["md_portafolio"],
        num_rows="dynamic",
        use_container_width=True,
        key="md_editor_portafolio",
    )
    st.session_state["md_portafolio"] = df_portafolio

    rf = st.number_input(
        "Tasa libre de riesgo anual (%)", value=4.08, step=0.01, key="md_rf",
        help="UST 1 año — verificado con el Fed H.15",
    )

    if not df_portafolio.empty:
        df_calc = df_portafolio.copy()
        df_calc["Sharpe"] = df_calc.apply(
            lambda fila: (fila["Retorno % anual"] - rf) / fila["Vol % anual"] if fila["Vol % anual"] else None,
            axis=1,
        )
        st.dataframe(
            df_calc.style.format({
                "Peso %": "{:.1f}", "Retorno % anual": "{:.2f}", "Vol % anual": "{:.2f}", "Sharpe": "{:.2f}",
            }),
            use_container_width=True,
        )

        # float(...) explícito: df_calc["Peso %"].sum() etc. devuelven
        # numpy.float64, que psycopg2 no sabe adaptar como parámetro de
        # una consulta parametrizada (falla con "schema np does not
        # exist" al intentar guardar el historial) — confirmado en una
        # corrida real antes de este fix, no asumido.
        peso_total = float(df_calc["Peso %"].sum())
        retorno_portafolio = float((df_calc["Peso %"] / 100 * df_calc["Retorno % anual"]).sum())
        vol_portafolio = float((df_calc["Peso %"] / 100 * df_calc["Vol % anual"]).sum())
        sharpe_portafolio = (retorno_portafolio - rf) / vol_portafolio if vol_portafolio else None

        col_p1, col_p2, col_p3, col_p4 = st.columns(4)
        col_p1.metric(
            "Peso total", f"{fmt_cl(peso_total, '.1f')}%",
            delta=None if abs(peso_total - 100) < 0.01 else "no suma 100%",
            delta_color="inverse",
        )
        col_p2.metric("Retorno portafolio", f"{fmt_cl(retorno_portafolio, '.2f')}%")
        col_p3.metric("Volatilidad portafolio", f"{fmt_cl(vol_portafolio, '.2f')}%")
        col_p4.metric("Sharpe portafolio", f"{fmt_cl(sharpe_portafolio, '.2f')}" if sharpe_portafolio is not None else "—")

    st.caption(
        "La volatilidad del portafolio aquí es un promedio ponderado simple entre "
        "activos (no usa matriz de covarianzas). Para el cálculo riguroso con "
        "correlaciones reales, usa la pestaña Laboratorio Financiero."
    )

    with st.expander("📟 Funciones Bloomberg de referencia — construcción y riesgo del portafolio"):
        _tabla_bloomberg([
            ("BETA", "Sensibilidad del precio respecto al mercado", "Contrastar contra la Vol % anual que ingresaste por activo"),
            ("PRTU", "Construcción de portafolio personalizado con pesos", "Replicar esta misma tabla directamente en la terminal"),
            ("PORT", "Seguimiento, atribución y rebalanceo en tiempo real", "Monitorear el portafolio una vez armado en PRTU"),
            ("VIX", "Índice de volatilidad implícita del S&P 500", "Contexto de régimen de volatilidad del mercado"),
            ("HVG", "Volatilidad histórica del activo, graficada", "Verificar la Vol % anual que ingresaste contra el dato real"),
            ("HS", "Spread y correlación histórica entre dos activos", "Chequear si dos posiciones son en la práctica la misma apuesta"),
        ])

    st.divider()
    st.subheader("4. Registro y descargas")

    if not df_portafolio.empty:
        st.download_button(
            "⬇️ Descargar planilla de riesgo-retorno (CSV)",
            df_calc.to_csv(index=False),
            file_name=f"riesgo_retorno_{date.today().isoformat()}.csv",
            mime="text/csv",
        )

    resumen_dia = pd.DataFrame([{
        "Fecha": date.today().isoformat(),
        "USD/CLP": st.session_state.get("md_usdclp") or None,
        "UF": st.session_state.get("md_uf") or None,
        "TPM Chile (%)": st.session_state.get("md_tpm") or None,
        "Saldo esperado": saldo_esperado,
        "Saldo informado": l_informado,
        "Diferencia cuadratura": diferencia,
        "Encaje excedente/déficit": e_resultado,
        "Retorno portafolio (%)": retorno_portafolio if not df_portafolio.empty else None,
        "Vol portafolio (%)": vol_portafolio if not df_portafolio.empty else None,
        "Sharpe portafolio": sharpe_portafolio if not df_portafolio.empty else None,
        "Brief": st.session_state.get("md_brief") or None,
    }])
    st.download_button(
        "⬇️ Descargar resumen del día (CSV)",
        resumen_dia.to_csv(index=False),
        file_name=f"resumen_mesa_dinero_{date.today().isoformat()}.csv",
        mime="text/csv",
    )

    st.markdown("**Historial de cuadraturas guardadas**")
    st.caption(
        "Guarda un snapshot de hoy para ir armando un track record de varios "
        "días de práctica — útil para mostrar en una entrevista. Se guarda en "
        "la misma base de datos del dashboard, no en el navegador, así que no "
        "se pierde entre sesiones."
    )

    if st.button("💾 Guardar día en el historial", key="md_guardar"):
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO cuadraturas_mesa_dinero "
                        "(guardado_en, saldo_esperado, saldo_informado, diferencia, "
                        "encaje_excedente, retorno_portafolio, vol_portafolio, "
                        "sharpe_portafolio, usdclp, uf, tpm_chile, brief) "
                        "VALUES "
                        "(:guardado_en, :saldo_esperado, :saldo_informado, :diferencia, "
                        ":encaje_excedente, :retorno_portafolio, :vol_portafolio, "
                        ":sharpe_portafolio, :usdclp, :uf, :tpm_chile, :brief)"
                    ),
                    {
                        "guardado_en": datetime.now(),
                        "saldo_esperado": saldo_esperado,
                        "saldo_informado": l_informado,
                        "diferencia": diferencia,
                        "encaje_excedente": e_resultado,
                        "retorno_portafolio": retorno_portafolio if not df_portafolio.empty else None,
                        "vol_portafolio": vol_portafolio if not df_portafolio.empty else None,
                        "sharpe_portafolio": sharpe_portafolio if not df_portafolio.empty else None,
                        "usdclp": st.session_state.get("md_usdclp") or None,
                        "uf": st.session_state.get("md_uf") or None,
                        "tpm_chile": st.session_state.get("md_tpm") or None,
                        "brief": st.session_state.get("md_brief") or None,
                    },
                )
            st.success("Día guardado en el historial.")
        except Exception as e:
            st.error(f"No se pudo guardar: {e}")

    try:
        df_historial = pd.read_sql(
            text(
                "SELECT guardado_en, saldo_esperado, saldo_informado, diferencia, "
                "encaje_excedente, retorno_portafolio, vol_portafolio, sharpe_portafolio, "
                "usdclp, uf, tpm_chile FROM cuadraturas_mesa_dinero "
                "ORDER BY guardado_en DESC LIMIT 60"
            ),
            engine,
        )
        if df_historial.empty:
            st.caption("Todavía no hay días guardados.")
        else:
            st.dataframe(df_historial, use_container_width=True, hide_index=True)

            if len(df_historial) >= 2:
                df_hist_asc = df_historial.sort_values("guardado_en")
                fig_hist = go.Figure()
                fig_hist.add_trace(go.Scatter(
                    x=df_hist_asc["guardado_en"], y=df_hist_asc["sharpe_portafolio"],
                    mode="lines+markers", name="Sharpe portafolio",
                ))
                fig_hist.update_layout(
                    height=280, xaxis_title="Fecha guardado", yaxis_title="Sharpe portafolio",
                )
                st.plotly_chart(fig_hist, use_container_width=True)

            st.download_button(
                "⬇️ Descargar historial completo (CSV)",
                df_historial.to_csv(index=False),
                file_name="historial_mesa_dinero.csv",
                mime="text/csv",
            )
    except Exception as e:
        st.caption(f"No se pudo cargar el historial todavía: {e}")

    st.divider()
    st.subheader("5. Práctica: decisión de colocación de excedentes")
    st.caption(
        "Esta es la decisión central del día a día de una mesa de dinero: en qué "
        "instrumento colocas el excedente de caja. Cada escenario es aleatorio — "
        "practica calzando el plazo del instrumento con cuándo realmente necesitas "
        "el efectivo de vuelta, no solo persiguiendo la tasa más alta."
    )

    with st.expander("🔎 Cómo se busca esto en la práctica, no solo cómo se calcula"):
        st.caption(
            "Ejemplo real de esta semana, y de este mismo dashboard: la tarjeta de "
            "Imacec en el Brief Premercado mostraba -3,29%, mientras que la "
            "prensa reportaba -1,5% para julio 2026. La causa no era Google ni "
            "una IA — era un bug acá: el Imacec se guardaba como el nivel del "
            "índice (106,97), y el \"% de cambio\" se calculaba entre el índice "
            "de este mes y el del mes anterior — un cambio mes a mes sin "
            "desestacionalizar, no la variación interanual que efectivamente se "
            "reporta como \"el Imacec\". El IPC ya tenía este mismo problema "
            "resuelto (guarda tanto el índice como su variación a 12 meses por "
            "separado); al Imacec le faltaba el mismo tratamiento. Ya está "
            "corregido: ahora se guarda la serie oficial de variación a 12 meses "
            "del Banco Central (verificada contra el comunicado de prensa: "
            "-1,49% calculado acá vs. -1,5% publicado). Y al pedirle a una IA "
            "que explicara el -3,29% original, la respuesta tampoco fue del todo "
            "precisa (dijo +3,29% para septiembre 2025, cuando el Banco Central "
            "publicó +3,2% para ese mes). La lección para la mesa de dinero: un "
            "número de \"% de cambio\" calculado a ciegas entre dos observaciones "
            "de un índice no es automáticamente la cifra que se reporta como "
            "oficial — y ni una tarjeta automática ni una IA que la explica "
            "reemplazan confirmar contra el comunicado de prensa en bcentral.cl "
            "o la serie correcta en Bloomberg."
        )
        st.caption(
            "Aplica el mismo criterio al resto de los datos de esta pestaña: la TPM "
            "y las tasas de mercado monetario se buscan en bcentral.cl → "
            "Estadísticas, o en Bloomberg con las funciones de la sección 2 (BTMM, "
            "GC, WIRP); el tipo de cambio y el cobre, en bcentral.cl o con FXC/GMM; "
            "el S&P 500 y el VIX, con cualquier proveedor de precios en tiempo real "
            "o con WEI. Cuando un número te sorprenda, el primer paso siempre es "
            "confirmar la fuente antes de usarlo en una decisión."
        )

    def _nuevo_escenario_colocacion():
        """Arma un escenario aleatorio de práctica: cuánto excedente hay que
        colocar hoy, para cuándo se necesita ese efectivo de vuelta, y a qué
        tasa está cada instrumento ese día (con ruido alrededor de la TPM
        ingresada en la sección 1, para que la respuesta no sea siempre la
        misma)."""
        tpm_ref = st.session_state.get("md_tpm") or 5.0
        excedente = random.choice([45_000_000, 80_000_000, 120_000_000, 175_000_000, 260_000_000])
        horizonte = random.choice([1, 7, 30, 90])
        plantilla = {
            "Fondo mutuo money market": {"plazo": 0, "spread": -0.35, "riesgo": "Muy bajo", "liquidez": "Rescate el mismo día"},
            "Overnight interbancario": {"plazo": 1, "spread": -0.10, "riesgo": "Contraparte bancaria", "liquidez": "Vence mañana"},
            "Pacto (repo) con el Banco Central": {"plazo": 7, "spread": -0.05, "riesgo": "Mínimo (colateral BC)", "liquidez": "Alta"},
            "DAP a plazo con banco comercial": {"plazo": 30, "spread": 0.45, "riesgo": "Contraparte bancaria", "liquidez": "Multa por rescate anticipado"},
            "PDBC (Banco Central, mercado secundario)": {"plazo": 90, "spread": 0.25, "riesgo": "Precio si se vende antes de vencer", "liquidez": "Hay que vender en el secundario"},
        }
        instrumentos = {}
        for nombre, datos in plantilla.items():
            tasa = round(max(tpm_ref + datos["spread"] + random.uniform(-0.15, 0.15), 0.10), 2)
            instrumentos[nombre] = {**datos, "tasa": tasa}
        return {"excedente": excedente, "horizonte": horizonte, "instrumentos": instrumentos}

    if "md_escenario" not in st.session_state:
        st.session_state["md_escenario"] = _nuevo_escenario_colocacion()
    if "md_colocacion_historial" not in st.session_state:
        st.session_state["md_colocacion_historial"] = []

    if st.button("🎲 Nuevo escenario del día", key="md_nuevo_escenario"):
        st.session_state["md_escenario"] = _nuevo_escenario_colocacion()

    escenario = st.session_state["md_escenario"]

    col_esc1, col_esc2 = st.columns(2)
    col_esc1.metric("Excedente a colocar hoy", f"${fmt_cl(escenario['excedente'], ',.0f')}".replace(",", "."))
    col_esc2.metric("No necesitas el efectivo antes de", f"{escenario['horizonte']} día(s)")

    df_instrumentos = pd.DataFrame([
        {
            "Instrumento": nombre,
            "Plazo (días)": datos["plazo"],
            "Tasa hoy (%)": datos["tasa"],
            "Riesgo": datos["riesgo"],
            "Liquidez antes del plazo": datos["liquidez"],
        }
        for nombre, datos in escenario["instrumentos"].items()
    ])
    st.dataframe(df_instrumentos, hide_index=True, use_container_width=True)

    eleccion = st.radio(
        "¿En qué instrumento colocarías el excedente de hoy?",
        options=list(escenario["instrumentos"].keys()),
        key="md_colocacion_eleccion",
    )

    if st.button("✅ Evaluar mi decisión", key="md_colocacion_evaluar"):
        instrumentos = escenario["instrumentos"]
        elegido = instrumentos[eleccion]
        seguros = {n: d for n, d in instrumentos.items() if d["plazo"] <= escenario["horizonte"]}
        mejor_seguro_nombre = max(seguros, key=lambda n: seguros[n]["tasa"]) if seguros else None

        if elegido["plazo"] > escenario["horizonte"]:
            st.error(
                f"⚠️ Descalce de liquidez: elegiste un instrumento a {elegido['plazo']} días, pero "
                f"necesitabas el efectivo en {escenario['horizonte']}. Para conseguirlo antes tendrías "
                f"que vender o rescatar anticipadamente — con riesgo de precio o multa, exactamente lo "
                f"que la tesorería trata de evitar."
                + (f" La mejor opción sin ese riesgo hoy era **{mejor_seguro_nombre}** al "
                   f"{fmt_cl(seguros[mejor_seguro_nombre]['tasa'], '.2f')}%." if mejor_seguro_nombre else "")
            )
            eficiencia = 0.0
        elif mejor_seguro_nombre and eleccion != mejor_seguro_nombre:
            diferencia_tasa = seguros[mejor_seguro_nombre]["tasa"] - elegido["tasa"]
            eficiencia = (elegido["tasa"] / seguros[mejor_seguro_nombre]["tasa"]) * 100
            st.warning(
                f"El plazo calza bien, pero dejaste tasa sobre la mesa: **{mejor_seguro_nombre}** "
                f"ofrecía {fmt_cl(seguros[mejor_seguro_nombre]['tasa'], '.2f')}% (vs. {fmt_cl(elegido['tasa'], '.2f')}% "
                f"elegido), {fmt_cl(diferencia_tasa, '.2f')} puntos más, sin asumir más riesgo de liquidez para "
                f"este horizonte."
            )
        else:
            eficiencia = 100.0
            st.success(
                f"✅ Calce óptimo: {eleccion} a {fmt_cl(elegido['tasa'], '.2f')}% era la mejor tasa disponible "
                f"que seguía cubriendo tu necesidad de liquidez en {escenario['horizonte']} día(s)."
            )

        st.session_state["md_colocacion_historial"].append({
            "Ronda": len(st.session_state["md_colocacion_historial"]) + 1,
            "Elección": eleccion,
            "Horizonte (días)": escenario["horizonte"],
            "Eficiencia": round(eficiencia, 0),
        })

    if st.session_state["md_colocacion_historial"]:
        df_hist_coloc = pd.DataFrame(st.session_state["md_colocacion_historial"])
        st.markdown("**Tu historial de rondas (esta sesión)**")
        st.dataframe(df_hist_coloc, hide_index=True, use_container_width=True)
        st.caption(
            f"Eficiencia promedio: {fmt_cl(df_hist_coloc['Eficiencia'].mean(), '.0f')}% (100% = elegiste "
            "siempre la mejor tasa disponible sin descalce de liquidez). Se reinicia si recargas "
            "la página — es para practicar en la sesión, no queda guardado en el historial de la BD."
        )

    with st.expander("📟 Cómo ejecutarías esta decisión en Bloomberg, paso a paso"):
        st.caption(
            "No es una función suelta: encadenar varias funciones en orden es lo "
            "que la guía ENFIN4350 llama analizar tasas (Paso 1b) y monitorear el "
            "portafolio (Paso 5), aplicado a esta decisión puntual."
        )
        _tabla_bloomberg([
            ("BTMM", "Resumen de tasas de mercado monetario y bonos soberanos por país", "Contexto: ¿cómo está el nivel general de tasas en Chile hoy?"),
            ("GC / CRVF", "Grafica la curva de rendimiento soberana o de swaps; CRVF la localiza si no la tienes cargada", "Ver la forma de la curva CLP — empinada, plana o invertida — para saber si conviene alargar el plazo"),
            ("WIRP", "Probabilidades implícitas de movimientos de la TPM en la próxima reunión", "Alta probabilidad de recorte → conviene lockear un plazo más largo ahora; alta probabilidad de alza → conviene quedarse corto y renovar después"),
            ("YAS", "Rendimiento y spread de un bono o instrumento específico", "Confirmar la tasa exacta del instrumento elegido (ej. un PDBC concreto) antes de ejecutar, no solo la tasa indicativa"),
            ("PRTU", "Construcción de portafolio personalizado con pesos", "Registrar la colocación ya ejecutada como una posición más del portafolio"),
            ("PORT", "Seguimiento, atribución y rebalanceo en tiempo real", "Monitorear esa colocación junto con el resto de la cartera hasta que venza"),
        ])

    with st.expander("🧮 Excel avanzado: macro para automatizar esta misma decisión"):
        st.caption(
            "La tercera responsabilidad del puesto es justamente esta: planillas "
            "automatizadas, no repetir la decisión a mano cada vez. La macro de "
            "abajo replica en VBA la misma lógica que acabas de aplicar arriba "
            "(filtrar por plazo ≤ horizonte, elegir la mejor tasa entre las que "
            "califican, marcar un descalce), sobre una planilla con el horizonte "
            "en B1 y la tabla de instrumentos desde A3."
        )
        st.code(
            'Sub RecomendarColocacion()\n'
            '    \' Recomienda el instrumento con mejor tasa entre los que respetan\n'
            '    \' el horizonte de liquidez (Plazo <= Horizonte), y marca en rojo\n'
            '    \' cualquier instrumento que generaría un descalce de liquidez.\n'
            '    Dim horizonte As Long\n'
            '    Dim fila As Long\n'
            '    Dim mejorFila As Long\n'
            '    Dim mejorTasa As Double\n'
            '\n'
            '    horizonte = Range("B1").Value\n'
            '    mejorTasa = -1\n'
            '    mejorFila = 0\n'
            '\n'
            '    fila = 4\n'
            '    Do While Range("A" & fila).Value <> ""\n'
            '        Dim plazo As Long, tasa As Double\n'
            '        plazo = Range("B" & fila).Value\n'
            '        tasa = Range("C" & fila).Value\n'
            '\n'
            '        If plazo > horizonte Then\n'
            '            \' Descalce: el instrumento vence después de cuándo se\n'
            '            \' necesita el efectivo -- se marca, no se considera.\n'
            '            Range("A" & fila & ":C" & fila).Interior.Color = RGB(244, 199, 195)\n'
            '        Else\n'
            '            Range("A" & fila & ":C" & fila).Interior.ColorIndex = xlNone\n'
            '            If tasa > mejorTasa Then\n'
            '                mejorTasa = tasa\n'
            '                mejorFila = fila\n'
            '            End If\n'
            '        End If\n'
            '\n'
            '        fila = fila + 1\n'
            '    Loop\n'
            '\n'
            '    If mejorFila = 0 Then\n'
            '        MsgBox "Ningún instrumento respeta el horizonte de " & horizonte & " días.", vbExclamation\n'
            '        Exit Sub\n'
            '    End If\n'
            '\n'
            '    Range("A" & mejorFila & ":C" & mejorFila).Interior.Color = RGB(198, 224, 180)\n'
            '    Range("E1").Value = "Recomendado: " & Range("A" & mejorFila).Value & " (" & mejorTasa & "%)"\n'
            '\n'
            '    MsgBox "Mejor opción sin descalce: " & Range("A" & mejorFila).Value & _\n'
            '           " a " & mejorTasa & "%.", vbInformation\n'
            'End Sub',
            language="vbnet",
        )
        st.caption(
            "Cómo usarla: Alt+F11 abre el editor de VBA → clic derecho en el "
            "proyecto → Insertar → Módulo → pega el código → vuelve a Excel → "
            "pestaña Programador → Macros → RecomendarColocacion → Ejecutar. Se "
            "puede asignar a un botón (Programador → Insertar → Botón) para no "
            "tener que abrir el editor cada vez."
        )

        libro_excel = Workbook()
        hoja = libro_excel.active
        hoja.title = "Colocacion"
        hoja["A1"] = "Horizonte (días)"
        hoja["B1"] = escenario["horizonte"]
        hoja["A3"], hoja["B3"], hoja["C3"] = "Instrumento", "Plazo (días)", "Tasa (%)"
        fila_excel = 4
        for nombre, datos in escenario["instrumentos"].items():
            hoja[f"A{fila_excel}"] = nombre
            hoja[f"B{fila_excel}"] = datos["plazo"]
            hoja[f"C{fila_excel}"] = datos["tasa"]
            fila_excel += 1
        hoja["E1"] = "Recomendado:"
        hoja.column_dimensions["A"].width = 34
        hoja.column_dimensions["E"].width = 40
        buffer_excel = io.BytesIO()
        libro_excel.save(buffer_excel)

        st.download_button(
            "⬇️ Descargar planilla base (con el escenario de hoy, sin la macro)",
            buffer_excel.getvalue(),
            file_name="colocacion_excedentes_base.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        st.caption(
            "El archivo trae el mismo escenario que ves arriba, en el layout que "
            "espera la macro (horizonte en B1, tabla desde A3). No incluye la "
            "macro — Excel no guarda macros en .xlsx, solo en .xlsm — así que hay "
            "que abrirlo, guardarlo como .xlsm y recién ahí pegar el código de "
            "arriba."
        )

    # ------------------------------------------------------------------
    st.divider()
    st.subheader("6. 📈 Laboratorio Renta Variable")
    st.caption(
        "Dos ejercicios de un curso de Renta Variable con reglas mecánicas y "
        "totalmente especificadas: el sistema no \"opina\" si acertaste — vuelve a "
        "aplicar las mismas reglas en código y te muestra el detalle acción por "
        "acción. Mismo patrón que la sección 5: datos fijos → tu decisión → "
        "evaluación con feedback. \"Nuevo intento\" reordena las acciones para que "
        "no memorices por posición (la respuesta correcta no cambia)."
    )

    # ===== Módulo A — Passive Screener (Dodd-Graham) =====
    st.markdown("#### Módulo A — Passive Screener (Dodd-Graham)")
    st.caption(
        "Screener pasivo estilo Graham: te quedas solo con las acciones que pasan "
        "**dos** filtros de PE **a la vez**. Yield de los AAA corporate bonds = 5%. "
        "El PE de cada acción se calcula como Precio / EPS."
    )

    RV_SCREENER_ACCIONES = {
        "A": {"precio": 12.0, "eps": 1.05, "pe_prom": 25.0},
        "B": {"precio": 24.0, "eps": 2.30, "pe_prom": 34.0},
        "C": {"precio": 32.0, "eps": 1.76, "pe_prom": 25.0},
        "D": {"precio": 2.0, "eps": 0.07, "pe_prom": 50.0},
        "E": {"precio": 17.0, "eps": 0.80, "pe_prom": 70.0},
        "F": {"precio": 23.0, "eps": 1.30, "pe_prom": 21.0},
        "G": {"precio": 6.0, "eps": 0.50, "pe_prom": 22.0},
    }
    RV_SCREENER_YIELD_AAA = 0.05
    RV_SCREENER_UMBRAL_C1 = 1 / RV_SCREENER_YIELD_AAA   # PE < 20
    RV_SCREENER_FACTOR_C2 = 0.40                        # PE < 40% del PE promedio 5 años

    def _rv_screener_detalle(letra):
        d = RV_SCREENER_ACCIONES[letra]
        pe = d["precio"] / d["eps"]
        umbral_c2 = RV_SCREENER_FACTOR_C2 * d["pe_prom"]
        c1 = pe < RV_SCREENER_UMBRAL_C1
        c2 = pe < umbral_c2
        return {"letra": letra, "pe": pe, "umbral_c2": umbral_c2, "c1": c1, "c2": c2, "ambos": c1 and c2}

    RV_SCREENER_CORRECTAS = {l for l in RV_SCREENER_ACCIONES if _rv_screener_detalle(l)["ambos"]}

    st.session_state.setdefault("rv_screener_orden", list(RV_SCREENER_ACCIONES))
    st.session_state.setdefault("rv_screener_historial", [])

    if st.button("🔀 Nuevo intento (reordenar acciones)", key="rv_screener_nuevo"):
        orden_nuevo = list(RV_SCREENER_ACCIONES)
        random.shuffle(orden_nuevo)
        st.session_state["rv_screener_orden"] = orden_nuevo

    orden_a = st.session_state["rv_screener_orden"]
    st.dataframe(
        pd.DataFrame([
            {
                "Acción": l,
                "Precio": RV_SCREENER_ACCIONES[l]["precio"],
                "EPS 2016": RV_SCREENER_ACCIONES[l]["eps"],
                "PE promedio 5 años": RV_SCREENER_ACCIONES[l]["pe_prom"],
            }
            for l in orden_a
        ]),
        hide_index=True, use_container_width=True,
    )
    st.caption(
        f"**Criterio 1:** PE < 1 / yield AAA = 1 / {fmt_cl(RV_SCREENER_YIELD_AAA, '.2f')} = "
        f"**{fmt_cl(RV_SCREENER_UMBRAL_C1, '.0f')}**.  ·  **Criterio 2:** PE < "
        f"{fmt_cl(RV_SCREENER_FACTOR_C2, '.0%')} del PE promedio de los últimos 5 años de esa acción."
    )

    seleccion_a = st.multiselect(
        "¿Qué acciones cumplen AMBOS criterios a la vez?",
        options=orden_a,
        key="rv_screener_seleccion",
    )

    if st.button("✅ Evaluar screener", key="rv_screener_evaluar"):
        elegidas_a = set(seleccion_a)
        faltaron_a = RV_SCREENER_CORRECTAS - elegidas_a
        sobraron_a = elegidas_a - RV_SCREENER_CORRECTAS

        if elegidas_a == RV_SCREENER_CORRECTAS:
            st.success(
                "✅ Correcto. "
                + (f"Cumplen ambos criterios: **{', '.join(sorted(RV_SCREENER_CORRECTAS))}**."
                   if RV_SCREENER_CORRECTAS
                   else "Ninguna acción cumple ambos criterios a la vez, y así lo marcaste.")
            )
            acierto_a = 1.0
        elif not sobraron_a and faltaron_a:
            st.warning(
                "Parcialmente correcto: todo lo que marcaste sí cumple ambos criterios, "
                f"pero te faltó **{', '.join(sorted(faltaron_a))}**."
            )
            acierto_a = len(elegidas_a & RV_SCREENER_CORRECTAS) / len(RV_SCREENER_CORRECTAS)
        else:
            partes_a = []
            if sobraron_a:
                partes_a.append(
                    f"marcaste **{', '.join(sorted(sobraron_a))}** que no cumple(n) los dos criterios"
                )
            if faltaron_a:
                partes_a.append(f"te faltó **{', '.join(sorted(faltaron_a))}**")
            st.error("⚠️ Incorrecto: " + "; ".join(partes_a) + ".")
            n_ok = len(RV_SCREENER_CORRECTAS) or 1
            acierto_a = max(len(elegidas_a & RV_SCREENER_CORRECTAS) - len(sobraron_a), 0) / n_ok

        st.markdown("**Detalle acción por acción**")
        st.dataframe(
            pd.DataFrame([
                {
                    "Acción": x["letra"],
                    "PE (Precio/EPS)": round(x["pe"], 2),
                    "Umbral C1": RV_SCREENER_UMBRAL_C1,
                    "Pasa C1": "sí" if x["c1"] else "no",
                    "Umbral C2 (40%·PEprom)": round(x["umbral_c2"], 1),
                    "Pasa C2": "sí" if x["c2"] else "no",
                    "¿Ambos?": "✅ sí" if x["ambos"] else "no",
                }
                for x in (_rv_screener_detalle(l) for l in orden_a)
            ]),
            hide_index=True, use_container_width=True,
        )
        st.caption(
            "Por qué estas dos reglas: el Criterio 1 exige que la acción rente más "
            "(vía earnings yield = 1/PE) que un bono AAA — si el PE ≥ 20, el "
            "earnings yield ≤ 5% y no compensa el riesgo extra de la acción. El "
            "Criterio 2 exige que además esté barata **contra su propia historia** "
            "(PE actual < 40% de su PE típico de 5 años). Varias acciones pasan una "
            "y fallan la otra (C y G pasan C1 pero no C2; E pasa C2 pero no C1): "
            "solo las que pasan las dos entran a la cartera."
        )

        st.session_state["rv_screener_historial"].append({
            "Intento": len(st.session_state["rv_screener_historial"]) + 1,
            "Marcaste": ", ".join(sorted(elegidas_a)) or "(ninguna)",
            "Respuesta": ", ".join(sorted(RV_SCREENER_CORRECTAS)) or "(ninguna)",
            "Acierto": f"{fmt_cl(acierto_a, '.0%')}",
        })

    if st.session_state["rv_screener_historial"]:
        st.dataframe(
            pd.DataFrame(st.session_state["rv_screener_historial"]),
            hide_index=True, use_container_width=True,
        )

    # ===== Módulo B — Contrarian Value Investor =====
    st.divider()
    st.markdown("#### Módulo B — Contrarian Value Investor")
    st.caption(
        "Ser contrarian = comprar las que peor lo hicieron el año pasado, apostando "
        "a que reviertan. Armas una cartera equal-weight de 5 acciones y el sistema "
        "calcula tu retorno real a 6 meses con los datos ya dados, comparándolo "
        "contra la cartera momentum (las 5 mejores del año pasado)."
    )

    RV_CONTRARIAN = {
        "A": {"ly": -0.02, "m6": -0.05}, "B": {"ly": -0.07, "m6": -0.03},
        "C": {"ly": 0.02, "m6": -0.05}, "D": {"ly": 0.07, "m6": 0.02},
        "E": {"ly": 0.10, "m6": -0.03}, "F": {"ly": -0.06, "m6": 0.04},
        "G": {"ly": -0.20, "m6": 0.03}, "H": {"ly": -0.04, "m6": 0.05},
        "I": {"ly": 0.20, "m6": 0.03}, "J": {"ly": 0.14, "m6": -0.08},
        "L": {"ly": -0.07, "m6": -0.01}, "M": {"ly": -0.11, "m6": 0.03},
        "N": {"ly": 0.05, "m6": 0.01},
    }
    RV_CONTRARIAN_N = 5

    _rv_ordenadas_ly = sorted(RV_CONTRARIAN, key=lambda l: RV_CONTRARIAN[l]["ly"])
    RV_CONTRARIAN_PEORES = _rv_ordenadas_ly[:RV_CONTRARIAN_N]              # G, M, B, L, F
    RV_CONTRARIAN_MEJORES = _rv_ordenadas_ly[::-1][:RV_CONTRARIAN_N]      # I, J, E, D, N

    def _rv_contrarian_retorno(letras):
        """Retorno equal-weight a 6 meses: promedio simple del performance
        posterior de las acciones de la cartera."""
        return sum(RV_CONTRARIAN[l]["m6"] for l in letras) / len(letras)

    RV_CONTRARIAN_RET_PEORES = _rv_contrarian_retorno(RV_CONTRARIAN_PEORES)     # +0.012
    RV_CONTRARIAN_RET_MEJORES = _rv_contrarian_retorno(RV_CONTRARIAN_MEJORES)   # -0.010

    st.session_state.setdefault("rv_contrarian_orden", list(RV_CONTRARIAN))
    st.session_state.setdefault("rv_contrarian_historial", [])

    if st.button("🔀 Nuevo intento (reordenar acciones)", key="rv_contrarian_nuevo"):
        orden_nuevo = list(RV_CONTRARIAN)
        random.shuffle(orden_nuevo)
        st.session_state["rv_contrarian_orden"] = orden_nuevo

    orden_b = st.session_state["rv_contrarian_orden"]
    st.dataframe(
        pd.DataFrame([
            {
                "Acción": l,
                "Performance año pasado": f"{fmt_cl(RV_CONTRARIAN[l]['ly'], '+.0%')}",
                "Performance 6 meses después": f"{fmt_cl(RV_CONTRARIAN[l]['m6'], '+.0%')}",
            }
            for l in orden_b
        ]),
        hide_index=True, use_container_width=True,
    )
    st.caption(
        "En el momento de decidir solo conocerías la columna \"año pasado\". La de "
        "\"6 meses después\" es lo que efectivamente pasó — el sistema la usa para "
        "evaluar tu cartera; elegir mirándola es hacerse trampa."
    )

    seleccion_b = st.multiselect(
        f"Elige las {RV_CONTRARIAN_N} acciones de tu cartera contrarian "
        "(las peores del año pasado):",
        options=orden_b,
        key="rv_contrarian_seleccion",
    )

    if st.button("✅ Evaluar cartera", key="rv_contrarian_evaluar"):
        if len(seleccion_b) != RV_CONTRARIAN_N:
            st.error(
                f"⚠️ Elige exactamente {RV_CONTRARIAN_N} acciones (llevas {len(seleccion_b)})."
            )
        else:
            elegidas_b = set(seleccion_b)
            correctas_b = set(RV_CONTRARIAN_PEORES)
            ret_usuario = _rv_contrarian_retorno(list(elegidas_b))
            faltaron_b = correctas_b - elegidas_b
            sobraron_b = elegidas_b - correctas_b

            if elegidas_b == correctas_b:
                st.success(
                    f"✅ Correcto: elegiste las {RV_CONTRARIAN_N} peores del año pasado "
                    f"(**{', '.join(sorted(correctas_b))}**)."
                )
                acierto_b = 1.0
            else:
                st.warning(
                    "Parcialmente correcto: marcaste "
                    f"**{', '.join(sorted(sobraron_b))}** en vez de "
                    f"**{', '.join(sorted(faltaron_b))}**. Igual calculo el retorno de tu cartera."
                )
                acierto_b = len(elegidas_b & correctas_b) / RV_CONTRARIAN_N

            st.dataframe(
                pd.DataFrame([
                    {"Cartera": "Tuya",
                     "Acciones": ", ".join(sorted(elegidas_b)),
                     "Retorno 6 meses (equal-weight)": f"{fmt_cl(ret_usuario, '+.2%')}"},
                    {"Cartera": "Contrarian (5 peores reales)",
                     "Acciones": ", ".join(sorted(correctas_b)),
                     "Retorno 6 meses (equal-weight)": f"{fmt_cl(RV_CONTRARIAN_RET_PEORES, '+.2%')}"},
                    {"Cartera": "Momentum (5 mejores)",
                     "Acciones": ", ".join(sorted(RV_CONTRARIAN_MEJORES)),
                     "Retorno 6 meses (equal-weight)": f"{fmt_cl(RV_CONTRARIAN_RET_MEJORES, '+.2%')}"},
                ]),
                hide_index=True, use_container_width=True,
            )
            st.caption(
                f"En estos datos ganó la cartera **contrarian**: "
                f"{fmt_cl(RV_CONTRARIAN_RET_PEORES, '+.1%')} vs. {fmt_cl(RV_CONTRARIAN_RET_MEJORES, '+.1%')} de "
                f"momentum ({fmt_cl((RV_CONTRARIAN_RET_PEORES - RV_CONTRARIAN_RET_MEJORES), '+.1%')} de "
                "diferencia). Las que más cayeron el año pasado (G −20%, M −11%) rebotaron "
                "(+3% cada una a 6 meses), mientras que las estrellas del año pasado se dieron "
                "vuelta (J: +14% → −8%; E: +10% → −3%). Es el patrón de **mean reversion**: "
                "en este set no hubo persistencia del ganador, y comprar barato al que nadie "
                "quería pagó. No es una ley — es el resultado de este ejercicio puntual, que "
                "ilustra por qué un value investor mira al que el mercado castigó."
            )

            st.session_state["rv_contrarian_historial"].append({
                "Intento": len(st.session_state["rv_contrarian_historial"]) + 1,
                "Tu cartera": ", ".join(sorted(elegidas_b)),
                "Tu retorno 6m": f"{fmt_cl(ret_usuario, '+.2%')}",
                "Acierto vs 5 peores": f"{fmt_cl(acierto_b, '.0%')}",
            })

    if st.session_state["rv_contrarian_historial"]:
        st.dataframe(
            pd.DataFrame(st.session_state["rv_contrarian_historial"]),
            hide_index=True, use_container_width=True,
        )

    with st.expander("📟 Cómo se haría esto en Bloomberg"):
        _tabla_bloomberg([
            ("EQS", "Equity Screening: filtros cuantitativos sobre un universo (PE, PB, yield, deuda) que se guardan y re-corren", "Automatizar el Módulo A — un screen con PE < 1/yield_AAA y PE < 0,4·PE_5a en vez de acción por acción"),
            ("FA", "Financial Analysis: estados financieros y ratios históricos de una empresa, incluida la serie de PE", "Obtener el PE actual y el PE promedio de 5 años que pide el screener"),
            ("RV", "Relative Valuation: múltiplos de la empresa contra un grupo de comparables", "Ver si un PE bajo es realmente barato o es todo el sector el que cotiza deprimido"),
            ("PORT", "Portfolio & Risk Analytics: carga una cartera y calcula retorno, atribución y riesgo en cualquier ventana", "Backtestear la cartera contrarian contra la momentum del Módulo B sobre datos reales"),
            ("TRA", "Total Return Analysis: retorno total de un activo o cartera entre dos fechas", "Medir el retorno a 6 meses de cada pata, como en el Módulo B"),
        ])


# --- Tab 10: Defensa Top-Down (pestaña propia) ---
if _seccion == "Defensa Top-Down":
    st.header("Defensa Top-Down")

    # Misma puerta y mismo desbloqueo que Divisas y Mesa de Dinero; corta con
    # st.stop() por el mismo motivo que allá (código al nivel del módulo).
    if not _puerta_de_acceso("dtd", PRIVADO_DEFENSA):
        st.stop()

    st.caption(
        "Espacio de trabajo para la Tarea de Inversiones \"Análisis Top-Down y "
        "Defensa de Inversión\" (FEN U. de Chile). Las 16 preguntas de sensibilidad "
        "de mercado están transcritas EXACTO del enunciado; cada una se contesta con "
        "un widget de decisión + una nota corta. Caso: una farmacéutica global (no "
        f"chilena). Entrega: {DEFENSA_TOPDOWN_ENTREGA}. Esto no califica "
        "correcto/incorrecto — no hay pauta, la tesis se defiende por juicio."
    )
    render_defensa_topdown()


# FRI 2.0 · plantilla de página: al final, las notas metodológicas largas en un solo desplegable (fri2.estilos).
if _MODO_FRI and fri_ui.modo_configurado() == "fri2":
    import fri2.estilos as _estilos_fri2_final
    _estilos_fri2_final.volcar_metodologia()
    _estilos_fri2_final.pie_derechos(AUTORA)   # aviso de derechos de autor al pie de todas las pantallas
