"""Subpestañas de Macroeconomía de FRI: Actividad, Inflación, Mercado laboral, Política monetaria, Sector externo y
Condiciones financieras.

Solo presentación e interpretación. Las series son las que ya descarga el dashboard (scripts/actualizar_bcch.py y
actualizar_acciones.py) y llegan por sus mismos cargadores. Los cálculos no triviales son funciones existentes:
    renta_fija.curva_en_fecha, renta_fija_ui.pendiente_2s10s y renta_fija_ui._paso_banco_central (curvas y política)
    fx_carry.diferencial_vigente y fx_carry.correlacion_movil
    panoramas.tarjeta y frescura (valor, variación, fecha y estado de cada indicador)
Aquí solo se agregan comparaciones descriptivas (cambio en 12 meses, promedio, percentil): no son modelos.

LECTURAS. Los textos se arman con los datos del momento. Los vínculos con los mercados se rotulan «posibles mecanismos»:
describen una vía de transmisión, no una causa demostrada por estos datos ni un pronóstico.
Un indicador que la base no tiene (PIB, componentes del IPC, balanza comercial, actividad de China…) se declara; no se inventa.
"""
from __future__ import annotations
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import html
from dataclasses import dataclass

import pandas as pd
import streamlit as st

import fx_carry
import renta_fija as rf
import renta_fija_ui as rfui
from catalogo_fx import NOMBRE_COBRE, NOMBRE_TASA_CHILE, NOMBRE_TASA_EEUU, NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, TICKER_DXY
from constants import TICKER_PETROLEO_WTI, TICKER_VIX
from fri import panoramas as p
from fri.estilos import T
from tabla_tooltips import tabla_con_tooltips

# Claves exactas de series_macro (tests/test_fri_macro.py comprueba que existan en los scripts de descarga).
IMACEC_NIVEL = "IMACEC"
IPC_INDICE = "IPC (índice, empalme base 2023=100)"
UF = "Unidad de fomento (UF)"
DESEMPLEO_SIN_AJUSTE = "Tasa de desocupación nacional (INE, sin ajuste estacional)"
UNRATE = "Tasa de desempleo de EEUU (UNRATE)"
ICSA = "Solicitudes iniciales de seguro de desempleo de EEUU (ICSA)"
NFCI = "Índice de condiciones financieras nacionales de Chicago Fed (NFCI)"
TASAS_EXTERNAS = [   # (etiqueta, serie, qué es)
    ("Zona euro (BCE)", "Tasa de política del BCE, zona euro (facilidad de depósito, ECBDFR)", "tasa de política"),
    ("Reino Unido (SONIA)", "Tasa overnight SONIA de Reino Unido (IUDSOIA)", "tasa de mercado a un día"),
    ("Japón", "Tasa interbancaria de corto plazo de Japón (OCDE, IRSTCI01JPM156N)", "tasa de mercado, promedio mensual"),
    ("México", "Tasa interbancaria de corto plazo de México (OCDE, IRSTCI01MXM156N)", "tasa de mercado, promedio mensual"),
    ("Brasil", "Tasa interbancaria de corto plazo de Brasil (OCDE, IRSTCI01BRM156N)", "tasa de mercado, promedio mensual"),
]
META_INFLACION = 3.0     # meta del BCCh: inflación anual de 3 % a un horizonte de dos años
TICKERS = {"Sector externo": (TICKER_DXY, TICKER_PETROLEO_WTI), "Condiciones financieras": (TICKER_VIX,)}
SERIES_USADAS = {p.NOMBRE_IMACEC, IMACEC_NIVEL, p.NOMBRE_IPC, IPC_INDICE, UF, p.NOMBRE_DESEMPLEO, DESEMPLEO_SIN_AJUSTE, UNRATE, ICSA,
                 NFCI, NOMBRE_COBRE, NOMBRE_TASA_CHILE, NOMBRE_TASA_EEUU, NOMBRE_TIPO_DE_CAMBIO_OBSERVADO,
                 *(n for _, n, _ in TASAS_EXTERNAS)}


# ---------------------------------------------------------------------------
# Comparaciones descriptivas
# ---------------------------------------------------------------------------
def hace_un_anio(s: pd.Series) -> float | None:
    """Última observación en o antes de un año antes del último dato (None si quedó a más de 45 días de esa fecha)."""
    if len(s) < 2:
        return None
    objetivo = s.index[-1] - pd.DateOffset(years=1)
    previas = s[s.index <= objetivo]
    return float(previas.iloc[-1]) if len(previas) and (objetivo - previas.index[-1]).days <= 45 else None


def ultimos_anios(s: pd.Series, anios: int = 5) -> pd.Series:
    return s[s.index >= s.index[-1] - pd.DateOffset(years=anios)] if len(s) else s


def percentil(s: pd.Series) -> float | None:
    """% de las observaciones de los últimos 5 años menores o iguales al último dato (mínimo 24 observaciones)."""
    v = ultimos_anios(s)
    return float((v <= v.iloc[-1]).mean() * 100) if len(v) >= 24 else None


def variacion_mensual(indice: pd.Series) -> pd.Series:
    """Variación % contra el mes anterior, solo entre meses consecutivos."""
    if len(indice) < 2:
        return pd.Series(dtype=float)
    meses = pd.Series(indice.index.year * 12 + indice.index.month, index=indice.index)
    return (indice.pct_change() * 100)[meses.diff() == 1].dropna()


def ultimo_cambio(s: pd.Series) -> tuple[pd.Timestamp, float] | None:
    """(fecha, cambio) del último movimiento de una tasa que se mantiene fija entre decisiones."""
    cambios = s.diff()
    cambios = cambios[cambios.abs() > 1e-9]
    return (cambios.index[-1], float(cambios.iloc[-1])) if len(cambios) else None


