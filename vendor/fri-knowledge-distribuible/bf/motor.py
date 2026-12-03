"""Motor de recuperación KB-4: mejoras léxicas incrementales sobre FTS5/BM25.

Las mejoras se activan por letra, para medirlas por separado sobre el mismo índice:

- ``A`` normalización lingüística: palabras vacías ES/EN ampliadas que NO eliminan
  negaciones ni términos normativos (se conservan como frase con la palabra
  siguiente); raíces morfológicas como prefijo; glosario bilingüe KB-4; siglas;
  identificadores normativos completos como frase («21-8» → "21 8"); letras griegas.
- ``B`` relevancia documental: pesos por columna (encabezado, contexto de páginas
  vecinas, metadatos) y reordenamiento por cobertura de conceptos ponderada por IDF,
  que reduce el peso de un término aislado; penalización de páginas de referencias,
  índice o actividades (menciones no sustantivas).
- ``C`` vigencia normativa: si la consulta pide la regulación actual, los borradores
  pierden prioridad (no se ocultan); si pide comparar, no se penaliza nada.
- ``D`` evidencia múltiple: tras los primeros resultados se inserta su página
  contigua cuando cubre los mismos conceptos (respuestas repartidas en láminas
  consecutivas). La primera versión (diversidad por conceptos nuevos) se descartó
  en la calibración porque empeoraba la evidencia múltiple.

Sin letras, reproduce la consulta y los pesos de KB-3 (línea base).
Ninguna mejora usa el puntaje BM25 como señal de confianza: las señales de
cobertura y suficiencia se derivan de los conceptos de la consulta.
"""
from __future__ import annotations

import bisect
import math
import re
import unicodedata
from dataclasses import dataclass, field

from . import config
from .catalogo import cargar_json

# Pesos de columna: (doc_id, pagina, titulo, encabezado, texto, contexto, metadatos)
PESOS_KB3 = (0.0, 0.0, 0.3, 0.0, 1.0, 0.0, 0.0)
PESOS_B = (0.0, 0.0, 0.5, 1.5, 1.0, 0.2, 0.3)

# ------------------------------------------------------------------ A: normalización
STOP_KB3 = set("""
a al algo ante como con cual cuales cuando de del desde donde e el ella ellos en entre es esa ese eso
esta este esto estos fue ha hay la las le lo los mas me mi muy no o para pero por que qué se sea ser si
sin sobre son su sus tal te un una uno unos y ya cómo cuál cuáles dónde según explica explicar define
definir describe qué significa ejemplo
the of and or to in on for with by is are be as at an a what which how does do why when from that this
these those it its into explain define describe
""".split())
# Palabras de enunciado sin contenido financiero. NO incluye negaciones (no, sin, not,
# without, ni, nunca, excepto, salvo, sino) ni términos normativos o económicos
# (debe, deberá, mínimo, máximo, vigente, prohibido, obligatorio, cambio, tipo, tasa).
STOP_A = STOP_KB3 - {"no", "sin"} | set("""
 pueden podría tiene tienen tener existe hace hacen haga afectan resulta 
cumple cumplen da dan dar sirve sirven usa usan utiliza utilizan
diferencia diferencian diferenciar distinguir distinción relaciona
relacionan relacionar compara comparar comparan forma manera modo caso casos qué quién quiénes cuánto
cuánta cuántos mediante través partir respecto cada otra otro otras otros mismo misma algún alguna
aquí allí entonces cuyo cuya así también solo sólo ser estar está están era fueron sido según
como cómo cuál dónde cuándo porque hay
 differences relate related distinguish compare comparison
can could would should may might used using use way ways case cases there their them they these
under about also only other same each such than then very well whether
""".split())
NEGACIONES = {"no", "sin", "not", "without", "ni", "nunca", "excepto", "salvo", "sino", "never", "except"}
# Sin tildes: se comparan con palabras ya normalizadas (los sufijos con tilde nunca
# coincidían; corregido en la ronda 3 de calibración).
SUFIJOS_ES = ("aciones", "iciones", "idades", "amente", "imientos", "imiento", "acion", "icion", "ciones",
              "cion", "idad", "mente", "ados", "adas", "idos", "idas", "ivos", "ivas", "ado", "ada", "ido", "ida",
              "ivo", "iva", "es", "os", "as", "ar", "er", "ir", "o", "a", "s")
