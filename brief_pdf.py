"""PDF del FRI Daily Brief: español completo primero y versión en inglés al final (rediseño del 21-12-2026).

Orden: lo más importante, indicadores, agenda, noticias en español, inglés a dos columnas y notas. No calcula ni redacta nada:
recibe la edición validada (daily_brief.documento), los indicadores (market_data.calcular_resumen_mercado) y los eventos
(calendario_economico). Los avisos que antes se repetían en cada noticia son marcas († y ‡) explicadas una sola vez al final."""
from __future__ import annotations

import io

import pandas as pd
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, HRFlowable, KeepTogether, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

import daily_brief as db
import informe_base as ib

MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
DERECHOS = "© 2026 Belén Muñoz Garvizo. Todos los derechos reservados."
ETIQUETAS = {"IPSA (proxy ECH)": "ECH (ETF de acciones chilenas)", "TPM EEUU": "Fondos federales EE. UU.", "Bono UST 10 años": "Tesoro EE. UU. 10 años",
             "IPC (inflación anual)": "IPC, 12 meses", "Imacec": "Imacec, 12 meses", "Tasa de desempleo": "Desempleo (desestac.)",
             "Tasa de desempleo (sin ajuste)": "Desempleo"}
UNIDADES = {"USD/barril": "US$/barril"}
N_DESTACADAS = 3
OCUPACION_MINIMA = 0.25      # fracción de la última página


def _estilo(nombre: str, tam: float, interlineado: float, **kw) -> ParagraphStyle:
    base = {"fontName": "Helvetica", "textColor": ib._C["ink"]}
    return ParagraphStyle(nombre, fontSize=tam, leading=interlineado, **{**base, **kw})


E = {
    "titulo": _estilo("bp_titulo", 24, 29, fontName=ib.SERIF, spaceAfter=3),
    "fecha": _estilo("bp_fecha", 9, 12, textColor=ib._C["muted"]),
    "seccion": _estilo("bp_seccion", 14, 17, fontName=ib.SERIF, spaceBefore=9),
    "tema": _estilo("bp_tema", 7.8, 10, fontName="Helvetica-Bold", textColor=ib._C["naranja"], spaceBefore=5, spaceAfter=2),
    "destacada": _estilo("bp_destacada", 10.5, 14, fontName=ib.SERIF_BOLD),
    "titular": _estilo("bp_titular", 11, 13.5, fontName=ib.SERIF_BOLD, spaceAfter=2),
    "texto": _estilo("bp_texto", 9, 12.4, spaceAfter=2.5),
    "fuente": _estilo("bp_fuente", 7.5, 9.6, textColor=ib._C["muted"]),
    "agenda": _estilo("bp_agenda", 9, 12.4, spaceAfter=2),
    "titular_en": _estilo("bp_titular_en", 9.6, 11.6, fontName=ib.SERIF_BOLD, spaceAfter=1.5),
    "texto_en": _estilo("bp_texto_en", 8, 10.5, spaceAfter=2),
    "tema_en": _estilo("bp_tema_en", 7, 9, fontName="Helvetica-Bold", textColor=ib._C["naranja"], spaceBefore=3, spaceAfter=1.5),
}


def _medios(n: dict) -> list[dict]:
    """Una fuente por medio (la primera), en su orden."""
    vistos: dict = {}
    for f in n["fuentes"]:
        vistos.setdefault(f["medio"], f)
    return list(vistos.values())


def destacadas(noticias: list[dict], cuantas: int = N_DESTACADAS) -> list[dict]:
    """Regla fija, sin IA: las noticias que cuentan más medios distintos; en empate, el orden de la edición."""
    return sorted(noticias, key=lambda n: -len(_medios(n)))[:cuantas]


def _ordenadas(doc: dict) -> list[dict]:
    return [n for clave in db.CLAVES_SECCION for n in doc["noticias"] if n["seccion"] == clave]


def _marcas(n: dict) -> str:
    return (" †" if n["solo_titular"] else "") + (" ‡" if n.get("notas") else "")


