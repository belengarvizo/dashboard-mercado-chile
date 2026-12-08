"""
Piezas comunes de los informes en PDF del dashboard (renta fija y, después, renta variable y FX).

PARA QUÉ EXISTE
    Los informes salen de la misma base de datos que las pantallas, pero se leen fuera del dashboard: alguien los
    descarga, los imprime o los manda. Por eso tienen su propio formato, pensado para papel, y su propia exigencia:
    cada cifra tiene que poder rastrearse hasta su fuente y su fecha.

QUÉ NO HACE
    No calcula nada. Los números los traen los módulos de cada sección (renta_fija.py y compañía), que ya están
    probados. Acá solo se arma el documento: estilos, encabezados, tablas, recuadros y gráficos.

EL FORMATO (identidad FRI 2.0, Fase H)
    La misma identidad de la web (fri2/estilos.py): fondo blanco, títulos serif de peso regular, capítulos numerados en
    naranja, cuerpo sans serif, tablas con líneas horizontales y matices naranjas y grises, cifras en formato chileno
    (formato_numerico.cifra, también en los ejes de los gráficos). Sin rojo ni verde para variaciones: flecha vertical
    negra. Las publicaciones extensas pueden llevar portada editorial, índice y contraportada con degradado suave
    (construir_pdf); las breves no. La paleta vive acá: el Brief, el informe semanal y la minuta la importan.

LOS RECUADROS
    Hay dos, y la diferencia importa:
    - `recuadro_concepto`: explica un concepto (qué es la duración, qué es un spread). Fondo gris, al estilo de los
      recuadros del IPoM.
    - `recuadro_error`: nombra una lectura equivocada frecuente y la corrige. Barra negra a la izquierda. Es la parte
      que convierte el informe en algo que enseña: un dato sin la confusión típica al lado se entiende mal.
"""
from __future__ import annotations

import io
import re
from datetime import datetime

import reloj  # H3-D2: la hora del pie lleva su zona (America/Santiago)

import matplotlib

matplotlib.use("Agg", force=False)  # sin ventanas: el PDF se arma en el servidor
import matplotlib.pyplot as plt
import pandas as pd
from formato_numerico import cifra, direccion
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, HRFlowable, Image, KeepTogether, NextPageTemplate, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

# Paleta FRI 2.0 (la de fri2/estilos.py; sin Red ni Rose, que son solo de ilustraciones)
NARANJA, NEGRO, BLANCO = "#FD5108", "#000000", "#FFFFFF"
O400, O300, O200, O100 = "#FE7C39", "#FFAA72", "#FFCDA8", "#FFE8D4"
G500, G400, G300, G200, G100 = "#A1A8B3", "#B5BCC4", "#CBD1D6", "#DFE3E6", "#EEEFF1"
TANGERINA = "#FF9F00"   # solo degradados de visualizaciones
# Nombres heredados (los usan los generadores y sus gráficos): ahora apuntan a la identidad nueva.
NAVY = NEGRO            # títulos y líneas principales
GOLD = NARANJA          # acento
INK = NEGRO             # texto
MUTED = "#5C5C5C"       # negro atenuado (≈ 64 %), como el texto secundario de la web
RULE = G200
ROW_ALT = "#F6F7F8"     # gris 100 aclarado: alternancia de filas discreta
POSITIVO = NEGRO        # las variaciones no se colorean: flecha y signo
NEGATIVO = NEGRO
FONDO_CONCEPTO = G100
SERIF, SERIF_BOLD, SERIF_ITALIC = "Times-Roman", "Times-Bold", "Times-Italic"
FIRMA = "Creado por Belén Muñoz Garvizo"
MARCA = "FRI · Financial Research Intelligence"

MARGEN = 1.8 * cm
ANCHO_UTIL = letter[0] - 2 * MARGEN

_C = {n: colors.HexColor(v) for n, v in (
    ("navy", NAVY), ("gold", GOLD), ("ink", INK), ("muted", MUTED), ("rule", RULE),
    ("row_alt", ROW_ALT), ("positivo", POSITIVO), ("negativo", NEGATIVO), ("concepto", FONDO_CONCEPTO),
    ("naranja", NARANJA), ("o100", O100), ("o200", O200), ("g300", G300), ("g500", G500),
)}


