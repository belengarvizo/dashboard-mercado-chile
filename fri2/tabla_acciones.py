"""FRI 2.0: tabla de acciones (IPSA y Dow Jones) con grupos de columnas, vistas, buscador y orden (solo la presentación).

Usa exactamente el resumen que ya calcula el dashboard (calcular_resumen_ipsa / calcular_resumen_dow_jones): no recalcula
ni agrega cifras. Reglas de la identidad aprobada: las variaciones no se colorean (cifras en negro, el signo da la
dirección); la barra del YTD sí usa naranjo (positivo) o gris (negativo) porque acompaña a una forma; el estado de la fecha
sigue la regla única de atraso de FRI (más de 5 sesiones, calendarios_financieros) y se explica en la leyenda.
"""
from __future__ import annotations

import html

import pandas as pd

from formato_numerico import a_chileno
from fri2.tablas import CSS, barra, encabezados

KE_CLP, KE_USD = "Ke CAPM (%)", "Ke CAPM USD (%)"


def columnas(columna_ke: str = KE_CLP) -> list[tuple[str, str, str, str]]:
    """(grupo, columna del resumen, encabezado visible, formato)."""
    return [
        ("Rentabilidad", "1D %", "1D", "{:+.2f}%"),
        ("Rentabilidad", "1W %", "1W", "{:+.2f}%"),
        ("Rentabilidad", "1M %", "1M", "{:+.2f}%"),
        ("Rentabilidad", "YTD %", "YTD", "{:+.2f}%"),
        ("Riesgo", "Beta MCO", "β MCO", "{:.2f}"),
        ("Riesgo", "Beta Blume", "β Blume", "{:.2f}"),
        ("Riesgo", "Volatilidad anualizada (%)", "Vol. anual", "{:.2f}%"),
        ("CAPM", columna_ke, "Ke USD" if columna_ke == KE_USD else "Ke", "{:.2f}%"),
        ("Desempeño", "Sharpe", "Sharpe", "{:.2f}"),
        ("Desempeño", "Treynor (%)", "Treynor", "{:+.2f}%"),
        ("Desempeño", "Alfa Jensen (%, anual)", "α Jensen", "{:+.2f}%"),
    ]


COLUMNAS = columnas()
VISTAS = {
    "General": ["Rentabilidad", "Riesgo", "CAPM", "Desempeño"],
    "Retornos": ["Rentabilidad"],
    "Riesgo": ["Riesgo", "CAPM"],
    "Desempeño": ["Desempeño"],
}
ORDEN_TICKER = "Ticker (A–Z)"
COLUMNA_BARRA = "YTD %"

ESTADO_AL_DIA, ESTADO_REZAGO, ESTADO_ATRASADO = "al_dia", "rezago", "atrasado"


def estado_fecha(fecha: pd.Timestamp, mas_reciente: pd.Timestamp, atrasado: bool) -> str:
    """Al día = misma fecha que el dato más reciente de la tabla; atrasado = regla única de FRI (> 5 sesiones);
    el resto tiene rezago (5 sesiones o menos)."""
    if atrasado:
        return ESTADO_ATRASADO
    return ESTADO_AL_DIA if fecha >= mas_reciente else ESTADO_REZAGO


def _cifra(valor, formato: str) -> str:
    return "—" if valor is None or pd.isna(valor) else a_chileno(formato.format(valor))