SUFIJOS_EN = ("ations", "ation", "ities", "ity", "ness", "ings", "ing", "ments", "ment", "ies", "ed", "es", "ly", "s")
GRIEGAS = {"alfa": "α", "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "theta": "θ",
           "lambda": "λ", "mu": "μ", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "omega": "ω", "nu": "ν"}
CONSUMIR_FRASES = False    # True: una frase del glosario absorbe sus palabras (ronda 1)
GLOSARIO_POR_RAIZ = False  # evaluado en la ronda 3: sin efecto medible; desactivado
RE_IDENTIFICADOR = re.compile(r"(?<![\w-])(\d{1,3})\s*-\s*(\d{1,3}|[a-z])(?![\w-])")

# ------------------------------------------------------------------ C: intención normativa
RE_VIGENTE = re.compile(r"\b(vigente|vigentes|actual|actualmente|hoy|en vigor|norma(tiva)? (vigente|actual)|"
                        r"conforme a la norma|seg[uú]n la (norma|normativa)|currently|current regulation|in force)\b")
RE_COMPARA = re.compile(r"\b(borrador|consulta p[uú]blica|compar\w*|diferenci\w*|cambi[oó]|cambios|versi[oó]n anterior|"
                        r"hist[oó]ric\w*|evoluci[oó]n|draft|compare|changed)\b")
FACTOR_BORRADOR = 0.5

# ------------------------------------------------------------------ B / D: reordenamiento
FACTOR_TIPO = {"referencias": 0.35, "indice": 0.4, "actividades": 0.4, "contenido": 1.0}
CANDIDATOS = 150
GAMMA_COBERTURA = 1.5
PISO_COBERTURA = 0.2
ANCLAS_D = 3            # solo los tres primeros resultados atraen a su página vecina
COBERTURA_VECINA = 0.7  # la vecina debe cubrir al menos el 70 % de los conceptos de la anclada


def sin_tildes(t: str) -> str:
    t = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", t).lower())
    return _RE_COMBINANTES.sub("", t)


_RE_COMBINANTES = re.compile("[̀-ͯ᪰-᫿᷀-᷿⃐-⃿︠-︯]")
_RE_PALABRAS = re.compile(r"[^\W_]+")


def norm_texto(t: str) -> str:
    return " ".join(_RE_PALABRAS.findall(sin_tildes(t)))


_CACHE_NORM: dict[tuple, str] = {}


def _norm_pagina(f: dict) -> str:
    """Texto normalizado de una página (encabezado + texto), en caché: no cambia entre consultas."""
    if f.get("normalizado"):
        return f["normalizado"]
    clave = (f["doc_id"], f["pagina"], len(f["busqueda"]), f["encabezado"])
    if clave not in _CACHE_NORM:
        _CACHE_NORM[clave] = norm_texto(f["encabezado"] + " " + f["busqueda"])
    return _CACHE_NORM[clave]


@dataclass
class Concepto:
    nombre: str
    frases: list[str] = field(default_factory=list)    # coincidencia exacta (FTS: "frase")
    prefijos: list[str] = field(default_factory=list)  # raíz morfológica (FTS: "raiz"*)
    peso: float = 1.0
    opcional: bool = False                              # no cuenta para la cobertura


@dataclass
class Analisis:
    conceptos: list[Concepto]
    intencion: str | None   # "vigente" | "comparacion" | None
    negaciones: list[str]
    identificadores: list[str]

    def match(self) -> str:
        piezas, vistos = [], set()
        for c in self.conceptos:
            for f in c.frases:
                q = '"' + f.replace('"', "") + '"'
                if q not in vistos:
                    vistos.add(q)
                    piezas.append(q)
            for p in c.prefijos:
                q = '"' + p.replace('"', "") + '"*'
                if q not in vistos:
                    vistos.add(q)
                    piezas.append(q)
        return " OR ".join(piezas)