def _registrar_simbolos() -> bool:
    """Las flechas ↑ ↓ no existen en las fuentes estándar del PDF: se integra DejaVu Sans (la trae matplotlib, sin
    dependencias nuevas) solo para esos símbolos. Si no estuviera, se escriben con signo."""
    try:
        from pathlib import Path
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        pdfmetrics.registerFont(TTFont("FRI-Simbolos", str(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf")))
        return True
    except Exception:  # noqa: BLE001
        return False


SIMBOLOS = _registrar_simbolos()


def flecha(valor, decimales: int = 2) -> str:
    """↑ / ↓ / — (negra, vertical) para usar dentro de un Paragraph."""
    f = direccion(valor, decimales)
    if f == "—" or not SIMBOLOS:
        return f if f == "—" else ("+" if f == "↑" else "−")
    return f'<font name="FRI-Simbolos">{f}</font>'

_MD_BOLD = re.compile(r"\*\*(.+?)\*\*")
_MD_ITALIC = re.compile(r"\*(.+?)\*")


def md(texto: str) -> str:
    """Escapa el texto y convierte **negrita** y *cursiva* a las etiquetas que entiende Paragraph.

    La negrita va primero: si no, los dos asteriscos de **x** se tomarían como una cursiva vacía."""
    texto = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _MD_ITALIC.sub(r"<i>\1</i>", _MD_BOLD.sub(r"<b>\1</b>", texto))


ESTILOS = {
    "titulo": ParagraphStyle("titulo", fontName=SERIF, fontSize=25, leading=29, textColor=_C["navy"], spaceAfter=3),
    "subtitulo": ParagraphStyle("subtitulo", fontName=SERIF_ITALIC, fontSize=12.5, leading=16, textColor=_C["muted"], spaceAfter=2),
    "fecha": ParagraphStyle("fecha", fontName="Helvetica", fontSize=9, leading=12, textColor=_C["muted"]),
    "seccion": ParagraphStyle("seccion", fontName=SERIF, fontSize=16, leading=20, textColor=_C["navy"], spaceBefore=16, spaceAfter=2),
    "subseccion": ParagraphStyle("subseccion", fontName="Helvetica-Bold", fontSize=9.8, leading=13, textColor=_C["navy"], spaceBefore=9, spaceAfter=3),
    "portada_titulo": ParagraphStyle("portada_titulo", fontName=SERIF_BOLD, fontSize=34, leading=38, textColor=_C["navy"], spaceAfter=10),
    "portada_sub": ParagraphStyle("portada_sub", fontName=SERIF_ITALIC, fontSize=15, leading=19, textColor=_C["muted"], spaceAfter=18),
    "portada_dato": ParagraphStyle("portada_dato", fontName="Helvetica", fontSize=10, leading=14, textColor=_C["ink"]),
    "indice_titulo": ParagraphStyle("indice_titulo", fontName=SERIF, fontSize=22, leading=26, textColor=_C["navy"], spaceAfter=14),
    "cifra_valor": ParagraphStyle("cifra_valor", fontName="Helvetica", fontSize=22, leading=25, textColor=_C["naranja"]),
    "cifra_rotulo": ParagraphStyle("cifra_rotulo", fontName="Helvetica", fontSize=7.8, leading=10, textColor=_C["muted"]),
    "texto": ParagraphStyle("texto", fontName="Helvetica", fontSize=9.2, leading=13, textColor=_C["ink"], spaceAfter=6, alignment=4),
    "conclusion": ParagraphStyle("conclusion", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=_C["ink"], spaceAfter=7,
                                 leftIndent=10, bulletIndent=1, alignment=4),
    "nota": ParagraphStyle("nota", fontName="Helvetica-Oblique", fontSize=7.8, leading=10.5, textColor=_C["muted"], spaceAfter=8),
    "recuadro_titulo": ParagraphStyle("recuadro_titulo", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=_C["navy"], spaceAfter=3),
    "recuadro_texto": ParagraphStyle("recuadro_texto", fontName="Helvetica", fontSize=8.6, leading=12, textColor=_C["ink"], spaceAfter=4, alignment=4),
    "error_titulo": ParagraphStyle("error_titulo", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=_C["ink"], spaceAfter=3),
    "celda": ParagraphStyle("celda", fontName="Helvetica", fontSize=8, leading=10.5, textColor=_C["ink"]),
    "celda_encabezado": ParagraphStyle("celda_encabezado", fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=_C["navy"]),
}


def parrafo(texto: str, estilo: str = "texto") -> Paragraph:
    return Paragraph(md(texto), ESTILOS[estilo])


def conclusion(texto: str) -> Paragraph:
    """Una conclusión del resumen: viñeta, con la afirmación en negrita adelante y la evidencia atrás."""
    return Paragraph(md(texto), ESTILOS["conclusion"], bulletText="•")


def titulo_seccion(texto: str) -> list:
    """Capítulo: título serif regular; si viene numerado («3. Riesgo de mercado»), el número va en naranja. Regla fina debajo."""
    m = re.match(r"^(\d+(?:\.\d+)*)\.\s+(.*)$", texto)
    cuerpo = (f'<font color="{NARANJA}">{m.group(1)}.</font> {md(m.group(2))}' if m else md(texto))
    t = Paragraph(cuerpo, ESTILOS["seccion"])
    regla = HRFlowable(width="100%", thickness=0.6, color=_C["g300"], spaceBefore=2, spaceAfter=8)
    t.keepWithNext = regla.keepWithNext = 1    # el título nunca queda solo al pie: viaja con lo que lo sigue
    return [CondPageBreak(5 * cm), t, regla]


def cifras_destacadas(cifras: list[tuple[str, str, str]], columnas: int = 3) -> Table:
    """Franja de cifras destacadas: (rótulo, valor ya formateado, línea de detalle). Cifras grandes en naranja."""
    celdas = [[Paragraph(md(r), ESTILOS["cifra_rotulo"]), Paragraph(v, ESTILOS["cifra_valor"]), Paragraph(d, ESTILOS["cifra_rotulo"])]
              for r, v, d in cifras]
    filas = [celdas[i:i + columnas] + [""] * (columnas - len(celdas[i:i + columnas])) for i in range(0, len(celdas), columnas)]
    t = Table(filas, colWidths=[ANCHO_UTIL / columnas] * columnas)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.5, _C["rule"])]))
    return t