def tpm_real_ex_post(tpm: pd.Series, ipc12: pd.Series) -> pd.Series:
    """TPM vigente a fin de cada mes menos la inflación anual de ese mes (pp). Solo meses con TPM observada."""
    if tpm.empty or ipc12.empty:
        return pd.Series(dtype=float)
    fin_de_mes = tpm.resample("ME").last()
    fin_de_mes.index = fin_de_mes.index.to_period("M")
    inflacion_mes = ipc12.copy()
    inflacion_mes.index = inflacion_mes.index.to_period("M")
    real = (fin_de_mes - inflacion_mes).dropna()
    real.index = real.index.to_timestamp()
    return real


def _n(x: float, dec: int = 2, signo: bool = False) -> str:
    return p.c.num(x, dec, signo)


def _es_diaria(s: pd.Series) -> bool:
    return len(s) > 2 and s.index.to_series().diff().dt.days.median() <= 4


# ---------------------------------------------------------------------------
# Piezas de pantalla
# ---------------------------------------------------------------------------
@dataclass
class Fila:
    etiqueta: str
    serie: pd.Series
    unidad: str                # «%», «pp», «CLP», «USD/lb», «índice», …
    fuente: str
    frecuencia: str            # «diaria» | «semanal» | «mensual»
    que_es: str

    @property
    def es_tasa(self) -> bool:
        return self.unidad in ("%", "pp")


def explicacion(f: Fila) -> str:
    """Explicación emergente con los datos de ESTA serie: qué es, cuánto vale, cómo cambió y dónde está en su rango."""
    s = f.serie
    valor, fecha = float(s.iloc[-1]), p._fecha(s.index[-1], f.frecuencia == "mensual")
    partes = [f"<b>{html.escape(f.etiqueta)} = {_n(valor)} {html.escape(f.unidad)}</b> ({fecha})", html.escape(f.que_es)]
    previo = hace_un_anio(s)
    if previo is not None:
        dif = valor - previo
        if abs(dif) < 0.005:
            partes.append("Está prácticamente igual que hace un año.")
        elif f.es_tasa:
            partes.append(f"Está {_n(abs(dif))} pp {'más alto' if dif > 0 else 'más bajo'} que hace un año ({_n(previo)} {f.unidad}).")
        elif previo > 0 and valor > 0:
            partes.append(f"{'Subió' if dif > 0 else 'Bajó'} {_n(abs(valor / previo - 1) * 100, 1)} % en un año.")
    pc = percentil(s)
    if pc is not None:
        lugar = "en la parte alta" if pc >= 80 else "en la parte baja" if pc <= 20 else "en la zona media"
        partes.append(f"Percentil {fmt_cl(pc, '.0f')} de los últimos 5 años: {lugar} de su rango reciente.")
    partes.append(f"<i>Fuente: {html.escape(f.fuente)} · frecuencia {f.frecuencia}.</i>")
    return "<br><br>".join(partes)


def _cambio_anual(f: Fila) -> str:
    valor, previo = float(f.serie.iloc[-1]), hace_un_anio(f.serie)
    if previo is None:
        return "—"
    if f.es_tasa:
        return f"{_n(valor - previo, 2, True)} pp"
    return f"{_n((valor / previo - 1) * 100, 1, True)} %" if previo > 0 and valor > 0 else _n(valor - previo, 2, True)


def tabla(filas: list[Fila]) -> None:
    con_datos = {f.etiqueta: f for f in filas if len(f.serie)}
    if con_datos:
        datos = {}
        for nombre, f in con_datos.items():
            v5, pc = ultimos_anios(f.serie), percentil(f.serie)
            datos[nombre] = {"Último": f"{_n(f.serie.iloc[-1])} {f.unidad}",
                             "Dato de": p._fecha(f.serie.index[-1], f.frecuencia == "mensual"),
                             "Cambio 12 meses": _cambio_anual(f), "Rango 5 años": f"{_n(v5.min())} a {_n(v5.max())}",
                             "Percentil 5 años": "—" if pc is None else f"{fmt_cl(pc, '.0f')}", "Frecuencia": f.frecuencia, "Fuente": f.fuente}
        st.markdown(tabla_con_tooltips(pd.DataFrame(datos).T, [], [], {}, lambda n, _: explicacion(con_datos[n]),
                                       titulo_primera_columna="Indicador"), unsafe_allow_html=True)
        st.caption("Pasa el cursor sobre el nombre de un indicador para ver su explicación con los datos actuales. "
                   "Si la base tiene menos de 5 años de una serie, el rango y el percentil usan lo disponible.")
    faltan = [f.etiqueta for f in filas if not len(f.serie)]
    if faltan:
        st.caption("Sin datos disponibles: " + ", ".join(faltan) + ".")


