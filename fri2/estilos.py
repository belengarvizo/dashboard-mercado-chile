"""FRI 2.0: identidad visual (FRI_INTERFAZ=fri2).

Paleta aprobada (sin colores de identidad adicionales):
    principales  Orange #FD5108 · White #FFFFFF · Black #000000
    naranjas     400 #FE7C39 · 300 #FFAA72 · 200 #FFCDA8 · 100 #FFE8D4
    grises       500 #A1A8B3 · 400 #B5BCC4 · 300 #CBD1D6 · 200 #DFE3E6 · 100 #EEEFF1
    restringidos Tangerine #FF9F00 (solo degradados de visualizaciones) · Red #FA143C y Rose #F05596 (solo ilustraciones).
Las variaciones no se colorean (ni rojo ni verde): flecha vertical negra ↑ ↓ — y magnitud (Fase H).
Fondo blanco, sin bloques oscuros ni fotografías; serif editorial en títulos, sans serif en navegación, datos y formularios;
cifras grandes en naranja; divisiones finas. Marca propia FRI, sin logotipos ni nombres de terceros.

Los componentes heredados de FRI 1.0 leen sus colores del diccionario fri.estilos.T al dibujarse: aplicar() lo actualiza con
esta paleta, así todo lo reutilizado (tablas, indicadores, agenda, investigación, informes) toma la identidad nueva."""
from __future__ import annotations

import re

ORANGE, WHITE, BLACK = "#FD5108", "#FFFFFF", "#000000"
O400, O300, O200, O100 = "#FE7C39", "#FFAA72", "#FFCDA8", "#FFE8D4"
G500, G400, G300, G200, G100 = "#A1A8B3", "#B5BCC4", "#CBD1D6", "#DFE3E6", "#EEEFF1"
TANGERINE, RED, ROSE = "#FF9F00", "#FA143C", "#F05596"   # restringidos
PALETA = {"orange": ORANGE, "white": WHITE, "black": BLACK, "o400": O400, "o300": O300, "o200": O200, "o100": O100,
          "g500": G500, "g400": G400, "g300": G300, "g200": G200, "g100": G100, "tangerine": TANGERINE, "red": RED, "rose": ROSE}
TEXTO_2 = "rgba(0,0,0,0.78)"     # negro atenuado (no es un color nuevo): texto secundario legible sobre blanco
TEXTO_3 = "rgba(0,0,0,0.60)"     # notas y metadatos

# Equivalencias con las claves que usan los componentes de FRI 1.0.
TOKENS = {
    "fondo": WHITE, "fondo_profundo": WHITE, "superficie": WHITE, "superficie_2": G100, "superficie_destacada": O100,
    "dorado": ORANGE, "dorado_suave": O400, "texto": BLACK, "texto_2": TEXTO_2, "texto_3": TEXTO_3,
    "borde": G200, "borde_fuerte": G300, "positivo": BLACK, "negativo": BLACK, "azul_dato": G500, "teal": O300, "transmision": O400,
    "minigrafico": ORANGE,   # Fase H (referencia aprobada): micrográficos de las tarjetas en naranja, no por tendencia
}
SERIF = "Georgia, 'Times New Roman', Times, serif"
SANS = "'Helvetica Neue', Helvetica, Arial, 'Segoe UI', system-ui, sans-serif"
# Tipografía centralizada (Fase H): tamaño en px y peso por rol. Serif regular en títulos; sans en lo funcional; cifras
# en sans LIGERA con dígitos tabulares; fórmulas con la fuente matemática de KaTeX (la que ya usa st.latex).
TIPO = {"titulo_pagina": (54, 400), "titulo_seccion": (27, 400), "encabezado": (15, 600), "navegacion": (15.5, 400),
        "texto": (15.5, 400), "boton": (14, 600), "cifra": (46, 300), "cifra_unidad": (15, 400), "tabla": (14, 400), "nota": (12.5, 400)}
DEGRADADO_CIFRA = f"linear-gradient(100deg, {TANGERINE} 0%, {O400} 38%, {ORANGE} 78%)"   # mandarina → naranja institucional
SEPARADORES = ",."   # Plotly: coma decimal y punto de miles (formato chileno, igual que formato_numerico.cifra)
# Orden fijo de colores para series (nunca se reasigna por rango). Fase H: curvas comparativas en naranja y gris; el negro
# queda como tercer color. Solo colores reservados para visualización.
COLORES_SERIES = [ORANGE, G500, O300, G400, O200, BLACK]   # referencia: naranja, gris, naranja claro
# Trazo por posición, en el mismo orden fijo: la 1.ª y la 3.ª serie (naranja / naranja claro) y la 2.ª y la 4.ª (gris /
# gris claro) se distinguen por el trazo, no solo por el tono (sin colores fuera de la paleta).
TRAZOS_SERIES = ["solid", "solid", "dash", "dash", "dot", "dot"]
# Mapas de color de las tablas con degradado (tabla_tooltips y app/dashboard.py). FRI 1.0 usaba rojo/verde y azul, fuera de
# la paleta 2.0. Variaciones: sin color por signo (el signo va escrito); la intensidad de naranja indica la magnitud.
# Magnitudes sin signo (volatilidad, beta, R²): blanco → gris. Tonos claros: el texto negro se lee en toda la escala.
DEGRADADO_VARIACION = [O300, WHITE, O300]
DEGRADADO_MAGNITUD = [WHITE, G400]
# Matriz de correlación (Plotly): negativa en gris, cero en blanco, positiva en naranjo (no es un juicio bueno/malo).
ESCALA_CORRELACION = [[0.0, G500], [0.5, WHITE], [1.0, ORANGE]]


