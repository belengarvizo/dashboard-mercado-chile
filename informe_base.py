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
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, HRFlowable, Image, KeepTogether, NextPageTemplate, PageBreak, PageTemplate,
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
    "seccion_numerada": ParagraphStyle("seccion_numerada", fontName=SERIF, fontSize=18, leading=26, textColor=_C["navy"],
                                       spaceBefore=16, spaceAfter=12),
    "firma": ParagraphStyle("firma", fontName=SERIF_ITALIC, fontSize=13, leading=16, textColor=_C["ink"]),
    "indice_numero": ParagraphStyle("indice_numero", fontName=SERIF, fontSize=15, leading=18),
    "indice_entrada": ParagraphStyle("indice_entrada", fontName=SERIF, fontSize=12.5, leading=16, textColor=_C["ink"]),
    "indice_pagina": ParagraphStyle("indice_pagina", fontName="Helvetica", fontSize=9.5, leading=12, textColor=_C["muted"], alignment=2),
    "subseccion": ParagraphStyle("subseccion", fontName="Helvetica-Bold", fontSize=9.8, leading=13, textColor=_C["navy"], spaceBefore=9, spaceAfter=3),
    "portada_titulo": ParagraphStyle("portada_titulo", fontName=SERIF, fontSize=40, leading=45, textColor=_C["navy"], spaceAfter=12),
    "portada_sub": ParagraphStyle("portada_sub", fontName=SERIF_ITALIC, fontSize=15, leading=19, textColor=_C["muted"], spaceAfter=18),
    "portada_dato": ParagraphStyle("portada_dato", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=_C["ink"], spaceAfter=2),
    "indice_titulo": ParagraphStyle("indice_titulo", fontName=SERIF, fontSize=28, leading=32, textColor=_C["navy"], spaceAfter=20),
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
    # identificadores largos sin espacios (códigos de series): se parten en cualquier carácter en vez de desbordar la celda
    "celda_id": ParagraphStyle("celda_id", fontName="Helvetica", fontSize=7.4, leading=9.6, textColor=_C["ink"], wordWrap="CJK"),
    "celda_encabezado": ParagraphStyle("celda_encabezado", fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=_C["navy"]),
}

# Revisión editorial (08-12-2026): ningún párrafo deja su última línea sola en la página siguiente ni su primera línea sola
# al pie (viudas y huérfanas prohibidas en todos los estilos de texto).
for _e in ESTILOS.values():
    _e.allowWidows = 0
    _e.allowOrphans = 0

# Rótulo de MUESTRA: si FRI_ROTULO_MUESTRA está definida (vistas previas y muestras locales; nunca en producción), cada página
# lo muestra en una franja visible arriba. Así ninguna muestra con datos sintéticos o de prueba se confunde con una edición real.
ROTULO_MUESTRA_VAR = "FRI_ROTULO_MUESTRA"


def rotulo_muestra() -> str | None:
    import os
    valor = os.environ.get(ROTULO_MUESTRA_VAR, "").strip()
    return valor or None