def grafico(titulo: str, nota: str, series: list[tuple], sufijo: str = " %", dec: int = 2, escalon: bool = False,
            referencia: tuple[float, str] | None = None) -> None:
    """Líneas históricas; los huecos largos de las series diarias no se unen (renta_fija_ui._cortar_en_huecos)."""
    with st.container(border=True):
        p._titulo_panel(titulo, nota)
        con_datos = [x for x in series if len(x[1])]
        if not con_datos:
            p._vacio("las series no tienen datos en la base.")
            return
        fig = p._figura(310)
        for nombre, s, color, estilo in con_datos:
            linea = rfui._cortar_en_huecos(s) if _es_diaria(s) else s
            fig.add_scatter(x=linea.index, y=linea.values, name=nombre, connectgaps=False,
                            line=dict(color=color, width=2.3, dash=estilo, shape="hv" if escalon else "linear"))
        # Etiquetas de los últimos valores: si dos quedan casi a la misma altura, se separan para que se lean.
        finales = sorted(con_datos, key=lambda x: float(x[1].iloc[-1]))
        rango = max(float(x[1].max()) for x in con_datos) - min(float(x[1].min()) for x in con_datos) or 1.0
        juntas = len(finales) == 2 and float(finales[1][1].iloc[-1]) - float(finales[0][1].iloc[-1]) < .09 * rango
        for i, (_, s, color, _e) in enumerate(finales):
            p._etiqueta_final(fig, s, f"{_n(s.iloc[-1], dec)}{sufijo}", color, desplazar=(12 if i else -12) if juntas else 0)
        if referencia:
            fig.add_hline(y=referencia[0], line=dict(color=T["texto_3"], width=1, dash="dot"), annotation_text=referencia[1],
                          annotation_font_color=T["texto_2"], annotation_position="bottom left")
        fig.update_yaxes(ticksuffix=sufijo, tickformat=f",.{dec}f")
        p._mostrar(fig)


def lectura(parrafos: list[str], mecanismos: list[str]) -> None:
    izq, der = st.columns([1.25, 1], gap="medium")
    with izq, st.container(border=True):
        p._titulo_panel("Interpretación económica", "Se actualiza con los datos")
        st.markdown("\n\n".join(parrafos) if parrafos else "Faltan datos para interpretar.")
    with der, st.container(border=True):
        p._titulo_panel("Implicancias para los mercados", "Posibles mecanismos, no causalidad")
        st.markdown("\n".join(f"- {m}" for m in mecanismos))


def aprender(texto: str, faltantes: str) -> None:
    import os
    if os.environ.get("FRI_INTERFAZ", "").strip().lower() != "fri2":   # FRI 2.0 (10-12-2026): las definiciones ya están en el
        with st.expander("Comprender estos indicadores"):              # cuadro que aparece al pasar el cursor por cada concepto
            st.markdown(texto)
    st.caption(f"No disponible en la base: {faltantes}. No se reemplaza con otra cosa.")


def kpis(tarjetas: list[str]) -> None:
    st.markdown(f'<div class="fri-kpis" style="grid-template-columns:repeat({len(tarjetas)},1fr)">' + "".join(tarjetas) + "</div>",
                unsafe_allow_html=True)


def _ventana():
    """Selector del período de los gráficos; devuelve la función que recorta cada serie."""
    opciones = {"2 años": 730, "5 años": 1826, "10 años": 3652, "Toda la historia": None}
    elegida = st.segmented_control("Período de los gráficos", list(opciones), default="5 años", key="fri_macro_ventana") or "5 años"
    dias = opciones[elegida]
    return lambda s: s if dias is None else p._ultimo_anio(s, dias)


# ---------------------------------------------------------------------------
# Actividad
# ---------------------------------------------------------------------------
def actividad(m, _px) -> None:
    v12, nivel, cobre = (p.serie_macro(m, n) for n in (p.NOMBRE_IMACEC, IMACEC_NIVEL, NOMBRE_COBRE))
    prom3 = v12.rolling(3).mean().dropna()
    kpis([
        p.tarjeta("Imacec: variación anual", v12, "BCCh", sufijo=" %", variacion="pp", mensual=True, perfil=p._perfil(p.NOMBRE_IMACEC)),
        p.tarjeta("Promedio de 3 meses", prom3, "Cálculo de FRI sobre BCCh", sufijo=" %", variacion="pp", mensual=True),
        p.tarjeta("Desocupación (desestacionalizada)", p.serie_macro(m, p.NOMBRE_DESEMPLEO), "INE", sufijo=" %", variacion="pp", invertir=True,
                  mensual=True, perfil=p._perfil(p.NOMBRE_DESEMPLEO)),     # no el nivel del Imacec: su cambio mensual trae estacionalidad
        p.tarjeta("Precio del cobre", cobre, "BCCh", unidad="USD/lb", perfil=p._perfil(NOMBRE_COBRE)),
    ])
    rec = _ventana()
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        grafico("Imacec: variación en 12 meses", "Dato mensual y promedio de 3 meses",
                [("Variación anual", rec(v12), T["azul_dato"], "solid"), ("Promedio 3 meses", rec(prom3), T["dorado"], "solid")],
                referencia=(0, "Sin crecimiento"))
    with c2:
        grafico("Imacec: nivel del índice", "Serie original, con estacionalidad", [("Imacec", rec(nivel), T["dorado"], "solid")],
                sufijo="", dec=1)
    textos = []
    if len(prom3) > 3:
        u, dif = float(v12.iloc[-1]), float(prom3.iloc[-1] - prom3.iloc[-4])
        ritmo = "se aceleró" if dif > 0.25 else "se desaceleró" if dif < -0.25 else "se mantuvo estable"
        textos.append(f"En **{p._fecha(v12.index[-1], True)}** la actividad medida por el Imacec "
                      f"{'creció' if u > 0 else 'cayó'} **{_n(abs(u))} %** frente al mismo mes del año anterior.")
        textos.append(f"El promedio de tres meses ({_n(prom3.iloc[-1])} %) filtra parte del ruido mensual: **{ritmo}** frente al de "
                      f"tres meses antes ({_n(dif, 2, True)} pp).")
        negativos = next((i for i, x in enumerate(v12.iloc[::-1]) if x >= 0), len(v12))
        if negativos:
            textos.append(f"Lleva **{negativos} {'mes' if negativos == 1 else 'meses seguidos'}** con variación anual negativa. "
                          "Eso describe una contracción interanual; no basta por sí solo para declarar una recesión.")
    lectura(textos, [
        "**Tasas.** Una actividad más débil puede reducir presiones inflacionarias y llevar al mercado a esperar una TPM menor; "
        "eso se reflejaría en las curvas con que se valorizan FRA y swaps.",
        "**Crédito y acciones.** Menor actividad puede presionar utilidades y riesgo de crédito, sobre todo en empresas de demanda interna.",
        "**Peso.** El cobre influye en la actividad minera y en el ingreso de divisas: revisa «Sector externo».",
    ])
    tabla([
        Fila("Imacec, variación anual", v12, "%", "BCCh", "mensual", "Cuánto cambió la actividad frente al mismo mes del año anterior; así se comunica habitualmente."),
        Fila("Imacec, nivel", nivel, "índice", "BCCh", "mensual", "Índice de actividad mensual. Tiene estacionalidad: por eso no se comparan meses consecutivos."),
        Fila("Cobre", cobre, "USD/lb", "BCCh", "diaria", "Principal exportación de Chile; referencia del ingreso externo."),
    ])
    aprender("- **Imacec** (Indicador Mensual de Actividad Económica): estimación mensual de la actividad con los bienes y servicios que "
             "forman el PIB; es su aproximación de alta frecuencia.\n- **Variación interanual**: compara el mismo mes de dos años y evita "
             "el efecto estacional, pero depende de la *base de comparación*: un mes débil hace un año infla la cifra de hoy.\n"
             "- **Promedio de tres meses**: cálculo de FRI para suavizar; no es una serie oficial.",
             "PIB trimestral, apertura sectorial del Imacec y un indicador de actividad de China con fuente verificada")