_GLOSARIOS: dict = {}


def glosario(nombre: str) -> list[tuple[str, list[str]]]:
    ruta = config.RAIZ_REPO / "catalogo" / nombre
    if nombre not in _GLOSARIOS:
        if not ruta.exists():
            _GLOSARIOS[nombre] = []
        else:
            d = cargar_json(ruta)
            ent = [(norm_texto(e["es"]), [norm_texto(x) for x in e["en"]]) for e in d["entradas"]]
            # Frases más largas primero: «mínimos cuadrados ordinarios» antes que «mínimos cuadrados».
            _GLOSARIOS[nombre] = sorted(ent, key=lambda x: -len(x[0].split()))
    return _GLOSARIOS[nombre]


def glosario_por_raiz() -> dict[str, list]:
    if "_raiz" not in _GLOSARIOS:
        idx: dict[str, list] = {}
        for clave, trad in glosario("glosario_kb4.json"):
            if " " not in clave and (r := raiz(clave)):
                idx.setdefault(r, []).append((clave, trad))
        _GLOSARIOS["_raiz"] = idx
    return _GLOSARIOS["_raiz"]


def raiz(palabra: str) -> str | None:
    if len(palabra) < 6 or palabra.isdigit():
        return None
    for suf in SUFIJOS_ES + SUFIJOS_EN:
        if palabra.endswith(suf) and len(palabra) - len(suf) >= 5:
            return palabra[: len(palabra) - len(suf)]
    return None