def _caja(titulo: str, parrafos: list[str], fondo, barra, estilo_titulo: str) -> KeepTogether:
    contenido = [Paragraph(md(titulo), ESTILOS[estilo_titulo])]
    contenido += [Paragraph(md(p), ESTILOS["recuadro_texto"]) for p in parrafos]
    tabla = Table([[contenido]], colWidths=[ANCHO_UTIL])
    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if fondo is not None:
        estilo.append(("BACKGROUND", (0, 0), (-1, -1), fondo))
    if barra is not None:
        estilo.append(("LINEBEFORE", (0, 0), (0, -1), 2.2, barra))
    tabla.setStyle(TableStyle(estilo))
    return KeepTogether([Spacer(1, 3), tabla, Spacer(1, 7)])


def recuadro_concepto(titulo: str, parrafos: list[str]) -> KeepTogether:
    """Recuadro que explica un concepto, al estilo de los del IPoM."""
    return _caja(titulo, parrafos, _C["concepto"], _C["naranja"], "recuadro_titulo")


def recuadro_error(titulo: str, parrafos: list[str]) -> KeepTogether:
    """Recuadro que nombra una lectura equivocada frecuente y la corrige."""
    return _caja(titulo, parrafos, None, _C["ink"], "error_titulo")


def tabla(datos: pd.DataFrame, anchos: list[float] | None = None, alinear_derecha_desde: int = 1) -> Table:
    """Tabla editorial: encabezado sobre naranja 100 con regla naranja, líneas horizontales grises y filas alternadas.

    `datos` ya viene con todo formateado como texto: esta función no redondea ni interpreta números."""
    encabezados = [Paragraph(md(str(c)), ESTILOS["celda_encabezado"]) for c in datos.columns]
    filas = [[Paragraph(md(str(v)), ESTILOS["celda"]) for v in fila] for fila in datos.itertuples(index=False)]
    if anchos is None:
        primera = ANCHO_UTIL * 0.16
        resto = (ANCHO_UTIL - primera) / max(len(datos.columns) - 1, 1)
        anchos = [primera] + [resto] * (len(datos.columns) - 1)
    t = Table([encabezados] + filas, colWidths=anchos, repeatRows=1)
    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (alinear_derecha_desde, 0), (-1, -1), "RIGHT"),
        ("BACKGROUND", (0, 0), (-1, 0), _C["o100"]),
        ("LINEBELOW", (0, 0), (-1, 0), 1.0, _C["naranja"]),
        ("LINEBELOW", (0, 1), (-1, -2), 0.3, _C["rule"]),
        ("LINEBELOW", (0, -1), (-1, -1), 0.7, _C["navy"]),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    for i in range(1, len(filas) + 1):
        if i % 2 == 0:
            estilo.append(("BACKGROUND", (0, i), (-1, i), _C["row_alt"]))
    t.setStyle(TableStyle(estilo))
    return t


