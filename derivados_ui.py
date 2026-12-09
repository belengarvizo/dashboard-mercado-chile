"""
Sección «Derivados» del dashboard: una cadena de opciones REAL, en vivo, con Black-Scholes contra el precio real
de mercado.

PARA QUÉ EXISTE
    Sigue el módulo de derivados de un curso de mercado de capitales (qué es una opción, la cadena de opciones de
    hoy, el modelo de Black-Scholes y la volatilidad implícita), con el mismo criterio de las otras secciones: los
    datos son reales, no un ejemplo con valores inventados.

POR QUÉ ESTA SECCIÓN ES DISTINTA A LAS DEMÁS
    Todas las otras secciones leen de la base (df_macro, df_precios), que el cron diario llena de antemano. Acá NO:
    una opción es un contrato con strike y vencimiento fijos, así que "la cadena de opciones de hoy" son contratos
    DISTINTOS a los de ayer. No existe una serie histórica real de la cadena completa (nadie la ha bajado desde
    antes), y guardar una tabla con cientos de combinaciones de strike y vencimiento todos los días es un proyecto
    aparte. Por eso esta sección consulta a Yahoo Finance EN VIVO, cada vez que se abre, y muestra solo el estado
    de HOY: no hay gráfico de evolución ni selector de período, porque no hay con qué compararlo.

DE DÓNDE SALEN LOS DATOS (todos reales; ninguno es de ejemplo)
    - La cadena de opciones de hoy (strikes, primas, bid/ask, volumen, interés abierto, volatilidad implícita que
      calcula el propio Yahoo) para 5 ETFs ya seguidos en otras secciones (catalogo_derivados.SUBYACENTES).
    - El precio del subyacente en vivo, también de Yahoo Finance.
    - La tasa libre de riesgo: la curva real del Tesoro de EEUU (tabla series_macro, la misma de Renta Fija),
      interpolada al plazo exacto de cada opción.
    - La volatilidad REALIZADA (histórica) del subyacente: medida con el mismo motor de Renta Fija y Renta
      Variable (renta_fija.volatilidad_anualizada) sobre los precios que ya trae la base.
    - SIN DATOS: historial de la cadena de opciones (ver arriba), dividendos del subyacente (Black-Scholes acá no
      los descuenta), opciones americanas (se ejercen antes del vencimiento; el modelo solo vale para europeas).

DECISIONES DE DISEÑO
    - La matemática de Black-Scholes vive en black_scholes.py (sin Streamlit, sin red, con sus pruebas). Acá se
      arma la pantalla y se hace la única llamada en vivo del módulo.
    - Las llamadas a Yahoo están cacheadas con un TTL corto (ver _TTL_CADENA): lo justo para que cambiar de
      vencimiento o de strike en la misma sesión no dispare una llamada nueva cada vez, pero sin servir un precio
      de hace horas como si fuera de ahora.
    - Los controles son solo de vista (qué subyacente, qué vencimiento, qué strike, cuántos strikes mostrar): no
      hay campos para inventar un precio o una volatilidad.
    - Selector de pasos con st.segmented_control (no st.tabs), estado bajo claves que empiezan con dv_.
    - Sin signo «$» en los textos: Streamlit lo toma como fórmula matemática.
"""
from __future__ import annotations
from formato_numerico import cifra, fmt_cl  # Fase H: separadores chilenos en textos

import math

import pandas as pd
import streamlit as st

import black_scholes as bs
import politica_fuentes as pf  # M-Y1
import reloj
import renta_fija as rf
import tiempo_al_vencimiento as tv  # H3-D2: T continuo ACT/365F hasta el cierre de negociación
import renta_fija_ui as rfui
from catalogo_derivados import SUBYACENTES, nombre_de

PASOS = ["1. Qué es una opción", "2. La cadena de opciones hoy", "3. Black-Scholes contra el mercado"]

# TTL corto a propósito: es la única sección que llama a una fuente externa EN VIVO (no desde la base). 5 minutos
# alcanza para que navegar entre pasos en la misma sesión no dispare una llamada nueva cada vez, sin servir un
# precio de hace horas como si fuera el de ahora.
_TTL_CADENA = 300
_TIMEOUT_YAHOO = 8  # igual de corto que el resto del dashboard cuando hay un usuario esperando (ver app/dashboard.py)

CANTIDADES_DE_STRIKES = {"10 strikes alrededor del precio": 10, "25 strikes alrededor del precio": 25, "Todos": None}


