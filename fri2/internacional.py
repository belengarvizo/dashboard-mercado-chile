"""FRI 2.0 · Internacional. Fuente principal: FRED (Federal Reserve Bank of St. Louis), CSV público sin clave.

Geografías: Estados Unidos (prioridad), zona euro, China, Japón y global. Lo que FRED no tiene al día no se rellena: se dice.
Se conservan las herramientas existentes: modelo de recesión de EE. UU., Laboratorio Financiero (CAPM, carteras, Nelson-Siegel),
ETF y renta variable, VaR, volatilidad y correlaciones."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from fri2 import componentes as c
from fri2 import datos as d

GEOS = ["Estados Unidos", "Zona euro", "China", "Japón", "Global"]
TABS = ["Panorama", "Actividad", "Inflación", "Empleo", "Política monetaria", "Tasas y curvas", "Mercados", "Riesgo"]

S = {   # nombre en series_macro
    "fed": "Tasa de política monetaria de EEUU (Effective Federal Funds Rate)",
    "sofr": "Tasa SOFR de EEUU (Secured Overnight Financing Rate)",
    "gdp": "PIB real de EEUU (GDPC1, miles de millones de USD encadenados de 2017, anualizado)",
    "indpro": "Producción industrial de EEUU (INDPRO, índice 2017=100)",
    "cpi": "IPC de EEUU (CPIAUCSL, índice 1982-84=100, desestacionalizado)",
    "pce": "Deflactor PCE subyacente de EEUU (PCEPILFE, índice 2017=100)",
    "payems": "Empleo no agrícola de EEUU (PAYEMS, miles de personas)",
    "unrate": "Tasa de desempleo de EEUU (UNRATE)",
    "icsa": "Solicitudes iniciales de seguro de desempleo de EEUU (ICSA)",
    "dfii10": "Rendimiento real del Tesoro de EEUU a 10 años (TIPS, DFII10)",
    "t10yie": "Inflación implícita (breakeven) a 10 años de EEUU (T10YIE)",
    "dolar": "Índice amplio del dólar de EEUU (DTWEXBGS, nominal, ene-2006=100)",
    "baa": "Spread bonos corporativos Baa vs Treasury 10 años (BAA10Y)",
    "nfci": "Índice de condiciones financieras nacionales de Chicago Fed (NFCI)",
    "ecb": "Tasa de política del BCE, zona euro (facilidad de depósito, ECBDFR)",
    "hicp": "IPC armonizado de la zona euro (HICP, CP0000EZ19M086NEST, índice 2025=100)",
    "gdp_ez": "PIB real de la zona euro (CLVMNACSCAB1GQEA19, millones de euros encadenados de 2010)",
    "y10_ez": "Rendimiento del bono soberano a 10 años de la zona euro (OCDE, IRLTLT01EZM156N)",
    "jp_call": "Tasa interbancaria de corto plazo de Japón (OCDE, IRSTCI01JPM156N)",
    "jp_10": "Rendimiento del bono soberano a 10 años de Japón (OCDE, IRLTLT01JPM156N)",
    "jp_un": "Tasa de desempleo de Japón (OCDE, LRUNTTTTJPM156S)",
    "cn_call": "Tasa interbancaria de corto plazo de China (OCDE, IRSTCI01CNM156N)",
    "cn_3m": "Tasa interbancaria a 3 meses de China (OCDE, IR3TIB01CNM156N)",
    "oas_ig": "Spread ajustado por opciones (OAS) de bonos corporativos grado de inversión de EEUU (ICE BofA, BAMLC0A0CM)",
    "oas_hy": "Spread ajustado por opciones (OAS) de bonos corporativos de alto rendimiento de EEUU (ICE BofA, BAMLH0A0HYM2)",
}
PLAZOS_UST = {"1 mes": 1 / 12, "3 meses": 0.25, "6 meses": 0.5, "1 año": 1, "2 años": 2, "3 años": 3, "5 años": 5, "7 años": 7, "10 años": 10, "20 años": 20, "30 años": 30}


def ust(plazo: str) -> str:
    return f"Bono del Tesoro de EEUU a {plazo} (Treasury Constant Maturity, H.15)"


def pestanas(clasica, v1, original, varias, rotulos):
    return [(t, _accion(t, clasica, v1, original, varias, rotulos)) for t in TABS]


def _accion(tab, clasica, v1, original, varias, rotulos):
    def accion(cargadores):
        geo = st.segmented_control("Geografía", GEOS, default=GEOS[0], key="fri2_geo", label_visibility="collapsed") or GEOS[0]
        try:
            macro = cargadores["macro"]()
        except Exception as e:  # noqa: BLE001
            st.warning(f"No se pudieron cargar las series: {e}")
            macro = pd.DataFrame(columns=["nombre", "fecha", "valor"])
        s = {k: d.serie(macro, v) for k, v in S.items()}
        if geo == "Estados Unidos":
            return _eeuu(tab, s, macro, cargadores, clasica, v1, original, varias, rotulos)
        return {"Zona euro": _euro, "China": _china, "Japón": _japon, "Global": _global}[geo](tab, s, cargadores, clasica, v1, rotulos)
    return accion


def _anual(s, per=12):
    return d.anual(s, per)


# ---------------------------------------------------------------------------
# Estados Unidos
# ---------------------------------------------------------------------------
def _eeuu(tab, s, macro, cargadores, clasica, v1, original, varias, rotulos):
    if tab == "Panorama":
        # 10-12-2026: sin el título «Estados Unidos en cifras»; las tarjetas van directo bajo la geografía elegida.
        c.cifras([c.cifra_serie("Fondos federales (efectiva)", s["fed"]), c.cifra_serie("SOFR", s["sofr"]),
                  c.cifra_serie("Treasury 10 años", d.serie(macro, ust("10 años"))), c.cifra_serie("Real 10 años (TIPS)", s["dfii10"]),
                  c.cifra_serie("Inflación implícita 10 años", s["t10yie"]), c.cifra_serie("IPC, variación anual", _anual(s["cpi"]), dec=1, mensual=True),
                  c.cifra_serie("PCE subyacente, anual", _anual(s["pce"]), dec=1, mensual=True), c.cifra_serie("Desempleo", s["unrate"], dec=1, mensual=True),
                  c.cifra_serie("PIB real, variación anual", _anual(s["gdp"], 4), dec=1, mensual=True), c.cifra_serie("Dólar global", s["dolar"], "", 1, var_unidad="pts")])
        c.seccion("Paneles coordinados", "un cursor común: tasa de política, Treasury a 10 años, inflación y desempleo")
        c.paneles([("Fondos federales", s["fed"], "%"), ("Treasury 10 años", d.serie(macro, ust("10 años")), "%"),
                   ("IPC, variación anual", _anual(s["cpi"]), "%"), ("Desempleo", s["unrate"], "%")])
        c.seccion("Implicancias para Chile", "Canales de transmisión, no pronósticos")
        c.texto("Tasas más altas en EE. UU. encarecen el financiamiento externo y suelen fortalecer el dólar global, lo que presiona al alza el "
                "USD/CLP; una desaceleración de EE. UU. tiende a pesar sobre el cobre y los términos de intercambio. Ver "
                '<a href="?s=investigacion&p=investigador&c=tipo-cambio" target="_self">conexiones del tipo de cambio</a>.')
        return None
    if tab == "Actividad":
        c.bloque(S["gdp"], s["gdp"], "PIB real, variación anual", transformar=lambda x: _anual(x, 4), dec=1, mensual=True,
                 meta={"unidad": "miles de millones de USD encadenados de 2017; aquí, variación % anual"})
        c.bloque(S["indpro"], s["indpro"], "Producción industrial, variación anual", transformar=_anual, dec=1, mensual=True,
                 meta={"unidad": "índice 2017=100; aquí, variación % anual"})
        return original("Abrir el modelo de recesión de EE. UU. (análisis original: Probit con curva de tasas y mercado laboral)",
                        "Modelo de Recesión EEUU")(cargadores)
    if tab == "Inflación":
        c.bloque(S["cpi"], s["cpi"], "IPC, variación anual", transformar=_anual, dec=1, mensual=True, referencias=[(2, "Meta Fed 2 % (PCE)")],
                 meta={"unidad": "índice 1982-84=100 desestacionalizado; aquí, variación % anual"})
        c.bloque(S["pce"], s["pce"], "PCE subyacente, variación anual", transformar=_anual, dec=1, mensual=True, referencias=[(2, "Meta 2 %")],
                 meta={"unidad": "índice 2017=100; aquí, variación % anual", "metodologia": "la Fed define su meta de 2 % con el PCE total"})
        c.bloque(S["t10yie"], s["t10yie"], "Inflación implícita a 10 años (breakeven)", comentario="Diferencia entre el Treasury nominal y el TIPS: "
                 "incluye primas de riesgo y liquidez; no es una encuesta de expectativas.", meta={"unidad": "%"})
        return None
    if tab == "Empleo":
        c.bloque(S["unrate"], s["unrate"], "Tasa de desempleo", dec=1, mensual=True, meta={"unidad": "% de la fuerza de trabajo"})
        c.bloque(S["payems"], s["payems"], "Empleo no agrícola, cambio mensual", unidad="miles", sufijo="", dec=0, mensual=True,
                 transformar=lambda x: x.diff().dropna(), meta={"unidad": "miles de personas; aquí, cambio mensual"})
        c.bloque(S["icsa"], s["icsa"], "Solicitudes iniciales de seguro de desempleo", unidad="", sufijo="", dec=0, meta={"unidad": "personas, semanal"})
        return None
    if tab == "Política monetaria":
        c.bloque(S["fed"], s["fed"], "Tasa efectiva de fondos federales", meta={"unidad": "%"})
        c.bloque(S["sofr"], s["sofr"], "SOFR", comentario="Tasa repo garantizada con Treasuries: la referencia que reemplazó a LIBOR.", meta={"unidad": "%"})
        c.enlaces([("Declaraciones y minutas del FOMC", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")])
        return None
    if tab == "Tasas y curvas":
        c.seccion("Curva del Tesoro (H.15)", "Hoy, hace 3 meses y hace un año")
        curva = {p: d.serie(macro, ust(p)) for p in PLAZOS_UST}
        _curva(curva)
        _superficie(curva)
        c.bloque(S["dfii10"], s["dfii10"], "Rendimiento real a 10 años (TIPS)", meta={"unidad": "%"})
        dif = (d.serie(macro, ust("10 años")) - d.serie(macro, ust("2 años"))).dropna()
        c.bloque("", dif, "Pendiente 10 − 2 años", unidad="pp", sufijo=" pp", referencias=[(0, "Curva invertida bajo 0")],
                 meta={"fuente": "Cálculo FRI con FRED (DGS10 − DGS2)", "codigo": "DGS10 − DGS2", "unidad": "puntos porcentuales"})
        c.bloque(S["baa"], s["baa"], "Spread corporativo Baa", unidad="pp", sufijo=" pp", meta={"unidad": "puntos porcentuales"})
        _oas(s)
        return None
    if tab == "Mercados":
        v1("mercados", "Panorama general")(cargadores)
        st.divider()
        return clasica("Renta Variable y ETFs", "Acciones Dow Jones", "Benchmark", rotulos=rotulos)(cargadores)
    if tab == "Riesgo":
        from fri2.interfaz import LABORATORIO_VISIBLE
        opciones = ["Condiciones financieras y crédito", "Correlaciones entre activos"] + (["Laboratorio Financiero (S&P 500)"] if LABORATORIO_VISIBLE else [])
        sub = st.segmented_control("Herramienta", opciones, default=opciones[0], key="fri2_int_riesgo", label_visibility="collapsed") or opciones[0]
        if sub == opciones[0]:
            _riesgo_internacional(s, macro)
            return None
        if sub == opciones[1]:
            c.nota("El universo incluye activos nacionales e internacionales. El riesgo de mercado chileno (VaR, drawdown, stress test) está en "
                   '<a href="?s=nacional&p=mercados" target="_self">Nacional → Mercados</a>.')
            v1("correlaciones", "Correlaciones y diversificación")(cargadores)
            return None
        return original("Abrir el Laboratorio Financiero completo (original): frontera media-varianza, CAPM y alfa de Jensen sobre acciones del S&P 500",
                        "Laboratorio Financiero")(cargadores)
    return None


def _oas(s) -> None:
    """OAS de ICE BofA (grado de inversión y alto rendimiento): series PROPIAS, en pp, con su cobertura real. No se empalman
    con el spread Baa (otra medida, de Moody's) ni se extienden hacia atrás."""
    ig, hy = s["oas_ig"], s["oas_hy"]
    c.seccion("Spreads ajustados por opciones (OAS)", "ICE BofA vía FRED · grado de inversión y alto rendimiento")
    if ig.empty and hy.empty:
        c.nota("Sin datos de OAS en la base.")
        return
    desde_ = min(x.index[0] for x in (ig, hy) if len(x))
    a, b = st.columns([1, 2.7], gap="large")
    with a:
        c.cifras([c.cifra_serie("OAS grado de inversión", ig, "pp", 2, var_unidad="pp"),
                  c.cifra_serie("OAS alto rendimiento", hy, "pp", 2, var_unidad="pp")])
    with b:
        c.grafico([("Grado de inversión", ig), ("Alto rendimiento", hy)], sufijo=" pp", alto=300, dec=2)
    c.nota(f"Cobertura real: desde {pd.Timestamp(desde_):%d-%m-%Y} (FRED entrega unos 3 años de estas series). Spread sobre la curva "
           "del Tesoro ajustado por opciones; no es el spread Baa − Tesoro 10 años de arriba (otra medida, de Moody's) y no se empalma con él.")
    c.ficha(S["oas_hy"], hy, unidad="puntos porcentuales", fuente="ICE Data Indices (ICE BofA US High Yield Index), vía FRED")


def _riesgo_internacional(s, macro) -> None:
    dif = (d.serie(macro, ust("10 años")) - d.serie(macro, ust("2 años"))).dropna()
    c.cifras([c.cifra_serie("Condiciones financieras (NFCI)", s["nfci"], "", 2, var_unidad="pts"), c.cifra_serie("Spread corporativo Baa", s["baa"], "pp"),
              c.cifra_serie("Pendiente 10 − 2 años (Tesoro)", dif, "pp"), c.cifra_serie("Dólar global", s["dolar"], "", 1, var_unidad="pts")])
    c.bloque(S["nfci"], s["nfci"], "Índice de condiciones financieras de Chicago (NFCI)", unidad="", sufijo="", referencias=[(0, "Promedio histórico")],
             comentario="Positivo: condiciones más restrictivas que el promedio; negativo: más holgadas.", meta={"unidad": "desviaciones estándar"})
    c.bloque(S["baa"], s["baa"], "Spread corporativo Baa", unidad="pp", sufijo=" pp", meta={"unidad": "puntos porcentuales"})
    c.texto("Transmisión hacia Chile (mecanismos posibles, no automáticos): condiciones más restrictivas y spreads más amplios suelen acompañar "
            "salidas de capital de emergentes, un dólar más fuerte y presión sobre el USD/CLP. Ver el "
            '<a href="?s=internacional&p=actividad" target="_self">modelo de recesión de EE. UU.</a>.')


def _superficie(curva: dict[str, pd.Series]) -> None:
    """Curva del Tesoro en el tiempo: último dato de cada mes, cinco años, sin rellenar plazos faltantes."""
    mensual = {p: s.set_axis(pd.to_datetime(s.index)).resample("ME").last() for p, s in curva.items() if len(s)}
    if len(mensual) < 4:
        return
    tabla = pd.DataFrame(mensual).dropna()
    tabla = tabla[tabla.index >= tabla.index[-1] - pd.DateOffset(years=5)] if len(tabla) else tabla
    if len(tabla) < 6:
        return
    c.seccion("Superficie de la curva", "rendimiento por plazo y fecha, fin de cada mes · arrastra para rotar")
    plazos = [PLAZOS_UST[p] for p in tabla.columns]
    c.superficie(plazos, [f.strftime("%m-%Y") for f in tabla.index], tabla.to_numpy(), "Plazo (años)", "Mes", "Rendimiento (%)")
    c.nota("Fuente: Reserva Federal, H.15 (FRED). Solo meses con los once plazos publicados.")


def _curva(curva: dict[str, pd.Series]) -> None:
    import plotly.graph_objects as go

    from fri2.estilos import G200, G500, O300, ORANGE
    if not any(len(x) for x in curva.values()):
        st.caption("Sin datos de la curva.")
        return
    fin = max(x.index[-1] for x in curva.values() if len(x))
    fig = go.Figure()
    # Referencia aprobada: curva actual naranja gruesa con área degradada; comparaciones en gris y naranja claro (sólidas).
    # Segmentos rectos entre plazos observados: no se suaviza (una curva suavizada sugeriría tasas que no se observan).
    for etiqueta, fecha, color, ancho in (("Hace un año", fin - pd.DateOffset(years=1), O300, 2), ("Hace 3 meses", fin - pd.DateOffset(months=3), G500, 2),
                                          ("Hoy", fin, ORANGE, 3.4)):
        xs, ys = [], []
        for p, anios in PLAZOS_UST.items():
            x = curva[p][curva[p].index <= fecha]
            if len(x):
                xs.append(anios)
                ys.append(float(x.iloc[-1]))
        principal = etiqueta == "Hoy"
        if principal and ys:
            base = min(ys) - 0.15
            fig.add_scatter(x=xs, y=[base] * len(xs), mode="lines", line=dict(width=0), hoverinfo="skip", showlegend=False)
        fig.add_scatter(x=xs, y=ys, mode="lines+markers", name=f"{etiqueta} ({fecha:%d-%m-%Y})",
                        line=dict(color=color, width=ancho), marker=dict(size=6 if principal else 4, color=color, line=dict(color="#FFFFFF", width=1)),
                        fill="tonexty" if principal and ys else None,
                        fillgradient=dict(type="vertical", colorscale=[[0, "rgba(253,81,8,0)"], [1, "rgba(253,81,8,0.14)"]]) if principal and ys else None,
                        hovertemplate=c._ventana(f"{etiqueta} ({fecha:%d-%m-%Y})", color, 2, " %", eje="y"))
    fig.update_layout(height=320, margin=dict(l=8, r=8, t=10, b=8), legend=dict(orientation="h", y=1.1, traceorder="reversed"), hovermode="x unified",
                      hoverlabel=dict(bgcolor="rgba(255,255,255,0.90)", bordercolor=G200, font=dict(size=18), grouptitlefont=dict(size=11, color=G500)))
    fig.update_xaxes(title="Plazo (años)", type="log", tickvals=[0.25, 0.5, 1, 2, 3, 5, 7, 10, 20, 30], ticktext=["3m", "6m", "1", "2", "3", "5", "7", "10", "20", "30"], gridcolor=G200)
    fig.update_yaxes(ticksuffix=" %")
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    c.nota("Fuente: Reserva Federal, H.15 (FRED, series DGS1MO a DGS30). Rendimientos de mercado secundario a vencimiento constante.")


# ---------------------------------------------------------------------------
# Zona euro, China, Japón y global
# ---------------------------------------------------------------------------
def _euro(tab, s, cargadores, clasica, v1, rotulos):
    if tab in ("Panorama", "Política monetaria"):
        if tab == "Panorama":
            c.cifras([c.cifra_serie("Tasa de depósito del BCE", s["ecb"]), c.cifra_serie("IPC armonizado, anual", _anual(s["hicp"]), dec=1, mensual=True),
                      c.cifra_serie("PIB real, variación anual", _anual(s["gdp_ez"], 4), dec=1, mensual=True),
                      c.cifra_serie("Bono soberano 10 años (promedio)", s["y10_ez"], mensual=True)])
        c.bloque(S["ecb"], s["ecb"], "Tasa de la facilidad de depósito del BCE", meta={"unidad": "%"})
        c.enlaces([("Decisiones de política monetaria del BCE", "https://www.ecb.europa.eu/press/govcdec/mopo/html/index.en.html")])
        return None
    if tab == "Actividad":
        c.bloque(S["gdp_ez"], s["gdp_ez"], "PIB real, variación anual", transformar=lambda x: _anual(x, 4), dec=1, mensual=True,
                 meta={"unidad": "millones de euros encadenados de 2010; aquí, variación % anual"})
        return None
    if tab == "Inflación":
        c.bloque(S["hicp"], s["hicp"], "IPC armonizado (HICP), variación anual", transformar=_anual, dec=1, mensual=True, referencias=[(2, "Meta BCE 2 %")],
                 meta={"unidad": "índice 2025=100; aquí, variación % anual"})
        return None
    if tab == "Tasas y curvas":
        c.bloque(S["y10_ez"], s["y10_ez"], "Bono soberano a 10 años (promedio zona euro, OCDE)", mensual=True,
                 comentario="Serie mensual de la OCDE; su último dato puede tener varios meses de rezago.", meta={"unidad": "%"})
        return None
    if tab == "Empleo":
        c.limite("La serie de desempleo de la zona euro en FRED (LRHUTTTTEZM156S) no tiene datos desde 2023: no se muestra ni se reemplaza.")
        return None
    if tab == "Mercados":
        c.limite("Sin índices bursátiles europeos con licencia de reproducción en la base. El EUR/USD está en Nacional → Mercados → Divisas.")
        return None
    c.limite("Sin series de riesgo específicas de la zona euro en la base. Ver Global → Riesgo.")
    return None


def _japon(tab, s, cargadores, clasica, v1, rotulos):
    if tab in ("Panorama", "Política monetaria"):
        if tab == "Panorama":
            c.cifras([c.cifra_serie("Tasa interbancaria de corto plazo", s["jp_call"], mensual=True), c.cifra_serie("Bono soberano 10 años", s["jp_10"], mensual=True),
                      c.cifra_serie("Desempleo", s["jp_un"], dec=1, mensual=True)])
        c.bloque(S["jp_call"], s["jp_call"], "Tasa interbancaria de corto plazo (OCDE)", mensual=True,
                 comentario="Tasa de mercado muy cercana a la de política del Banco de Japón; no es la tasa de política misma.", meta={"unidad": "%"})
        return None
    if tab == "Tasas y curvas":
        c.bloque(S["jp_10"], s["jp_10"], "Bono soberano a 10 años (OCDE)", mensual=True, meta={"unidad": "%"})
        return None
    if tab == "Empleo":
        c.bloque(S["jp_un"], s["jp_un"], "Tasa de desempleo (OCDE)", dec=1, mensual=True, meta={"unidad": "% de la fuerza de trabajo"})
        return None
    if tab == "Inflación":
        c.limite("El IPC de Japón en FRED (JPNCPIALLMINMEI) no tiene datos desde 2021: no se muestra ni se reemplaza.")
        return None
    c.limite("Sin series verificadas de Japón para esta pestaña en la base de FRI.")
    return None


def _china(tab, s, cargadores, clasica, v1, rotulos):
    c.limite("China tiene cobertura limitada en FRED: la interbancaria inmediata de la OCDE llega hasta junio de 2025, la de 3 meses "
             "es mensual y rezagada, y no hay un IPC o PIB verificado al día. FRI sigue a China por su canal hacia Chile: el precio del cobre.")
    if tab in ("Panorama", "Política monetaria"):
        c.bloque(S["cn_3m"], s["cn_3m"], "Tasa interbancaria a 3 meses (OCDE)", mensual=True, meta={"unidad": "%"},
                 comentario="Serie propia, distinta de la interbancaria inmediata: no la continúa ni se empalma con ella.")
        c.bloque(S["cn_call"], s["cn_call"], "Tasa interbancaria inmediata (OCDE, detenida en jun-2025)", mensual=True, meta={"unidad": "%"})
    if tab in ("Panorama", "Actividad", "Mercados"):
        from catalogo_fx import NOMBRE_COBRE
        macro = cargadores["macro"]()
        cobre = d.serie(macro, NOMBRE_COBRE)
        c.bloque(NOMBRE_COBRE, cobre, "Cobre (canal China → Chile)", unidad="USD/lb", sufijo="", meta={"unidad": "USD por libra"})
    return None


def _global(tab, s, cargadores, clasica, v1, rotulos):
    if tab == "Panorama":
        c.cifras([c.cifra_serie("Dólar global (índice amplio)", s["dolar"], "", 1, var_unidad="pts"), c.cifra_serie("Condiciones financieras (NFCI)", s["nfci"], "", 2, var_unidad="pts"),
                  c.cifra_serie("Spread Baa", s["baa"], "pp")])
    if tab in ("Panorama", "Mercados"):
        c.bloque(S["dolar"], s["dolar"], "Índice amplio del dólar de EE. UU.", unidad="", sufijo="", dec=1, meta={"unidad": "índice ene-2006=100"})
        if tab == "Mercados":
            return clasica("Commodities", "Benchmark", rotulos=rotulos)(cargadores)
        return None
    if tab == "Riesgo":
        c.bloque(S["nfci"], s["nfci"], "Índice de condiciones financieras de Chicago (NFCI)", unidad="", sufijo="", referencias=[(0, "Promedio histórico")],
                 comentario="Positivo: condiciones más restrictivas que el promedio; negativo: más holgadas.", meta={"unidad": "desviaciones estándar"})
        c.nota('El riesgo de mercado chileno (panorama del IPSA, VaR, stress test) está en <a href="?s=nacional&p=mercados" target="_self">Nacional → Mercados</a>.')
        return None
    if tab == "Política monetaria":
        macro = cargadores["macro"]()
        from fri.macro import TASAS_EXTERNAS
        c.grafico([(e, d.serie(macro, n)[lambda x: x.index >= pd.Timestamp.today() - pd.DateOffset(years=6)]) for e, n, _ in TASAS_EXTERNAS], " %", 320, escalon=True)
        c.nota("Tasas de política o interbancarias de corto plazo según disponibilidad en FRED (la tasa interbancaria de la OCDE no es la de política).")
        return None
    c.limite("Sin series globales específicas para esta pestaña; ver la geografía correspondiente.")
    return None