def dibujar_rotulo_muestra(canvas, ancho=None, alto=None) -> None:
    texto = rotulo_muestra()
    if not texto:
        return
    ancho, alto = ancho or letter[0], alto or letter[1]
    canvas.saveState()
    canvas.setFillColor(_C["naranja"])
    canvas.rect(0, alto - 0.62 * cm, ancho, 0.62 * cm, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawCentredString(ancho / 2, alto - 0.43 * cm, texto.upper())
    canvas.restoreState()


def parrafo(texto: str, estilo: str = "texto") -> Paragraph:
    return Paragraph(md(texto), ESTILOS[estilo])


def conclusion(texto: str) -> Paragraph:
    """Una conclusión del resumen: viñeta, con la afirmación en negrita adelante y la evidencia atrás."""
    return Paragraph(md(texto), ESTILOS["conclusion"], bulletText="•")


def titulo_seccion(texto: str) -> list:
    """Capítulo editorial: si viene numerado («3. Riesgo de mercado»), número grande en naranja sobre el título serif; si no,
    solo el título. Regla fina debajo; el título nunca queda solo al pie de página."""
    m = re.match(r"^(\d+(?:\.\d+)*)\.\s+(.*)$", texto)
    if m:
        cuerpo = f'<font size="30" color="{NARANJA}">{m.group(1)}.</font><br/>{md(m.group(2))}'
        t = Paragraph(cuerpo, ESTILOS["seccion_numerada"])
    else:
        t = Paragraph(md(texto), ESTILOS["seccion"])
    regla = HRFlowable(width="100%", thickness=0.5, color=_C["g300"], spaceBefore=3, spaceAfter=10)
    t.keepWithNext = regla.keepWithNext = 1
    return [CondPageBreak(6 * cm), t, regla]


class CifraDegradada(Flowable):
    """Cifra destacada (referencia aprobada): número grande con degradado mandarina → naranja, su unidad en negro y, debajo,
    la referencia temporal. El degradado se pinta recortado por el propio texto (modo de recorte), así que el número sigue
    siendo texto seleccionable (una sola vez: sin copia de respaldo que duplique la cifra al copiarla)."""

    def __init__(self, rotulo: str, valor: str, unidad: str, detalle: str, tam: float = 27):
        super().__init__()
        self.rotulo, self.valor, self.unidad, self.detalle, self.tam = rotulo, valor, unidad, detalle, tam

    def wrap(self, ancho, alto):
        self._ancho = ancho
        self._det = Paragraph(self.detalle, ESTILOS["cifra_rotulo"])
        _, self._alto_det = self._det.wrap(ancho - 4, alto)
        return ancho, 12 + self.tam * 1.12 + self._alto_det + 4

    def draw(self):
        c, tam = self.canv, self.tam
        alto = 12 + tam * 1.12 + self._alto_det + 4
        c.setFont("Helvetica", 7.8)
        c.setFillColor(_C["muted"])
        c.drawString(0, alto - 8, self.rotulo)
        base = alto - 12 - tam * 0.92
        ancho_valor = c.stringWidth(self.valor, "Helvetica", tam)
        c.saveState()
        t = c.beginText(0, base)
        t.setFont("Helvetica", tam)
        t.setTextRenderMode(7)                                      # el texto como recorte: el degradado se ve solo en las cifras
        t.textOut(self.valor)
        c.drawText(t)
        c.linearGradient(0, base, max(ancho_valor, 1), base, (colors.HexColor(TANGERINA), colors.HexColor(O400), colors.HexColor(NARANJA)),
                         (0, 0.45, 1), extend=True)
        c.restoreState()
        if self.unidad:
            c.setFont("Helvetica", tam * 0.42)
            c.setFillColor(_C["ink"])
            c.drawString(ancho_valor + 2, base, self.unidad)
        self._det.drawOn(c, 0, 0)


def cifras_destacadas(cifras: list[tuple], columnas: int = 3) -> Table:
    """Franja de cifras destacadas. Cada una: (rótulo, valor, detalle) o (rótulo, valor, unidad, detalle). Un valor con la
    unidad en marcado (<font …>unidad</font>) se separa solo."""
    celdas = []
    for c_ in cifras:
        if len(c_) == 4:
            r, v, u, d = c_
        else:
            r, v, d = c_
            partes = re.split(r"<font[^>]*>", v, maxsplit=1)
            v, u = partes[0], (re.sub(r"<[^>]+>", "", partes[1]).strip() if len(partes) > 1 else "")
        celdas.append(CifraDegradada(re.sub(r"\*\*", "", r), re.sub(r"<[^>]+>", "", v).strip(), u, d))
    filas = [celdas[i:i + columnas] + [""] * (columnas - len(celdas[i:i + columnas])) for i in range(0, len(celdas), columnas)]
    t = Table(filas, colWidths=[ANCHO_UTIL / columnas] * columnas)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                           ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.4, _C["rule"])]))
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
    def _celda(v) -> Paragraph:
        s = str(v)
        return Paragraph(md(s), ESTILOS["celda_id" if " " not in s and len(s) > 22 else "celda"])
    filas = [[_celda(v) for v in fila] for fila in datos.itertuples(index=False)]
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
                     "axes.prop_cycle": plt.cycler(color=[NARANJA, G500, O300, G400, O200, NEGRO])})