def analizar(consulta: str, opciones: frozenset, expandir: bool = True) -> Analisis:
    plano = sin_tildes(consulta)
    texto = norm_texto(consulta)
    A = "A" in opciones
    intencion = None
    if "C" in opciones:
        compara = bool(RE_COMPARA.search(plano))
        vigente = bool(RE_VIGENTE.search(plano))
        intencion = "comparacion" if compara else "vigente" if vigente else None
    if not A:
        # Línea base KB-3: un concepto por término; glosario KB-1 añadido como conceptos extra.
        tokens = []
        for tok in re.findall(r"[^\W_]+(?:[-'][^\W_]+)*", sin_tildes(unicodedata.normalize("NFKC", consulta))):
            if tok not in {sin_tildes(w) for w in STOP_KB3} and (len(tok) > 1 or tok.isdigit()):
                tokens.extend(p for p in re.split(r"[-']", tok) if p)
        conceptos = [Concepto(t, [t]) for t in dict.fromkeys(tokens)]
        if expandir:
            # Igual que KB-3: el glosario se compara con la consulta sin tildes pero con su
            # puntuación original (p. ej. «impulso-respuesta» no coincide con «impulso respuesta»).
            base = sin_tildes(unicodedata.normalize("NFKC", consulta))
            for e in cargar_json(config.GLOSARIO)["entradas"] if config.GLOSARIO.exists() else []:
                if re.search(rf"(?<!\w){re.escape(sin_tildes(e['es']))}(?!\w)", base):
                    conceptos += [Concepto(sin_tildes(t), [sin_tildes(t)]) for t in e["en"]]
        return Analisis(conceptos, intencion, [], [])

    stop = {sin_tildes(w) for w in STOP_A}
    conceptos: list[Concepto] = []
    identificadores = []
    # Identificadores normativos completos: «12-X», «21-8», «SR 26-2» → frase de tokens adyacentes.
    for m in RE_IDENTIFICADOR.finditer(plano):
        frase = f"{m.group(1)} {m.group(2)}"
        identificadores.append(f"{m.group(1)}-{m.group(2)}")
        conceptos.append(Concepto(f"{m.group(1)}-{m.group(2)}", [frase], peso=2.0))
    resto = RE_IDENTIFICADOR.sub(" ", plano)
    palabras = re.findall(r"[^\W_]+", resto)
    usadas = [False] * len(palabras)
    # Glosario y siglas: la frase española (o la sigla) se vuelve UN concepto con sus traducciones.
    if expandir:
        unido = " ".join(palabras)
        for clave, trad in glosario("glosario_kb4.json"):
            for m in re.finditer(rf"(?<!\w){re.escape(clave)}(?!\w)", unido):
                ini = len(unido[: m.start()].split())
                fin = ini + len(clave.split())
                if any(usadas[ini:fin]):
                    continue
                # Una frase de una sola palabra la consume; en las de varias, cada
                # palabra sigue siendo un concepto propio (evidencia parcial, KB-4 r2).
                if fin - ini == 1 or CONSUMIR_FRASES:
                    for i in range(ini, fin):
                        usadas[i] = True
                frases = [clave] + trad
                prefs = [r for r in (raiz(clave),) if r and " " not in clave]
                conceptos.append(Concepto(clave, list(dict.fromkeys(frases)), prefs))
    negaciones = []
    for i, w in enumerate(palabras):
        if usadas[i]:
            continue
        if w in NEGACIONES:
            # La negación no se descarta: se conserva unida a la palabra siguiente.
            sig = next((palabras[j] for j in range(i + 1, len(palabras)) if palabras[j] not in stop), None)
            if sig:
                negaciones.append(f"{w} {sig}")
                conceptos.append(Concepto(f"{w} {sig}", [f"{w} {sig}"], opcional=True, peso=0.5))
            continue
        if w in stop or (len(w) < 2 and not w.isdigit()):
            continue
        frases = [w]
        # Glosario por raíz: «valoriza» usa las traducciones de «valorización».
        if expandir and GLOSARIO_POR_RAIZ:
            rw = raiz(w)
            for clave, trad in glosario_por_raiz().get(rw, []) if rw else []:
                frases += trad
        if w in GRIEGAS:
            frases.append(GRIEGAS[w])
        prefs = [r for r in (raiz(w),) if r]
        conceptos.append(Concepto(w, frases, prefs))
    # Fusiona conceptos repetidos.
    unicos: dict[str, Concepto] = {}
    for c in conceptos:
        if c.nombre in unicos:
            unicos[c.nombre].frases = list(dict.fromkeys(unicos[c.nombre].frases + c.frases))
        else:
            unicos[c.nombre] = c
    return Analisis(list(unicos.values()), intencion, negaciones, identificadores)


_CACHE_PALABRAS: dict[str, tuple] = {}


def _palabras(txt: str) -> tuple[set, list, str]:
    if txt not in _CACHE_PALABRAS:
        if len(_CACHE_PALABRAS) > 20000:
            _CACHE_PALABRAS.clear()
        w = txt.split()
        _CACHE_PALABRAS[txt] = (set(w), sorted(set(w)), f" {txt} ")
    return _CACHE_PALABRAS[txt]


def coincide(c: Concepto, txt: str) -> bool:
    """¿Aparece el concepto en el texto normalizado? Equivale a _patron(c).search(txt)."""
    conjunto, ordenadas, rodeado = _palabras(txt)
    for f in c.frases:
        if (" " in f and f" {f} " in rodeado) or f in conjunto:
            return True
    for pre in c.prefijos:
        i = bisect.bisect_left(ordenadas, pre)
        if i < len(ordenadas) and ordenadas[i].startswith(pre):
            return True
    return False


def _patron(c: Concepto) -> re.Pattern:
    partes = [rf"(?<!\w){re.escape(f)}(?!\w)" for f in c.frases] + [rf"(?<!\w){re.escape(p)}\w*" for p in c.prefijos]
    return re.compile("|".join(partes))


def _fts_concepto(c: Concepto) -> str:
    return Analisis([c], None, [], []).match()