# ---------------------------------------------------------------------------
# Las únicas llamadas en vivo del dashboard: Yahoo Finance, cacheadas con TTL corto
# ---------------------------------------------------------------------------
@st.cache_data(ttl=_TTL_CADENA, show_spinner=False)
def _vencimientos_disponibles(ticker: str) -> tuple[str, ...]:
    """Las fechas de vencimiento que Yahoo tiene listadas HOY para este subyacente, o () si falla."""
    if not pf.yahoo_autorizado():   # M-Y1: sin consultas en vivo a Yahoo
        return ()
    try:
        import yfinance as yf
        return tuple(yf.Ticker(ticker).options)
    except Exception:
        return ()


@st.cache_data(ttl=_TTL_CADENA, show_spinner=False)
def _cadena_de_opciones(ticker: str, vencimiento: str):
    """(calls, puts) como DataFrames de Yahoo, o (None, None) si falla. No se reprocesa acá: se devuelve tal cual
    viene, y cada paso toma de ahí lo que necesita."""
    if not pf.yahoo_autorizado():   # M-Y1: sin consultas en vivo a Yahoo
        return None, None
    try:
        import yfinance as yf
        cadena = yf.Ticker(ticker).option_chain(vencimiento)
        return cadena.calls, cadena.puts
    except Exception:
        return None, None


@st.cache_data(ttl=_TTL_CADENA, show_spinner=False)
def _precio_en_vivo_con_hora(ticker: str):
    """(último precio del subyacente, instante de ese precio con zona) en vivo, o None si falla. Se piden barras de 1
    minuto para saber A QUÉ HORA es el precio (una barra diaria solo trae la fecha): el instante de valoración de
    Black-Scholes es el de este precio, no «ahora» (H3-D2)."""
    if not pf.yahoo_autorizado():   # M-Y1: sin consultas en vivo a Yahoo
        return None
    try:
        import yfinance as yf
        subyacente = yf.Ticker(ticker)
        # Primero el día en curso (≈390 barras); solo si viene vacío (por ejemplo, antes de la apertura) se piden 5 días.
        historico = subyacente.history(period="1d", interval="1m", timeout=_TIMEOUT_YAHOO)
        if historico is None or historico.empty:
            historico = subyacente.history(period="5d", interval="1m", timeout=_TIMEOUT_YAHOO)
        if historico is None or historico.empty or pd.isna(historico["Close"].iloc[-1]):
            return None
        inicio = pd.Timestamp(historico.index[-1])
        if inicio.tzinfo is None:
            return float(historico["Close"].iloc[-1]), None       # sin zona no se inventa la hora: «hora no informada»
        # La barra se fecha con su INICIO; su cierre es el precio al FINAL del minuto (tv.instante_del_cierre_de_barra).
        return float(historico["Close"].iloc[-1]), tv.instante_del_cierre_de_barra(inicio.to_pydatetime())
    except Exception:
        return None


def _precio_en_vivo(ticker: str) -> float | None:
    """El último precio del subyacente, en vivo (no el cierre de ayer que trae la base)."""
    con_hora = _precio_en_vivo_con_hora(ticker)
    return None if con_hora is None else con_hora[0]


# ---------------------------------------------------------------------------
# Tasa libre de riesgo: la curva real del Tesoro, interpolada al plazo exacto de la opción
# ---------------------------------------------------------------------------
def _tasa_libre_para(macro: pd.DataFrame, plazo_anios: float) -> tuple[float, bool] | None:
    """(tasa en decimal, se_recorto_al_plazo_minimo_de_la_curva) para el plazo pedido, o None sin datos.

    La curva real empieza en 1 mes (~0,083 años): una opción que vence en menos de eso usa igual la tasa a 1 mes
    (no hay una más corta en la base), y el segundo valor avisa que se hizo esa aproximación."""
    actual = rfui._curva_actual(macro)
    if actual is None:
        return None
    _, _, curva = actual
    minimo, maximo = float(curva.index.min()), float(curva.index.max())
    plazo_usado = min(max(plazo_anios, minimo), maximo)
    return rf.interpolar_tasa(curva, plazo_usado), plazo_usado != plazo_anios