# ---------------------------------------------------------------------------
# Inflación
# ---------------------------------------------------------------------------
def inflacion(m, _px) -> None:
    ipc12, indice, uf = (p.serie_macro(m, n) for n in (p.NOMBRE_IPC, IPC_INDICE, UF))
    mensual = variacion_mensual(indice)
    dif = {k: (p.serie_macro(m, rfui.CURVA_CHILE["BCP (pesos)"][k]) - p.serie_macro(m, rfui.CURVA_CHILE["BCU (UF, tasa real)"][k])).dropna()
           for k in (5, 10)}
    kpis([
        p.tarjeta("IPC: variación anual", ipc12, "INE/BCCh", sufijo=" %", variacion="pp", invertir=True, mensual=True, perfil=p._perfil(p.NOMBRE_IPC)),
        p.tarjeta("IPC: variación mensual", mensual, "Cálculo de FRI sobre INE/BCCh", sufijo=" %", variacion="pp", invertir=True, mensual=True),
        p.tarjeta("Unidad de Fomento", uf, "BCCh", unidad="CLP"),
        p.tarjeta("Diferencial BCP − BCU 5 años", dif[5], "Cálculo de FRI sobre BCCh", sufijo=" pp", variacion="pp"),
    ])
    rec = _ventana()
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        grafico("Inflación anual y meta del Banco Central", "Variación del IPC en 12 meses",
                [("IPC anual", rec(ipc12), T["dorado"], "solid")], referencia=(META_INFLACION, "Meta 3 % (a dos años)"))
    with c2:
        grafico("Compensación por inflación en los bonos", "Diferencial BCP − BCU del mismo plazo",
                [("5 años", rec(dif[5]), T["azul_dato"], "solid"), ("10 años", rec(dif[10]), T["dorado"], "solid")], sufijo=" pp")
    textos = []
    if len(ipc12) > 3:
        u, t = float(ipc12.iloc[-1]), float(ipc12.iloc[-1] - ipc12.iloc[-4])
        textos.append(f"La inflación anual fue **{_n(u)} %** en {p._fecha(ipc12.index[-1], True)}, {_n(abs(u - META_INFLACION))} pp "
                      f"{'sobre' if u > META_INFLACION else 'bajo'} la meta de 3 %.")
        textos.append(f"Frente a tres meses antes, la inflación anual {'subió' if t > 0 else 'bajó'} {_n(abs(t))} pp"
                      + (f"; solo en el último mes los precios variaron {_n(mensual.iloc[-1], 2, True)} %." if len(mensual) else "."))
    if len(dif[5]):
        textos.append(f"El diferencial nominal–real a 5 años es **{_n(dif[5].iloc[-1])} pp** ({p._fecha(dif[5].index[-1])}). Aproxima la "
                      "*compensación* por inflación: incluye primas por riesgo y liquidez, así que no es la inflación esperada.")
    uf_previa = hace_un_anio(uf)
    if uf_previa:
        textos.append(f"La UF acumuló {_n((uf.iloc[-1] / uf_previa - 1) * 100)} % en 12 meses; sigue al IPC con rezago.")
    lectura(textos, [
        "**Inflación → UF → swaps en UF.** El IPC determina el reajuste de la UF y, con ello, el valor en pesos de la pata reajustable (relación **contractual**).",
        "**Inflación → tasas reales.** Si la tasa nominal no se mueve, más inflación esperada baja la tasa real (relación **matemática** aproximada de Fisher).",
        "**Inflación → TPM.** Una inflación persistente sobre la meta puede retrasar recortes; la decisión depende del escenario completo "
        "del Consejo (posible **transmisión económica**).",
    ])
    tabla([
        Fila("IPC, variación anual", ipc12, "%", "INE/BCCh", "mensual", "Inflación en 12 meses: la cifra que se compara con la meta de 3 %."),
        Fila("IPC, variación mensual", mensual, "%", "FRI sobre INE/BCCh", "mensual", "Cambio del índice de un mes al siguiente; tiene estacionalidad."),
        Fila("UF", uf, "CLP", "BCCh", "diaria", "Unidad de cuenta reajustable: se ajusta cada día según la variación del IPC del mes anterior."),
        Fila("BCP − BCU a 5 años", dif[5], "pp", "FRI sobre BCCh", "diaria", "Tasa nominal menos tasa real del mismo plazo: aproxima la compensación por inflación."),
        Fila("BCP − BCU a 10 años", dif[10], "pp", "FRI sobre BCCh", "diaria", "Lo mismo a 10 años: suele ser menos sensible a sorpresas de corto plazo."),
    ])
    aprender("- **Meta de inflación**: el BCCh orienta su política a que la inflación proyectada sea 3 % a dos años; no exige 3 % cada mes.\n"
             "- **Aproximación de Fisher**: tasa nominal ≈ tasa real + inflación esperada + primas de riesgo. Por eso BCP − BCU no mide "
             "expectativas limpias.\n- **En los derivados**: la UF de hoy es un dato observado; la UF futura de un swap surge de las curvas "
             "nominal y real con que se valoriza, no de un pronóstico del IPC.",
             "componentes del IPC (subyacente, alimentos, energía) y encuestas de expectativas")