def _mezcla(color: str, fraccion_blanco: float) -> tuple:
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return tuple(x + (1 - x) * fraccion_blanco for x in (r, g, b))


def _acabado(ax) -> None:
    """Acabado de las referencias web aprobadas, adaptado al papel. Solo presentación: los datos, sus puntos y la forma de
    unirlos (recta entre observaciones) no cambian.
    - Línea principal naranja: trazo más grueso con halo suave, área degradada hasta el piso del gráfico y punto final con halo.
    - Barras: degradado cromático lateral (del tono claro al color de la barra).
    - Solo cuadrícula horizontal fina; sin marco."""
    import numpy as np
    from matplotlib import patheffects
    from matplotlib.colors import LinearSegmentedColormap, to_hex
    from matplotlib.patches import Rectangle
    xlim, ylim = ax.get_xlim(), ax.get_ylim()
    principal = None
    for linea in ax.get_lines():
        color = to_hex(linea.get_color()).upper()
        if color == NARANJA and len(linea.get_xdata()) > 1 and linea.get_linestyle() in ("-", "solid"):
            linea.set_linewidth(max(linea.get_linewidth(), 2.0))
            linea.set_path_effects([patheffects.Stroke(linewidth=linea.get_linewidth() + 4, foreground=NARANJA, alpha=0.14), patheffects.Normal()])
            principal = principal or linea
    if principal is not None:
        x = np.asarray(principal.get_xdata())
        y = np.asarray(principal.get_ydata(), dtype=float)
        if np.issubdtype(np.asarray(x).dtype, np.datetime64):
            from matplotlib.dates import date2num
            x = date2num(x)
        x = np.asarray(x, dtype=float)
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() > 1:
            x, y = x[ok], y[ok]
            piso = ylim[0]
            area = ax.fill_between(x, y, piso, color="none", linewidth=0)
            mapa = LinearSegmentedColormap.from_list("fri_area", [(1, 1, 1, 0), (*_mezcla(NARANJA, 0), 0.20)])
            img = ax.imshow(np.linspace(0, 1, 256).reshape(-1, 1), extent=(x.min(), x.max(), piso, max(y.max(), piso)),
                            origin="lower", aspect="auto", cmap=mapa, zorder=principal.get_zorder() - 1)
            img.set_clip_path(area.get_paths()[0], transform=ax.transData)
            ax.scatter([x[-1]], [y[-1]], s=70, color=NARANJA, alpha=0.16, linewidths=0, zorder=principal.get_zorder() + 1)
            ax.scatter([x[-1]], [y[-1]], s=14, color=NARANJA, edgecolors="white", linewidths=0.8, zorder=principal.get_zorder() + 2)
    for parche in list(ax.patches):
        if isinstance(parche, Rectangle) and parche.get_height() != 0 and parche.get_width() > 0 and parche.get_facecolor()[3] > 0:
            color = to_hex(parche.get_facecolor())
            mapa = LinearSegmentedColormap.from_list("fri_barra", [_mezcla(color, 0.45), _mezcla(color, 0)])
            x0, y0 = parche.get_x(), parche.get_y()
            img = ax.imshow(np.linspace(0, 1, 64).reshape(1, -1), extent=(x0, x0 + parche.get_width(), min(y0, y0 + parche.get_height()),
                            max(y0, y0 + parche.get_height())), aspect="auto", cmap=mapa, zorder=parche.get_zorder())
            img.set_clip_path(parche)
            parche.set_facecolor((1, 1, 1, 0))
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)
    for lado in ("top", "right", "left"):
        ax.spines[lado].set_visible(False)
    ax.spines["bottom"].set_color(G300)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="y", color=G200, linewidth=0.6)
    ax.grid(axis="x", visible=False)
    leyenda = ax.get_legend()
    if leyenda is not None:
        leyenda.set_frame_on(False)