def _fuentes(n: dict, fecha: str) -> str:
    partes = []
    for f in _medios(n):
        otra = "" if f["fecha"][:10] == fecha[:10] else f" ({db._fecha_dmy(f['fecha'])[:5]})"
        partes.append(f'<link href="{db._esc(f["enlace"])}" color="{ib.NARANJA}">{db._esc(f["medio"])}</link>{otra}')
    return " · ".join(partes)


def _fecha_dato(ind: dict) -> str:
    f = pd.Timestamp(ind["resultado"][2])
    return f"{MESES[f.month - 1]} {f.year}" if ind.get("cadencia") == "mensual" else f.strftime("%d-%m")


def _franja(indicadores: list[dict]) -> list:
    """Indicadores como cifras (las mismas de la web), cuatro por fila. Los que no tienen dato se nombran, no se estiman."""
    celdas, sin_dato = [], []
    for ind in indicadores:
        nombre = ETIQUETAS.get(ind["etiqueta"], ind["etiqueta"])
        if not ind["resultado"]:
            sin_dato.append(nombre)
            continue
        valor, cambio_pct, _f, cambio_abs = ind["resultado"]
        detalle = _fecha_dato(ind)
        if ind["badge_visible"]:
            delta, sufijo = (cambio_abs, " pp") if ind["unidad"] == "%" else (cambio_pct, " %")
            detalle = ("sin cambio" if ind["delta_sin_direccion"] else f"{ib.flecha(delta)} {ib.num(abs(delta), 2)}{sufijo}") + f" · {detalle}"
        celdas.append(ib.CifraDegradada(nombre, ib.num(valor, 2), UNIDADES.get(ind["unidad"], ind["unidad"]), detalle, tam=17))
    piezas: list = []
    if celdas:
        n = 5
        filas = [celdas[i:i + n] + [""] * (n - len(celdas[i:i + n])) for i in range(0, len(celdas), n)]
        t = Table(filas, colWidths=[ib.ANCHO_UTIL / n] * n)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                               ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                               ("LINEBELOW", (0, 0), (-1, -1), 0.4, ib._C["rule"])]))
        piezas.append(t)
    if sin_dato:
        piezas += [Spacer(1, 3), Paragraph("Sin dato en esta edición: " + "; ".join(db._esc(x) for x in sin_dato) + ".", E["fuente"])]
    return piezas


def _seccion(texto: str) -> list:
    t = Paragraph(texto, E["seccion"])
    r = HRFlowable(width="100%", thickness=0.9, color=ib._C["naranja"], spaceBefore=2, spaceAfter=5)
    t.keepWithNext = r.keepWithNext = 1
    return [CondPageBreak(2.6 * cm), t, r]


def _agenda(eventos: list) -> list:
    from calendario_economico import INDICADOR_POR_TIPO
    if not eventos:
        return [Paragraph("Sin publicaciones programadas en el calendario de FRI para los próximos 7 días.", E["agenda"])]
    salida = []
    for e in eventos:
        cuando = e.fecha_inicio.strftime("%d-%m")
        if e.fecha_fin != e.fecha_inicio:
            cuando += f" al {e.fecha_fin.strftime('%d-%m')}"
        cuando += f", {e.hora} h" if e.hora else ""
        salida.append(Paragraph(f"<b>{cuando}</b> · {db._esc(e.descripcion)} · {db._esc(INDICADOR_POR_TIPO[e.tipo]['organismo'])}"
                                + ("" if e.confirmado else " · fecha estimada, sin confirmar"), E["agenda"]))
    return salida


def _noticias_es(doc: dict, compacto: bool = False) -> list:
    piezas: list = []
    nombres = {k: es for k, es, _en in db.SECCIONES}
    anterior = None
    for n in _ordenadas(doc):
        bloque = []
        if n["seccion"] != anterior:
            bloque.append(Paragraph(nombres[n["seccion"]].upper(), E["tema"]))
            anterior = n["seccion"]
        bloque += [Paragraph(db._esc(n["titular"]) + _marcas(n), E["titular"]), Paragraph(db._esc(n["noticia"]), E["texto"])]
        piezas += [KeepTogether(bloque), KeepTogether(([] if n["analisis"] == db.SIN_ANALISIS else
                                                       [Paragraph(f"<b>Análisis.</b> {db._esc(n['analisis'])}", E["texto"])]) + [
                                                      Paragraph("Fuente: " + _fuentes(n, doc["fecha"]), E["fuente"])]), Spacer(1, 3 if compacto else 6)]
    return piezas or [Paragraph("No hubo noticias que superaran la validación hoy.", E["texto"])]