# ---------------------------------------------------------------------------
# Mercado laboral
# ---------------------------------------------------------------------------
def laboral(m, _px) -> None:
    sa, nsa, us, icsa = (p.serie_macro(m, n) for n in (p.NOMBRE_DESEMPLEO, DESEMPLEO_SIN_AJUSTE, UNRATE, ICSA))
    icsa = icsa / 1000
    kpis([
        p.tarjeta("Desocupación (desestacionalizada)", sa, "INE", sufijo=" %", variacion="pp", invertir=True, mensual=True, perfil=p._perfil(p.NOMBRE_DESEMPLEO)),
        p.tarjeta("Desocupación (sin ajuste)", nsa, "INE", sufijo=" %", variacion="pp", invertir=True, mensual=True),
        p.tarjeta("Desempleo en EE. UU.", us, "BLS vía FRED", sufijo=" %", variacion="pp", invertir=True, mensual=True, perfil=p._perfil(UNRATE)),
        p.tarjeta("Solicitudes de seguro en EE. UU.", icsa, "FRED (ICSA)", decimales=0, invertir=True, unidad="miles", perfil=p._perfil(ICSA)),
    ])
    rec = _ventana()
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        grafico("Tasa de desocupación de Chile", "Trimestre móvil",
                [("Desestacionalizada", rec(sa), T["dorado"], "solid"), ("Sin ajuste estacional", rec(nsa), T["azul_dato"], "dot")])
    with c2:
        grafico("Chile y Estados Unidos", "Cada país con su propia definición",
                [("Chile", rec(sa), T["dorado"], "solid"), ("Estados Unidos", rec(us), T["azul_dato"], "solid")])
    textos = []
    if len(sa) > 12:
        u, t3, previo, minimo = float(sa.iloc[-1]), float(sa.iloc[-1] - sa.iloc[-4]), hace_un_anio(sa), float(sa.iloc[-12:].min())
        textos.append(f"La desocupación desestacionalizada es **{_n(u)} %** (dato de {p._fecha(sa.index[-1], True)}), {_n(abs(t3))} pp "
                      f"{'más' if t3 > 0 else 'menos'} que tres observaciones antes"
                      + (f" y {_n(abs(u - previo))} pp {'sobre' if u > previo else 'bajo'} la de hace un año." if previo is not None else "."))
        textos.append(f"Está {_n(u - minimo)} pp sobre su mínimo de las últimas 12 observaciones.")
    if len(nsa) and len(sa) and nsa.index[-1] == sa.index[-1]:
        textos.append(f"La cifra sin ajuste —la que suele titular la prensa— es {_n(nsa.iloc[-1])} %: la diferencia de "
                      f"{_n(nsa.iloc[-1] - sa.iloc[-1], 2, True)} pp corresponde al ajuste estacional.")
    lectura(textos, [
        "**Consumo y crédito.** Más desempleo puede reducir el consumo y elevar la morosidad, lo que afecta a bancos y retail.",
        "**Política monetaria.** La holgura laboral puede moderar salarios e inflación de servicios y, con ello, las expectativas de TPM.",
        "**EE. UU.** Las sorpresas de empleo suelen mover las tasas del Tesoro y el dólar global: son un factor de riesgo para forwards USD/CLP.",
    ])
    tabla([
        Fila("Desocupación, desestacionalizada", sa, "%", "INE", "mensual", "Desocupados sobre fuerza de trabajo, sin el patrón estacional: permite comparar períodos consecutivos."),
        Fila("Desocupación, sin ajuste", nsa, "%", "INE", "mensual", "Tasa original del trimestre móvil; se compara con el mismo trimestre del año anterior."),
        Fila("Desempleo de EE. UU.", us, "%", "BLS vía FRED", "mensual", "El máximo empleo es parte del mandato de la Reserva Federal."),
        Fila("Solicitudes iniciales de EE. UU.", icsa, "miles", "FRED (ICSA)", "semanal", "Nuevas solicitudes de seguro de desempleo: señal temprana de despidos, muy volátil semana a semana."),
    ])
    aprender("- **Trimestre móvil**: el INE publica cada mes un promedio de tres meses; dos datos seguidos comparten dos meses de muestra.\n"
             "- **La tasa puede bajar por malas razones**: quien deja de buscar trabajo sale de la fuerza laboral. Sin la tasa de "
             "participación no se puede distinguir.", "ocupación, participación laboral, informalidad y remuneraciones")