# ---------------------------------------------------------------------------
# Controles compartidos (subyacente + vencimiento)
# ---------------------------------------------------------------------------
def _elegir_subyacente_y_vencimiento(clave: str) -> tuple[str, str] | None:
    ticker = st.selectbox(
        "Subyacente", list(SUBYACENTES), key=f"dv_subyacente_{clave}", format_func=lambda t: f"{t} · {nombre_de(t)}",
    )
    vencimientos = _vencimientos_disponibles(ticker)
    if not vencimientos:
        rfui._sin_datos(f"los vencimientos de {ticker} (Yahoo Finance no respondió)")
        return None
    # Por defecto, el primer vencimiento que NO sea hoy mismo: un contrato que vence hoy todavía tiene horas de
    # mercado por delante, pero _dias_al_vencimiento (en días completos) le da T=0, con lo que Black-Scholes deja
    # de poder explicar su precio (ver la nota en _paso_black_scholes). Igual se puede elegir a propósito.
    no_hoy = [i for i, v in enumerate(vencimientos) if _dias_al_vencimiento(v, ticker) > 0]
    vencimiento = st.selectbox("Vencimiento", vencimientos, index=no_hoy[0] if no_hoy else 0, key=f"dv_vencimiento_{clave}")
    return ticker, vencimiento


def _dias_al_vencimiento(vencimiento: str, ticker: str = "SPY") -> int:
    """Días COMPLETOS que quedan hasta el horizonte del modelo (cierre de negociación del día de vencimiento), medidos
    desde ahora. Solo para mostrar y para elegir el vencimiento por defecto: la valorización usa T continuo (tv.anios)."""
    return tv.dias_completos(tv.anios(tv.horizonte(ticker, vencimiento), reloj.ahora_utc()))


# ---------------------------------------------------------------------------
# Paso 1: qué es una opción
# ---------------------------------------------------------------------------
def _paso_concepto() -> None:
    st.markdown(
        "Una **opción** da el derecho, pero no la obligación, de comprar o vender un activo a un precio fijado de "
        "antemano (el **strike**), antes o en una fecha futura (el **vencimiento**). Quien la compra paga una "
        "**prima** hoy por ese derecho; quien la vende (el emisor) cobra la prima y asume la obligación si la otra "
        "parte decide ejercer."
    )
    st.markdown(
        "**Call** = derecho a *comprar* al strike. Conviene ejercerlo si el precio de mercado terminó por encima "
        "del strike. **Put** = derecho a *vender* al strike. Conviene ejercerlo si el precio de mercado terminó "
        "por debajo. Una opción cuyo ejercicio ya conviene HOY (un call con el subyacente sobre el strike, o un "
        "put con el subyacente bajo el strike) está **en dinero** (*in the money*, ITM); si no conviene, está "
        "**fuera de dinero** (*out of the money*, OTM)."
    )
    st.markdown(
        "El precio de una opción tiene dos partes: el **valor intrínseco** (lo que valdría si se ejerciera ahora "
        "mismo: max(precio − strike, 0) en un call) y el **valor de tiempo** (lo que se paga de más por la "
        "posibilidad de que, antes del vencimiento, el precio se mueva a favor). El valor de tiempo se reduce "
        "todos los días (eso se llama *theta*) y llega a cero justo en el vencimiento."
    )
    st.info(
        "Las opciones del mundo real (las que emite una bolsa, como las de esta sección) son **americanas**: se "
        "pueden ejercer en cualquier momento antes del vencimiento, no solo al final. Black-Scholes, el modelo del "
        "paso 3, está pensado para opciones **europeas** (solo al vencimiento). Es la aproximación más usada en la "
        "práctica y en la que se basa toda esta sección, pero es una simplificación: el modelo exacto para una "
        "americana es más complejo y no está implementado acá."
    )


# ---------------------------------------------------------------------------
# Paso 2: la cadena de opciones hoy
# ---------------------------------------------------------------------------
_COLUMNAS_CADENA = {
    "strike": "Strike", "lastPrice": "Último", "bid": "Bid", "ask": "Ask",
    "volume": "Volumen", "openInterest": "Interés abierto", "impliedVolatility": "Vol. implícita (Yahoo)",
}


def _preparar_tabla(cruda: pd.DataFrame, spot: float, cuantos: int | None) -> pd.DataFrame:
    tabla = cruda[list(_COLUMNAS_CADENA)].rename(columns=_COLUMNAS_CADENA).copy()
    tabla["En dinero"] = cruda["inTheMoney"].map({True: "Sí", False: "No"})
    tabla["Vol. implícita (Yahoo)"] = (tabla["Vol. implícita (Yahoo)"] * 100).round(1)
    tabla = tabla.sort_values("Strike").reset_index(drop=True)
    if cuantos is not None:
        cerca = (tabla["Strike"] - spot).abs().sort_values().index[:cuantos]
        tabla = tabla.loc[sorted(cerca)]
    return tabla