def _noticias_en(doc: dict, compacto: bool = False) -> list:
    """Dos noticias por fila, cada una con su tema (no depende del largo de la página)."""
    nombres = {k: en for k, _es, en in db.SECCIONES}
    celdas = [[Paragraph(nombres[n["seccion"]].upper(), E["tema_en"]), Paragraph(db._esc(n["en"]["titular"]) + _marcas(n), E["titular_en"]),
               Paragraph(db._esc(n["en"]["noticia"]), E["texto_en"]), Paragraph(f"<b>Analysis.</b> {db._esc(n['en']['analisis'])}", E["texto_en"])]
              for n in _ordenadas(doc) if n.get("en")]
    if not celdas:
        return []
    filas = [[celdas[i], "", celdas[i + 1] if i + 1 < len(celdas) else ""] for i in range(0, len(celdas), 2)]
    medio = 0.8 * cm
    col = (ib.ANCHO_UTIL - medio) / 2
    t = Table(filas, colWidths=[col, medio, col])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 1 if compacto else 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 1 if compacto else 5),
                           ("LINEBELOW", (0, 0), (-1, -2), 0.4, ib._C["rule"])]))
    return [t]


def _notas(doc: dict, tasas: bool) -> list:
    ns = doc["noticias"]
    t = []
    if any(n["solo_titular"] for n in ns):
        t.append("† Redactada solo a partir del titular de la fuente. / Written from the source headline only.")
    if any(n.get("notas") for n in ns):
        t.append("‡ Reúne titulares de distintos medios que FRI interpretó como un mismo hecho, sin leer las notas completas. / Groups headlines that "
                 "FRI read as the same event.")
    if any("news.google.com" in (f["enlace"] or "") for n in ns for f in n["fuentes"]):
        t.append("Algunos enlaces pasan por Google Noticias antes de llegar al medio.")
    sin_en = sum(1 for n in ns if not n.get("en"))
    if sin_en and any(n.get("en") for n in ns):
        t.append(f"Noticias sin versión en inglés: {sin_en}; su traducción no pasó el control de cifras. / Items withheld in English: {sin_en}.")
    t.append("«Lo más importante» reúne las noticias publicadas por más medios distintos.")
    if tasas:
        t.append("BCP − BCU aproxima la compensación por inflación e incluye primas de riesgo y liquidez; no es una inflación esperada pura.")
    if ns and all(n["analisis"] == db.SIN_ANALISIS for n in ns):
        t.append("Edición sin IA: son los titulares de las fuentes, sin análisis ni traducción. No es una recomendación de inversión.")
    else:
        t.append("Noticias seleccionadas y redactadas con IA (Gemini) desde titulares y descripciones públicas; FRI contrasta automáticamente sus cifras con "
                 "esas fuentes. No es una recomendación de inversión. / AI-written from public headlines; not investment advice.")
    return [KeepTogether([HRFlowable(width="100%", thickness=0.4, color=ib._C["rule"], spaceBefore=4, spaceAfter=4)]
                         + [Paragraph(" ".join(t), E["fuente"])])]


def generar(doc: dict, indicadores: list[dict], eventos: list, spread_2s10s: dict | None = None, bcp_bcu: dict | None = None) -> bytes:
    """`spread_2s10s`: renta_fija_ui.pendiente_2s10s; `bcp_bcu`: diferencial_bcp_bcu.ultimas_observaciones.

    Si la última página queda casi vacía, prueba con márgenes y separaciones un poco menores y se queda con esa versión solo si ahorra la página."""
    datos, paginas, ocupada = _armar(doc, indicadores, eventos, spread_2s10s, bcp_bcu)
    if paginas > 1 and ocupada < OCUPACION_MINIMA:
        otra, menos, _ = _armar(doc, indicadores, eventos, spread_2s10s, bcp_bcu, ajuste=0.45 * cm)
        if menos < paginas:
            return otra
    return datos