# ---------------------------------------------------------------------------
# Política monetaria
# ---------------------------------------------------------------------------
def politica(m, _px) -> None:
    tpm, fed, ipc12, spc = (p.serie_macro(m, n) for n in (NOMBRE_TASA_CHILE, NOMBRE_TASA_EEUU, p.NOMBRE_IPC, rfui.NOMBRE_SWAP90))
    real = tpm_real_ex_post(tpm, ipc12)
    kpis([
        p.tarjeta("TPM Chile", tpm, "BCCh", sufijo=" %", variacion="pb", perfil=p._perfil(NOMBRE_TASA_CHILE)),
        p.tarjeta("TPM real ex post", real, "TPM a fin de mes − IPC anual", sufijo=" %", variacion="pp", mensual=True),
        p.tarjeta("Swap Promedio Cámara 90 días", spc, "BCCh", sufijo=" %", variacion="pb"),
        p.tarjeta("Fondos federales (efectiva)", fed, "FRED (DFF)", sufijo=" %", variacion="pb", perfil=p._perfil(NOMBRE_TASA_EEUU)),
    ])
    rec = _ventana()
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        grafico("TPM y tasa de fondos federales", "Tasa anual", [("TPM Chile", rec(tpm), T["dorado"], "solid"),
                                                                 ("Fondos federales", rec(fed), T["azul_dato"], "dash")], escalon=True)
    with c2:
        grafico("TPM nominal y real ex post", "TPM a fin de mes − IPC anual",
                [("TPM", rec(tpm), T["dorado"], "solid"), ("TPM real ex post", rec(real), T["positivo"], "solid")], referencia=(0, "Tasa real cero"))
    textos, cambio = [], ultimo_cambio(tpm)
    if len(tpm):
        textos.append(f"La TPM está en **{_n(tpm.iloc[-1])} %**" + (f"; su último movimiento en la base fue de {_n(cambio[1] * 100, 0, True)} pb, "
                      f"con fecha {p._fecha(cambio[0])}." if cambio else " y no registra cambios en la historia disponible."))
    if len(real):
        textos.append(f"Descontada la inflación anual ya observada, la TPM real fue **{_n(real.iloc[-1])} %** en {p._fecha(real.index[-1], True)}. "
                      "Para decir si la política es contractiva habría que compararla con una tasa neutral, que la base no tiene.")
    dif = fx_carry.diferencial_vigente(spc, tpm)
    if dif and dif["vigente"]:
        textos.append(f"El Swap Promedio Cámara a 90 días estaba {_n(dif['diferencial'] * 100, 0, True)} pb respecto de la TPM al "
                      f"{p._fecha(dif['fecha_referencia'])}: refleja la tasa overnight promedio negociada para ese plazo, con sus primas; no es una proyección oficial.")
    lectura(textos, [
        "**TPM → curva corta → IRS y FRA.** La tasa overnight (ICP) sigue de cerca a la TPM; la pata flotante de un swap cámara la compone (relación **contractual**).",
        "**Expectativas.** Un swap se valoriza con la curva completa: la TPM de hoy por sí sola **no** es la curva de descuento.",
        "**Diferencial con EE. UU. → forwards.** Por paridad cubierta, el diferencial de tasas entra en el precio del forward USD/CLP "
        "(relación **matemática**); no predice el dólar spot.",
    ])
    p._titulo_panel("Comparación internacional", "Tasas de corto plazo disponibles en la base")
    paises = [("Chile (TPM)", NOMBRE_TASA_CHILE, "tasa de política"), ("Estados Unidos", NOMBRE_TASA_EEUU, "tasa efectiva de mercado, no el rango objetivo")]
    filas = []
    for etiqueta, nombre, tipo in paises + TASAS_EXTERNAS:
        s = p.serie_macro(m, nombre)
        filas.append(Fila(etiqueta, s, "%", "BCCh" if nombre == NOMBRE_TASA_CHILE else "FRED", "diaria" if _es_diaria(s) else "mensual",
                          f"Tasa de corto plazo ({tipo}). No son conceptos idénticos entre países."))
    tabla(filas)
    p._titulo_panel("Transmisión a la renta fija", "El análisis «Banco Central y tasas» de Mercados → Renta fija")
    rfui._paso_banco_central(rfui._recortar(m))