# Decimales con que se muestra cada columna de la cadena (formato chileno: coma decimal y punto de miles).
_DECIMALES_CADENA = {"Strike": 2, "Último": 2, "Bid": 2, "Ask": 2, "Volumen": 0, "Interés abierto": 0}


def _cadena_para_mostrar(tabla: pd.DataFrame) -> pd.DataFrame:
    """La misma tabla con las cifras escritas en formato chileno («6,41», «25.442», «18,2%»). Solo presentación: los
    cálculos usan la tabla numérica de _preparar_tabla. Un dato vacío se muestra como «—»."""
    vista = tabla.copy()
    for columna, decimales in _DECIMALES_CADENA.items():
        vista[columna] = [cifra(v, decimales) if pd.notna(v) else "—" for v in tabla[columna]]
    vista["Vol. implícita (Yahoo)"] = [f"{cifra(v, 1)}%" if pd.notna(v) else "—" for v in tabla["Vol. implícita (Yahoo)"]]
    return vista


def _paso_cadena(macro: pd.DataFrame) -> None:
    st.markdown(
        "La **cadena de opciones** de hoy: todos los contratos de call y de put que se transan ahora mismo sobre "
        "un subyacente, para un vencimiento elegido. Es información en vivo de la bolsa, no un dato que se guarde "
        "día a día en este dashboard (ver el porqué arriba, en la descripción de la sección)."
    )
    elegido = _elegir_subyacente_y_vencimiento("cadena")
    if elegido is None:
        return
    ticker, vencimiento = elegido
    spot = _precio_en_vivo(ticker)
    calls, puts = _cadena_de_opciones(ticker, vencimiento)
    if spot is None or calls is None or calls.empty:
        rfui._sin_datos(f"la cadena de opciones de {ticker} para el {vencimiento} (Yahoo Finance no respondió)")
        return

    dias = _dias_al_vencimiento(vencimiento, ticker)
    instante_spot = (_precio_en_vivo_con_hora(ticker) or (None, None))[1]
    h = tv.horizonte(ticker, vencimiento)
    T = tv.anios(h, reloj.ahora_utc())
    c1, c2 = st.columns(2)
    c1.metric(f"Último precio de {ticker}", f"{rfui._fmt(spot, 2)}")
    c2.metric("Días al vencimiento", f"{dias}", help=f"Tiempo hasta el cierre de negociación del día de vencimiento: "
              f"{tv.texto_de_tiempo(T)}.")
    st.caption(f"Vencimiento: {vencimiento} · Subyacente: {nombre_de(ticker)} · Precio del subyacente de las "
               f"{_hora_de(instante_spot)} (Yahoo Finance).")

    cuantos_nombre = st.radio("Cuántos strikes mostrar", list(CANTIDADES_DE_STRIKES), horizontal=True, key="dv_cuantos_strikes")
    cuantos = CANTIDADES_DE_STRIKES[cuantos_nombre]

    st.subheader("Calls")
    rfui._tabla(_cadena_para_mostrar(_preparar_tabla(calls, spot, cuantos)), numericas=list(_COLUMNAS_CADENA.values())[1:], mostrar_todo=True)
    if puts is not None and not puts.empty:
        st.subheader("Puts")
        rfui._tabla(_cadena_para_mostrar(_preparar_tabla(puts, spot, cuantos)), numericas=list(_COLUMNAS_CADENA.values())[1:], mostrar_todo=True)

    st.caption(
        "**Último** = precio de la última operación cerrada (puede ser de hace rato si el contrato no se transa seguido); "
        "**Bid/Ask** = lo que un comprador ofrece pagar y un vendedor pedir ahora mismo, la referencia más fresca. "
        "**Vol. implícita (Yahoo)** es la que calcula el propio Yahoo con su modelo: en el paso 3 se calcula la de un "
        "contrato puntual con Black-Scholes y se compara."
    )


# ---------------------------------------------------------------------------
# Paso 3: Black-Scholes contra el mercado
# ---------------------------------------------------------------------------
def _precio_de_mercado(fila: pd.Series) -> float | None:
    """Precio de referencia de un contrato: el punto medio entre bid y ask si los hay (más fresco), si no el último
    precio transado. None si no hay ningún dato utilizable."""
    bid, ask, ultimo = float(fila["bid"]), float(fila["ask"]), float(fila["lastPrice"])
    if bid > 0 and ask > 0:
        return (bid + ask) / 2
    return ultimo if ultimo > 0 else None


def _hora_de(instante) -> str:
    """«27-11-2026 15:58 ET (17:58 Santiago)», o «hora no informada»."""
    if instante is None:
        return "hora no informada"
    ny = instante.astimezone(reloj.ZONA_NUEVA_YORK)
    return f"{ny:%d-%m-%Y %H:%M} ET ({instante.astimezone(reloj.ZONA_SANTIAGO):%H:%M} Santiago)"