def mapas_de_tabla():
    """(divergente, secuencial) de matplotlib con la paleta 2.0."""
    from matplotlib.colors import LinearSegmentedColormap
    return (LinearSegmentedColormap.from_list("fri2_variacion", DEGRADADO_VARIACION),
            LinearSegmentedColormap.from_list("fri2_magnitud", DEGRADADO_MAGNITUD))


def aplicar() -> None:
    """Pone la paleta 2.0 en los componentes heredados y en la plantilla por defecto de los gráficos."""
    from fri import estilos as e1
    e1.T.update(TOKENS)
    e1.SERIF, e1.SANS = SERIF, SANS
    import plotly.graph_objects as go
    import plotly.io as pio
    pio.templates["fri2"] = go.layout.Template(layout=go.Layout(
        colorway=COLORES_SERIES, font=dict(family=SANS, color=BLACK, size=13), paper_bgcolor=WHITE, plot_bgcolor=WHITE, separators=SEPARADORES,
        xaxis=dict(gridcolor=G100, linecolor=G300, zerolinecolor=G300, tickfont=dict(color=TEXTO_3)),
        yaxis=dict(gridcolor=G100, linecolor=G300, zerolinecolor=G300, tickfont=dict(color=TEXTO_3)),
        legend=dict(bgcolor="rgba(255,255,255,0)", font=dict(color=TEXTO_2)),
        hoverlabel=dict(bgcolor="rgba(255,255,255,0.88)", bordercolor=G300, font=dict(color=BLACK, family=SANS))))
    pio.templates.default = "plotly_white+fri2"
    for nombre in list(pio.templates):          # formato chileno también en gráficos que fijan su propia plantilla
        pio.templates[nombre].layout.separators = SEPARADORES
    import pandas as pd                         # tablas con estilo: coma decimal (formato por omisión; los enteros como
    pd.set_option("styler.format.decimal", ",")  # los años no se agrupan) y, en las plantillas, también punto de miles
    from pandas.io.formats.style import Styler
    if not getattr(Styler.format, "_fri_chileno", False):
        original = Styler.format

        def formato(self, formatter=None, subset=None, na_rep=None, precision=None, decimal=",", thousands=None, *a, **kw):
            # Punto de miles solo en las columnas con plantilla (así un año sin plantilla no queda «2.026»).
            if isinstance(formatter, dict) and subset is None:
                subset = [c for c in formatter if c in self.data.columns]
            if formatter is not None and thousands is None:
                thousands = "."
            return original(self, formatter, subset, na_rep, precision, decimal, thousands, *a, **kw)
        formato._fri_chileno = True
        Styler.format = formato
    _fechas_y_series_chilenas()
    import tabla_tooltips    # tablas con degradado (commodities, ETF, acciones): paleta 2.0 en vez de rojo/verde/azul
    tabla_tooltips.CMAP_DIVERGENTE, tabla_tooltips.CMAP_SECUENCIAL = mapas_de_tabla()
    import fri2.tablas    # tablas de instrumentos: grupos de columnas, cifras en negro, sin degradados
    tabla_tooltips.RENDERIZADOR_ALTERNATIVO = fri2.tablas.tabla_generica
    import renta_fija_ui  # tablas simples (bonos, curvas, cadena de opciones): mismo estilo; cifras ya vienen como texto
    if not getattr(renta_fija_ui._tabla, "_fri2", False):
        original_tabla = renta_fija_ui._tabla

        def _tabla(datos, numericas=(), mostrar_todo: bool = False):
            import streamlit as st
            contenido = fri2.tablas.tabla_desde_dataframe(datos, True, numericas)
            if contenido is None:
                return original_tabla(datos, numericas, mostrar_todo)
            st.markdown(contenido if mostrar_todo else fri2.tablas.con_desplazamiento(contenido, len(datos)), unsafe_allow_html=True)

        _tabla._fri2 = True
        renta_fija_ui._tabla = _tabla
    from fri import riesgo   # mapa de calor de correlaciones con la paleta aprobada (−1 gris · 0 blanco · +1 naranja)
    riesgo.ESCALA[:] = [[0.0, G500], [0.5, WHITE], [1.0, ORANGE]]


FORMATO_FECHA_CAMPO = "DD-MM-YYYY"   # campos de fecha de Streamlit (por omisión «2026/12/09»)
# Ejes de fecha de Plotly: Plotly escribe los meses en inglés («Jan 2024»); en números no hay idioma («01-2024»).
FORMATO_FECHA_EJE = [dict(dtickrange=[None, "M1"], value="%d-%m-%Y"), dict(dtickrange=["M1", "M12"], value="%m-%Y"),
                     dict(dtickrange=["M12", None], value="%Y")]
FORMATO_FECHA_DETALLE = "%d-%m-%Y"   # fecha del recuadro al pasar el mouse


def _es_fecha(x) -> bool:
    import datetime as dt
    import numpy as np
    import pandas as pd
    if isinstance(x, (dt.date, pd.Timestamp, np.datetime64)):
        return True
    return isinstance(x, str) and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T].*)?", x))


def preparar_figura(fig) -> None:
    """Formato chileno en los ejes de fecha y trazos distintos por serie. Respeta lo que el gráfico ya fija."""
    dispersiones = [t for t in fig.data if t.type == "scatter"]
    lineas = [t for t in dispersiones if (t.mode or "lines").startswith("lines") and t.showlegend is not False
              and t.hoverinfo != "skip" and t.line.width != 0]
    # Solo cuando los colores salen del orden automático (ahí se repiten los tonos): si el gráfico ya eligió colores o
    # trazos (p. ej. la curva del Tesoro de la referencia aprobada), se respeta tal cual. Con 1–2 series el tono basta.
    ya_elegidos = any(t.line.dash is not None for t in dispersiones) or any(t.line.color is not None for t in lineas)
    if len(lineas) > 2 and not ya_elegidos:
        for i, t in enumerate(lineas):
            t.line.dash = TRAZOS_SERIES[i % len(TRAZOS_SERIES)]
    ejes = set()
    for t in fig.data:
        x = getattr(t, "x", None)
        if x is not None and len(x) and _es_fecha(x[0]):
            ejes.add("xaxis" + (str(t.xaxis)[1:] if getattr(t, "xaxis", None) else ""))
    for eje in ejes:
        e = fig.layout[eje]
        if not e.tickformat and not e.tickformatstops:
            e.tickformatstops = FORMATO_FECHA_EJE
        if not e.hoverformat:
            e.hoverformat = FORMATO_FECHA_DETALLE