def nota(texto: str) -> KeepTogether:
    """Nota al pie de una tabla o gráfico: unidades, criterio y fuente.

    Va entera en una página: partida en dos, la frase se corta y la fuente de la cifra queda lejos del dato."""
    return KeepTogether([Paragraph(md(texto), ESTILOS["nota"])])


def con_su_nota(pieza, texto: str) -> KeepTogether:
    """Une un gráfico (o una tabla corta) con su nota, para que el salto de página no los separe.

    La nota se arma acá y no con `nota()`: anidar un KeepTogether dentro de otro hace que reportlab mande el bloque
    entero a la página siguiente aunque quepa, y el informe se llena de páginas casi vacías (medido: 5 páginas pasaron a 7)."""
    return KeepTogether([pieza, Paragraph(md(texto), ESTILOS["nota"])])


def _ejes_chilenos(ax) -> None:
    """Rótulos numéricos de los ejes en formato chileno (coma decimal, punto de miles), sin cambiar los datos ni la escala.
    Envuelve el formateador original y le delega TODO (posiciones de las marcas incluidas: sin eso, el escalar devuelve
    rótulos vacíos); solo intercambia los separadores del texto. Los ejes de fechas no se tocan."""
    from matplotlib import dates as mdates
    from matplotlib.ticker import Formatter, FuncFormatter

    class _Chileno(Formatter):
        def __init__(self, original):
            self.original = original

        def set_axis(self, axis):
            super().set_axis(axis)
            self.original.set_axis(axis)

        def set_locs(self, locs):
            self._locs_fri = locs
            self.original.set_locs(locs)

        def __call__(self, x, pos=None):
            return str(self.original(x, pos)).replace(",", "\x00").replace(".", ",").replace("\x00", ".")

        def get_offset(self):
            return self.original.get_offset()

    for eje in (ax.xaxis, ax.yaxis):
        f = eje.get_major_formatter()
        if isinstance(f, (_Chileno, FuncFormatter, mdates.DateFormatter, mdates.AutoDateFormatter, mdates.ConciseDateFormatter)):   # FuncFormatter: ya usa fmt_cl
            continue
        if hasattr(f, "set_useOffset"):
            f.set_useOffset(False)
        eje.set_major_formatter(_Chileno(f))


plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
                     "axes.prop_cycle": plt.cycler(color=[NARANJA, NEGRO, G500, O300, G300, O400])})


def grafico(dibujar, alto_cm: float = 6.5, ancho_cm: float | None = None) -> Image:
    """Convierte un gráfico de matplotlib en una imagen para el PDF.

    `dibujar(ax)` recibe el eje y dibuja encima. La figura se cierra siempre, porque matplotlib las acumula en memoria
    y un informe con varios gráficos generado muchas veces terminaría llenándola."""
    ancho_cm = ancho_cm if ancho_cm is not None else ANCHO_UTIL / cm
    fig, ax = plt.subplots(figsize=(ancho_cm / 2.54, alto_cm / 2.54), dpi=200)
    try:
        dibujar(ax)
        _ejes_chilenos(ax)
        ax.tick_params(labelsize=7, colors=INK)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        for lado in ("left", "bottom"):
            ax.spines[lado].set_color(RULE)
        ax.grid(axis="y", color=RULE, linewidth=0.5, alpha=0.8)
        ax.set_axisbelow(True)
        fig.tight_layout(pad=0.4)
        datos = io.BytesIO()
        fig.savefig(datos, format="png", bbox_inches="tight", facecolor="white")
    finally:
        plt.close(fig)
    # El alto va explícito: reportlab no lo deduce solo. Se saca de las proporciones reales del PNG, que `bbox_inches`
    # pudo haber recortado respecto del tamaño pedido.
    datos.seek(0)
    ancho_px, alto_px = ImageReader(datos).getSize()
    datos.seek(0)
    ancho_pt = ancho_cm * cm
    return Image(datos, width=ancho_pt, height=ancho_pt * alto_px / ancho_px)