# UMBRAL OPERATIVO DE ADVERTENCIA, no una garantía: una última operación más antigua que esto respecto del instante de
# valoración se advierte como no contemporánea; una más reciente tampoco prueba que lo sea (solo no se advierte).
_ANTIGUEDAD_MAXIMA_DE_COTIZACION = pd.Timedelta(minutes=30)


def _avisar_precio_no_contemporaneo(fila: pd.Series, valoracion) -> None:
    """H3-D2: distingue la hora del precio de la opción del instante de valoración. Bid/ask: Yahoo no informa su hora.
    Último transado: si es mucho más antiguo que el precio del subyacente, se advierte que no son contemporáneos."""
    bid, ask = float(fila["bid"]), float(fila["ask"])
    if bid > 0 and ask > 0:
        st.caption("Precio de la opción: punto medio bid/ask. Yahoo Finance no informa la hora de esa cotización, así que no "
                   "se puede afirmar que sea contemporánea del precio del subyacente.")
        return
    ultima = pd.Timestamp(fila["lastTradeDate"]) if "lastTradeDate" in fila and pd.notna(fila["lastTradeDate"]) else None
    if ultima is None:
        st.caption("Precio de la opción: última operación, sin hora informada.")
        return
    if ultima.tzinfo is None:
        ultima = ultima.tz_localize("UTC")
    if pd.Timestamp(valoracion) - ultima > _ANTIGUEDAD_MAXIMA_DE_COTIZACION:
        st.warning(f"Precio de la opción: la última operación es del {_hora_de(ultima.to_pydatetime())}, anterior al precio "
                   "del subyacente. **No son contemporáneos**: la comparación con Black-Scholes y la volatilidad implícita "
                   "mezclan momentos distintos.")
    else:
        st.caption(f"Precio de la opción: última operación del {_hora_de(ultima.to_pydatetime())}.")


# Volatilidad implícita que informa Yahoo: referencia del PROVEEDOR, no valor verdadero ni validación del cálculo propio.
# Se compara solo si ambas son válidas: números finitos dentro del mismo rango que acepta el despeje de Black-Scholes.
# Ese rango (0,1 % a 500 %) es un criterio OPERATIVO del algoritmo de FRI (límites de búsqueda del despeje), no un
# límite financiero universal: una volatilidad fuera de él no es imposible, solo queda fuera de lo que FRI evalúa.
VOL_VALIDA_MIN, VOL_VALIDA_MAX = bs.VOLATILIDAD_MINIMA, bs.VOLATILIDAD_MAXIMA
CAUSAS_POSIBLES = ("la convención de tiempo al vencimiento, el precio de referencia de la opción o del subyacente, los "
                   "dividendos, el modelo usado o que las cotizaciones no sean contemporáneas")