def _armar(doc, indicadores, eventos, spread_2s10s, bcp_bcu, ajuste: float = 0) -> tuple[bytes, int, float]:
    fecha = db._fecha_dmy(doc["fecha"])
    salida = io.BytesIO()
    m, pie, techo = ib.MARGEN, 1.9 * cm - ajuste / 3, 1.5 * cm - ajuste

    def pagina(canvas, d):
        ib.dibujar_rotulo_muestra(canvas)
        canvas.saveState()
        canvas.setStrokeColor(ib._C["rule"])
        canvas.setLineWidth(0.5)
        canvas.line(m, 1.45 * cm, letter[0] - m, 1.45 * cm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(ib._C["muted"])
        canvas.drawString(m, 1.08 * cm, f"FRI Daily Brief · {fecha} · {DERECHOS}")
        canvas.drawRightString(letter[0] - m, 1.08 * cm, f"Página {d.page}")
        canvas.restoreState()

    kw = dict(leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    d = BaseDocTemplate(salida, pagesize=letter, title=f"FRI Daily Brief {fecha}", author="Belén Muñoz Garvizo")
    d.addPageTemplates([PageTemplate("brief", [Frame(m, pie, ib.ANCHO_UTIL, letter[1] - pie - techo, id="cuerpo", **kw)], onPage=pagina)])

    corte = doc.get("corte_noticias")
    detalle = f"{fecha} · Noticias hasta las {pd.Timestamp(corte):%H:%M} del {pd.Timestamp(corte):%d-%m} (hora de Santiago)" if corte else fecha
    cuerpo = [ib.Logo(15), Spacer(1, 5), Paragraph("FRI Daily Brief", E["titulo"]), Paragraph(detalle, E["fecha"]),
              HRFlowable(width="100%", thickness=1.4, color=ib._C["naranja"], spaceBefore=5, spaceAfter=2)]
    tops = destacadas(_ordenadas(doc))
    if tops:
        cuerpo += _seccion("Lo más importante de hoy")
        filas = [[Paragraph(f'<font color="{ib.NARANJA}">{i}</font>', E["destacada"]), Paragraph(db._esc(n["titular"]), E["destacada"])] for i, n in enumerate(tops, 1)]
        t = Table(filas, colWidths=[0.7 * cm, ib.ANCHO_UTIL - 0.7 * cm])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        cuerpo.append(t)
    cuerpo += _seccion("Indicadores") + _franja(indicadores)
    tasas = []
    if spread_2s10s:
        tasas.append(f"Curva de EE. UU. (10 − 2 años): <b>{ib.num(spread_2s10s['spread'], 2, True)} pp</b> al {pd.Timestamp(spread_2s10s['fecha']):%d-%m}")
    if bcp_bcu:
        tasas.append(f"BCP − BCU a 10 años: <b>{ib.num(bcp_bcu['valor'], 2)} pp</b> al {pd.Timestamp(bcp_bcu['fecha']):%d-%m}")
    if tasas:
        cuerpo += [Spacer(1, 5), Paragraph(" · ".join(tasas), E["agenda"])]
    cuerpo += _seccion("Agenda de los próximos 7 días") + _agenda(eventos)
    cuerpo += _seccion("Noticias y análisis") + _noticias_es(doc, bool(ajuste))
    ingles = _noticias_en(doc, bool(ajuste))
    if ingles:
        cuerpo += _seccion("English version") + ingles
    cuerpo += _notas(doc, bool(bcp_bcu))
    fin = {}

    class _Fin(Spacer):
        """Marca invisible al final: guarda cuánto se ocupó de la última página."""
        def draw(self):
            fin["y"] = self.canv.absolutePosition(0, 0)[1]

    d.build(cuerpo + [_Fin(1, 0.1)])
    util = letter[1] - pie - techo
    return salida.getvalue(), d.page, (letter[1] - techo - fin.get("y", 0)) / util
