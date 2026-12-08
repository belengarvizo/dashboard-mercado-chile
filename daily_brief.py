"""FRI Daily Brief: noticias del día con su análisis, en español y luego en inglés profesional (publicación diaria).

FLUJO (scripts/generar_brief.py; las mismas dos llamadas diarias a Gemini de antes, sin costo nuevo)
    1. Titulares de la base `noticias` (motor existente, fuentes autorizadas), cada uno con un NÚMERO, su medio, fecha, enlace y,
       si el canal lo trae, la descripción pública del RSS.
    2. Llamada 1 (español): Gemini agrupa y redacta cada noticia (titular, síntesis, relevancia e implicancias) CITANDO los
       números de los titulares que la respaldan. Responde JSON.
    3. `validar_es`: descarta noticias sin respaldo, duplicadas o con cifras que no aparecen en sus fuentes ni en los
       indicadores entregados. Si una noticia solo tiene titulares (sin descripción), se rotula y se le agrega la advertencia.
    4. Llamada 2 (inglés): traducción completa de cada noticia. `validar_en` exige las MISMAS cifras en ambas versiones; si no
       coinciden, la versión en inglés se omite y se declara.
    5. Fuente, fecha y enlace salen de la base, nunca del modelo.
SIN glosarios, tablas de vocabulario ni ejercicios. La tabla de indicadores va al final del PDF (app/dashboard.py).
Las ediciones antiguas (formato inglés + <<<ES>>> + glosario) se siguen mostrando con su formato original."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

MARCA = "FRI-DAILY-BRIEF-1"

SECCIONES = (
    ("internacional", "Internacional y geopolítica", "International and geopolitical news"),
    ("chile", "Política chilena, legislación y políticas públicas", "Chilean politics, legislation and public policy"),
    ("economia", "Economía, finanzas y empresas", "Economy, finance and business"),
    ("mercados", "Mercados internacionales y nacionales", "International and domestic markets"),
    ("banca", "Banca, derivados y regulación", "Banking, derivatives and regulation"),
)
CLAVES_SECCION = tuple(s[0] for s in SECCIONES)
AVISO_SOLO_TITULAR = ("Información disponible: solo el titular de la fuente; el comentario se limita a lo que el titular permite "
                      "afirmar.")
AVISO_SOLO_TITULAR_EN = "Available information: only the source headline; the commentary is limited to what the headline supports."

PROMPT_ES = """Eres un analista económico que prepara el FRI Daily Brief para inversionistas en Chile.

Indicadores de mercado más recientes (datos observados):
{indicadores}

Publicaciones institucionales recientes registradas en FRI:
{institucional}

Titulares del día, numerados. Cada uno indica medio, fecha y, cuando existe, la descripción pública del RSS. «SOLO TITULAR»
significa que no hay más información que el titular:
{titulares}

Tarea: selecciona los acontecimientos con relevancia económica o financiera (también políticos, legislativos, geopolíticos,
tecnológicos, empresariales y comerciales cuando tengan consecuencias económicas). Prioriza relevancia, calidad, actualidad y
consecuencias económicas. No acumules titulares: agrupa en UNA noticia los titulares que cuentan el mismo hecho.

Responde SOLO un objeto JSON con esta forma exacta:
{{"noticias": [{{"seccion": "<una de: {secciones}>", "ids": [<números de los titulares que respaldan la noticia>],
  "titular": "<titular en español>", "noticia": "<síntesis del acontecimiento, 1–3 oraciones>",
  "analisis": "<relevancia económica y financiera y sus potenciales implicancias, 2–4 oraciones>"}}]}}

Reglas obligatorias:
- Escribe en español de Chile, profesional. Decimales con coma (1,5%).
- Usa SOLO hechos y cifras presentes en los titulares, descripciones o indicadores de arriba. No agregues cifras, fechas,
  nombres ni detalles que no estén ahí.
- Si los titulares de una noticia son todos «SOLO TITULAR», limita la síntesis a lo que dice el titular.
- Las implicancias van en lenguaje condicional y prudente («podría», «es posible que»). No afirmes causalidades no respaldadas
  ni hagas pronósticos de precios.
- La sección «banca» solo si hay hechos de banca, derivados o regulación ese día; no la rellenes.
- Entre 8 y 16 noticias en total. No repitas un mismo hecho en dos noticias."""

PROMPT_EN = """Translate each item of this Chilean financial news brief into natural, precise, professional financial English.

