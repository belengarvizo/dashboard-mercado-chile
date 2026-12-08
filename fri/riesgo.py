"""Riesgo y derivados de FRI: «Panorama general» y «Correlaciones y diversificación».

Presentación sobre motores existentes; no hay un motor de portafolios ni de riesgo nuevo:
    market_data.calcular_retornos_reales / matriz_retornos_alineados   retornos diarios sin precios congelados, alineados
    renta_fija.estadisticas_de_retornos / retornos_de_cartera / beta_contra
    renta_variable.correlacion_contra
    portfolio_lab.calcular_frontera, matriz_covarianza_anual, linea_mercado_capitales, sharpe_treynor
El VaR usa las mismas dos fórmulas que la sección «Riesgo» (calcular_var en app/dashboard.py), sin su ajuste por liquidez,
que solo aplica a acciones del IPSA (tests/test_fri_riesgo.py las compara).

ACTIVOS. La base no tiene una serie diaria directa del IPSA. ECH se ofrece como lo que es —un ETF en dólares que sigue al
índice MSCI Chile— y nunca se rotula IPSA. Cada cifra lleva activo, moneda, período, observaciones y fuente.
CARTERAS. Solo acciones y ETF de una misma moneda: los índices no se compran, y los futuros continuos y los pares de divisas
no tienen un retorno de inversión comparable (decisión H1-b1 sobre commodities).
"""
from __future__ import annotations
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import numpy as np
import pandas as pd
import streamlit as st
from scipy import stats

import capm_chile
import portfolio_lab as lab
import renta_fija as rf
import renta_fija_ui as rfui
import renta_variable as rv
from catalogo_commodities import COMMODITIES
from catalogo_etfs_acciones import ETFS_ACCIONES
from catalogo_fx import PARES_FX, etiqueta_corta
from catalogo_renta_fija import ETFS_RENTA_FIJA
from constants import (TICKER_DOW_JONES, TICKER_NASDAQ, TICKERS_DOW_JONES, TICKERS_IPSA, TICKERS_LABORATORIO_50)
from fri import grafo
from fri import panoramas as p
from fri.estilos import T
from glosario import nombre_completo
from market_data import calcular_retornos_reales, matriz_retornos_alineados

SP500 = "^GSPC"
MIN_OBS = 60
NOMBRE_TREASURY_1Y = rfui.nombre_treasury("1 año")
INDICES = {SP500: "S&P 500 (índice de precio)", TICKER_DOW_JONES: "Dow Jones (índice de precio)", TICKER_NASDAQ: "Nasdaq Composite (índice de precio)"}
ESCALA = [[0.0, "#e34948"], [0.5, "#f0efec"], [1.0, "#2a78d6"]]     # la misma del heatmap original
MIN_SEMANAS = 30
NOTA_SEMANAL = ("Semanal: entre el último día común de cada semana, sin rellenar precios ni usar la semana en curso. USD/CLP es el dólar observado del BCCh en su fecha de transacción "
                "(el promedio del día, no un cierre), porque el par de Yahoo se fecha con otra convención.")
PERIODOS = {"1 año": 1, "2 años": 2, "3 años": 3, "5 años": 5}


# ---------------------------------------------------------------------------
# Catálogo (solo activos que el dashboard ya descarga)
# ---------------------------------------------------------------------------
def catalogo() -> dict[str, dict]:
    """{ticker: nombre, tipo, moneda}. tipo: indice | etf | accion | futuro | divisa."""
    c: dict[str, dict] = {"ECH": {"nombre": "ECH · ETF iShares MSCI Chile (no es el IPSA)", "tipo": "etf", "moneda": "USD"}}
    c.update({t: {"nombre": n, "tipo": "indice", "moneda": "USD"} for t, n in INDICES.items()})
    for t in ETFS_ACCIONES:
        c.setdefault(t, {"nombre": f"{t} · {ETFS_ACCIONES[t]['nombre']}", "tipo": "etf", "moneda": "USD"})
    c.update({t: {"nombre": f"{t} · {d['nombre']}", "tipo": "etf", "moneda": "USD"} for t, d in ETFS_RENTA_FIJA.items()})
    c.update({t: {"nombre": f"{t.removesuffix('.SN')} · {nombre_completo(t)} (Chile)", "tipo": "accion", "moneda": "CLP"} for t in TICKERS_IPSA})
    c.update({t: {"nombre": f"{t} · {nombre_completo(t)}", "tipo": "accion", "moneda": "USD"} for t in TICKERS_DOW_JONES if t not in c})
    c.update({t: {"nombre": f"{d['nombre']} (futuro continuo)", "tipo": "futuro", "moneda": "USD"} for t, d in COMMODITIES.items()})
    c.update({t: {"nombre": f"{etiqueta_corta(t)} (tipo de cambio)", "tipo": "divisa", "moneda": "por par"} for t in PARES_FX})
    return c


