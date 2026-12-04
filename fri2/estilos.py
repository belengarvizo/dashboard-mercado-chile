"""FRI 2.0: identidad visual (FRI_INTERFAZ=fri2).

Paleta aprobada (sin colores de identidad adicionales):
    principales  Orange #FD5108 · White #FFFFFF · Black #000000
    naranjas     400 #FE7C39 · 300 #FFAA72 · 200 #FFCDA8 · 100 #FFE8D4
    grises       500 #A1A8B3 · 400 #B5BCC4 · 300 #CBD1D6 · 200 #DFE3E6 · 100 #EEEFF1
    restringidos Tangerine #FF9F00 · Red #FA143C · Rose #F05596 — solo estados (alerta, cifra negativa), nunca identidad.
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
    "borde": G200, "borde_fuerte": G300, "positivo": BLACK, "negativo": RED, "azul_dato": G500, "teal": O300, "transmision": O400,
}
SERIF = "Georgia, 'Times New Roman', Times, serif"
SANS = "'Helvetica Neue', Helvetica, Arial, 'Segoe UI', system-ui, sans-serif"
# Orden fijo de colores para series (nunca se reasigna por rango): naranja, negro, gris, naranjas claros.
COLORES_SERIES = [ORANGE, BLACK, G500, O300, G300, O200]


def aplicar() -> None:
    """Pone la paleta 2.0 en los componentes heredados y en la plantilla por defecto de los gráficos."""
    from fri import estilos as e1
    e1.T.update(TOKENS)
    e1.SERIF, e1.SANS = SERIF, SANS
    import plotly.graph_objects as go
    import plotly.io as pio
    pio.templates["fri2"] = go.layout.Template(layout=go.Layout(
        colorway=COLORES_SERIES, font=dict(family=SANS, color=BLACK, size=13), paper_bgcolor=WHITE, plot_bgcolor=WHITE,
        xaxis=dict(gridcolor=G100, linecolor=G300, zerolinecolor=G300, tickfont=dict(color=TEXTO_3)),
        yaxis=dict(gridcolor=G100, linecolor=G300, zerolinecolor=G300, tickfont=dict(color=TEXTO_3)),
        legend=dict(bgcolor="rgba(255,255,255,0)", font=dict(color=TEXTO_2)),
        hoverlabel=dict(bgcolor=WHITE, bordercolor=G300, font=dict(color=BLACK, family=SANS))))
    pio.templates.default = "plotly_white+fri2"
    from fri import riesgo   # mapa de calor de correlaciones con la paleta aprobada (−1 gris · 0 blanco · +1 naranja)
    riesgo.ESCALA[:] = [[0.0, G500], [0.5, WHITE], [1.0, ORANGE]]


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

/* ---- Barra superior ---- */
.fri2-barra {{ display: flex; align-items: center; gap: 28px; padding: 18px 0 14px 0; border-bottom: 1px solid {BLACK}; flex-wrap: wrap; }}
.fri2-marca {{ display: flex; align-items: baseline; gap: 10px; text-decoration: none !important; margin-right: 10px; }}
.fri2-marca .sigla {{ font-family: {SERIF}; font-size: 30px; color: {BLACK}; letter-spacing: .5px; }}
.fri2-marca .cuadro {{ width: 12px; height: 12px; background: {ORANGE}; display: inline-block; transform: translateY(-2px); }}
.fri2-marca .nombre {{ font-size: 12.5px; color: {TEXTO_3}; letter-spacing: .3px; }}
.fri2-nav {{ display: flex; gap: 26px; flex-wrap: wrap; flex: 1; }}
.fri2-nav a {{ font-size: 15.5px; color: {BLACK} !important; text-decoration: none !important; padding: 6px 0 8px 0; border-bottom: 3px solid transparent; }}
.fri2-nav a:hover {{ border-bottom-color: {O200}; }}
.fri2-nav a.activo {{ border-bottom-color: {ORANGE}; font-weight: 600; }}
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
.fri2-cifras {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 0; }}
.fri2-cifra {{ padding: 16px 18px 18px 0; border-bottom: 1px solid {G200}; margin-right: 18px; }}
.fri2-cifra .rotulo {{ font-size: 13px; color: {TEXTO_2}; min-height: 34px; }}
.fri2-cifra .valor {{ font-family: {SERIF}; font-size: 38px; color: {ORANGE}; line-height: 1.05; margin: 6px 0 4px 0; white-space: nowrap; }}
.fri2-cifra .valor small {{ font-size: 15px; color: {BLACK}; margin-left: 3px; }}
.fri2-cifra .var {{ font-size: 13px; color: {BLACK}; }}
.fri2-cifra .var.neg {{ color: {RED}; }}
.fri2-cifra .meta {{ font-size: 11.5px; color: {TEXTO_3}; margin-top: 4px; }}
.fri2-cifra.na .valor {{ color: {G500}; font-size: 24px; }}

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
.stButton button, [data-testid="stDownloadButton"] button {{ border-radius: 0 !important; }}
.stButton button[kind="primary"], [data-testid="stDownloadButton"] button[kind="primary"] {{ background: {ORANGE} !important; border-color: {ORANGE} !important; color: {WHITE} !important; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius: 0 !important; border-color: {G200} !important; background: {WHITE} !important; box-shadow: none !important; }}
[data-testid="stMetricValue"] {{ color: {ORANGE} !important; font-family: {SERIF}; }}
[data-testid="stExpander"] details {{ border-radius: 0 !important; border-color: {G200} !important; background: {WHITE} !important; }}
[data-testid="stAlert"] {{ border-radius: 0 !important; }}
[data-baseweb="select"] > div, [data-baseweb="input"], input, textarea {{ border-radius: 0 !important; background: {WHITE} !important; color: {BLACK} !important; }}
[data-testid="stTab"] {{ font-family: {SANS}; }}
[data-testid="stTab"][aria-selected="true"] {{ background: {WHITE} !important; box-shadow: inset 0 -3px 0 {ORANGE} !important; }}
.fri-panel-titulo .t, .fri-encabezado .h1 {{ font-family: {SERIF} !important; color: {BLACK} !important; }}
.fri-panel-titulo {{ border-left: none !important; border-top: 1px solid {BLACK}; padding-top: 10px !important; }}
.fri-kpi, .fri-grupo, .fri-foco, .fri-tarjeta-nav {{ background: {WHITE} !important; border-color: {G200} !important; box-shadow: none !important; border-radius: 0 !important; }}
.fri-kpi .valor, .fri-kpi .v {{ color: {ORANGE} !important; font-family: {SERIF}; }}
.fri-agenda-aviso {{ background: {O100} !important; border-color: {O200} !important; color: {BLACK} !important; border-radius: 0 !important; }}
.fri-agenda-int {{ background: {G100} !important; color: {BLACK} !important; border-color: {G300} !important; }}
.fri-agenda-cl {{ background: {O100} !important; color: {BLACK} !important; border-color: {O200} !important; }}
.fri-agenda-est.conf, .fri-agenda-est.dato, .fri-agenda-est.estim, .fri-agenda-est.trans {{ border-color: {G300} !important; color: {BLACK} !important; }}
.chip-pos {{ background: {G100} !important; color: {BLACK} !important; }}
.chip-neg {{ background: {O100} !important; color: {RED} !important; }}
.chip-neu {{ background: {G100} !important; color: {TEXTO_2} !important; }}

/* ---- Sistema de visualización ---- */
.fri2-cifra .valor, .fri2-cifra .var, .fri2-tabla td, .fri-tabla td, .fri2-texto b {{ font-variant-numeric: tabular-nums lining-nums; }}
.js-plotly-plot text {{ font-variant-numeric: tabular-nums; }}
.fri2-micro {{ display: block; margin: 8px 0 2px 0; }}
.fri2-tabla td .fri2-micro {{ display: inline-block; margin: 0; vertical-align: middle; }}
.js-plotly-plot .hoverlayer .hovertext path, .js-plotly-plot .hoverlayer .legend rect.bg {{ filter: drop-shadow(0 6px 16px rgba(0,0,0,.10)); }}
.js-plotly-plot .rangeselector .button rect {{ rx: 0; }}
[data-testid="stPlotlyChart"] {{ transition: opacity .25s ease; }}
.fri2-cifra {{ transition: background .2s ease; }}
.fri2-cifra:hover {{ background: linear-gradient(180deg, {O100} 0%, {WHITE} 70%); }}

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
  .fri2-cifra .valor {{ font-size: 30px; }}
  .fri2-tabla, .fri-tabla {{ display: block; overflow-x: auto; }}
}}
</style>
"""


GEOMETRIA = f"""<svg class="fri2-geo" viewBox="0 0 260 150" aria-hidden="true">
<defs><pattern id="fri2-puntos" width="10" height="10" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r="1" fill="{G300}"/></pattern>
<linearGradient id="fri2-desv" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{WHITE}" stop-opacity="1"/><stop offset="1" stop-color="{WHITE}" stop-opacity="0"/></linearGradient></defs>
<rect x="60" y="0" width="200" height="150" fill="url(#fri2-puntos)"/><rect x="60" y="0" width="120" height="150" fill="url(#fri2-desv)"/>
<rect x="196" y="10" width="54" height="54" fill="{O100}"/><rect x="168" y="38" width="28" height="28" fill="{ORANGE}"/>
<polyline points="96,128 150,128 166,112 250,112" fill="none" stroke="{BLACK}" stroke-width="1"/><circle cx="166" cy="112" r="3" fill="{ORANGE}"/>
<line x1="0" y1="149" x2="260" y2="149" stroke="{G200}" stroke-width="1"/>
</svg>"""