def html_tabla(resumen: pd.DataFrame, vista: str, construir_tooltip, tooltip_html, columna_ke: str = KE_CLP) -> str:
    """Tabla HTML de la vista elegida. `resumen` ya viene filtrado y ordenado; las filas atrasadas quedan en gris."""
    grupos = VISTAS[vista]
    elegidas = [c for c in columnas(columna_ke) if c[0] in grupos]
    fechas = pd.to_datetime(resumen["Última actualización"]) if len(resumen) else pd.Series(dtype="datetime64[ns]")
    mas_reciente = fechas.max() if len(fechas) else None
    maximo_barra = float(resumen[COLUMNA_BARRA].abs().max()) if len(resumen) and resumen[COLUMNA_BARRA].notna().any() else 0.0

    filas = []
    for ticker, fila in resumen.iterrows():
        atrasado = bool(fila["_atrasado_bool"])
        contenido = construir_tooltip(ticker, fila)
        etiqueta = html.escape(str(ticker))
        celdas = [f'<td class="fri2-tb-izq fri2-tb-ticker">{tooltip_html(etiqueta, contenido) if contenido else etiqueta}</td>']
        anterior = None
        for grupo, col, _titulo, fmt in elegidas:
            sep = ' class="fri2-tb-sep"' if grupo != anterior else ""
            texto = _cifra(fila[col], fmt)
            if col == COLUMNA_BARRA:
                texto += barra(fila[col], maximo_barra)
            celdas.append(f"<td{sep}>{texto}</td>")
            anterior = grupo
        fecha = pd.Timestamp(fila["Última actualización"])
        estado = estado_fecha(fecha, mas_reciente, atrasado)
        detalle = html.escape(str(fila.get("Atraso", "") or ""), quote=True)
        titulo = f' title="{detalle}"' if detalle else ""
        celdas.append(f'<td class="fri2-tb-sep"{titulo}><span class="fri2-tb-punto fri2-tb-{estado}"></span>{fecha:%d-%m}</td>')
        filas.append(('<tr class="fri2-tb-atrasada">' if atrasado else "<tr>") + "".join(celdas) + "</tr>")

    return (CSS + '<table class="fri2-tb">' + encabezados([(g, t) for g, _c, t, _f in elegidas], "Ticker", final="Fecha")
            + "<tbody>" + "".join(filas) + "</tbody></table>")


def html_pie(resumen: pd.DataFrame, total: int) -> str:
    fechas = pd.to_datetime(resumen["Última actualización"]) if len(resumen) else None
    al_dia = f" ({fechas.max():%d-%m})" if fechas is not None and len(fechas) else ""
    return (f'<div class="fri2-tb-pie">'
            f'<span><span class="fri2-tb-punto fri2-tb-al_dia"></span>Dato más reciente{al_dia}</span>'
            f'<span><span class="fri2-tb-punto fri2-tb-rezago"></span>Con rezago (5 sesiones o menos)</span>'
            f'<span><span class="fri2-tb-punto fri2-tb-atrasado"></span>Atrasado (más de 5 sesiones; fila en gris)</span>'
            f'<span class="fri2-tb-conteo">{len(resumen)} de {total} acciones visibles</span></div>')


def filtrar_y_ordenar(resumen: pd.DataFrame, busqueda: str, orden: str, nombre, columna_ke: str = KE_CLP) -> pd.DataFrame:
    """Búsqueda por ticker o nombre de la empresa (sin distinguir mayúsculas); orden por ticker o de mayor a menor."""
    vista = resumen
    texto = (busqueda or "").strip().lower()
    if texto:
        vista = vista[[texto in str(t).lower() or texto in str(nombre(t)).lower() for t in vista.index]]
    columna = next((c for _g, c, titulo, _f in columnas(columna_ke) if titulo == orden), None)
    if columna is None:
        return vista.sort_index()
    return vista.sort_values(columna, ascending=False, na_position="last")


def mostrar(resumen: pd.DataFrame, construir_tooltip, nombre, columna_ke: str = KE_CLP, clave: str = "ipsa") -> None:
    import streamlit as st
    from glosario import TOOLTIP_CSS, tooltip_html

    izquierda, centro, derecha = st.columns([2.2, 1.6, 1.2], vertical_alignment="bottom")
    with izquierda:
        vista = st.segmented_control("Vista", list(VISTAS), default="General", key=f"fri2_{clave}_vista",
                                     label_visibility="collapsed") or "General"
    with centro:
        busqueda = st.text_input("Buscar acción", placeholder="Buscar acción…", key=f"fri2_{clave}_buscar",
                                 label_visibility="collapsed")
    with derecha:
        opciones = [ORDEN_TICKER] + [titulo for g, _c, titulo, _f in columnas(columna_ke) if g in VISTAS[vista]]
        orden = st.selectbox("Ordenar por", opciones, key=f"fri2_{clave}_orden_{vista}", label_visibility="collapsed",
                             format_func=lambda o: o if o == ORDEN_TICKER else f"{o} (mayor a menor)")

    visibles = filtrar_y_ordenar(resumen, busqueda, orden, nombre, columna_ke)
    if visibles.empty:
        st.markdown(CSS + html_pie(visibles, len(resumen)), unsafe_allow_html=True)
        st.caption("Ninguna acción coincide con la búsqueda.")
        return
    st.markdown(TOOLTIP_CSS + html_tabla(visibles, vista, construir_tooltip, tooltip_html, columna_ke)
                + html_pie(visibles, len(resumen)), unsafe_allow_html=True)