# ---------------------------------------------------------------------------
# Sector externo
# ---------------------------------------------------------------------------
def externo(m, px) -> None:
    usd, cobre = p.serie_macro(m, NOMBRE_TIPO_DE_CAMBIO_OBSERVADO), p.serie_macro(m, NOMBRE_COBRE)
    dxy, wti = p.serie_precio(px, TICKER_DXY), p.serie_precio(px, TICKER_PETROLEO_WTI)
    vacio = "Sin precios disponibles en esta instalación."
    kpis([
        p.tarjeta("USD/CLP (observado)", usd, "BCCh", invertir=True, perfil=p._perfil(NOMBRE_TIPO_DE_CAMBIO_OBSERVADO)),
        p.tarjeta("Cobre", cobre, "BCCh", unidad="USD/lb", perfil=p._perfil(NOMBRE_COBRE)),
        p.tarjeta("Petróleo WTI (futuro)", wti, "Yahoo Finance", unidad="USD/barril", invertir=True, motivo_vacio=vacio),
        p.tarjeta("Dólar global (DXY)", dxy, "Yahoo Finance", motivo_vacio=vacio),
    ])
    rec = _ventana()
    moviles = {n: fx_carry.correlacion_movil(usd, s, 120) for n, s in (("Cobre", cobre), ("Dólar global (DXY)", dxy)) if len(s) > 130 and len(usd) > 130}
    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        grafico("Dólar observado", "Pesos por dólar", [("USD/CLP", rec(usd), T["dorado"], "solid")], sufijo="", dec=0)
    with c2:
        grafico("Precio del cobre", "USD por libra", [("Cobre", rec(cobre), T["azul_dato"], "solid")], sufijo="")
    with c3:
        grafico("Correlación del dólar", "Móvil, 120 cambios diarios",
                [(n, rec(s), color, "solid") for (n, s), color in zip(moviles.items(), (T["azul_dato"], T["dorado"]))], sufijo="", referencia=(0, ""))
    textos, previo, previo_cu = [], hace_un_anio(usd), hace_un_anio(cobre)
    if previo:
        ch = (float(usd.iloc[-1]) / previo - 1) * 100
        textos.append(f"El dólar observado está en **{_n(usd.iloc[-1])} CLP** ({p._fecha(usd.index[-1])}): en 12 meses "
                      f"{'subió' if ch > 0 else 'bajó'} {_n(abs(ch), 1)} %, es decir, el peso se {'depreció' if ch > 0 else 'apreció'}.")
    if previo_cu:
        ch = (float(cobre.iloc[-1]) / previo_cu - 1) * 100
        textos.append(f"El cobre {'subió' if ch > 0 else 'bajó'} {_n(abs(ch), 1)} % en 12 meses.")
    if len(moviles.get("Cobre", [])):
        v = float(moviles["Cobre"].iloc[-1])
        fuerza = "débil" if abs(v) < .2 else "moderada" if abs(v) < .5 else "alta"
        signo = ("El signo negativo es coherente con «cobre al alza, dólar a la baja»." if v < -.05 else
                 "En esta ventana no aparece la relación inversa que suele esperarse.")
        textos.append(f"La correlación reciente entre los cambios del dólar y del cobre es **{fmt_cl(v, '.2f')}** ({fuerza}). {signo} Cambia en el tiempo, "
                      "no prueba causalidad y puede estar atenuada porque las dos series no se miden a la misma hora.")
    lectura(textos, [
        "**Tipo de cambio → forwards y CCS.** El spot es un insumo directo de ambos; sus sensibilidades miden el riesgo cambiario (relación **matemática**).",
        "**Dólar → inflación.** Una depreciación puede traspasarse a los precios de bienes transables, con magnitud y rezago variables.",
        "**Cobre → términos de intercambio → peso.** Un cobre más alto puede aumentar la oferta de dólares; las tasas o el riesgo global pueden dominar.",
    ])
    tabla([
        Fila("USD/CLP observado", usd, "CLP", "BCCh", "diaria", "Resume las transacciones del día hábil anterior en el mercado cambiario formal."),
        Fila("Cobre", cobre, "USD/lb", "BCCh", "diaria", "Principal producto de exportación de Chile."),
        Fila("Petróleo WTI", wti, "USD/barril", "Yahoo Finance", "diaria", "Chile es importador neto: un alza encarece importaciones. Es un futuro continuo y puede saltar al cambiar de contrato."),
        Fila("Dólar global (DXY)", dxy, "índice", "Yahoo Finance", "diaria", "Dólar frente a seis monedas desarrolladas; no incluye al peso chileno."),
    ])
    aprender("- **China** es el principal destino del cobre chileno: por eso el metal se mira como canal de transmisión de su demanda. Es un "
             "canal, **no un indicador de la actividad china**.\n- **El dólar observado de hoy** resume operaciones del día hábil *anterior*: "
             "al combinarlo con precios de mercado hay que alinear esa fecha.",
             "balanza comercial, cuenta corriente, términos de intercambio y actividad de China")


# ---------------------------------------------------------------------------
# Condiciones financieras
# ---------------------------------------------------------------------------
def _curva(titulo: str, pivote: pd.DataFrame) -> None:
    with st.container(border=True):
        p._titulo_panel(titulo, "Última curva completa y la de un año antes")
        if pivote.dropna().empty:
            p._vacio("no hay una fecha con todos los plazos.")
            return
        f1, c1 = rf.curva_en_fecha(pivote, pivote.index.max())
        fig = p._figura(310)
        fig.add_scatter(x=list(c1.index), y=list(c1.values), name=p._fecha(f1), mode="lines+markers", line=dict(color=T["dorado"], width=2.6))
        try:
            f0, c0 = rf.curva_en_fecha(pivote, f1 - pd.DateOffset(years=1))
            fig.add_scatter(x=list(c0.index), y=list(c0.values), name=p._fecha(f0), mode="lines+markers",
                            line=dict(color=T["azul_dato"], width=2, dash="dot"))
        except ValueError:
            pass
        fig.update_xaxes(ticksuffix=" años")
        fig.update_yaxes(ticksuffix=" %", tickformat=",.2f")
        fig.update_layout(hovermode="closest")
        p._mostrar(fig)