def grafico(dibujar, alto_cm: float = 6.5, ancho_cm: float | None = None) -> Image:
    """Convierte un gráfico de matplotlib en una imagen para el PDF, con el acabado editorial de FRI (`_acabado`).

    `dibujar(ax)` recibe el eje y dibuja encima. La figura se cierra siempre, porque matplotlib las acumula en memoria
    y un informe con varios gráficos generado muchas veces terminaría llenándola."""
    ancho_cm = ancho_cm if ancho_cm is not None else ANCHO_UTIL / cm
    fig, ax = plt.subplots(figsize=(ancho_cm / 2.54, alto_cm / 2.54), dpi=220)
    try:
        dibujar(ax)
        _ejes_chilenos(ax)
        ax.tick_params(labelsize=7, colors=MUTED)
        ax.set_axisbelow(True)
        _acabado(ax)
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


def _logo(canvas, x: float, y: float, tam: float = 24) -> None:
    """Logotipo «FRI.»: sigla serif negra con el punto naranja."""
    canvas.saveState()
    canvas.setFont(SERIF_BOLD, tam)
    canvas.setFillColor(_C["ink"])
    canvas.drawString(x, y, "FRI")
    ancho = canvas.stringWidth("FRI", SERIF_BOLD, tam)
    canvas.setFillColor(_C["naranja"])
    canvas.circle(x + ancho + tam * 0.16, y + tam * 0.09, tam * 0.1, stroke=0, fill=1)
    canvas.restoreState()


class Logo(Flowable):
    """El logotipo como pieza del documento (encabezado de las publicaciones breves)."""

    def __init__(self, tam: float = 20):
        super().__init__()
        self.tam = tam

    def wrap(self, ancho, alto):
        return ancho, self.tam * 1.25

    def draw(self):
        _logo(self.canv, 0, self.tam * 0.22, self.tam)


def _malla(canvas, x0: float, y0: float, ancho: float, alto: float, filas: int = 16, columnas: int = 34, intensidad: float = 1.0) -> None:
    """Ilustración geométrica (referencia de la superficie aprobada): malla de líneas naranjas translúcidas en perspectiva,
    más intensa al frente. Es una ilustración, no un dato. Vectorial."""
    import math
    canvas.saveState()
    puntos = []
    for i in range(filas):
        t = i / (filas - 1)                                         # 0 = fondo, 1 = frente
        fila = []
        for j in range(columnas):
            u = j / (columnas - 1)
            sesgo = (1 - t) * 0.18
            x = x0 + ancho * (sesgo + u * (1 - 2 * sesgo))
            cresta = math.exp(-((u - 0.58) / 0.2) ** 2) * (0.55 + 0.45 * math.sin(math.pi * t))
            y = y0 + alto * (0.62 * (1 - t) + 0.34 * cresta + 0.05 * math.sin(2 * math.pi * (u + t)))
            fila.append((x, y))
        puntos.append(fila)
    canvas.setLineWidth(0.6)
    for i, fila in enumerate(puntos):                               # líneas a lo ancho
        t = i / (filas - 1)
        canvas.setStrokeColor(_C["naranja"] if t > 0.5 else colors.HexColor(O300))
        canvas.setStrokeAlpha((0.18 + 0.62 * t) * intensidad)
        p = canvas.beginPath()
        p.moveTo(*fila[0])
        for pt in fila[1:]:
            p.lineTo(*pt)
        canvas.drawPath(p, stroke=1, fill=0)
    canvas.setStrokeColor(colors.HexColor(O400))
    for j in range(0, columnas, 2):                                 # líneas en profundidad
        canvas.setStrokeAlpha(0.28 * intensidad)
        p = canvas.beginPath()
        p.moveTo(*puntos[0][j])
        for i in range(1, filas):
            p.lineTo(*puntos[i][j])
        canvas.drawPath(p, stroke=1, fill=0)
    canvas.restoreState()