Rules:
- Keep EXACTLY the same facts, figures, dates, names, sources and degree of uncertainty. Do not add or remove information.
- Write numbers in English style (1.5%, 1,234.5) but keep every figure's value identical.
- Translate "titular", "noticia" and "analisis" fully. No glossary, no notes, no explanations.

Input (JSON):
{items}

Answer ONLY a JSON object: {{"items": [{{"i": <same index>, "titular": "...", "noticia": "...", "analisis": "..."}}]}}"""


@dataclass
class Noticia:
    seccion: str
    ids: list[int]
    titular: str
    noticia: str
    analisis: str
    solo_titular: bool
    fuentes: list[dict]           # [{medio, fecha (ISO), enlace, titulo_original}]
    en: dict | None = None        # {titular, noticia, analisis} validado
    nota_en: str = ""
    notas: list | None = None     # advertencias de verificación (agrupación no verificada, etc.)
    en_candidato: dict | None = None   # traducción rechazada por el control de cifras (solo auditoría; no se publica)


# ---------------------------------------------------------------------------- prompts
def numerar(titulares: list[dict]) -> list[dict]:
    """Agrega «n» (1..N) a cada titular. Cada titular trae fuente, titulo, link, fecha_publicacion, resumen, solo_titular."""
    return [{**t, "n": i} for i, t in enumerate(titulares, 1)]


def prompt_es(titulares: list[dict], indicadores: str, institucional: str = "") -> str:
    lineas = []
    for t in titulares:
        fecha = str(t["fecha_publicacion"])[:16]
        extra = f" — {t['resumen']}" if t.get("resumen") and not t.get("solo_titular") else " — SOLO TITULAR"
        lineas.append(f"[{t['n']}] ({t['fuente']}, {fecha}) {t['titulo']}{extra}")
    return PROMPT_ES.format(indicadores=indicadores or "(sin indicadores)", institucional=institucional or "(ninguna)",
                            titulares="\n".join(lineas) or "(sin titulares)", secciones=", ".join(CLAVES_SECCION))


def prompt_en(noticias: list[Noticia]) -> str:
    items = [{"i": i, "titular": n.titular, "noticia": n.noticia, "analisis": n.analisis} for i, n in enumerate(noticias)]
    return PROMPT_EN.format(items=json.dumps(items, ensure_ascii=False))


# ---------------------------------------------------------------------------- lectura y validación
def leer_json(texto: str) -> dict:
    """Objeto JSON de la respuesta del modelo (tolera bloques ```json)."""
    t = texto.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    inicio, fin = t.find("{"), t.rfind("}")
    if inicio < 0 or fin < 0:
        raise ValueError("la respuesta no trae un objeto JSON")
    return json.loads(t[inicio:fin + 1])


_NUM = re.compile(r"(?<![\w])[-−+]?\d[\d.,]*")


def cifras(texto: str, estilo: str = "es") -> list[float]:
    """Números de un texto como floats. estilo «es»: 1.234,5 · «en»: 1,234.5. Ignora años sueltos (1900–2100)."""
    salida = []
    for m in _NUM.findall(texto or ""):
        s = m.replace("−", "-").rstrip(".,")
        if not s or s in "+-":
            continue
        if estilo == "es":
            s = s.replace(".", "").replace(",", ".") if "," in s or re.fullmatch(r"[-+]?\d{1,3}(\.\d{3})+", s) else s
        else:
            s = s.replace(",", "")
        try:
            v = float(s)
        except ValueError:
            continue
        salida.append(round(abs(v), 4))
    return salida


# Escalas: una misma cifra puede escribirse «US$ 116 mil millones» (fuente), «116.000 millones» (redacción) o «US$116 billion»
# (inglés). Se normaliza cada número por la palabra de escala que lo sigue, para no confundir un cambio de escala con una
# cifra inventada. Revisión del 08-12-2026 (dos descartes del primer Brief con Gemini eran de este tipo).
_ESCALAS = (("mil millones", 1e9), ("miles de millones", 1e9), ("billones", 1e12), ("millones", 1e6), ("millón", 1e6),
            ("mil", 1e3), ("trillion", 1e12), ("billion", 1e9), ("million", 1e6), ("thousand", 1e3), ("bn", 1e9), ("mn", 1e6))
_NUM_ESCALA = re.compile(r"(?<![\w])([-−+]?\d[\d.,]*)\s*(" + "|".join(re.escape(e) for e, _ in _ESCALAS) + r")?\b", re.I)


def magnitudes(texto: str, estilo: str = "es") -> list[float]:
    """Números con su escala aplicada (116 mil millones → 1,16e11). Sin palabra de escala, el número tal cual."""
    salida = []
    for num, escala in _NUM_ESCALA.findall(texto or ""):
        v = cifras(num, estilo)
        if not v:
            continue
        factor = next((f for e, f in _ESCALAS if escala and e == escala.lower()), 1.0)
        salida.append(round(v[0] * factor, 4))
    return salida


def _disponibles(texto: str) -> set[float]:
    """Cifras que una redacción puede usar sin inventar: las del texto (en ambos estilos), sus magnitudes con escala y los
    reescalamientos habituales (a millones, miles de millones o mil; redondeo a 1–2 decimales)."""
    base = set(cifras(texto, "es")) | set(cifras(texto, "en"))
    mags = set(magnitudes(texto, "es")) | set(magnitudes(texto, "en"))
    extra = set()
    for m in mags | base:
        for div in (1e3, 1e6, 1e9):
            for dec in (0, 1, 2):
                extra.add(round(m / div, dec))
    return base | mags | extra


def _es_anio(v: float) -> bool:
    return v.is_integer() and 1900 <= v <= 2100


def validar_es(datos: dict, titulares: list[dict], indicadores: str, institucional: str = "") -> tuple[list[Noticia], list[dict]]:
    """Noticias válidas y lo descartado con su texto completo (auditoría). `institucional`: el mismo bloque de publicaciones
    institucionales que recibió el modelo (sus cifras también son fuente válida)."""
    por_n = {t["n"]: t for t in titulares}
    validas, descartes, usados = [], [], set()
    for k, d in enumerate(datos.get("noticias", [])):
        try:
            seccion, ids = d["seccion"], [int(x) for x in d["ids"]]
            titular, noticia, analisis = d["titular"].strip(), d["noticia"].strip(), d["analisis"].strip()
        except (KeyError, TypeError, ValueError, AttributeError):
            descartes.append({"motivo": f"#{k}: forma inválida", "noticia": d})
            continue
        if seccion not in CLAVES_SECCION:
            descartes.append({"motivo": f"#{k}: sección desconocida {seccion!r}", "noticia": d})
            continue
        ids = [i for i in dict.fromkeys(ids) if i in por_n]
        if not ids:
            descartes.append({"motivo": f"#{k}: sin titulares de respaldo válidos", "noticia": d})
            continue
        if set(ids) & usados:
            descartes.append({"motivo": f"#{k}: repite titulares ya usados ({sorted(set(ids) & usados)})", "noticia": d})
            continue
        base = " ".join(f"{por_n[i]['titulo']} {por_n[i].get('resumen') or ''}" for i in ids) + " " + indicadores + " " + institucional
        disponibles = _disponibles(base)
        redaccion = f"{titular} {noticia} {analisis}"
        sin_respaldo = [v for v in cifras(redaccion) if not _es_anio(v) and v not in disponibles
                        and not any(m in disponibles for m in magnitudes(redaccion) if abs(m) >= abs(v) and m != v and round(m / max(v, 1e-9)) in (1e3, 1e6, 1e9))]
        if sin_respaldo:
            descartes.append({"motivo": f"#{k}: cifras sin respaldo en sus fuentes {sin_respaldo}", "noticia": d})
            continue
        solo = all(por_n[i].get("solo_titular") or not por_n[i].get("resumen") for i in ids)
        fuentes = [{"medio": por_n[i]["fuente"], "fecha": str(por_n[i]["fecha_publicacion"])[:10], "enlace": por_n[i]["link"],
                    "titulo_original": por_n[i]["titulo"]} for i in ids]
        usados |= set(ids)
        validas.append(Noticia(seccion, ids, titular, noticia, analisis, solo, fuentes))
    return validas, descartes


def validar_en(datos: dict, noticias: list[Noticia]) -> list[str]:
    """Adjunta la versión en inglés a cada noticia si conserva exactamente sus cifras. Devuelve las observaciones."""
    obs = []
    por_i = {}
    for it in datos.get("items", []):
        try:
            por_i[int(it["i"])] = it
        except (KeyError, TypeError, ValueError):
            continue
    for i, n in enumerate(noticias):
        it = por_i.get(i)
        if not it or not all(isinstance(it.get(c), str) and it[c].strip() for c in ("titular", "noticia", "analisis")):
            n.nota_en = "English version not available for this item."
            obs.append(f"#{i}: sin traducción")
            continue
        es = sorted(magnitudes(f"{n.titular} {n.noticia} {n.analisis}", "es"))
        en = sorted(magnitudes(f"{it['titular']} {it['noticia']} {it['analisis']}", "en"))
        if es != en:
            n.nota_en = "English version withheld: its figures did not match the Spanish text."
            n.en_candidato = {c: it[c] for c in ("titular", "noticia", "analisis")}
            obs.append(f"#{i}: cifras distintas ES {es} / EN {en}")
            continue
        n.en = {c: it[c].strip() for c in ("titular", "noticia", "analisis")}
    return obs


# ---------------------------------------------------------------------------- respaldo sin IA
_PALABRAS_SECCION = (
    ("banca", ("cmf", "banco central", "banca", "bancos", "derivad", "basilea", "regulaci", "fed ", "federal reserve", "ecb",
               "bank of england", "supervis", "capital requirement", "basel")),
    ("chile", ("proyecto de ley", "congreso", "senado", "cámara", "gobierno", "ministro", "ministra", "hacienda", "presupuesto",
               "reforma", "dipres", "boric", "kast", "elecci")),
    ("mercados", ("bolsa", "ipsa", "dólar", "dolar", "s&p", "nasdaq", "wall street", "acciones", "stocks", "bond", "yields",
                  "treasur", "cobre", "copper", "oil", "petróleo", "markets")),
)
SIN_ANALISIS = "Sin análisis: la redacción con IA no estuvo disponible para esta edición."
SIN_ANALISIS_EN = "English version requires the AI step, which was not available for this edition."


_PALABRAS_ECONOMICAS = ("econom", "inflaci", "inflation", "tasa", "rate", "bank", "banco", "mercado", "market", "stock", "acciones",
                        "bolsa", "dólar", "dolar", "peso", "precio", "price", "cobre", "copper", "oil", "petróleo", "arancel",
                        "tariff", "trade", "comercio", "deuda", "debt", "bond", "bono", "fiscal", "presupuesto", "budget", "empleo",
                        "jobs", "desempleo", "pib", "gdp", "crecimiento", "growth", "inversi", "invest", "empresa", "company",
                        "earnings", "utilidad", "ventas", "sales", "minería", "mining", "energ", "tecnolog", "chip", "ai ",
                        "ia ", "hacienda", "fed", "ley", "regulaci", "sanction", "sancion", "export", "import", "imacec", "ipc")


def es_economica(titular: dict) -> bool:
    """Respaldo sin IA: solo titulares con señales económicas explícitas (sin modelo no se puede juzgar la relevancia de otro modo)."""
    texto = f" {titular['titulo']} {titular.get('resumen') or ''} ".lower()
    return titular.get("categoria") == "institucional" or any(p in texto for p in _PALABRAS_ECONOMICAS)


def seccion_por_palabras(titular: dict) -> str:
    texto = f" {titular['titulo']} {titular.get('resumen') or ''} ".lower()
    for clave, palabras in _PALABRAS_SECCION:
        if any(p in texto for p in palabras):
            return clave
    return "internacional" if titular.get("categoria") == "internacional" else "economia"


def sin_redaccion(titulares: list[dict], por_seccion: int = 4) -> list[Noticia]:
    """Respaldo cuando Gemini no está disponible: titulares y descripciones REALES, tal como los publica cada fuente, sin
    análisis ni traducción (lo declara). Prioriza los que traen descripción y los más recientes; sin duplicados por título."""
    vistos, cupo, salida = set(), {k: 0 for k in CLAVES_SECCION}, []
    orden = sorted(titulares, key=lambda t: (not t.get("resumen"), -pd_ts(t["fecha_publicacion"])))
    for t in orden:
        clave = re.sub(r"\W+", "", t["titulo"].lower())[:60]
        sec = seccion_por_palabras(t)
        if clave in vistos or cupo[sec] >= por_seccion or not es_economica(t):
            continue
        vistos.add(clave)
        cupo[sec] += 1
        solo = bool(t.get("solo_titular")) or not t.get("resumen")
        salida.append(Noticia(sec, [t["n"]], t["titulo"], t.get("resumen") or "(La fuente publica solo el titular.)", SIN_ANALISIS,
                              solo, [{"medio": t["fuente"], "fecha": str(t["fecha_publicacion"])[:10], "enlace": t["link"],
                                      "titulo_original": t["titulo"]}], None, SIN_ANALISIS_EN))
    return salida


def pd_ts(valor) -> float:
    import pandas as pd
    return pd.Timestamp(valor).timestamp()


# ---------------------------------------------------------------------------- revisión determinista (08-12-2026)
_TEMA_ECONOMIA = re.compile(r"(?i)\b(ipc|inflaci[oó]n|imacec|pib|desempleo|desocupaci[oó]n|empleo|laboral(?:es)?|avisos de trabajo|remuneraciones|salarios|exportaciones|importaciones|"
                            r"d[eé]ficit comercial|cpi|inflation|gdp|payrolls|jobs report)\b")
_TEMA_LEGISLATIVO = re.compile(r"(?i)\b(proyecto de ley|congreso|senado|c[aá]mara de diputados|indicaciones|tramitaci[oó]n|cfa)\b")
_SENSIBLE = re.compile(r"(?i)\b(muere|muri[oó]|fallec\w*|dies|died|death|renuncia\w*|resign\w*|quiebra|bankrupt\w*|arrest\w*|"
                       r"detenid\w*|ataque|attack\w*|impeach\w*|acusaci[oó]n constitucional|default)\b")


def revisar(noticias: list[Noticia], titulares: list[dict]) -> tuple[list[Noticia], list[dict]]:
    """Reglas que no dependen de cifras:
    - TEMA: una noticia de indicadores económicos (IPC, Imacec, empleo, comercio exterior…) va en «economía», salvo que sea
      sobre su tramitación legislativa.
    - SENSIBLES (muertes, renuncias, quiebras, detenciones, ataques, impagos): con solo titulares, exigen al menos DOS medios
      distintos; si no, se descartan (quedan en el registro).
    - AGRUPACIÓN: si una noticia reúne varios titulares sin descripción, se advierte que la identidad del hecho se infirió de
      los titulares (p. ej., «MK4» y «proyecto de la casa propia»)."""
    por_n = {t["n"]: t for t in titulares}
    salida, descartes = [], []
    for n in noticias:
        texto_fuentes = " ".join(por_n[i]["titulo"] for i in n.ids if i in por_n)
        redaccion = f"{n.titular} {n.noticia}"
        n.notas = list(n.notas or [])
        if n.seccion == "chile" and _TEMA_ECONOMIA.search(redaccion) and not _TEMA_LEGISLATIVO.search(redaccion):
            n.seccion = "economia"
        medios = {f["medio"] for f in n.fuentes}
        if _SENSIBLE.search(redaccion + " " + texto_fuentes) and n.solo_titular and len(medios) < 2:
            descartes.append({"motivo": f"afirmación sensible con un solo medio y solo titular ({', '.join(sorted(medios))})",
                              "noticia": {"titular": n.titular, "noticia": n.noticia, "ids": n.ids}})
            continue
        if len(n.ids) > 1 and n.solo_titular:
            n.notas.append("Agrupación de titulares de distintos medios: la identidad del hecho se infirió de los titulares, sin el "
                           "texto de las notas.")
        salida.append(n)
    return salida, descartes


def tipo_enlace(url: str) -> str:
    return "vía Google Noticias (redirección)" if "news.google.com" in (url or "") else "enlace directo"


# ---------------------------------------------------------------------------- empaquetado
def documento(noticias: list[Noticia], fecha: str, descartes: list, obs_en: list[str], modelo: str,
              generado_en: str | None = None, corte_noticias: str | None = None) -> dict:
    """`generado_en` y `corte_noticias` (hora de Santiago, ISO): el PDF distingue la hora de generación, el corte de las noticias
    y si la edición es efectivamente preapertura (generada antes de las 09:30)."""
    edicion = None
    if generado_en:
        hh = generado_en[11:16]
        edicion = "preapertura" if hh and hh < "09:30" else "posterior a la apertura bursátil"
    return {"marca": MARCA, "fecha": fecha, "modelo": modelo, "generado_en": generado_en, "corte_noticias": corte_noticias,
            "edicion": edicion,
            "noticias": [n.__dict__ for n in noticias], "descartes": descartes, "observaciones_traduccion": obs_en}


def es_documento(texto) -> bool:
    return isinstance(texto, str) and texto.lstrip().startswith("{") and MARCA in texto[:200]


def cargar(texto: str) -> dict:
    return json.loads(texto)


def a_markdown(doc: dict) -> str:
    """Versión web (columna `contenido`): cada noticia en español y luego en inglés, con su fuente."""
    nombres = {k: (es, en) for k, es, en in SECCIONES}
    lineas = []
    for clave in CLAVES_SECCION:
        items = [n for n in doc["noticias"] if n["seccion"] == clave]
        if not items:
            continue
        es, en = nombres[clave]
        lineas.append(f"## {es} · {en}")
        for n in items:
            lineas.append(f"### {n['titular']}")
            lineas.append(n["noticia"])
            lineas.append(f"*Análisis.* {n['analisis']}")
            if n["solo_titular"]:
                lineas.append(f"*{AVISO_SOLO_TITULAR}*")
            if n.get("en"):
                lineas.append(f"**{n['en']['titular']}**")
                lineas.append(n["en"]["noticia"])
                lineas.append(f"*Analysis.* {n['en']['analisis']}")
                if n["solo_titular"]:
                    lineas.append(f"*{AVISO_SOLO_TITULAR_EN}*")
            elif n.get("nota_en"):
                lineas.append(f"*{n['nota_en']}*")
            lineas.append("Fuente / Source: " + "; ".join(f"[{f['medio']}, {f['fecha']}]({f['enlace']})" for f in n["fuentes"]))
            lineas.append("")
    return "\n".join(lineas).strip()


# ---------------------------------------------------------------------------- PDF
def _esc(texto: str) -> str:
    return (texto or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fecha_dmy(iso: str) -> str:
    try:
        a, m, d = iso[:10].split("-")
        return f"{d}-{m}-{a}"
    except ValueError:
        return iso


def piezas_pdf(doc: dict, agregar_titulo_seccion, estilo_titular, estilo_texto, estilo_nota) -> list:
    """Flowables de las noticias, por sección: español, luego inglés, luego fuente con enlace. Usa los estilos del Brief."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, Spacer

    import informe_base as ib
    estilo_en = ParagraphStyle("brief_en", parent=estilo_texto, textColor=ib._C["muted"])
    estilo_en_tit = ParagraphStyle("brief_en_tit", parent=estilo_titular, textColor=ib._C["muted"], spaceBefore=3)
    piezas: list = []
    nombres = {k: (es, en) for k, es, en in SECCIONES}
    for clave in CLAVES_SECCION:
        items = [n for n in doc["noticias"] if n["seccion"] == clave]
        if not items:
            continue
        es, en = nombres[clave]
        antes = len(piezas)
        agregar_titulo_seccion(piezas, f"{es} · {en}")
        encabezado = [f for f in piezas[antes:] if isinstance(f, (Paragraph, HRFlowable))]   # título y regla (no el salto)
        del piezas[antes + len(piezas[antes:]) - len(encabezado):]
        for k, n in enumerate(items):
            bloque = [Paragraph(_esc(n["titular"]), estilo_titular), Paragraph(_esc(n["noticia"]), estilo_texto),
                      Paragraph(f"<b>Análisis.</b> {_esc(n['analisis'])}", estilo_texto)]
            if n["solo_titular"]:
                bloque.append(Paragraph(AVISO_SOLO_TITULAR, estilo_nota))
            for nota in n.get("notas") or []:
                bloque.append(Paragraph(_esc(nota), estilo_nota))
            if n.get("en"):
                bloque += [Paragraph(_esc(n["en"]["titular"]), estilo_en_tit), Paragraph(_esc(n["en"]["noticia"]), estilo_en),
                           Paragraph(f"<b>Analysis.</b> {_esc(n['en']['analisis'])}", estilo_en)]
                if n["solo_titular"]:
                    bloque.append(Paragraph(AVISO_SOLO_TITULAR_EN, estilo_nota))
            elif n.get("nota_en"):
                bloque.append(Paragraph(_esc(n["nota_en"]), estilo_nota))
            fuentes = "; ".join(f'{_esc(f["medio"])}, {_fecha_dmy(f["fecha"])} — <link href="{_esc(f["enlace"])}" color="{ib.NARANJA}">'
                                f'{tipo_enlace(f["enlace"])}</link>' for f in n["fuentes"])
            bloque.append(Paragraph(f"Fuente / Source: {fuentes}", estilo_nota))
            bloque.append(HRFlowable(width="100%", thickness=0.3, color=ib._C["rule"], spaceBefore=2, spaceAfter=6))
            # cada noticia (español, inglés y fuente) queda junta; el título de la sección, junto a su primera noticia
            if k == 0:
                piezas.append(KeepTogether(encabezado + bloque))   # el título nunca queda solo al pie de la página
            else:
                piezas.append(KeepTogether(bloque))
        piezas.append(Spacer(1, 4))
    if not piezas:
        piezas.append(Paragraph("No hubo noticias que superaran la validación hoy. · No news items passed validation today.", estilo_nota))
    return piezas