def _vol_valida(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and VOL_VALIDA_MIN <= v <= VOL_VALIDA_MAX else None


def comparacion_con_yahoo(vol_modelo, vol_yahoo) -> str:
    """Texto que compara la volatilidad implícita propia con la que informa Yahoo, sin calificar la diferencia
    ni atribuirle una causa. La diferencia se calcula con las cifras redondeadas que se muestran (27.5% − 11.2% = 16.3
    puntos), para que el lector pueda rehacer la resta."""
    propia, yahoo = _vol_valida(vol_modelo), _vol_valida(vol_yahoo)
    if propia is None or yahoo is None:
        return ("Yahoo Finance no informa una volatilidad implícita válida para este contrato (o no se pudo despejar la "
                "propia), así que no se comparan. Se considera válida una volatilidad entre 0,1 y 500 por ciento: es el "
                "criterio operativo del algoritmo de FRI, no un límite financiero universal.")
    a, b = round(propia * 100, 1), round(yahoo * 100, 1)
    diferencia = round(a - b, 1)
    if diferencia == 0:
        cifra = "Diferencia: 0,0 puntos porcentuales."
    else:
        cifra = (f"Diferencia: {fmt_cl(abs(diferencia), '.1f')} puntos porcentuales ({fmt_cl(a, '.1f')}% − {fmt_cl(b, '.1f')}%; la propia está "
                 f"{'por sobre' if diferencia > 0 else 'por debajo de'} la del proveedor).")
    return (f"Referencia del proveedor: Yahoo Finance informa una volatilidad implícita de {fmt_cl(b, '.1f')}% para este contrato, "
            f"calculada con su propio método; no es un valor verdadero ni sirve para validar el cálculo de esta página. "
            f"{cifra} Las diferencias pueden originarse en {CAUSAS_POSIBLES}; con los datos disponibles no se puede "
            f"determinar cuál explica la de este contrato.")


def _paso_black_scholes(macro: pd.DataFrame, precios: pd.DataFrame) -> None:
    st.markdown(
        "**Black-Scholes** calcula cuánto *debería* valer una opción a partir de cinco datos: el precio de hoy del "
        "subyacente, el strike, el tiempo al vencimiento, la tasa libre de riesgo y la volatilidad esperada. De "
        "esos cinco, los cuatro primeros se observan; la volatilidad no se observa, hay que suponerla."
    )
    elegido = _elegir_subyacente_y_vencimiento("bs")
    if elegido is None:
        return
    ticker, vencimiento = elegido
    spot = _precio_en_vivo(ticker)
    calls, puts = _cadena_de_opciones(ticker, vencimiento)
    if spot is None or calls is None or calls.empty:
        rfui._sin_datos(f"la cadena de opciones de {ticker} para el {vencimiento} (Yahoo Finance no respondió)")
        return

    tipo_nombre = st.radio("Tipo de opción", ["Call", "Put"], horizontal=True, key="dv_tipo")
    tipo = tipo_nombre.lower()
    tabla_elegida = calls if tipo == "call" else puts
    if tabla_elegida is None or tabla_elegida.empty:
        rfui._sin_datos(f"los {tipo_nombre.lower()}s de {ticker} para el {vencimiento}")
        return
    strikes = sorted(tabla_elegida["strike"].unique())
    strike_por_defecto = min(strikes, key=lambda k: abs(k - spot))
    strike = st.selectbox("Strike", strikes, index=strikes.index(strike_por_defecto), key="dv_strike",
                          format_func=lambda k: f"{rfui._fmt(k, 2)}" + (" (el más cercano al precio actual)" if k == strike_por_defecto else ""))
    fila = tabla_elegida[tabla_elegida["strike"] == strike].iloc[0]
    precio_mercado = _precio_de_mercado(fila)
    if precio_mercado is None:
        rfui._sin_datos("un precio de mercado utilizable para este contrato (ni bid/ask ni última operación)")
        return

    # H3-D2: un solo T (años ACT/365F hasta el cierre de negociación del día de vencimiento), medido desde el instante
    # del precio del subyacente. Es el mismo T para la tasa, el precio teórico, la volatilidad implícita y las griegas.
    instante_spot = (_precio_en_vivo_con_hora(ticker) or (None, None))[1]
    valoracion, del_precio = tv.instante_de_valoracion(instante_spot)
    h = tv.horizonte(ticker, vencimiento)
    T = tv.anios(h, valoracion)
    consulta = reloj.ahora_utc()
    if tv.vencido_al_consultar(h, consulta):
        st.warning(
            f"**Contrato vencido**: su negociación terminó el {_hora_de(h.cierre_de_negociacion)}. Lo que sigue es una "
            f"**valorización histórica** al {_hora_de(valoracion)}, no una valorización vigente."
        )
    elif pd.Timestamp(consulta) - pd.Timestamp(valoracion) > _ANTIGUEDAD_MAXIMA_DE_COTIZACION:
        st.info(f"Valorización al último precio disponible del subyacente ({_hora_de(valoracion)}), no al momento de la "
                f"consulta ({_hora_de(consulta)}).")
    if tv.terminado(h, valoracion):
        st.warning(
            "El horizonte de este contrato **ya terminó** al instante de valoración: T = 0. Black-Scholes solo da el **valor "
            "intrínseco** con el precio de ese instante, que NO es la liquidación contractual (esta depende del precio al "
            "cierre y de las decisiones de ejercicio). No se despeja volatilidad implícita ni se calculan griegas."
        )
    _avisar_precio_no_contemporaneo(fila, valoracion)
    tasa = _tasa_libre_para(macro, T)
    if tasa is None:
        rfui._sin_datos("la curva de tasas del Tesoro para calcular la tasa libre de riesgo")
        return
    r, tasa_recortada = tasa

    vol_realizada = None
    if ticker in precios:
        vol_pct = rf.volatilidad_anualizada(precios[ticker])
        vol_realizada = vol_pct / 100 if vol_pct is not None else None

    vol_implicita = bs.volatilidad_implicita(precio_mercado, spot, strike, T, r, tipo) if T > 0 else None

    st.subheader("Los cinco datos de Black-Scholes para este contrato")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Subyacente (S)", f"{rfui._fmt(spot, 2)}")
    c2.metric("Strike (K)", f"{rfui._fmt(strike, 2)}")
    c3.metric("Tiempo al vencimiento (T)", tv.texto_de_tiempo(T), help=f"T = {fmt_cl(T, '.6f')} años (ACT/365F).")
    c4.metric("Tasa libre de riesgo (r)", f"{fmt_cl(r * 100, '.2f')}%")
    c5.metric("Precio de mercado", f"{rfui._fmt(precio_mercado, 2)}")
    if tasa_recortada:
        st.caption(
            "La tasa usada es la del plazo más corto que tiene la curva real (1 mes): este contrato vence antes de eso "
            "y no hay una tasa más corta en la base."
        )
    st.caption(
        f"Instante de consulta: {_hora_de(consulta)}. Instante de valoración: {_hora_de(valoracion)}"
        + (" (el del último precio del subyacente)." if del_precio else " (no se conoce la hora del precio del subyacente: "
           "se usa el momento de la consulta).")
        + f" Horizonte: {_hora_de(h.cierre_de_negociacion)} (cierre de negociación). Plazo de ejercicio: "
        f"{_hora_de(h.plazo_de_ejercicio)} (regla general de FINRA; los intermediarios pueden fijar uno anterior; el modelo no "
        "lo usa). " + " ".join(h.aproximaciones)
    )

    st.subheader("Dos volatilidades, dos precios")
    if vol_realizada is not None:
        precio_con_realizada = bs.precio(spot, strike, T, r, vol_realizada, tipo)
        st.markdown(
            f"**Con la volatilidad REALIZADA** (lo que el precio de {ticker} se movió de verdad en el último año: "
            f"{fmt_cl(vol_realizada * 100, '.1f')}%), Black-Scholes da un precio teórico de **{rfui._fmt(precio_con_realizada, 2)}**, "
            f"contra un precio de mercado de **{rfui._fmt(precio_mercado, 2)}**."
            + (" El mercado paga más de lo que la volatilidad pasada justificaría."
               if precio_mercado > precio_con_realizada
               else " El mercado paga menos de lo que la volatilidad pasada justificaría."
               if precio_mercado < precio_con_realizada else "")
        )
    else:
        st.info(f"No hay suficiente historial de precios de {ticker} en la base para medir su volatilidad realizada.")

    if vol_implicita is not None:
        st.markdown(
            f"**Despejando al revés** — qué volatilidad hace que Black-Scholes dé exactamente el precio de mercado — "
            f"sale una **volatilidad implícita de {fmt_cl(vol_implicita * 100, '.1f')}%**."
        )
        st.caption(comparacion_con_yahoo(vol_implicita, fila.get("impliedVolatility")))
        if vol_realizada is not None:
            diferencia = (vol_implicita - vol_realizada) * 100
            if abs(diferencia) < 0.05:
                comparacion = "prácticamente igual a la realizada"
            else:
                comparacion = f"{fmt_cl(abs(diferencia), '.1f')} puntos {'por sobre' if diferencia > 0 else 'por debajo de'} la realizada"
            st.caption(
                f"La implícita está {comparacion}. Que la implícita sea mayor es lo más común: el mercado suele cobrar "
                "un premio por la incertidumbre futura, no solo repetir lo que ya pasó. Se conoce como *prima de riesgo "
                "de volatilidad*."
            )
    else:
        st.info(
            "No se pudo despejar una volatilidad implícita para este contrato: su precio de mercado está fuera de lo "
            "que Black-Scholes puede explicar con una volatilidad entre 0,1% y 500%, el rango de búsqueda de FRI (un "
            "criterio operativo del algoritmo, no un límite financiero universal). Pasa sobre todo en contratos con muy "
            "poca liquidez, donde el precio mostrado no es confiable."
        )

    if vol_implicita is not None:
        g = bs.griegas(spot, strike, T, r, vol_implicita, tipo)
        st.subheader("Las griegas de este contrato")
        st.caption("Calculadas con la volatilidad implícita (la que hace que el modelo calce con el precio de mercado).")
        d1, d2, d3, d4, d5 = st.columns(5)
        d1.metric("Delta", f"{fmt_cl(g.delta, '+.3f')}", help="Cuánto cambia el precio de la opción por 1 que sube el subyacente.")
        d2.metric("Gamma", f"{fmt_cl(g.gamma, '.4f')}", help="Cuánto cambia el delta por 1 que sube el subyacente.")
        d3.metric("Theta (por día)", f"{fmt_cl(g.theta, '+.3f')}", help="Cuánto pierde la opción de valor cada día que pasa, solo por el paso del tiempo.")
        d4.metric("Vega (por 1 pp de vol.)", f"{fmt_cl(g.vega, '+.3f')}", help="Cuánto cambia el precio si la volatilidad sube 1 punto porcentual.")
        d5.metric("Rho (por 1 pp de tasa)", f"{fmt_cl(g.rho, '+.3f')}", help="Cuánto cambia el precio si la tasa libre de riesgo sube 1 punto porcentual.")

    st.info(
        "**Lo que este paso no hace:** no descuenta dividendos del subyacente, no corrige por ser una opción americana "
        "(se puede ejercer antes del vencimiento: aquí se valora con Black-Scholes europeo) y asume que la volatilidad es "
        "constante hasta el vencimiento. Ninguna de las tres es exactamente cierta en el mercado real; son las "
        "simplificaciones estándar de Black-Scholes. El tiempo se mide en años ACT/365F hasta el cierre de negociación "
        "del día de vencimiento, que es una aproximación del horizonte (ver arriba)."
    )


# ---------------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------------
# FRI 2.0 (fri2/derivados.py) dibuja su propia navegación y elige la subpestaña: la deja en esta clave de la sesión, en
# la misma ejecución, justo antes de que se dibuje esta pantalla. Entonces no se repiten el título «Derivados» ni su
# selector. Se lee y se borra (un solo uso), así la interfaz clásica nunca la ve. Sin la clave: pantalla completa.
CLAVE_SUBPESTANA_EXTERNA = "fri2_dv_subpestana_externa"


def render_derivados(df_macro: pd.DataFrame, df_precios: pd.DataFrame) -> None:
    """Tres subpestañas aprobadas (FRI_MASTER_SPEC §2.4): Valorización y Sensibilidades y escenarios usan el Financial
    Pricing Engine (pricing_ui.py); Mercado y volatilidad conserva los tres pasos de siempre sin cambios."""
    import pricing_ui  # import diferido: el motor solo se carga al abrir Derivados

    macro = rfui._recortar(df_macro)
    precios = rfui._precios_en_columnas(df_precios)
    externa = st.session_state.pop(CLAVE_SUBPESTANA_EXTERNA, None)
    if externa in pricing_ui.SUBPESTANAS:
        subpestana = externa
    else:
        st.header("Derivados")
        subpestana = st.segmented_control("Subpestaña de Derivados", pricing_ui.SUBPESTANAS, default=pricing_ui.SUBPESTANAS[0],
                                          key="dv_subpestana", label_visibility="collapsed") or pricing_ui.SUBPESTANAS[0]
    # I-2b: el motor usa además la UF y el dólar observado oficiales del BCCh (fuera del recorte de Renta fija).
    import pricing_formularios as pf_form
    macro_motor = df_macro[df_macro["nombre"].isin(set(macro["nombre"]) | {pf_form.NOMBRE_UF, pf_form.NOMBRE_DOLAR_OBSERVADO})]         if df_macro is not None and not df_macro.empty else macro
    if subpestana == pricing_ui.SUBPESTANAS[0]:
        pricing_ui.render_valorizacion(macro_motor, precios)
        return
    if subpestana == pricing_ui.SUBPESTANAS[1]:
        pricing_ui.render_sensibilidades(macro_motor, precios)
        return
    if not pf.yahoo_autorizado():   # M-Y1: la cadena de opciones y el precio vienen de Yahoo en vivo
        st.markdown(pf.html_no_disponible(
            "Subpestaña: Mercado y volatilidad (cadena de opciones de Yahoo Finance en vivo).",
            "Valorización y Sensibilidades y escenarios funcionan con el motor y datos que usted ingresa (origen MANUAL)."),
            unsafe_allow_html=True)
        return
    st.subheader("Mercado y volatilidad: la cadena de opciones de hoy")
    st.info(
        "Esta sección es distinta a las demás: en vez de leer la base, consulta a **Yahoo Finance en vivo** cada vez "
        "que se abre. Una opción es un contrato de strike y vencimiento fijos, así que no existe un historial propio "
        "que guardar: lo que se muestra es la cadena de **hoy**, nada más."
    )
    paso = st.segmented_control("Paso", PASOS, default=PASOS[0], key="dv_paso", label_visibility="collapsed") or PASOS[0]

    if paso == PASOS[0]:
        _paso_concepto()
    elif paso == PASOS[1]:
        _paso_cadena(macro)
    else:
        _paso_black_scholes(macro, precios)