def _pie_de_pagina(titulo_corto: str, version: str | None = None):
    """Cabecera y numeración discretas: logotipo pequeño y marca arriba (desde la página 2); pie con título, versión, hora y
    página."""
    marca_hora = reloj.marca_de_generacion()
    rotulo_version = f" · {version}" if version else ""

    def dibujar(canvas, doc):
        dibujar_rotulo_muestra(canvas)
        canvas.saveState()
        if doc.page > 1:
            _logo(canvas, MARGEN, letter[1] - 1.15 * cm, 10)
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(_C["muted"])
            canvas.drawRightString(letter[0] - MARGEN, letter[1] - 1.12 * cm, "Financial Research Intelligence")
            canvas.setStrokeColor(_C["rule"])
            canvas.setLineWidth(0.4)
            canvas.line(MARGEN, letter[1] - 1.32 * cm, letter[0] - MARGEN, letter[1] - 1.32 * cm)
        canvas.setStrokeColor(_C["rule"])
        canvas.setLineWidth(0.5)
        canvas.line(MARGEN, 1.5 * cm, letter[0] - MARGEN, 1.5 * cm)
        canvas.setFont("Helvetica", 7.3)
        canvas.setFillColor(_C["muted"])
        canvas.drawString(MARGEN, 1.1 * cm, f"{titulo_corto}{rotulo_version} — generado el {marca_hora}")
        canvas.drawRightString(letter[0] - MARGEN, 1.1 * cm, f"Página {doc.page}")
        canvas.restoreState()

    return dibujar


def _pagina_portada(canvas, doc) -> None:
    """Portada: fondo blanco, logotipo arriba y la malla geométrica naranja en la parte inferior."""
    dibujar_rotulo_muestra(canvas)
    _logo(canvas, MARGEN, letter[1] - 2.6 * cm, 30)
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(_C["muted"])
    canvas.drawString(MARGEN, letter[1] - 3.15 * cm, "Financial Research Intelligence")
    canvas.restoreState()
    _malla(canvas, 0, 0.6 * cm, letter[0], 9.2 * cm)


def _pagina_contraportada(canvas, doc) -> None:
    """Contraportada: fondo blanco, geometría abstracta naranja en la mitad superior y logotipo al pie; la firma va en el
    contenido, debajo de la geometría (sin superponerse)."""
    dibujar_rotulo_muestra(canvas)
    _malla(canvas, letter[0] * 0.16, letter[1] * 0.58, letter[0] * 0.84, 8.0 * cm, filas=12, columnas=26, intensidad=0.85)
    canvas.saveState()
    canvas.setFillColor(_C["o100"])
    canvas.rect(MARGEN, letter[1] * 0.60, 1.6 * cm, 1.6 * cm, stroke=0, fill=1)
    canvas.setFillColor(_C["naranja"])
    canvas.rect(MARGEN + 1.0 * cm, letter[1] * 0.60 + 0.6 * cm, 0.8 * cm, 0.8 * cm, stroke=0, fill=1)
    canvas.restoreState()
    _logo(canvas, MARGEN, 3.2 * cm, 26)


def portada(titulo: str, subtitulo: str, lineas_de_fecha: list[str]) -> list:
    """Encabezado editorial de la primera página (publicaciones breves, sin portada aparte): logotipo, título y fechas."""
    piezas = [Logo(18), Spacer(1, 10),
              Paragraph(md(titulo), ESTILOS["titulo"]),
              Paragraph(md(subtitulo), ESTILOS["subtitulo"]),
              Spacer(1, 5)]
    piezas += [Paragraph(md(l), ESTILOS["fecha"]) for l in lineas_de_fecha]
    piezas.append(HRFlowable(width="100%", thickness=0.5, color=_C["g300"], spaceBefore=12, spaceAfter=8))
    return piezas


def portada_editorial(titulo: str, subtitulo: str, datos: list[str]) -> list:
    """Portada de página completa (publicaciones extensas): composición minimalista, título grande serif, fecha y datos."""
    return [Spacer(1, 2.4 * cm), HRFlowable(width=1.2 * cm, thickness=3, color=_C["naranja"], spaceAfter=18, hAlign="LEFT"),
            Paragraph(md(titulo), ESTILOS["portada_titulo"]), Paragraph(md(subtitulo), ESTILOS["portada_sub"])] + \
           [Paragraph(md(d), ESTILOS["portada_dato"]) for d in datos]


def contraportada(lineas: list[str]) -> list:
    """Contraportada minimalista: firma y las líneas de identificación de la edición."""
    return [Spacer(1, letter[1] * 0.47), Paragraph(f"<i>{FIRMA}</i>", ESTILOS["firma"]), Spacer(1, 6),
            Paragraph(MARCA, ESTILOS["fecha"]), Spacer(1, 14)] + [Paragraph(md(l), ESTILOS["nota"]) for l in lineas]