def buscar_paginas(con, analisis: Analisis, opciones: frozenset, k: int, pesos=None,
                   solo_docs: list[str] | None = None) -> tuple[list[dict], dict]:
    """Devuelve candidatos ordenados (dicts con doc_id, pagina, puntaje, ...) y señales."""
    match = analisis.match()
    if not match:
        return [], {"match": "", "conceptos": []}
    B, C, D = "B" in opciones, "C" in opciones, "D" in opciones
    columnas = [d[0] for d in con.execute("SELECT * FROM fts LIMIT 0").description]
    esquema_kb4 = "encabezado" in columnas
    if B and not esquema_kb4:
        raise ValueError("la mejora B requiere un índice con esquema kb4 (encabezado, contexto, metadatos)")
    limite = max(CANDIDATOS, k * 20) if (B or C or D) else k * 20
    if esquema_kb4:
        pesos = pesos or (PESOS_B if B else PESOS_KB3)
        if not B:
            match = "{titulo texto} : (" + match + ")"
        sql = (f"SELECT f.doc_id, f.pagina, bm25(fts, {', '.join(map(str, pesos))}) AS s, "
               "snippet(fts, 4, '«', '»', '…', 28) AS ext, p.etiqueta, p.busqueda, m.encabezado, m.tipo, m.normalizado "
               "FROM fts f JOIN paginas_texto p ON p.doc_id = f.doc_id AND p.pagina = f.pagina "
               "JOIN paginas_meta m ON m.doc_id = f.doc_id AND m.pagina = f.pagina "
               "WHERE fts MATCH ? ORDER BY s LIMIT ?")
    else:
        # Índice con el esquema de KB-3: SQL idéntico al de KB-3 (sin encabezado ni tipo).
        # La tabla auxiliar paginas_meta (si existe) no es FTS: no altera BM25.
        tiene_meta = con.execute("SELECT count(*) FROM sqlite_master WHERE name = 'paginas_meta'").fetchone()[0]
        sql = ("SELECT f.doc_id, f.pagina, bm25(fts, 0, 0, 0.3, 1.0) AS s, "
               "snippet(fts, 3, '«', '»', '…', 28) AS ext, p.etiqueta, p.busqueda, '' AS encabezado, "
               "'contenido' AS tipo, " + ("m.normalizado" if tiene_meta else "NULL") + " AS normalizado "
               "FROM fts f JOIN paginas_texto p ON p.doc_id = f.doc_id AND p.pagina = f.pagina "
               + ("JOIN paginas_meta m ON m.doc_id = f.doc_id AND m.pagina = f.pagina " if tiene_meta else "")
               + "WHERE fts MATCH ? ORDER BY s LIMIT ?")
    params: list = [match]
    if solo_docs is not None:  # filtro de categorías ANTES del límite de candidatos
        sql = sql.replace("WHERE fts MATCH ?", f"WHERE fts MATCH ? AND f.doc_id IN ({','.join('?' * len(solo_docs))})")
        params += solo_docs
    filas = [dict(r) for r in con.execute(sql, (*params, limite))]
    for f in filas:
        f["puntaje"] = -f["s"]
    if not opciones:
        # Línea base KB-3: sin conceptos, cobertura ni señales (KB-3 no las tenía).
        return filas, {"match": match}
    conceptos = [c for c in analisis.conceptos if not c.opcional]
    n_total = con.execute("SELECT count(*) FROM fts").fetchone()[0] or 1
    idf = {}
    for c in conceptos:
        df = con.execute("SELECT count(*) FROM fts WHERE fts MATCH ?", (_fts_concepto(c),)).fetchone()[0]
        idf[c.nombre] = c.peso * math.log(1 + n_total / (1 + df))
    peso_total = sum(idf.values()) or 1.0
    for f in filas:
        txt = _norm_pagina(f)
        f["conceptos"] = {c.nombre for c in conceptos if coincide(c, txt)}
        f["cobertura"] = sum(idf[n] for n in f["conceptos"]) / peso_total
        if B:
            factor = (PISO_COBERTURA + (1 - PISO_COBERTURA) * f["cobertura"]) ** GAMMA_COBERTURA
            factor *= FACTOR_TIPO.get(f["tipo"], 1.0)
            f["puntaje"] *= factor
    if C and analisis.intencion == "vigente":
        borradores = _borradores()
        for f in filas:
            if f["doc_id"] in borradores:
                f["puntaje"] *= FACTOR_BORRADOR
    filas.sort(key=lambda f: -f["puntaje"])
    if D and filas:
        filas = _diversificar(filas, k)
    sen = senales(filas[:5], conceptos, idf, analisis)
    return filas, {"match": match, **sen}