def retornos(df: pd.DataFrame, ticker: str, anios: int) -> pd.Series:
    """Retornos diarios reales del activo en los últimos `anios` años desde su último dato."""
    if df is None or df.empty:
        return pd.Series(dtype=float)
    d = df[df["ticker"] == ticker].assign(fecha=lambda x: pd.to_datetime(x["fecha"])).sort_values("fecha").set_index("fecha")
    if d.empty:
        return pd.Series(dtype=float)
    r = calcular_retornos_reales(d["precio_cierre"], d["volumen"]).dropna()
    return r[r.index >= r.index[-1] - pd.DateOffset(years=anios)] if len(r) else r


def var_historico(r: pd.Series, confianza: float) -> float:
    return float(-np.percentile(r, (1 - confianza) * 100) * 100)


def var_parametrico(r: pd.Series, confianza: float) -> float:
    return float(-(r.mean() + stats.norm.ppf(1 - confianza) * r.std()) * 100)


def caida(r: pd.Series) -> pd.Series:
    """Caída (%) desde el máximo anterior, incluido el valor inicial."""
    acumulado = (1 + r).cumprod()
    return (acumulado / acumulado.cummax().clip(lower=1.0) - 1) * 100


USDCLP = "USDCLP=X"


def con_dolar_observado(df: pd.DataFrame, macro: pd.DataFrame | None) -> pd.DataFrame:
    """Para CORRELACIONES, reemplaza el par USD/CLP de Yahoo por el dólar observado del BCCh en su fecha de TRANSACCIÓN.

    Yahoo fecha los pares «=X» con otra convención (trading_correlacion.py) y desplazarlos sería una suposición. El observado tiene una
    convención oficial: lo publicado el día D resume las operaciones del día hábil bancario anterior, y capm_chile ya la aplica. No se
    adelanta información ni se rellena: cada valor queda en el día en que se transó, y sin dato no hay fila. Sin la serie, queda el par de Yahoo.

    SOLO DESCRIPTIVO. Ordena por FECHA ECONÓMICA (cuándo se transó), no por FECHA DE DISPONIBILIDAD (cuándo se publicó: un día hábil
    después). Sirve para medir co-movimientos históricos; NO para backtesting ni para estrategias que decidan con la información
    disponible en cada momento: ahí el valor de D solo puede usarse desde su publicación (ver capm_chile.etf_en_clp con `corte`)."""
    if df.empty or USDCLP not in set(df["ticker"]):
        return df
    obs = p.serie_macro(macro, capm_chile.NOMBRE_OBSERVADO) if macro is not None else pd.Series(dtype=float)
    if len(obs) < MIN_OBS:
        return df
    tx = capm_chile.observado_por_fecha_de_transaccion(obs)
    return pd.concat([df[df["ticker"] != USDCLP], pd.DataFrame({"ticker": USDCLP, "fecha": tx.index, "precio_cierre": tx.to_numpy(), "volumen": np.nan})], ignore_index=True)


def retornos_semanales(df: pd.DataFrame, tickers: list[str], inicio=None, fin=None) -> pd.DataFrame:
    """Retornos entre el último día COMÚN de cada semana (viernes a viernes) y el de la semana siguiente; misma regla que capm_chile.

    Todos los activos se miden sobre las mismas fechas de inicio y fin. Sin precios congelados ni rellenados; si una semana no tiene un día
    común, se omite junto con el retorno que la cruzaría. La semana en curso, incompleta, no se usa."""
    columnas = {}
    for x in tickers:
        d = df[df["ticker"] == x].assign(fecha=lambda z: pd.to_datetime(z["fecha"])).drop_duplicates("fecha", keep="last").set_index("fecha")
        columnas[x] = capm_chile.precios_validos(d["precio_cierre"].astype(float), d["volumen"])
    precios = pd.DataFrame(columnas).dropna()
    if inicio is not None:
        precios = precios[precios.index >= pd.Timestamp(inicio)]
    if fin is not None:
        precios = precios[precios.index <= pd.Timestamp(fin)]
    if len(precios) < 2:
        return pd.DataFrame(columns=tickers, dtype=float)
    ultimo = max(pd.to_datetime(df["fecha"]).max(), precios.index[-1])
    semanas = precios.groupby(precios.index.to_period("W-FRI")).last()
    semanas = semanas[semanas.index.end_time.normalize() <= ultimo]
    r = semanas.pct_change()
    consecutivas = pd.Series(semanas.index.asi8, index=semanas.index).diff() == 1
    r = r[consecutivas]
    r.index = r.index.end_time.normalize()
    return r.dropna()


def _n(x, dec=2, signo=False) -> str:
    return p.c.num(x, dec, signo)


def _tarjeta(nombre: str, valor: str, serie, color: str, pie: str) -> str:
    return p.c.kpi(nombre, valor, "", "", np.asarray(serie), color, pie)