class _Indice(TableOfContents):
    """Índice editorial: número naranja, título negro, página a la derecha, separadores finos y espacios amplios (sin puntos)."""

    def wrap(self, ancho, alto):
        entradas = self._lastEntries or [(0, "…", "", None)]
        filas = []
        for entrada in entradas:
            _, texto, pagina = entrada[:3]
            m = re.match(r"^(\d+(?:\.\d+)*)\.\s*(.*)$", texto)
            numero, titulo = (m.group(1), m.group(2)) if m else ("", texto)
            filas.append([Paragraph(f'<font color="{NARANJA}">{numero}</font>', ESTILOS["indice_numero"]),
                          Paragraph(md(titulo), ESTILOS["indice_entrada"]), Paragraph(str(pagina), ESTILOS["indice_pagina"])])
        self._table = Table(filas, colWidths=[1.3 * cm, ancho - 2.9 * cm, 1.6 * cm])
        self._table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, _C["rule"]),
                                         ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                                         ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        self.width, self.height = self._table.wrapOn(self.canv, ancho, alto)
        return self.width, self.height


class _Documento(BaseDocTemplate):
    """Documento con plantillas de página (portada, interior, contraportada) e índice automático de capítulos."""

    def __init__(self, salida, titulo_corto: str, primera: str = "interior", version: str | None = None, **kw):
        super().__init__(salida, pagesize=letter, leftMargin=MARGEN, rightMargin=MARGEN, topMargin=1.9 * cm, bottomMargin=2.1 * cm, **kw)
        marco = Frame(MARGEN, 2.1 * cm, ANCHO_UTIL, letter[1] - 4.0 * cm, id="cuerpo", leftPadding=0, rightPadding=0)
        pie = _pie_de_pagina(titulo_corto, version)
        plantillas = [
            PageTemplate("interior", [marco], onPage=pie),
            # marco de la portada: entre el borde superior de la malla (~9,8 cm) y el logotipo (~3,6 cm del borde)
            PageTemplate("portada", [Frame(MARGEN, 9.8 * cm, ANCHO_UTIL, letter[1] - 13.4 * cm, id="portada")], onPage=_pagina_portada),
            PageTemplate("contraportada", [Frame(MARGEN, 2.1 * cm, ANCHO_UTIL, letter[1] - 4.0 * cm, id="contra")], onPage=_pagina_contraportada),
        ]
        self.addPageTemplates(sorted(plantillas, key=lambda t: t.id != primera))   # la primera página usa `primera`

    def afterFlowable(self, f):
        if isinstance(f, Paragraph) and f.style.name in ("seccion", "seccion_numerada"):
            texto = re.sub(r"<br\s*/?>", " ", f.text)
            texto = re.sub(r"<[^>]+>", "", texto).replace("&nbsp;", " ").replace("&amp;", "&")
            self.notify("TOCEntry", (0, " ".join(texto.split()), self.page))


def construir_pdf(piezas: list, titulo_corto: str, titulo_documento: str, portada: list | None = None, indice: bool = False,
                  contraportada: list | None = None, version: str | None = None, tras_indice: list | None = None) -> bytes:
    """Arma el PDF y devuelve sus bytes (para st.download_button, que necesita bytes y no un archivo).

    Publicaciones extensas: `portada` (piezas de portada_editorial) en página propia, `indice` de capítulos con su página
    (con `tras_indice` debajo, en la misma página) y `contraportada` (piezas de contraportada()). Las breves no los llevan: el documento empieza en el interior."""
    salida = io.BytesIO()
    doc = _Documento(salida, titulo_corto, primera="portada" if portada else "interior", version=version, title=titulo_documento, author="Belén Muñoz Garvizo", subject=MARCA, creator=MARCA)
    historia: list = []
    if portada:
        historia += portada + [NextPageTemplate("interior"), PageBreak()]
    if indice:
        historia += [Paragraph("Contenido", ESTILOS["indice_titulo"]), Spacer(1, 6), _Indice()] + (tras_indice or []) + [PageBreak()]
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