def _pie_de_pagina(titulo_corto: str):
    """Cabecera y numeración discretas: marca arriba a la derecha (desde la página 2) y pie con título, hora y página."""
    marca_hora = reloj.marca_de_generacion()

    def dibujar(canvas, doc):
        canvas.saveState()
        if doc.page > 1:
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(_C["muted"])
            canvas.drawRightString(letter[0] - MARGEN, letter[1] - 1.05 * cm, MARCA)
            canvas.setFillColor(_C["naranja"])
            canvas.rect(letter[0] - MARGEN - canvas.stringWidth(MARCA, "Helvetica", 7) - 9, letter[1] - 1.05 * cm, 5, 5, stroke=0, fill=1)
        canvas.setStrokeColor(_C["rule"])
        canvas.setLineWidth(0.5)
        canvas.line(MARGEN, 1.5 * cm, letter[0] - MARGEN, 1.5 * cm)
        canvas.setFont("Helvetica", 7.3)
        canvas.setFillColor(_C["muted"])
        canvas.drawString(MARGEN, 1.1 * cm, f"{titulo_corto} — generado el {marca_hora}")
        canvas.drawRightString(letter[0] - MARGEN, 1.1 * cm, f"Página {doc.page}")
        canvas.restoreState()

    return dibujar


def _geometria(canvas, x: float, y: float, escala: float = 1.0) -> None:
    """La geometría financiera discreta de la cabecera web (fri2/estilos.GEOMETRIA): cuadros naranjas y un trazo escalonado."""
    canvas.saveState()
    canvas.setFillColor(_C["o100"])
    canvas.rect(x + 108 * escala, y + 66 * escala, 54 * escala, 54 * escala, stroke=0, fill=1)
    canvas.setFillColor(_C["naranja"])
    canvas.rect(x + 80 * escala, y + 54 * escala, 28 * escala, 28 * escala, stroke=0, fill=1)
    canvas.setStrokeColor(_C["navy"])
    canvas.setLineWidth(0.8)
    p = canvas.beginPath()
    p.moveTo(x + 8 * escala, y + 8 * escala); p.lineTo(x + 62 * escala, y + 8 * escala)
    p.lineTo(x + 78 * escala, y + 24 * escala); p.lineTo(x + 162 * escala, y + 24 * escala)
    canvas.drawPath(p, stroke=1, fill=0)
    canvas.setFillColor(_C["naranja"])
    canvas.circle(x + 78 * escala, y + 24 * escala, 2.6 * escala, stroke=0, fill=1)
    canvas.restoreState()


def _degradado(canvas, abajo: str, arriba: str) -> None:
    """Degradado vertical suave de página completa (contraportada). Colores claros de la paleta: nunca oscuros."""
    canvas.saveState()
    p = canvas.beginPath()
    p.rect(0, 0, letter[0], letter[1])
    canvas.clipPath(p, stroke=0, fill=0)
    canvas.linearGradient(0, 0, 0, letter[1], (colors.HexColor(abajo), colors.HexColor(arriba)), extend=False)
    canvas.restoreState()


def portada(titulo: str, subtitulo: str, lineas_de_fecha: list[str]) -> list:
    """Encabezado editorial de la primera página (publicaciones breves, sin portada aparte)."""
    piezas = [
        HRFlowable(width=0.9 * cm, thickness=3, color=_C["naranja"], spaceAfter=10, hAlign="LEFT"),
        Paragraph(md(titulo), ESTILOS["titulo"]),
        Paragraph(md(subtitulo), ESTILOS["subtitulo"]),
        Spacer(1, 5),
    ]
    piezas += [Paragraph(md(l), ESTILOS["fecha"]) for l in lineas_de_fecha]
    piezas.append(HRFlowable(width="100%", thickness=0.6, color=_C["g300"], spaceBefore=10, spaceAfter=6))
    return piezas


def portada_editorial(titulo: str, subtitulo: str, datos: list[str]) -> list:
    """Portada de página completa para publicaciones extensas: serif bold, geometría discreta y firma."""
    return [Spacer(1, 6.2 * cm), HRFlowable(width=1.2 * cm, thickness=3.5, color=_C["naranja"], spaceAfter=16, hAlign="LEFT"),
            Paragraph(md(titulo), ESTILOS["portada_titulo"]), Paragraph(md(subtitulo), ESTILOS["portada_sub"])] + \
           [Paragraph(md(d), ESTILOS["portada_dato"]) for d in datos] + \
           [Spacer(1, 1.4 * cm), Paragraph(f"<i>{FIRMA}</i>", ParagraphStyle("firma", fontName=SERIF_ITALIC, fontSize=11.5, leading=14)),
            Paragraph(MARCA, ESTILOS["fecha"])]