# Colores de FRI 1.0 que siguen escritos a mano en gráficos heredados (renta fija, Laboratorio Financiero, atribución, grupos de
# ETF, correlaciones): cada uno pasa a un color de la paleta, elegido para que las series de un mismo gráfico sigan distinguiéndose.
TRADUCCION_COLORES = {
    "#2a78d6": ORANGE, "blue": ORANGE,                                      # azules → naranjo institucional
    "#e34948": BLACK, "#d03b3b": BLACK, "#2b2b2b": BLACK, "red": BLACK,      # rojos → negro
    "#0ca30c": G500, "#1baf7a": G500, "green": G500,                         # verdes → gris 500
    "#8a8f98": G500, "#898781": G500, "#8a8a8a": G400,                       # grises fuera de la paleta → grises de la paleta
    "#eda100": O300, "#eb6834": O400, "#d68a2a": O400, "#e87ba4": O200, "#4a3aa7": G400,
    "#f0efec": WHITE, "#f5f5f2": WHITE, "#fcfcfb": WHITE,                    # centros de escalas divergentes → blanco
}


def _traducir(valor):
    if isinstance(valor, str):
        return TRADUCCION_COLORES.get(valor.strip().lower(), valor)
    if isinstance(valor, dict):
        return {k: _traducir(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return type(valor)(_traducir(v) for v in valor)
    return valor


def recolorear(fig):
    """La misma figura con los colores de FRI 1.0 traducidos a la paleta (devuelve una figura nueva solo si cambió algo)."""
    import plotly.graph_objects as go
    original = fig.to_dict()
    traducida = _traducir(original)
    return go.Figure(traducida) if traducida != original else fig


# Plantilla de página (10-12-2026): las notas metodológicas largas de las secciones heredadas no interrumpen la lectura; se
# guardan mientras se dibuja la página y se muestran juntas al final, en «Metodología y supuestos», bajo el título del bloque al
# que pertenecen. Las notas cortas (fuente, fecha, unidad) se quedan en su lugar. Solo FRI 2.0.
LARGO_NOTA_DIFERIDA = 250
_NOTAS = {"titulo": "", "lista": []}


def reiniciar_notas() -> None:
    _NOTAS["titulo"], _NOTAS["lista"] = "", []


def es_nota_metodologica(texto, tipo: str) -> bool:
    t = str(texto or "").strip()
    if tipo == "info":
        return t.lstrip("*_ ").lower().startswith("nota metodológica")
    return len(t) > LARGO_NOTA_DIFERIDA


def volcar_metodologia() -> None:
    """Al final de la página: el desplegable con las notas guardadas (si hay)."""
    import streamlit as st
    if not _NOTAS["lista"]:
        return
    with st._main.expander("Metodología y supuestos"):
        anterior = None
        for titulo, texto in _NOTAS["lista"]:
            if titulo and titulo != anterior:
                st.markdown(f"**{titulo}**")
                anterior = titulo
            st.markdown(texto)
    reiniciar_notas()


ANIO_INICIO_PROYECTO = 2026   # primer commit: 17-08-2026


def aviso_derechos(autora: str) -> str:
    """Texto del aviso de derechos de autor (pie de todas las pantallas de FRI 2.0)."""
    return (f"© {ANIO_INICIO_PROYECTO} {autora}. Todos los derechos reservados. "
            "Prohibida su reproducción total o parcial sin autorización de la autora.")


def pie_derechos(autora: str) -> None:
    import html as _html
    import streamlit as st
    if autora:
        st._main.markdown(f'<div class="fri2-derechos">{_html.escape(aviso_derechos(autora))}</div>', unsafe_allow_html=True)


def _fechas_y_series_chilenas() -> None:
    """st.plotly_chart y st.date_input con formato chileno por omisión (solo con FRI 2.0, como Styler.format arriba)."""
    import streamlit as st
    from streamlit.delta_generator import DeltaGenerator
    if getattr(DeltaGenerator.plotly_chart, "_fri_chileno", False):
        return
    grafico_original, fecha_original, tabla_original = DeltaGenerator.plotly_chart, DeltaGenerator.date_input, DeltaGenerator.dataframe

    def plotly_chart(self, figure_or_data, *a, **kw):
        if hasattr(figure_or_data, "data") and hasattr(figure_or_data, "layout"):
            try:
                figure_or_data = recolorear(figure_or_data)
                preparar_figura(figure_or_data)
            except Exception:   # solo presentación: un gráfico raro se muestra como venía
                pass
        return grafico_original(self, figure_or_data, *a, **kw)

    def date_input(self, *a, **kw):
        kw.setdefault("format", FORMATO_FECHA_CAMPO)
        return fecha_original(self, *a, **kw)

    def dataframe(self, data=None, *a, **kw):
        # Tablas simples de FRI 1.0 con el estilo de FRI 2.0. Las que usan selección, configuración de columnas u otras
        # opciones (o son largas) siguen siendo st.dataframe, para no perder funciones.
        if not a and set(kw) <= tablas_fri2.PARAMETROS_COMPATIBLES:
            try:
                contenido = tablas_fri2.tabla_desde_dataframe(data, kw.get("hide_index"))
            except Exception:   # noqa: BLE001  solo presentación
                contenido = None
            if contenido is not None:
                filas = len(getattr(data, "data", data))
                alto = kw.get("height") if isinstance(kw.get("height"), (int, float)) else None
                return self.markdown(tablas_fri2.con_desplazamiento(contenido, filas, alto), unsafe_allow_html=True)
        return tabla_original(self, data, *a, **kw)

    import fri2.tablas as tablas_fri2
    plotly_chart._fri_chileno = date_input._fri_chileno = dataframe._fri_chileno = True
    DeltaGenerator.plotly_chart, DeltaGenerator.date_input, DeltaGenerator.dataframe = plotly_chart, date_input, dataframe
    st.plotly_chart, st.date_input, st.dataframe = st._main.plotly_chart, st._main.date_input, st._main.dataframe

    subtitulo_original, nota_original, info_original = DeltaGenerator.subheader, DeltaGenerator.caption, DeltaGenerator.info

    def subheader(self, body, *a, **kw):
        _NOTAS["titulo"] = str(body)
        return subtitulo_original(self, body, *a, **kw)

    def caption(self, body, *a, **kw):
        if es_nota_metodologica(body, "caption"):
            _NOTAS["lista"].append((_NOTAS["titulo"], str(body)))
            return None
        return caption_original(self, body, *a, **kw)

    def info(self, body, *a, **kw):
        if es_nota_metodologica(body, "info"):
            _NOTAS["lista"].append((_NOTAS["titulo"], str(body)))
            return None
        return info_original(self, body, *a, **kw)

    caption_original = nota_original
    subheader._fri_chileno = caption._fri_chileno = info._fri_chileno = True
    DeltaGenerator.subheader, DeltaGenerator.caption, DeltaGenerator.info = subheader, caption, info
    st.subheader, st.caption, st.info = st._main.subheader, st._main.caption, st._main.info


def _base_heredada() -> str:
    """CSS de los componentes de FRI 1.0 con la paleta nueva, sin fotografías ni degradados oscuros."""
    from fri import estilos as e1
    css = e1.css(TOKENS)
    css = re.sub(r"url\('[^']*'\)[^;]*", "none", css)                        # sin fotografías
    css = re.sub(r"(radial|linear)-gradient\([^;]*?\)(\s*,\s*(radial|linear)-gradient\([^;]*?\))*", WHITE, css)
    css = re.sub(r"rgba\((8|11|13|17),\s*(24|31|38|48),\s*(33|42|49|60),\s*[0-9.]+\)", WHITE, css)
    return css


def css() -> str:
    return _base_heredada() + f"""
<style>
/* ======================= FRI 2.0 ======================= */
:root {{ --fri-serif: {SERIF}; --fri-sans: {SANS}; --fri-naranja: {ORANGE}; --fri-degradado: {DEGRADADO_CIFRA}; }}
html, body, [data-testid="stAppViewContainer"], .stApp, [data-testid="stMain"] {{ background: {WHITE} !important; color: {BLACK}; font-family: {SANS}; }}
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stSidebarCollapseButton"] {{ display: none !important; }}
[data-testid="stHeader"] {{ display: none !important; }}
.block-container {{ padding: 0 2.4rem 3rem 2.4rem !important; max-width: 1360px; }}
h1, h2, h3, .fri2-serif {{ font-family: {SERIF}; font-weight: 400; color: {BLACK}; letter-spacing: -0.2px; }}
p, li, label, .stMarkdown {{ color: {BLACK}; }}
/* Aviso «Fuente no disponible» (politica_fuentes): fondo oscuro propio; su párrafo hereda el texto claro (contraste) */
div[style*="background:#2a2517"] p, div[style*="background: rgb(42, 37, 23)"] p {{ color: inherit !important; }}
a {{ color: {BLACK}; text-decoration-color: {ORANGE}; text-underline-offset: 3px; }}
a:hover {{ color: {ORANGE}; }}
/* Links del contenido: Streamlit los pinta azules con una regla más específica (y celestes si ya se visitaron); el azul no
   está en la paleta. Negro con subrayado naranjo; naranjo al pasar el mouse. */
[data-testid="stMarkdownContainer"] a, [data-testid="stMarkdownContainer"] a:visited, [data-testid="stCaptionContainer"] a,
[data-testid="stCaptionContainer"] a:visited, [data-testid="stAlertContainer"] a, [data-testid="stExpander"] a, .stMarkdown a {{
  color: {BLACK} !important; text-decoration: underline; text-decoration-color: {ORANGE}; text-underline-offset: 3px; }}
[data-testid="stMarkdownContainer"] a:hover, [data-testid="stCaptionContainer"] a:hover, [data-testid="stAlertContainer"] a:hover,
[data-testid="stExpander"] a:hover, .stMarkdown a:hover {{ color: {ORANGE} !important; }}

/* ---- Barra superior ---- */
.fri2-barra {{ display: flex; align-items: center; gap: 28px; padding: 18px 0 14px 0; border-bottom: 1px solid {BLACK}; flex-wrap: wrap; }}
.fri2-marca {{ display: flex; align-items: baseline; gap: 10px; text-decoration: none !important; margin-right: 10px; }}
.fri2-marca .sigla {{ font-family: {SERIF}; font-size: 30px; color: {BLACK}; letter-spacing: .5px; }}
.fri2-marca .cuadro {{ width: 12px; height: 12px; background: {ORANGE}; display: inline-block; transform: translateY(-2px); }}
.fri2-marca .nombre {{ font-size: 12.5px; color: {TEXTO_3}; letter-spacing: .3px; }}
.fri2-nav {{ display: flex; gap: 26px; flex-wrap: wrap; flex: 1; }}
.fri2-nav a {{ font-size: 15.5px; color: {BLACK} !important; text-decoration: none !important; padding: 6px 0 8px 0; border-bottom: 3px solid transparent; }}
.fri2-nav a:hover {{ border-bottom-color: {O200}; color: {BLACK} !important; }}
.fri2-nav a.activo {{ border-bottom-color: {ORANGE}; }}
.fri2-nav a:focus-visible, .fri2-util a:focus-visible, .fri2-marca:focus-visible {{ outline: 2px solid {ORANGE}; outline-offset: 3px; }}
.fri2-util {{ display: flex; gap: 18px; font-size: 13.5px; flex-wrap: wrap; }}
.fri2-util a {{ color: {TEXTO_2} !important; text-decoration: none !important; }}
.fri2-util a.activo, .fri2-util a:hover {{ color: {ORANGE} !important; }}
.fri2-meta {{ display: flex; justify-content: space-between; gap: 16px; font-size: 12.5px; color: {TEXTO_3}; padding: 8px 0 0 0; flex-wrap: wrap; }}

/* ---- Cabecera editorial con geometría discreta ---- */
.fri2-cabecera {{ position: relative; padding: 40px 0 26px 0; border-bottom: 1px solid {G200}; margin-bottom: 6px; overflow: hidden; }}
[data-testid="stMarkdownContainer"] .fri2-cabecera h1 {{ font-family: {SERIF} !important; font-weight: 400 !important; padding: 0 !important; }}
.fri2-cabecera .ruta {{ font-size: 12.5px; letter-spacing: 1.6px; text-transform: uppercase; color: {ORANGE}; font-weight: 600; }}
.fri2-cabecera h1 {{ font-family: {SERIF}; font-size: clamp(34px, 4vw, 54px); line-height: 1.08; margin: 10px 0 12px 0; max-width: 860px; }}
.fri2-cabecera .bajada {{ font-size: 17px; color: {TEXTO_2}; max-width: 760px; line-height: 1.5; }}
.fri2-cabecera .firma {{ font-family: {SERIF}; font-style: italic; font-size: 14.5px; color: {BLACK}; margin-top: 14px; }}
.fri2-cabecera .firma::before {{ content: ""; display: inline-block; width: 28px; height: 2px; background: {ORANGE}; margin: 0 10px 4px 0; }}
.fri2-geo {{ position: absolute; right: 0; top: 26px; width: 260px; height: 150px; pointer-events: none; }}

/* ---- Cifras ---- */
/* Tarjetas de cifra (referencia aprobada): borde suave, esquinas levemente redondeadas, pie con línea fina */
.fri2-cifras {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px; margin: 6px 0 10px 0; }}
.fri2-cifra {{ padding: 16px 16px 10px 16px; border: 1px solid {G200}; border-radius: 6px; background: {WHITE};
  box-shadow: 0 1px 2px rgba(0,0,0,.03); display: flex; flex-direction: column; }}
.fri2-cifra .rotulo {{ font-size: 14px; color: {BLACK}; min-height: 22px; }}
.fri2-cifra .pie {{ display: flex; justify-content: space-between; gap: 8px; border-top: 1px solid {G200}; margin-top: auto;
  padding-top: 7px; font-size: 11.5px; color: {TEXTO_3}; font-variant-numeric: tabular-nums; }}
.fri2-cifra .pie span:last-child:not(:first-child) {{ color: {BLACK}; white-space: nowrap; }}
.fri2-cifra .meta {{ margin: 0 0 6px 0 !important; }}
.fri2-cifra.larga .valor {{ font-size: 36px; letter-spacing: -1px; }}
.fri2-cifra .valor small {{ white-space: nowrap; }}
.fri2-cifra .fri2-micro {{ width: 100%; height: auto; margin: 8px 0 6px 0; }}
/* Cifras «Institutional Fintech»: sans ligera, tabular, degradado mandarina → naranja con respaldo sólido #FD5108 */
.fri2-cifra .valor {{ font-family: {SANS}; font-weight: {TIPO['cifra'][1]}; font-size: {TIPO['cifra'][0]}px; letter-spacing: -0.8px;
  color: {ORANGE}; line-height: 1.05; margin: 6px 0 4px 0; white-space: nowrap; font-variant-numeric: tabular-nums lining-nums; }}
@supports ((-webkit-background-clip: text) or (background-clip: text)) {{
  .fri2-cifra .valor .num, .fri2-cifra .valor small, [data-testid="stMetricValue"] div, .fri-kpi .valor, .fri-kpi .v {{ background-image: {DEGRADADO_CIFRA};
    -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; color: {ORANGE};
    filter: drop-shadow(0 1px 1px rgba({int(ORANGE[1:3],16)},{int(ORANGE[3:5],16)},{int(ORANGE[5:7],16)},.10)); }}
}}
.fri2-cifra .valor small {{ font-size: {TIPO['cifra_unidad'][0]}px; font-weight: 400; color: {ORANGE}; margin-left: 4px; letter-spacing: 0; }}   /* unidad pequeña con el mismo degradado de la cifra */
.fri2-cifra .var {{ font-size: 13px; color: {BLACK}; font-variant-numeric: tabular-nums; }}
.fri2-cifra .var .flecha, .chip {{ color: {BLACK} !important; font-weight: 600; }}
.fri2-cifra .meta {{ font-size: 11.5px; color: {TEXTO_3}; margin-top: 4px; }}
.fri2-cifra.na .valor {{ color: {G500}; font-size: 24px; }}
.fri-kpi .valor small {{ color: {BLACK} !important; -webkit-text-fill-color: {BLACK}; font-weight: 400; }}
.fri-kpi.na .valor {{ color: {G500} !important; -webkit-text-fill-color: {G500} !important; background: none !important; filter: none !important; font-size: 22px !important; }}
.fri2-cifra.na .valor .num {{ background: none !important; -webkit-text-fill-color: {G500} !important; filter: none !important; }}

/* ---- Bloques editoriales ---- */
.fri2-seccion {{ display: flex; align-items: baseline; gap: 14px; margin: 34px 0 12px 0; border-top: 1px solid {BLACK}; padding-top: 12px; }}
.fri2-seccion .t {{ font-family: {SERIF} !important; font-size: 27px !important; font-weight: 400 !important;
  color: {BLACK} !important; margin: 0 !important; padding: 0 !important; line-height: 1.2 !important; }}
.fri2-seccion span {{ font-size: 13px; color: {TEXTO_3}; }}
.fri2-texto {{ font-size: 15.5px; line-height: 1.6; color: {BLACK}; max-width: 880px; }}
.fri2-texto b {{ font-weight: 600; }}
.fri2-columnas {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 34px; }}
.fri2-nota {{ font-size: 12.5px; color: {TEXTO_3}; line-height: 1.5; margin-top: 6px; }}
.fri2-ficha {{ font-size: 12px; color: {TEXTO_3}; border-left: 2px solid {O200}; padding: 4px 0 4px 10px; margin: 6px 0 14px 0; line-height: 1.55; }}
.fri2-limite {{ font-size: 13.5px; background: {O100}; border-left: 3px solid {ORANGE}; padding: 10px 14px; margin: 10px 0; color: {BLACK}; }}
.fri2-enlaces {{ display: flex; flex-wrap: wrap; gap: 8px 22px; font-size: 14px; margin: 8px 0 4px 0; }}
.fri2-enlaces a::after {{ content: " ↗"; color: {ORANGE}; }}
.fri2-etiqueta {{ display: inline-block; font-size: 11px; letter-spacing: .8px; text-transform: uppercase; padding: 2px 8px; border: 1px solid {BLACK}; margin-right: 6px; }}
.fri2-etiqueta.obs {{ border-color: {BLACK}; }}
.fri2-etiqueta.sup {{ border-color: {G500}; color: {TEXTO_2}; }}
.fri2-etiqueta.teo {{ border-color: {ORANGE}; color: {ORANGE}; }}

/* ---- Tablas editoriales (informe anual) ---- */
.fri2-tabla, .fri-tabla {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
.fri2-tabla th, .fri-tabla th {{ text-align: right; font-weight: 600; color: {BLACK} !important; border-bottom: 2px solid {BLACK} !important;
  padding: 8px 8px; background: {WHITE} !important; font-size: 12.5px; }}
.fri2-tabla th:first-child, .fri2-tabla td:first-child, .fri-tabla th:first-child, .fri-tabla td:first-child {{ text-align: left; }}
.fri2-tabla th, .fri2-tabla td, .fri-tabla th, .fri-tabla td {{ border-left: none !important; border-right: none !important; border-top: none; }}
.fri2-tabla, .fri-tabla, .fri2-tabla tr, .fri-tabla tr {{ border: none !important; }}
.fri2-tabla td, .fri-tabla td {{ text-align: right; padding: 8px 8px; border-bottom: 1px solid {G200} !important; color: {BLACK} !important; background: {WHITE} !important; }}
.fri2-tabla tr.total td {{ font-weight: 600; border-top: 1px solid {BLACK} !important; }}
.fri2-tabla td.destacado {{ color: {ORANGE} !important; font-weight: 600; }}

/* ---- Controles de Streamlit ---- */
[data-testid="stButtonGroup"] button {{ border-radius: 0 !important; border: 1px solid {G300} !important; background: {WHITE} !important; color: {BLACK} !important; }}
[data-testid="stButtonGroup"] button[kind$="Active"], [data-testid="stButtonGroup"] button[aria-checked="true"] {{
  background: {BLACK} !important; color: {WHITE} !important; border-color: {BLACK} !important; }}
[data-testid="stButtonGroup"] button p {{ color: inherit !important; }}
.stButton button, [data-testid="stDownloadButton"] button {{ border-radius: 0 !important; font-weight: {TIPO['boton'][1]} !important; }}
.stButton button p, [data-testid="stDownloadButton"] button p, [data-baseweb="select"] div {{ font-weight: {TIPO['boton'][1]}; }}
button:focus-visible, [role="tab"]:focus-visible {{ outline: 2px solid {ORANGE} !important; outline-offset: 2px; }}
.stButton button[kind="primary"], [data-testid="stDownloadButton"] button[kind="primary"] {{ background: {ORANGE} !important; border-color: {ORANGE} !important; color: {WHITE} !important; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius: 0 !important; border-color: {G200} !important; background: {WHITE} !important; box-shadow: none !important; }}
[data-testid="stMetricValue"] {{ color: {ORANGE} !important; font-family: {SANS}; font-weight: 300; font-variant-numeric: tabular-nums; }}
/* Recuadros de cifras de FRI 1.0 (st.metric) con el aspecto de las tarjetas de FRI 2.0 (.fri2-cifra) */
[data-testid="stMetric"] {{ padding: 16px 16px 12px 16px !important; border: 1px solid {G200} !important; border-radius: 6px !important;
  background: {WHITE} !important; box-shadow: 0 1px 2px rgba(0,0,0,.03) !important; }}
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] p {{ font-size: 14px !important; color: {BLACK} !important; }}
[data-testid="stMetricValue"] {{ font-size: 40px !important; letter-spacing: -0.8px; line-height: 1.1; }}
[data-testid="stMetricDelta"] {{ color: {BLACK} !important; }}
[data-testid="stMetricDelta"] svg {{ fill: {BLACK} !important; color: {BLACK} !important; }}
[data-testid="stExpander"] details {{ border-radius: 0 !important; border-color: {G200} !important; background: {WHITE} !important; }}
[data-testid="stAlert"] {{ border-radius: 0 !important; }}
/* Recuadro informativo (st.info): el celeste de Streamlit no está en la paleta; mismo aspecto que .fri2-limite */
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {{ background: {O100} !important; border-left: 3px solid {ORANGE};
  border-radius: 0 !important; color: {BLACK} !important; }}
/* Avisos (st.warning, st.error) y confirmaciones (st.success): sin amarillo, rosado ni verde. Aviso = naranjo 100 con borde
   naranjo; error = naranjo 200 (más intenso); confirmación = gris 100 con borde negro. Texto siempre negro. */
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {{ background: {O100} !important;
  border-left: 3px solid {ORANGE}; border-radius: 0 !important; color: {BLACK} !important; }}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {{ background: {O200} !important;
  border-left: 3px solid {ORANGE}; border-radius: 0 !important; color: {BLACK} !important; }}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {{ background: {G100} !important;
  border-left: 3px solid {BLACK}; border-radius: 0 !important; color: {BLACK} !important; }}
[data-testid="stAlertContainer"] [data-testid^="stAlertContent"], [data-testid="stAlertContainer"] [data-testid^="stAlertContent"] * {{
  color: {BLACK} !important; }}
/* Títulos grandes de las secciones de FRI 1.0 (st.title / st.header): el menú ya indica la sección (10-12-2026).
   Los subtítulos de cada bloque (st.subheader, h3) se mantienen. */
[data-testid="stHeading"]:has(h1), [data-testid="stHeading"]:has(h2) {{ display: none !important; }}
/* Textos grises de contexto (10-12-2026): la línea «Datos: … · Investigación económica…» bajo el menú y la bajada gris de cada
   título de sección no se muestran en ninguna sección. */
.fri2-meta, .fri2-seccion > span {{ display: none !important; }}
/* Pie con el aviso de derechos de autor (11-12-2026) */
.fri2-derechos {{ margin: 36px 0 8px 0; padding-top: 12px; border-top: 1px solid {G200}; font-size: 12px; color: {TEXTO_3};
  text-align: center; }}
/* Brief Premercado en la Síntesis: una tarjeta por sección del resumen, en dos columnas (10-12-2026) */
.fri2-brief {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin: 6px 0 10px 0; align-items: start; }}
.fri2-brief-tarjeta {{ border: 1px solid {G200}; border-top: 3px solid {ORANGE}; border-radius: 6px; background: {WHITE};
  padding: 16px 18px 10px 18px; box-shadow: 0 1px 2px rgba(0,0,0,.03); }}
.fri2-brief-tarjeta .titulo {{ font-family: {SERIF}; font-size: 20px; color: {BLACK}; margin-bottom: 10px; }}
.fri2-brief-tarjeta .sub {{ font-size: 12px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; color: {ORANGE};
  margin: 12px 0 4px 0; }}
.fri2-brief-tarjeta ul {{ list-style: none; padding-left: 0; margin: 0 0 6px 0; }}
.fri2-brief-tarjeta li {{ position: relative; padding: 0 0 9px 18px; font-size: 14.5px; line-height: 1.55; color: {BLACK}; }}
.fri2-brief-tarjeta li::before {{ content: ""; position: absolute; left: 2px; top: .62em; width: 6px; height: 6px; background: {ORANGE}; }}
.fri2-brief-tarjeta p, .fri2-brief-entrada p {{ font-size: 14.5px; line-height: 1.55; margin: 0 0 8px 0; }}
.fri2-brief-entrada {{ margin: 4px 0 10px 0; }}
@media (max-width: 900px) {{ .fri2-brief {{ grid-template-columns: 1fr; }} }}
/* Campos de fecha: blancos como los demás campos (el tema les da el gris secundario) */
[data-testid="stDateInput"] div {{ background-color: {WHITE} !important; }}
[data-baseweb="select"] > div, [data-baseweb="input"], input, textarea {{ border-radius: 0 !important; background: {WHITE} !important; color: {BLACK} !important; }}
[data-testid="stTab"] {{ font-family: {SANS}; }}
[data-testid="stTab"][aria-selected="true"] {{ background: {WHITE} !important; box-shadow: inset 0 -3px 0 {ORANGE} !important; }}
.fri-panel-titulo .t, .fri-encabezado .h1 {{ font-family: {SERIF} !important; color: {BLACK} !important; }}
.fri-panel-titulo {{ border-left: none !important; border-top: 1px solid {BLACK}; padding-top: 10px !important; }}
.fri-kpi, .fri-grupo, .fri-foco, .fri-tarjeta-nav {{ background: {WHITE} !important; border-color: {G200} !important; box-shadow: none !important; border-radius: 0 !important; }}
.fri-kpi {{ border-radius: 6px !important; box-shadow: 0 1px 2px rgba(0,0,0,.03) !important; transition: background .2s ease, border-color .2s ease; }}
.fri-kpi .valor {{ font-size: 34px !important; line-height: 1.1 !important; letter-spacing: -0.6px; }}
.fri-kpi:hover {{ background: linear-gradient(180deg, {O100} 0%, {WHITE} 85%) !important; border-color: {O200} !important; }}
.fri-kpi .valor, .fri-kpi .v {{ color: {ORANGE} !important; font-family: {SANS}; font-weight: 300; font-variant-numeric: tabular-nums; }}
.fri-agenda-aviso {{ background: {O100} !important; border-color: {O200} !important; color: {BLACK} !important; border-radius: 0 !important; }}
.fri-agenda-int {{ background: {G100} !important; color: {BLACK} !important; border-color: {G300} !important; }}
.fri-agenda-cl {{ background: {O100} !important; color: {BLACK} !important; border-color: {O200} !important; }}
.fri-agenda-est.conf, .fri-agenda-est.dato, .fri-agenda-est.estim, .fri-agenda-est.trans {{ border-color: {G300} !important; color: {BLACK} !important; }}
.chip-pos {{ background: {G100} !important; color: {BLACK} !important; }}
.chip-neg {{ background: {G100} !important; color: {BLACK} !important; }}
.chip-neu {{ background: {G100} !important; color: {TEXTO_2} !important; }}

/* ---- Sistema de visualización ---- */
.fri2-cifra .valor, .fri2-cifra .var, .fri2-tabla td, .fri-tabla td, .fri2-texto b {{ font-variant-numeric: tabular-nums lining-nums; }}
.js-plotly-plot text {{ font-variant-numeric: tabular-nums; }}
.fri2-micro {{ display: block; margin: 8px 0 2px 0; }}
.fri2-tabla td .fri2-micro {{ display: inline-block; margin: 0; vertical-align: middle; }}
.js-plotly-plot .hoverlayer .hovertext path, .js-plotly-plot .hoverlayer .legend rect.bg {{ filter: drop-shadow(0 6px 16px rgba(0,0,0,.10)); }}
.js-plotly-plot .rangeselector .button rect {{ rx: 0; }}
.js-plotly-plot .annotation .bg {{ filter: drop-shadow(0 6px 14px rgba(0,0,0,.10)); }}
.js-plotly-plot .hoverlayer .legend .legendtitletext {{ font-size: 11px !important; fill: {G500} !important; }}
/* Fase H: las máscaras del navegador temporal de Plotly son rectángulos NEGROS translúcidos (franja casi negra bajo los
   gráficos). Se reemplazan por un velo gris claro de la paleta; el navegador conserva su función. */
.js-plotly-plot .rangeslider-mask-min, .js-plotly-plot .rangeslider-mask-max {{ fill: {G300} !important; fill-opacity: .45 !important; }}
.js-plotly-plot .rangeslider-mask-min-opp-axis, .js-plotly-plot .rangeslider-mask-max-opp-axis {{ fill: {WHITE} !important; fill-opacity: 0 !important; }}
.js-plotly-plot .rangeslider-handle-min, .js-plotly-plot .rangeslider-handle-max {{ fill: {ORANGE} !important; }}
[data-testid="stPlotlyChart"] {{ transition: opacity .25s ease; }}
.fri2-cifra {{ transition: background .2s ease, border-color .2s ease; }}
.fri2-cifra:hover {{ background: linear-gradient(180deg, {O100} 0%, {WHITE} 85%); border-color: {O200}; }}
/* Líneas y barras (referencia aprobada): la serie principal naranja lleva un degradado a lo largo (naranja claro →
   naranja institucional) y un halo suave de profundidad; las barras naranjas, un degradado cromático lateral. Si el
   degradado no se resuelve, queda el naranja sólido (respaldo dentro de la misma declaración: nunca negro). */
.js-plotly-plot .scatterlayer .js-line[style*="stroke: rgb(253, 81, 8)"] {{ stroke: url(#fri-linea) rgb(253, 81, 8) !important;
  filter: drop-shadow(0 3px 5px rgba(253, 81, 8, .28)); }}
.js-plotly-plot .barlayer .point path[style*="fill: rgb(253, 81, 8)"] {{ fill: url(#fri-barra) rgb(253, 81, 8) !important; }}

/* ---- Móvil ---- */
@media (max-width: 820px) {{
  .block-container {{ padding: 0 16px 2rem 16px !important; }}
  .fri2-barra {{ gap: 10px; }}
  .fri2-nav {{ gap: 16px; overflow-x: auto; flex-wrap: nowrap; width: 100%; padding-bottom: 2px; }}
  .fri2-nav a {{ white-space: nowrap; font-size: 15px; }}
  .fri2-util {{ width: 100%; overflow-x: auto; flex-wrap: nowrap; }}
  .fri2-util a {{ white-space: nowrap; }}
  .fri2-geo {{ display: none; }}
  .fri2-columnas {{ grid-template-columns: 1fr; }}
  .fri2-cifras {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .fri2-cifra .valor {{ font-size: 34px; }}
  .fri2-tabla, .fri-tabla {{ display: block; overflow-x: auto; }}
}}
</style>
<svg width="0" height="0" style="position:absolute;width:0;height:0;overflow:hidden" aria-hidden="true" focusable="false"><defs>
<linearGradient id="fri-linea" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="900" y2="0"><stop offset="0" stop-color="{O300}"/><stop offset=".55" stop-color="{O400}"/><stop offset="1" stop-color="{ORANGE}"/></linearGradient>
<linearGradient id="fri-barra" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{O300}"/><stop offset="1" stop-color="{ORANGE}"/></linearGradient>
</defs></svg>
"""


GEOMETRIA = f"""<svg class="fri2-geo" viewBox="0 0 260 150" aria-hidden="true">
<defs><pattern id="fri2-puntos" width="10" height="10" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r="1" fill="{G300}"/></pattern>
<linearGradient id="fri2-desv" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{WHITE}" stop-opacity="1"/><stop offset="1" stop-color="{WHITE}" stop-opacity="0"/></linearGradient></defs>
<rect x="60" y="0" width="200" height="150" fill="url(#fri2-puntos)"/><rect x="60" y="0" width="120" height="150" fill="url(#fri2-desv)"/>
<rect x="196" y="10" width="54" height="54" fill="{O100}"/><rect x="168" y="38" width="28" height="28" fill="{ORANGE}"/>
<polyline points="96,128 150,128 166,112 250,112" fill="none" stroke="{BLACK}" stroke-width="1"/><circle cx="166" cy="112" r="3" fill="{ORANGE}"/>
<line x1="0" y1="149" x2="260" y2="149" stroke="{G200}" stroke-width="1"/>
</svg>"""