_BORRADORES: set | None = None


def _borradores() -> set:
    global _BORRADORES
    if _BORRADORES is None:
        from .catalogo import cargar
        _BORRADORES = {d.id for d in cargar() if d.datos.get("version_documento") == "borrador_consulta_publica"}
    return _BORRADORES


def _diversificar(filas: list[dict], k: int) -> list[dict]:
    """Evidencia complementaria por contigüidad (KB-4 r2).

    Las respuestas repartidas suelen continuar en la página siguiente o anterior del
    mismo documento (una línea de defensa por lámina, una prueba por diapositiva).
    Tras cada uno de los primeros ``ANCLAS_D`` resultados se inserta su página vecina
    si está entre los candidatos y cubre al menos ``COBERTURA_VECINA`` de los
    conceptos de la anclada. Las páginas casi duplicadas de otro documento no se
    tocan (p. ej. borrador y norma definitiva con el mismo texto).
    """
    por_clave = {(f["doc_id"], f["pagina"]): f for f in filas}
    salida: list[dict] = []
    usados: set = set()
    for n, f in enumerate(filas):
        if (f["doc_id"], f["pagina"]) in usados:
            continue
        salida.append(f)
        usados.add((f["doc_id"], f["pagina"]))
        if n < ANCLAS_D:
            vecinas = [por_clave.get((f["doc_id"], f["pagina"] + d)) for d in (1, -1)]
            vecinas = [v for v in vecinas if v is not None and (v["doc_id"], v["pagina"]) not in usados
                       and v["cobertura"] >= COBERTURA_VECINA * f["cobertura"]]
            if vecinas:
                v = max(vecinas, key=lambda x: x["puntaje"])
                salida.append(v)
                usados.add((v["doc_id"], v["pagina"]))
    return salida


def senales(top: list[dict], conceptos: list[Concepto], idf: dict, analisis: Analisis) -> dict:
    """Señales de cobertura y suficiencia (no usan el puntaje BM25)."""
    peso_total = sum(idf.values()) or 1.0
    union = set().union(*(f["conceptos"] for f in top)) if top else set()
    mejor = max((f["cobertura"] for f in top), default=0.0)
    faltan = [c.nombre for c in conceptos if c.nombre not in union]
    # Conceptos raros (IDF alto) sin evidencia pesan más que palabras frecuentes.
    faltan_pesados = [n for n in faltan if idf.get(n, 0) >= 0.5 * max(idf.values() or [0])]
    ids_sin = [i for i in analisis.identificadores if i not in union]
    if mejor >= 0.75 and not faltan_pesados and not ids_sin:
        nivel = "alta"
    elif mejor >= 0.5 and len(faltan_pesados) <= 1:
        nivel = "media"
    else:
        nivel = "baja"
    return {"conceptos": [c.nombre for c in conceptos], "cobertura_mejor_pagina": round(mejor, 3),
            "cobertura_top5": round(sum(idf[n] for n in union) / peso_total, 3),
            "conceptos_sin_evidencia": faltan, "conceptos_raros_sin_evidencia": faltan_pesados,
            "identificadores_no_encontrados": ids_sin, "documentos_distintos_top5": len({f["doc_id"] for f in top}),
            "intencion_normativa": analisis.intencion, "negaciones": analisis.negaciones, "suficiencia": nivel}