class _Documento(BaseDocTemplate):
    """Documento con plantillas de página (portada, interior, contraportada) e índice automático de capítulos."""

    def __init__(self, salida, titulo_corto: str, primera: str = "interior", **kw):
        super().__init__(salida, pagesize=letter, leftMargin=MARGEN, rightMargin=MARGEN, topMargin=1.7 * cm, bottomMargin=2.1 * cm, **kw)
        marco = Frame(MARGEN, 2.1 * cm, ANCHO_UTIL, letter[1] - 3.8 * cm, id="cuerpo")
        pie = _pie_de_pagina(titulo_corto)
        plantillas = [
            PageTemplate("interior", [marco], onPage=pie),
            PageTemplate("portada", [Frame(MARGEN, 2.1 * cm, ANCHO_UTIL, letter[1] - 3.8 * cm, id="portada")],
                         onPage=lambda c, d: _geometria(c, letter[0] - MARGEN - 170, letter[1] - 6.2 * cm, 1.0)),
            PageTemplate("contraportada", [Frame(MARGEN, 2.1 * cm, ANCHO_UTIL, letter[1] - 3.8 * cm, id="contra")],
                         onPage=lambda c, d: _degradado(c, O100, BLANCO)),
        ]
        self.addPageTemplates(sorted(plantillas, key=lambda t: t.id != primera))   # la primera página usa `primera`

    def afterFlowable(self, f):
        if isinstance(f, Paragraph) and f.style.name == "seccion":
            texto = re.sub(r"<[^>]+>", "", f.text).replace("&nbsp;", " ").replace("&amp;", "&")
            self.notify("TOCEntry", (0, texto, self.page))


def construir_pdf(piezas: list, titulo_corto: str, titulo_documento: str, portada: list | None = None, indice: bool = False,
                  contraportada: list | None = None) -> bytes:
    """Arma el PDF y devuelve sus bytes (para st.download_button, que necesita bytes y no un archivo).

    Publicaciones extensas: `portada` (piezas de portada_editorial) en página propia, `indice` de capítulos con su página
    y `contraportada` (piezas sobre un degradado suave). Las breves no los llevan: el documento empieza en el interior."""
    salida = io.BytesIO()
    doc = _Documento(salida, titulo_corto, primera="portada" if portada else "interior", title=titulo_documento, author="Belén Muñoz Garvizo", subject=MARCA, creator=MARCA)
    historia: list = []
    if portada:
        historia += portada + [NextPageTemplate("interior"), PageBreak()]
    if indice:
        toc = TableOfContents()
        toc.levelStyles = [ParagraphStyle("toc0", fontName="Helvetica", fontSize=10.5, leading=17, textColor=_C["ink"], leftIndent=0)]
        toc.dotsMinLevel = 0
        historia += [Paragraph("Contenido", ESTILOS["indice_titulo"]), toc, PageBreak()]
    historia += piezas
    if contraportada is not None:
        historia += [NextPageTemplate("contraportada"), PageBreak()] + contraportada
    if indice:
        doc.multiBuild(historia)
    else:
        doc.build(historia)
    return salida.getvalue()


# ---------------------------------------------------------------------------
# Formato de números: el mismo de las tablas del dashboard (punto decimal)
# ---------------------------------------------------------------------------
def num(valor, decimales: int = 2, con_signo: bool = False) -> str:
    """Número formateado, o «—» si no hay dato (nunca un cero inventado).

    Un valor que a la precisión mostrada es cero se imprime sin signo («0.00», no «-0.00» ni «+0.00»): el signo de algo
    que se lee como cero no informa nada y sugiere una dirección que la cifra no tiene (I-7). Solo cambia el texto: el
    valor que se calcula y se guarda no se toca."""
    if valor is None or pd.isna(valor):
        return "—"
    return cifra(valor, decimales, con_signo)   # H2: la regla vive en formato_numerico (una sola implementación)


def pct(valor, decimales: int = 2, con_signo: bool = False) -> str:
    return "—" if valor is None or pd.isna(valor) else f"{num(valor, decimales, con_signo)}%"


def fecha(valor) -> str:
    return "—" if valor is None or pd.isna(valor) else pd.Timestamp(valor).strftime("%d-%m-%Y")