def _mapa_de_calor(matriz: pd.DataFrame, nombres: dict, alto: int = 360, texto: str = "%{z:.2f}", simetrica: bool = True) -> None:
    import plotly.graph_objects as go
    rotulos = [nombres.get(t, t) for t in matriz.columns]
    fig = p._figura(alto)
    limite = dict(zmin=-1, zmax=1) if simetrica else {}
    fig.add_trace(go.Heatmap(z=matriz.values, x=rotulos, y=rotulos, colorscale=ESCALA if simetrica else "Blues", texttemplate=texto if len(matriz) <= 14 else None,
                             hovertemplate="%{y} y %{x}: %{z:.4f}<extra></extra>", **limite))
    fig.update_yaxes(autorange="reversed", ticksuffix="")
    fig.update_layout(hovermode="closest", margin=dict(l=6, r=6, t=12, b=6))
    p._mostrar(fig)


def _corto(t: str) -> str:
    return {"HG=F": "Cobre", "GC=F": "Oro", "CL=F": "WTI", SP500: "S&P 500", TICKER_DOW_JONES: "Dow Jones", TICKER_NASDAQ: "Nasdaq"}.get(
        t, etiqueta_corta(t) if t in PARES_FX else t.removesuffix(".SN"))


def _kpis(tarjetas: list[str]) -> None:
    st.markdown(f'<div class="fri-kpis" style="grid-template-columns:repeat({len(tarjetas)},1fr)">' + "".join(tarjetas) + "</div>",
                unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Panorama general
# ---------------------------------------------------------------------------
def panorama(cargadores: dict) -> None:
    cat = catalogo()
    a, b, c, d = st.columns([2.2, 2.2, 1, 1])
    activo = a.selectbox("Activo o índice", list(cat), format_func=lambda t: cat[t]["nombre"], key="fri_riesgo_activo")
    bench = b.selectbox("Índice de referencia (benchmark)", [t for t in cat if t != activo], format_func=lambda t: cat[t]["nombre"],
                        index=[t for t in cat if t != activo].index(SP500 if activo != SP500 else "ECH"), key=f"fri_riesgo_bench_{activo}")
    periodo = c.selectbox("Período", list(PERIODOS), index=1, key="fri_riesgo_periodo")
    confianza = {"95 %": .95, "99 %": .99}[d.selectbox("Confianza del VaR", ["95 %", "99 %"], key="fri_riesgo_conf")]
    anios = PERIODOS[periodo]
    factores = [t for t in dict.fromkeys([activo, SP500, "HG=F", "USDCLP=X"])]
    df = cargadores["precios"](tickers=tuple(dict.fromkeys([activo, bench] + factores)))
    r, rb = retornos(df, activo, anios), retornos(df, bench, anios)
    if len(r) < MIN_OBS:
        st.info(f"{cat[activo]['nombre']}: la base tiene {len(r)} retornos en el período; se necesitan al menos {MIN_OBS}. Elige otro activo o período.")
        return
    e = rf.estadisticas_de_retornos(r)
    vh, vp, dd = var_historico(r, confianza), var_parametrico(r, confianza), caida(r)
    con_divisa = "divisa" in (cat[activo]["tipo"], cat[bench]["tipo"])
    df_corr = con_dolar_observado(df, cargadores["macro"]())
    if con_divisa:
        sem = retornos_semanales(df_corr, [activo, bench], r.index[0])
        a_corr, b_corr = sem[activo], sem[bench]
    else:
        a_corr, b_corr = r, rb
    corr = rv.correlacion_contra(a_corr, b_corr)
    pct = f"{fmt_cl(confianza * 100, '.0f')} %"
    vol_movil = (r.rolling(60).std() * np.sqrt(252) * 100).dropna()
    var_movil = (-r.rolling(250).quantile(1 - confianza) * 100).dropna()
    ventana = 26 if con_divisa else 60
    comunes = pd.concat([a_corr, b_corr], axis=1, join="inner").dropna()
    corr_movil = comunes.iloc[:, 0].rolling(ventana).corr(comunes.iloc[:, 1]).dropna()
    _kpis([
        _tarjeta("Volatilidad anualizada", f"{_n(e['volatilidad'], 1)} %", vol_movil, T["azul_dato"], f"Desviación diaria × √252 · {len(r)} retornos"),
        _tarjeta(f"VaR histórico ({pct}, 1 día)", f"{_n(vh)} %", var_movil, T["dorado"], f"Paramétrico normal: {_n(vp)} %"),
        _tarjeta("Drawdown máximo", f"{_n(dd.min(), 1)} %", dd, T["negativo"], f"Mínimo el {p._fecha(dd.idxmin())}"),
        _tarjeta(f"Correlación con {_corto(bench)}", "—" if corr is None else _n(corr), corr_movil, T["azul_dato"], f"Retornos {'semanales' if con_divisa else 'diarios'} comunes · {len(comunes)}"),
    ])
    st.caption(f"**Activo:** {cat[activo]['nombre']} · **Moneda:** {cat[activo]['moneda']} · **Benchmark:** {cat[bench]['nombre']} ({cat[bench]['moneda']}) · "
               f"**Período:** {p._fecha(r.index[0])} a {p._fecha(r.index[-1])} · **Frecuencia:** diaria · **Fuente:** precios de Yahoo Finance en la base de FRI, "
               "sin días de precio congelado. No hay una serie diaria directa del IPSA en la base; ECH es un ETF en dólares y no la reemplaza.")
    izq, der = st.columns([1.6, 1], gap="medium")
    with izq, st.container(border=True):
        p._titulo_panel("Evolución del riesgo", cat[activo]["nombre"])
        medida = st.segmented_control("Medida", ["Volatilidad", "VaR", "Drawdown"], default="Volatilidad", key="fri_riesgo_medida",
                                      label_visibility="collapsed") or "Volatilidad"
        serie, nota, color = {"Volatilidad": (vol_movil, "Volatilidad anualizada móvil de 60 días", T["azul_dato"]),
                              "VaR": (var_movil, f"VaR histórico móvil de 250 días ({pct}, 1 día)", T["dorado"]),
                              "Drawdown": (dd, "Caída desde el máximo anterior", T["negativo"])}[medida]
        p._linea([(medida, serie, color, "solid")], " %", 1, alto=300)
        st.caption(nota + ".")
    with der, st.container(border=True):
        p._titulo_panel("Matriz de correlación", "Retornos semanales")
        disponibles = [t for t in factores if len(retornos(df, t, anios)) >= MIN_OBS]
        m = retornos_semanales(df_corr, disponibles, r.index[0]) if len(disponibles) >= 2 else pd.DataFrame()
        if len(m) < MIN_SEMANAS:
            p._vacio("no hay suficientes semanas comunes.")
        else:
            _mapa_de_calor(m.corr(), {t: _corto(t) for t in m.columns}, 300)
            st.caption(f"{len(m)} semanas, {p._fecha(m.index[0])} a {p._fecha(m.index[-1])}. " + NOTA_SEMANAL)
    _lecturas(cat[activo], a_corr, b_corr, r, e, vh, vp, dd, corr, confianza, cat[bench], vol_movil)
    grafo.bloque(grafo.POR_PANTALLA["riesgo"])


def _lecturas(a: dict, a_corr, b_corr, r, e, vh, vp, dd, corr, confianza, b: dict, vol_movil) -> None:
    sk, ku = float(stats.skew(r)), float(stats.kurtosis(r))
    beta = rf.beta_contra(a_corr, b_corr)
    excesos = int((r * 100 < -vh).sum())
    t1, t2 = st.columns(2, gap="medium")
    with t1, st.container(border=True):
        p._titulo_panel("Riesgo de mercado")
        st.markdown(f"En un día «malo» de los que ocurren con probabilidad cercana a {fmt_cl(100 - confianza * 100, '.0f')} %, la pérdida del período fue de **{_n(vh)} % o más** "
                    f"({excesos} de {len(r)} días). El VaR **no** dice cuánto se pierde más allá de ese umbral.")
        st.markdown(f"El VaR paramétrico, que supone normalidad, da {_n(vp)} %: "
                    + ("**menor** que el histórico, señal de que la normal se queda corta en este umbral." if vp < vh - .05 else
                       "**mayor** que el histórico en este umbral." if vp > vh + .05 else "muy similar al histórico.")
                    + f" Asimetría {_n(sk, 2, True)}; exceso de curtosis {_n(ku, 2, True)}"
                    + (" (colas más gordas que la normal)." if ku > .5 else "."))
    with t2, st.container(border=True):
        p._titulo_panel("Diversificación")
        if corr is None:
            st.markdown("No hay suficientes fechas comunes con el benchmark.")
        else:
            fuerza = "alta: aportan poca diversificación entre sí" if corr >= .7 else "media: diversifican en parte" if corr >= .3 else \
                "baja: se movieron en buena medida por su cuenta" if corr > -.3 else "negativa: tendieron a moverse en sentido opuesto"
            st.markdown(f"La correlación con {b['nombre']} fue **{_n(corr)}** ({fuerza})."
                        + (f" La beta fue **{_n(beta)}**: por cada 1 % del benchmark, el activo se movió en promedio {_n(beta)} %." if beta is not None else ""))
            if a["moneda"] != b["moneda"]:
                st.markdown(f"⚠️ Monedas distintas ({a['moneda']} y {b['moneda']}): la relación mezcla el activo con el tipo de cambio.")
        st.markdown("Las correlaciones suelen subir en las crisis. [Ir a Correlaciones y diversificación](?s=riesgo&p=correlaciones)")
    t3, t4 = st.columns(2, gap="medium")
    with t3, st.container(border=True):
        p._titulo_panel("Derivados")
        st.markdown(f"Volatilidad **realizada** del período: {_n(e['volatilidad'], 1)} %"
                    + (f"; la de los últimos 60 días: {_n(vol_movil.iloc[-1], 1)} %." if len(vol_movil) else ".")
                    + " Una opción se valoriza con la volatilidad **futura** esperada (implícita): la realizada es solo una referencia o un supuesto.")
        st.markdown("Mayor volatilidad encarece calls y puts (vega). [Ir a Derivados](?s=riesgo&p=derivados)")
    with t4, st.container(border=True):
        p._titulo_panel("Panorama de riesgos")
        actual = float(dd.iloc[-1])
        st.markdown(f"La peor caída desde un máximo fue de **{_n(dd.min(), 1)} %** y hoy el activo está "
                    + ("en su máximo del período." if actual > -.05 else f"{_n(abs(actual), 1)} % bajo su máximo del período."))
        if len(vol_movil) > 1:
            pc = float((vol_movil <= vol_movil.iloc[-1]).mean() * 100)
            st.markdown(f"La volatilidad reciente está en el percentil {fmt_cl(pc, '.0f')} del período: "
                        + ("riesgo elevado frente a su propia historia." if pc >= 80 else "riesgo contenido frente a su propia historia." if pc <= 20 else "en un rango habitual."))
    with st.expander("Metodología y limitaciones"):
        st.markdown("- **Volatilidad**: desviación estándar de los retornos diarios × √252.\n- **VaR histórico**: percentil de los retornos observados; "
                    "**paramétrico**: media y desviación con distribución normal. Horizonte de 1 día, en % del valor, en la moneda del activo.\n"
                    "- **Drawdown**: caída desde el máximo acumulado anterior del período.\n- **Correlación y beta**: retornos diarios en fechas comunes.\n"
                    "- Son medidas **históricas**: no garantizan el riesgo futuro. Los índices de precio no incluyen dividendos y los futuros continuos "
                    "pueden saltar al cambiar de contrato.")


# ---------------------------------------------------------------------------
# Correlaciones y diversificación
# ---------------------------------------------------------------------------
POR_DEFECTO = ["ECH", "SPY", "EEM", "TLT", "LQD", "HG=F", "USDCLP=X"]


@st.cache_data(ttl=3600, show_spinner="Calculando la frontera…")
def _frontera(df_retornos: pd.DataFrame, tasa: float, corta: bool, limite: float | None, ingenua: bool) -> dict | None:
    cov = lab.matriz_covarianza_diagonal(lab.matriz_covarianza_anual(df_retornos)) if ingenua else None
    return lab.calcular_frontera(df_retornos, tasa, permitir_short=corta, limite_abs=limite, cov_optimizacion=cov)


def correlaciones(cargadores: dict) -> None:
    cat = catalogo()
    p._titulo_panel("1. Matrices de correlación y su evolución", "Elige los activos y el período")
    a, b = st.columns([3, 1])
    elegidos = a.multiselect("Activos", list(cat), default=[t for t in POR_DEFECTO if t in cat], format_func=lambda t: cat[t]["nombre"], key="fri_corr_activos")
    periodo = b.selectbox("Período", list(PERIODOS), index=2, key="fri_corr_periodo")
    if len(elegidos) < 2:
        st.info("Elige al menos dos activos.")
        return
    df = con_dolar_observado(cargadores["precios"](tickers=tuple(dict.fromkeys(elegidos + [SP500]))), cargadores["macro"]())
    fin = pd.to_datetime(df["fecha"]).max() if len(df) else pd.NaT
    inicio = fin - pd.DateOffset(years=PERIODOS[periodo]) if pd.notna(fin) else None
    usables = [t for t in elegidos if len(retornos(df, t, PERIODOS[periodo])) >= MIN_OBS]
    fuera = [cat[t]["nombre"] for t in elegidos if t not in usables]
    if fuera:
        st.warning("Sin historia suficiente en la base para el período: " + ", ".join(fuera) + ".")
    r = matriz_retornos_alineados(df, usables, fecha_inicio=inicio, fecha_fin=fin) if len(usables) >= 2 else pd.DataFrame()
    if len(r) < MIN_OBS:
        st.info("No hay suficientes fechas con dato en todos los activos elegidos.")
        return
    _bloque_correlaciones(cat, r, retornos_semanales(df, usables, inicio, fin), usables)
    grafo.bloque(grafo.POR_PANTALLA["correlaciones"])
    p._titulo_panel("2. Construcción de carteras y frontera eficiente", "Motor del Laboratorio Financiero")
    _bloque_cartera(cargadores, cat, usables, inicio, fin)


def _bloque_correlaciones(cat: dict, r: pd.DataFrame, sem: pd.DataFrame, usables: list[str]) -> None:
    nombres = {t: _corto(t) for t in usables}
    frecuencia = st.segmented_control("Frecuencia de los retornos", ["Semanal", "Diaria"], default="Semanal", key="fri_corr_frec") or "Semanal"
    base = r if frecuencia == "Diaria" else sem
    otras = [_corto(t) for t in usables if cat[t]["tipo"] == "divisa" and t != USDCLP]
    if otras and any(cat[t]["tipo"] != "divisa" for t in usables):
        st.warning(f"{', '.join(otras)}: Yahoo fecha estos pares con otra convención y FRI no los desplaza, porque sería una suposición. Frente a otros activos su correlación "
                   + ("**diaria** sale cercana a cero sin que sean independientes: usa la semanal." if frecuencia == "Diaria" else "semanal queda algo **subestimada**."))
    if len(base) < MIN_SEMANAS:
        st.info("No hay suficientes observaciones comunes con esa frecuencia.")
        return
    m = base.corr()
    izq, der = st.columns(2, gap="medium")
    with izq, st.container(border=True):
        p._titulo_panel("Matriz de correlación", f"Retornos {'diarios' if frecuencia == 'Diaria' else 'semanales'}")
        _mapa_de_calor(m, nombres, 400)
        st.caption(f"{len(base)} observaciones, {p._fecha(base.index[0])} a {p._fecha(base.index[-1])}, solo fechas con dato en todos. " + NOTA_SEMANAL)
    with der, st.container(border=True):
        p._titulo_panel("Correlación móvil", f"Retornos {'diarios' if frecuencia == 'Diaria' else 'semanales'}")
        x, y, z = st.columns(3)
        t1 = x.selectbox("Activo A", usables, format_func=_corto, key="fri_corr_a")
        resto = [t for t in usables if t != t1]
        t2 = y.selectbox("Activo B", resto, format_func=_corto, key=f"fri_corr_b_{t1}")
        opciones = [60, 120, 250] if frecuencia == "Diaria" else [26, 52, 104]
        ventana = z.selectbox("Ventana (días)" if frecuencia == "Diaria" else "Ventana (semanas)", opciones, key=f"fri_corr_ventana_{frecuencia}")
        movil = base[t1].rolling(ventana).corr(base[t2]).dropna()
        if len(movil) < 2:
            p._vacio("la ventana es más larga que la historia común.")
        else:
            p._linea([(f"{_corto(t1)} y {_corto(t2)}", movil, T["dorado"], "solid")], "", 2, alto=300)
            st.caption(f"Entre {_n(movil.min())} y {_n(movil.max())}; hoy {_n(movil.iloc[-1])}. Una sola cifra promedio esconde estos cambios.")
    pares = m.where(np.triu(np.ones(m.shape, dtype=bool), k=1)).stack()
    (a1, a2), (b1, b2) = pares.idxmin(), pares.idxmax()
    with st.container(border=True):
        p._titulo_panel("Interpretación")
        mayor = float(pares.max())
        parecido = ("Tener ambos agrega poca diversificación." if mayor >= .7 else "Se movieron juntos solo en parte." if mayor >= .3 else
                    "Aun el par más parecido se movió casi por su cuenta.")
        st.markdown(f"- **Más parecidos:** {_corto(b1)} y {_corto(b2)} ({_n(mayor)}). {parecido}\n"
                    f"- **Menos parecidos:** {_corto(a1)} y {_corto(a2)} ({_n(pares.min())}). "
                    + ("Tendieron a compensarse en el período." if pares.min() < -.1 else "Sus movimientos fueron en parte independientes.")
                    + f"\n- **Promedio entre pares:** {_n(pares.mean())}. Correlación no es causalidad, y suele aumentar en episodios de tensión.")
        monedas = {cat[t]["moneda"] for t in usables if cat[t]["tipo"] != "divisa"}
        if len(monedas) > 1:
            st.markdown("⚠️ Hay activos en pesos y en dólares: cada retorno está en su propia moneda y no se convierte. La correlación para un inversionista que mide todo en pesos sería distinta.")
    with st.expander("Matriz de covarianza anualizada"):
        cov = lab.matriz_covarianza_anual(r)
        st.dataframe(cov.rename(index=nombres, columns=nombres).style.format("{:.4f}"), use_container_width=True)
        st.caption("Covarianza de retornos diarios × 252. La diagonal es la varianza de cada activo; es la matriz Σ de Markowitz.")


def _bloque_cartera(cargadores: dict, cat: dict, usables: list[str], inicio, fin) -> None:
    universo = st.segmented_control("Universo", ["Activos elegidos arriba", "50 acciones de EE. UU."], default="Activos elegidos arriba",
                                    key="fri_cart_universo") or "Activos elegidos arriba"
    if universo.startswith("Activos"):
        tickers = [t for t in usables if cat[t]["tipo"] in ("etf", "accion")]
        excluidos = [_corto(t) for t in usables if t not in tickers]
        if excluidos:
            st.caption(f"Fuera de la cartera: {', '.join(excluidos)}. Un índice no se compra directamente; un futuro continuo o un tipo de cambio no tienen un retorno de inversión comparable.")
        monedas = {cat[t]["moneda"] for t in tickers}
        if len(monedas) > 1:
            st.warning("La cartera mezcla activos en pesos y en dólares. Para no combinar retornos en monedas distintas, deja solo acciones chilenas o solo activos en dólares.")
            return
        moneda = monedas.pop() if monedas else "USD"
    else:
        tickers, moneda = list(TICKERS_LABORATORIO_50), "USD"
    if len(tickers) < 2:
        st.info("Elige arriba al menos dos acciones o ETF para construir una cartera.")
        return
    df = cargadores["precios"](tickers=tuple(dict.fromkeys(tickers + [SP500])))
    datos = lab.preparar_datos_laboratorio(df, tickers, inicio, fin)
    r = datos["df_retornos"]
    if datos["tickers_excluidos"]:
        st.caption("Excluidos por historia insuficiente: " + ", ".join(f"{t} ({n} obs.)" for t, n in datos["tickers_excluidos"]) + ".")
    if r.shape[1] < 2 or len(r) < MIN_OBS:
        st.info("No hay suficientes datos comunes para optimizar esta selección.")
        return
    nombre_tasa, rotulo = ((rfui.NOMBRE_PDBC14, "PDBC a 14 días (BCCh)") if moneda == "CLP" else (NOMBRE_TREASURY_1Y, "Treasury a 1 año (H.15)"))
    serie_tasa = p.serie_macro(cargadores["macro"](), nombre_tasa)
    serie_tasa = serie_tasa[serie_tasa.index <= fin]
    a, b, c, d = st.columns(4)
    corta = a.checkbox("Permitir venta corta", value=False, key="fri_cart_corta")
    usar_limite = b.checkbox("Límite por activo", value=False, key="fri_cart_lim")
    limite = b.slider("Máximo por activo (%)", 5, 100, 40, 5, key="fri_cart_lim_v") / 100 if usar_limite else None
    ingenua = c.checkbox("Ignorar covarianzas al optimizar", key="fri_cart_ing", help="Muestra qué pasa si se optimiza como si los activos no se movieran juntos.")
    if serie_tasa.empty:
        st.info(f"La base no tiene {rotulo}; sin tasa libre de riesgo no se calcula la cartera de máximo Sharpe.")
        return
    tasa = d.number_input(f"Tasa libre de riesgo (% anual, {moneda})", value=round(float(serie_tasa.iloc[-1]), 2), step=0.05, key=f"fri_cart_tasa_{moneda}") / 100
    d.caption(f"Predeterminada: {rotulo}, {p._fecha(serie_tasa.index[-1])}.")
    if limite is not None and limite * r.shape[1] < 1 - 1e-9:
        st.error(f"Con un máximo de {fmt_cl(limite * 100, '.0f')} % por activo y {r.shape[1]} activos no se puede llegar a 100 %. Sube el límite o agrega activos.")
        return
    res = _frontera(r, tasa, corta, limite, ingenua)
    if res is None:
        st.error("El optimizador no encontró una solución con esas restricciones.")
        return
    _resultado_cartera(r, res, tasa, retornos(df, SP500, 5), moneda, corta)


def _resultado_cartera(r: pd.DataFrame, res: dict, tasa: float, mercado: pd.Series, moneda: str, corta: bool) -> None:
    carteras = {"Mínima varianza": res["w_minvar"]}
    if res.get("w_tangencia") is not None:
        carteras["Máximo Sharpe"] = res["w_tangencia"]
    carteras["Partes iguales"] = pd.Series(1 / r.shape[1], index=r.columns)
    filas = {}
    for nombre, w in carteras.items():
        w = w / w.sum()
        serie = rf.retornos_de_cartera(r, w.to_dict())
        ret, vol = float(w @ res["mu_anual"]), float(np.sqrt(w @ res["cov_anual"] @ w))
        beta = rf.beta_contra(serie, mercado)
        sharpe, treynor = lab.sharpe_treynor(ret, vol, tasa, beta)
        if beta is not None and abs(beta) < .1:
            treynor = None            # dividir por una beta casi nula da una cifra sin significado económico
        filas[nombre] = {"Retorno medio anual": ret, "Volatilidad": vol, "Sharpe": sharpe, "Treynor": treynor, "Beta vs S&P 500": beta,
                         "VaR 95 % (1 día)": var_historico(serie, .95) / 100, "Drawdown máximo": float(caida(serie).min()) / 100,
                         "N.º efectivo de activos": 1 / float((w ** 2).sum())}
    tabla = pd.DataFrame(filas).T.astype(float)
    izq, der = st.columns([1.4, 1], gap="medium")
    with izq, st.container(border=True):
        p._titulo_panel("Frontera eficiente", "Retorno y volatilidad anualizados, dentro de la muestra")
        fig = p._figura(440)
        fig.update_layout(hovermode="closest")
        if res["frontera"]:
            xs, ys = zip(*sorted(res["frontera"]))
            fig.add_scatter(x=xs, y=ys, mode="lines", name="Frontera", line=dict(color=T["azul_dato"], width=3))
        vols = np.sqrt(np.diag(res["cov_anual"]))
        fig.add_scatter(x=vols, y=res["mu_anual"], mode="markers+text" if len(vols) <= 14 else "markers", text=[_corto(t) for t in r.columns],
                        textposition="top center", name="Activos", marker=dict(color=T["texto_3"], size=8),
                        hovertemplate="%{text}: volatilidad %{x:.1%}, retorno %{y:.1%}<extra></extra>")
        if "Máximo Sharpe" in carteras and filas["Máximo Sharpe"]["Sharpe"] and filas["Máximo Sharpe"]["Sharpe"] > 0:
            xl, yl, _ = lab.linea_mercado_capitales(tasa, res["ret_tangencia"], res["vol_tangencia"], max(float(vols.max()), res["vol_tangencia"]) * 1.05)
            fig.add_scatter(x=xl, y=yl, mode="lines", name="Línea de mercado de capitales", line=dict(color=T["texto_2"], width=1.4, dash="dash"))
        for nombre, color in (("Mínima varianza", T["positivo"]), ("Máximo Sharpe", T["dorado"]), ("Partes iguales", T["texto"])):
            if nombre in filas:
                fig.add_scatter(x=[filas[nombre]["Volatilidad"]], y=[filas[nombre]["Retorno medio anual"]], mode="markers", name=nombre,
                                marker=dict(color=color, size=14, symbol="star"))
        fig.update_xaxes(title="Volatilidad", tickformat=".0%")
        fig.update_yaxes(title="Retorno medio", tickformat=".0%")
        p._mostrar(fig)
    with der, st.container(border=True):
        p._titulo_panel("Pesos", "Cada columna suma 100 %")
        pesos = pd.DataFrame({k: (v / v.sum()).rename(index=_corto) for k, v in carteras.items()})
        pesos = pesos[(pesos.drop(columns="Partes iguales").abs() > 5e-4).any(axis=1)].sort_values("Mínima varianza", ascending=False)
        st.dataframe(pesos.style.format("{:+.1%}" if corta else "{:.1%}"), use_container_width=True, height=min(440, 40 + 35 * len(pesos)))
    formatos = {"Retorno medio anual": "{:+.1%}", "Volatilidad": "{:.1%}", "Sharpe": "{:.2f}", "Treynor": "{:+.1%}", "Beta vs S&P 500": "{:.2f}",
                "VaR 95 % (1 día)": "{:.2%}", "Drawdown máximo": "{:.1%}", "N.º efectivo de activos": "{:.1f}"}
    st.dataframe(pd.DataFrame({c: tabla[c].map(lambda v, f=f: "n. e." if pd.isna(v) else f.format(v)) for c, f in formatos.items()}),
                 use_container_width=True)
    st.caption("n. e.: no estimable. El Treynor no se muestra si la beta está entre −0,1 y 0,1: dividir por un número casi nulo no tiene significado económico.")
    mv, ig = filas["Mínima varianza"], filas["Partes iguales"]
    with st.container(border=True):
        p._titulo_panel("Interpretación")
        textos = [f"La cartera de **mínima varianza** habría tenido una volatilidad de {_n(mv['Volatilidad'] * 100, 1)} %, frente a {_n(ig['Volatilidad'] * 100, 1)} % "
                  f"repartiendo en partes iguales y {_n(float(vols.min()) * 100, 1)} % del activo menos volátil."]
        if "Máximo Sharpe" in filas:
            ms, mayor = filas["Máximo Sharpe"], carteras["Máximo Sharpe"].abs().idxmax()
            textos.append(f"La de **máximo Sharpe** ({_n(ms['Sharpe'])}) concentra {_n(carteras['Máximo Sharpe'][mayor] * 100, 0)} % en {_corto(mayor)} y equivale a "
                          f"{_n(ms['N.º efectivo de activos'], 1)} activos efectivos: depende mucho de los retornos pasados, que son su dato menos confiable.")
            if ms["Sharpe"] <= 0:
                textos.append("Su Sharpe no es positivo: en este período ninguna combinación superó de forma atractiva a la tasa libre de riesgo.")
        else:
            textos.append("No existe una cartera de máximo Sharpe válida con esta tasa y estas restricciones.")
        textos.append("**Dentro de la muestra.** Los pesos se eligieron mirando los mismos datos con que se miden: no es un resultado que se hubiera podido obtener "
                      "ni una recomendación de inversión. No incluye costos de transacción.")
        st.markdown("\n\n".join(textos))
    with st.expander("Comprender la optimización"):
        st.markdown(r"**Markowitz**: se buscan pesos $w$ que minimizan $w^\top\Sigma w$ para cada retorno $w^\top\mu$, con $\sum w_i = 1$. $\Sigma$ es la matriz de "
                    r"covarianza anualizada de arriba." "\n\n"
                    r"**Sharpe** $=(\mu_p-r_f)/\sigma_p$: retorno sobre la tasa libre por unidad de riesgo **total**. **Treynor** $=(\mu_p-r_f)/\beta_p$: por unidad de riesgo "
                    "**sistemático**.\n\n**Diversificar funciona** porque la volatilidad de la cartera es menor que el promedio ponderado de las volatilidades si los activos no "
                    f"se mueven exactamente juntos. Retornos en {moneda}; la media es el promedio diario × 252 (no una tasa compuesta).")
