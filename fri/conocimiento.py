"""Único punto de acceso de FRI al Financial Knowledge Brain (paquete fri-knowledge 1.2, contrato 1.2).

DÓNDE ESTÁ EL PAQUETE (la primera que exista):
    1. FRI_CONOCIMIENTO_DIR: una carpeta ya descomprimida (vista previa local).
    2. vendor/fri_knowledge/: el paquete ORIGINAL completo, descomprimido e ignorado por Git (solo en el equipo de la propietaria).
    3. vendor/fri-knowledge-distribuible/: paquete DERIVADO del original por scripts/derivar_conocimiento_distribuible.py. Trae el código
       y el catálogo sin cambios, y en el índice SOLO el texto de los documentos autorizados para el repositorio; los demás no están
       (ni en las páginas ni en el índice de búsqueda). Es lo único del Knowledge Brain que puede ir a Git.
El zip original nunca va al repositorio.

AUTORIZACIÓN POR DOCUMENTO Y POR MODALIDAD (sin tocar el catálogo del Knowledge Brain): fri/conocimiento_autorizacion.json, o el archivo
que indique FRI_CONOCIMIENTO_AUTORIZACION. Cada documento tiene:
    modalidad             «texto» (su texto está en FRI) o «referencia» (solo ficha bibliográfica y enlace oficial; sus citas y
                          conexiones se conservan, pero no se muestra ni se guarda su texto).
    texto_en_repositorio  su texto puede entrar al paquete distribuible (Git público = distribución).
    mostrar_extractos     aparece en las búsquedas, con su extracto.
    mostrar_paginas       se puede leer página por página.
Lo que no está autorizado no se busca, no se cita con texto ni se abre. Sin el archivo no se muestra ninguno.

VERIFICACIÓN. Antes de usarlo se comprueba MANIFIESTO.json contra un SHA-256 anclado en este código (el del paquete original o el del
distribuible) y el SHA-256 de cada archivo. Si algo difiere, no se usa.

LÍMITES. Solo FTS5 (biblioteca estándar), en solo lectura: sin red, embeddings ni modelos externos. `contexto_para_modelo_externo` no se usa.
La recuperación medida es baja (la página correcta está entre las cinco primeras en menos de la mitad de las preguntas): los resultados
se presentan como «páginas que podrían ser pertinentes». Por eso la metodología de cada instrumento y las citas de la red de conexiones
se enlazan directamente (documento y página), sin depender del buscador."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
from functools import lru_cache
from pathlib import Path

CONTRATO = "1.2"
SHA256_PAQUETE = "e89e4ff7fdf75e6500fdc226fa5da8d38df1728cea0034a4236243de9b0a75b2"
# SHA-256 del MANIFIESTO.json de ese paquete: ancla la verificación en el código, no en la carpeta que se verifica.
SHA256_MANIFIESTO = "825799600b7138ff1782f6be9820fb3ac800612d3788151aff04c0fd0fa61a57"
# SHA-256 del MANIFIESTO.json del paquete distribuible derivado (lo imprime scripts/derivar_conocimiento_distribuible.py).
SHA256_MANIFIESTO_DISTRIBUIBLE = "fe1a15884ccded5c0d8aabf62a89e64edd8cf6534d45cf77541a78826d36bc54"

# Qué es cada clase de fuente y cómo se rotula. La metodología interna nunca es evidencia regulatoria.
ETIQUETAS = {
    "normativa_oficial": "Normativa chilena",
    "guia_oficial_extranjera": "Guía de EE. UU.",
    "normativa_extranjera": "Norma de EE. UU.: no rige en Chile",
    "publicacion_banca_central": "Banco central",
    "documentacion_interna_fri": "Metodología interna de FRI: no es evidencia regulatoria",
}
MODALIDADES = ("texto", "referencia")
PERMISOS = ("texto_en_repositorio", "mostrar_extractos", "mostrar_paginas")


class ConocimientoNoDisponible(RuntimeError):
    """El paquete no está instalado o no pasó la verificación (el mensaje se muestra en pantalla)."""


REPO = Path(__file__).resolve().parents[1]
DISTRIBUIBLE = REPO / "vendor" / "fri-knowledge-distribuible"


def raiz() -> Path:
    propia = os.environ.get("FRI_CONOCIMIENTO_DIR")
    if propia:
        return Path(propia)
    completo = REPO / "vendor" / "fri_knowledge"
    if (completo / "MANIFIESTO.json").exists() or not (DISTRIBUIBLE / "MANIFIESTO.json").exists():
        return completo
    return DISTRIBUIBLE


def validar_autorizacion(docs: dict) -> None:
    """Coherencia de cada entrada: una referencia no muestra ni guarda texto; un texto se muestra de algún modo."""
    for i, d in docs.items():
        if d.get("modalidad") not in MODALIDADES or any(not isinstance(d.get(p), bool) for p in PERMISOS):
            raise ConocimientoNoDisponible(f"autorización mal formada para {i}: modalidad y los tres permisos son obligatorios")
        if d["modalidad"] == "referencia" and any(d[p] for p in PERMISOS):
            raise ConocimientoNoDisponible(f"{i} es solo referencia: no puede guardar ni mostrar texto")
        if d["modalidad"] == "texto" and not (d["mostrar_extractos"] or d["mostrar_paginas"]):
            raise ConocimientoNoDisponible(f"{i} tiene modalidad texto pero no se muestra de ningún modo")


def autorizacion() -> dict:
    """{doc_id: {modalidad, texto_en_repositorio, mostrar_extractos, mostrar_paginas, fundamento}} decidido por la propietaria."""
    ruta = Path(os.environ.get("FRI_CONOCIMIENTO_AUTORIZACION") or REPO / "fri" / "conocimiento_autorizacion.json")
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if datos.get("paquete_sha256") != SHA256_PAQUETE:
        raise ConocimientoNoDisponible("la autorización corresponde a otro paquete")
    docs = {i: d for i, d in datos.get("documentos", {}).items() if isinstance(d, dict)}
    validar_autorizacion(docs)
    return docs


def _sha(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def verificar(carpeta: Path) -> dict:
    """Manifiesto verificado (original o distribuible), o ConocimientoNoDisponible con el motivo."""
    ruta = carpeta / "MANIFIESTO.json"
    if not ruta.exists():
        raise ConocimientoNoDisponible("el paquete fri-knowledge 1.2 no está instalado en este servicio")
    huella = _sha(ruta)
    if huella not in (SHA256_MANIFIESTO, SHA256_MANIFIESTO_DISTRIBUIBLE):
        raise ConocimientoNoDisponible("el manifiesto no corresponde al paquete fri-knowledge 1.2 aprobado ni a su versión distribuible")
    m = json.loads(ruta.read_text(encoding="utf-8"))
    if huella == SHA256_MANIFIESTO_DISTRIBUIBLE and (m.get("derivado_de") or {}).get("paquete_sha256") != SHA256_PAQUETE:
        raise ConocimientoNoDisponible("el paquete distribuible no deriva del paquete aprobado")
    raiz_real = os.path.realpath(carpeta)
    archivos = m.get("archivos") or {}
    inseguras = [n for n in archivos if not _ruta_segura(n, raiz_real)]                          # regla 7: rutas del manifiesto
    if inseguras:
        raise ConocimientoNoDisponible(f"rutas inválidas en el manifiesto: {', '.join(inseguras)}")
    malos = [n for n, h in archivos.items() if not (carpeta / n).exists() or _sha(carpeta / n) != h]   # reglas 3 y 4
    if malos:
        raise ConocimientoNoDisponible(f"archivos que no coinciden con el manifiesto: {', '.join(malos)}")
    permitidos = set(archivos) | {"MANIFIESTO.json"}
    enlaces, adicionales = [], []
    for p in sorted(carpeta.rglob("*")):                                                         # reglas 5, 6 y 8
        rel = p.relative_to(carpeta).as_posix()
        if p.is_symlink() or not os.path.realpath(p).startswith(raiz_real + os.sep) and os.path.realpath(p) != raiz_real:
            enlaces.append(rel)
        elif p.is_file() and rel not in permitidos and not _auxiliar_permitido(rel):
            adicionales.append(rel)
    if enlaces:
        raise ConocimientoNoDisponible(f"enlaces o rutas que salen del paquete: {', '.join(enlaces)}")
    if adicionales:
        raise ConocimientoNoDisponible(f"archivos no autorizados en el paquete (no están en el manifiesto): {', '.join(adicionales)}")
    if huella == SHA256_MANIFIESTO_DISTRIBUIBLE:                                                 # regla 10: texto restringido
        sobrantes = _con_texto(carpeta) - set(m.get("documentos") or {})
        if sobrantes:
            raise ConocimientoNoDisponible(f"el índice trae texto de documentos no autorizados para distribución: {', '.join(sorted(sobrantes))}")
    return m


# Archivos auxiliares permitidos fuera del manifiesto (regla 6): SOLO el bytecode que genera el propio import de `bf`.
AUXILIARES = re.compile(r"^(?:[^/]+/)*__pycache__/[^/]+\.pyc$")


def _bytecode_fuera_del_paquete() -> None:
    """La excepción de `__pycache__` no debe abrir una vía de código: un .pyc fabricado con la fecha y el tamaño del fuente
    sería ejecutado en lugar del .py verificado. Con `sys.pycache_prefix`, Python lee y escribe el bytecode SOLO en esa
    carpeta propia y nunca usa un `__pycache__` dentro del paquete; así el código que corre es el .py cuya huella se verificó."""
    if sys.pycache_prefix is None:
        import tempfile
        sys.pycache_prefix = os.path.join(tempfile.gettempdir(), "fri_pycache")


def _auxiliar_permitido(rel: str) -> bool:
    return bool(AUXILIARES.match(rel))


def _referencia_segura(url: str, clase: str) -> bool:
    """Regla 9: todo valor con esquema debe ser https://; nunca rutas absolutas ni file:, javascript:, http:. Un texto de
    procedencia sin esquema (p. ej. «repositorio local …@commit:docs/…») solo se acepta en la documentación interna de FRI."""
    v = url.strip()
    if not v:
        return True
    if re.match(r"^[A-Za-z]:[\\/]", v) or v.startswith(("/", "\\")):
        return False
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", v):
        return v.lower().startswith("https://")
    return clase == "documentacion_interna_fri"


def _ruta_segura(rel: str, raiz_real: str) -> bool:
    """Relativa, POSIX, sin «..», sin unidad ni barra inicial, y dentro de la carpeta del paquete."""
    if not rel or rel.startswith(("/", "\\")) or "\\" in rel or re.match(r"^[A-Za-z]:", rel) or ".." in rel.split("/"):
        return False
    return os.path.realpath(os.path.join(raiz_real, rel)).startswith(raiz_real + os.sep)


def _con_texto(base: Path) -> set[str]:
    """Documentos cuyo texto está de verdad en el índice de esta carpeta."""
    con = sqlite3.connect(f"file:{(base / 'indice_fri.sqlite').as_posix()}?mode=ro", uri=True)
    try:
        return {r[0] for r in con.execute("SELECT DISTINCT doc_id FROM paginas_texto")}
    finally:
        con.close()


@lru_cache(maxsize=2)
def _cargar(carpeta: str, _autorizacion: str):
    base = Path(carpeta)
    verificar(base)
    try:
        sqlite3.connect(":memory:").execute("create virtual table t using fts5(x)")
    except sqlite3.OperationalError as e:
        raise ConocimientoNoDisponible(f"este servicio no tiene FTS5 en SQLite ({e})") from e
    if carpeta not in sys.path:
        sys.path.insert(0, carpeta)
    _bytecode_fuera_del_paquete()
    from bf.catalogo import cargar
    from bf.contrato import VERSION_CONTRATO, Biblioteca
    if VERSION_CONTRATO != CONTRATO:
        raise ConocimientoNoDisponible(f"contrato {VERSION_CONTRATO}; FRI espera {CONTRATO}")
    aut, presentes = autorizacion(), _con_texto(base)
    catalogo = cargar(base / "catalogo" / "catalogo.json")
    from bf.contrato import clase_fuente
    desconocidas = sorted({d.id for d in catalogo if clase_fuente(d) not in ETIQUETAS})                # regla 11
    if desconocidas:
        raise ConocimientoNoDisponible(f"documentos con una clase de fuente no reconocida: {', '.join(desconocidas)}")
    inseguras = sorted({d.id for d in catalogo if not _referencia_segura((d.fuente or {}).get("url_oficial") or "", clase_fuente(d))})
    if inseguras:                                                                                      # regla 9
        raise ConocimientoNoDisponible(f"documentos con una referencia externa no segura (solo https): {', '.join(inseguras)}")
    textos = [d for d in catalogo if aut.get(d.id, {}).get("modalidad") == "texto" and aut[d.id]["mostrar_extractos"] and d.id in presentes]
    referencias = {d.id: d for d in catalogo if d.id in aut and d.id not in {x.id for x in textos}}
    if not textos and not referencias:
        raise ConocimientoNoDisponible("la propietaria aún no autorizó mostrar documentos del paquete en FRI")
    return Biblioteca(base / "indice_fri.sqlite", textos, modalidad="paquete_fri"), referencias, presentes


def biblioteca():
    return _cargar(str(raiz()), json.dumps(autorizacion(), sort_keys=True))[0]


def _referencias() -> dict:
    return _cargar(str(raiz()), json.dumps(autorizacion(), sort_keys=True))[1]


def disponible() -> tuple[bool, str]:
    try:
        biblioteca()
        return True, ""
    except ConocimientoNoDisponible as e:
        return False, str(e)


def _ficha(d, texto: bool) -> dict:
    from bf.contrato import clase_fuente
    return {"id": d.id, "titulo": d.titulo, "clase": clase_fuente(d), "etiqueta": ETIQUETAS.get(clase_fuente(d), clase_fuente(d)),
            "institucion": d.datos.get("institucion") or ", ".join(d.datos.get("autores") or []) or (d.datos.get("atribucion") or "no registrada").split(",")[0], "jurisdiccion": d.datos.get("jurisdiccion"), "version": d.version,
            "vigencia": d.vigencia, "fecha": d.datos.get("fecha_documento"), "idioma": d.datos.get("idioma"), "paginas": d.datos.get("paginas"),
            "url": (d.fuente or {}).get("url_oficial"), "atribucion": d.datos.get("atribucion"),
            "licencia": (d.datos.get("licencia") or {}).get("tipo"), "motor": d.datos.get("motor"),
            "unidad": "sección" if d.datos.get("formato") == "markdown" else "página",
            "categorias": [d.datos.get("categoria_principal"), *(d.datos.get("categorias_secundarias") or [])],
            "texto": texto}


def documentos(referencias: bool = False) -> list[dict]:
    """Ficha de cada documento con texto en FRI; con `referencias`, también los que están solo como referencia (texto=False)."""
    fichas = [_ficha(d, True) for d in biblioteca().cat.values()]   # primero: verifica el paquete y deja importable el módulo «bf»
    return fichas + ([_ficha(d, False) for d in _referencias().values()] if referencias else [])


def _consulta(sql: str, parametros: tuple = ()) -> list[tuple]:
    con = sqlite3.connect(f"file:{(raiz() / 'indice_fri.sqlite').as_posix()}?mode=ro", uri=True)
    try:
        return con.execute(sql, parametros).fetchall()
    finally:
        con.close()


def pagina(doc_id: str, numero: int) -> dict | None:
    """Texto literal de una página o sección, con su cita. Acceso directo: no pasa por el buscador."""
    b = biblioteca()
    if doc_id not in b.cat or not autorizacion().get(doc_id, {}).get("mostrar_paginas"):
        return None
    from bf.contrato import cita_doc
    fila = _consulta("SELECT p.texto, p.etiqueta, p.calidad, m.encabezado FROM paginas_texto p JOIN paginas_meta m USING (doc_id, pagina) "
                     "WHERE doc_id=? AND pagina=?", (doc_id, int(numero)))
    if not fila:
        return None
    texto, etiqueta, calidad, encabezado = fila[0]
    d = b.cat[doc_id]
    return {"texto": texto, "encabezado": (encabezado or "").lstrip("# "), "calidad": calidad, "cita": cita_doc(d, int(numero), etiqueta),
            "markdown": d.datos.get("formato") == "markdown", "url": (d.fuente or {}).get("url_oficial")}


def indice_de(doc_id: str) -> list[tuple[int, str]]:
    if doc_id not in biblioteca().cat or not autorizacion().get(doc_id, {}).get("mostrar_paginas"):
        return []
    return [(p, (e or "").lstrip("# ")[:110]) for p, e in _consulta("SELECT pagina, encabezado FROM paginas_meta WHERE doc_id=? ORDER BY pagina", (doc_id,))]


def circulares_por_hoja(doc_id: str) -> list[dict]:
    """Qué circular modificó cada hoja, leído del pie «Circular N°… / dd.mm.aaaa» del propio texto oficial."""
    if doc_id not in biblioteca().cat:
        return []
    grupos: dict[tuple[str, str], list[int]] = {}
    for p, t in _consulta("SELECT pagina, texto FROM paginas_texto WHERE doc_id=? ORDER BY pagina", (doc_id,)):
        for numero, fecha in re.findall(r"Circular N[°º] ?([\d.]+) ?/ ?(\d{2}\.\d{2}\.\d{4})", t):
            grupos.setdefault((numero, fecha), []).append(p)
    return sorted(({"circular": n, "fecha": f"{f[6:]}-{f[3:5]}-{f[:2]}", "hojas": sorted(set(h))} for (n, f), h in grupos.items()),
                  key=lambda x: x["fecha"], reverse=True)