def condiciones(m, px) -> None:
    bcp = {k: p.serie_macro(m, n) for k, n in rfui.CURVA_CHILE["BCP (pesos)"].items()}
    bcu = {k: p.serie_macro(m, n) for k, n in rfui.CURVA_CHILE["BCU (UF, tasa real)"].items()}
    baa, nfci, vix = p.serie_macro(m, rfui.NOMBRE_BAA10Y), p.serie_macro(m, NFCI), p.serie_precio(px, TICKER_VIX)
    pendiente = (bcp[10] - bcp[2]).dropna()
    us = rfui.pendiente_2s10s(m)
    kpis([
        p.tarjeta("BCP 10 años (nominal)", bcp[10], "BCCh", sufijo=" %", variacion="pb", invertir=True, perfil=p._perfil(rfui.NOMBRE_BCP10)),
        p.tarjeta("BCU 10 años (real)", bcu[10], "BCCh", sufijo=" %", variacion="pb", invertir=True),
        p.tarjeta("Spread corporativo Baa (EE. UU.)", baa, "FRED (BAA10Y)", sufijo=" pp", variacion="pb", invertir=True),
        p.tarjeta("Condiciones financieras (EE. UU.)", nfci, "FRED (NFCI)", variacion="indice", invertir=True, perfil=p._perfil(NFCI), unidad="índice"),
    ])
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        _curva("Curva nominal de Chile (BCP)", pd.concat(bcp, axis=1))
    with c2:
        _curva("Curva del Tesoro de EE. UU. (H.15)", rfui._pivote_curva(m))
    rec = _ventana()
    c3, c4 = st.columns(2, gap="medium")
    with c3:
        grafico("Pendiente de la curva chilena", "BCP 10 años − BCP 2 años", [("10 − 2 años", rec(pendiente), T["dorado"], "solid")],
                sufijo=" pp", referencia=(0, "Curva plana"))
    with c4:
        grafico("Spread corporativo en EE. UU.", "Bonos Baa − Treasury a 10 años", [("Spread Baa", rec(baa), T["azul_dato"], "solid")], sufijo=" pp")
    textos = []
    if len(pendiente):
        v = float(pendiente.iloc[-1])
        forma = ("los plazos largos rinden más, lo habitual." if v > .05 else "está invertida: los plazos cortos rinden más." if v < -.05 else "está casi plana.")
        textos.append(f"La curva en pesos tiene una pendiente de **{_n(v, 2, True)} pp** entre 2 y 10 años ({p._fecha(pendiente.index[-1])}): {forma}")
    if us:
        textos.append(f"En EE. UU. el spread 2s10s es {_n(us['spread'], 2, True)} pp ({p._fecha(us['fecha'])}): curva "
                      f"{'invertida' if us['invertida'] else 'sin inversión en ese tramo'}.")
    if len(nfci):
        textos.append(f"El NFCI está en {_n(nfci.iloc[-1], 2, True)}: condiciones {'más restrictivas' if nfci.iloc[-1] > 0 else 'más holgadas'} que su promedio histórico.")
    if percentil(baa) is not None:
        textos.append(f"El spread Baa ({_n(baa.iloc[-1])} pp) está en el percentil {fmt_cl(percentil(baa), '.0f')} de los últimos 5 años.")
    lectura(textos, [
        "**Tasas largas → duración.** Un alza de tasas baja el precio de los bonos ya emitidos, en proporción aproximada a su duración (relación **matemática**).",
        "**Spreads → financiamiento.** Un spread mayor encarece emitir deuda y puede reflejar más percepción de riesgo.",
        "**Curvas de derivados.** BCP y Tesoro son tasas **soberanas**: no equivalen a las curvas de swaps (ICP, SOFR) con que se valorizan los derivados.",
    ])
    filas = [Fila(f"BCP {k} años", s, "%", "BCCh", "diaria", "Tasa nominal en pesos de bonos del Banco Central en el mercado secundario; algunos plazos transan poco.") for k, s in bcp.items()]
    filas += [Fila(f"BCU {k} años", s, "%", "BCCh", "diaria", "Tasa real (sobre UF) de bonos del Banco Central en el mercado secundario.") for k, s in bcu.items()]
    tabla(filas + [
        Fila("Treasury 10 años", p.serie_macro(m, p.NOMBRE_TREASURY_10), "%", "FRED (H.15)", "diaria", "Referencia mundial de tasas largas en dólares."),
        Fila("PDBC 14 días", p.serie_macro(m, rfui.NOMBRE_PDBC14), "%", "BCCh", "diaria", "Pagarés descontables del Banco Central: tasa muy corta, cercana a la TPM."),
        Fila("Spread Baa", baa, "pp", "FRED (BAA10Y)", "diaria", "Bonos corporativos Baa menos Treasury a 10 años: compensación por riesgo de crédito y liquidez."),
        Fila("NFCI", nfci, "índice", "FRED (NFCI)", "semanal", "Índice de la Fed de Chicago: positivo, condiciones más restrictivas que el promedio; negativo, más holgadas."),
        Fila("VIX", vix, "índice", "Yahoo Finance", "diaria", "Volatilidad implícita del S&P 500 a 30 días. No mide la volatilidad de activos chilenos."),
    ])
    aprender("- **Curva invertida**: ha antecedido recesiones en EE. UU. con rezagos variables y también ha dado señales falsas. El modelo de "
             "recesión original se abre desde la pestaña Actividad.\n- **Nominal y real**: el BCP paga pesos; el BCU paga sobre UF. "
             "Compararlos exige inflación esperada y primas.",
             "tasas de créditos bancarios, spreads corporativos chilenos, curva swap chilena completa y EMBI de Chile")


VISTAS = {"Actividad": actividad, "Inflación": inflacion, "Mercado laboral": laboral, "Política monetaria": politica,
          "Sector externo": externo, "Condiciones financieras": condiciones}


def mostrar(pestana: str, cargadores: dict) -> None:
    """Dibuja una subpestaña con los cargadores cacheados del dashboard."""
    macro = cargadores["macro"]()
    tickers = TICKERS.get(pestana)
    precios = cargadores["precios"](tickers=tickers) if tickers else pd.DataFrame()
    VISTAS[pestana](macro, precios)
    from fri import grafo
    grafo.bloque(grafo.POR_PANTALLA[pestana], macro)
