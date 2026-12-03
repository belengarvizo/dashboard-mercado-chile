"""Único punto de acceso de FRI al Financial Knowledge Brain (paquete fri-knowledge 1.2, contrato 1.2).

DÓNDE ESTÁ EL PAQUETE (la primera que exista):
    1. FRI_CONOCIMIENTO_DIR: una carpeta ya descomprimida (vista previa local).
    2. vendor/fri_knowledge/: carpeta descomprimida, ignorada por Git.
    3. vendor/fri-knowledge-v1-2.zip: el zip distribuible ORIGINAL, sin editar, que solo entra al repositorio si la propietaria lo
       autoriza. Se comprueba su SHA-256 y se descomprime en una carpeta temporal del servicio al primer uso (el disco del servicio es
       efímero: se repite en cada arranque, sin costo).
AUTORIZACIÓN POR DOCUMENTO (sin tocar el catálogo del Knowledge Brain): fri/conocimiento_autorizacion.json, o el archivo que indique
FRI_CONOCIMIENTO_AUTORIZACION. Separa «guardar en Git» de «mostrar en FRI». Un documento sin «mostrar_en_fri: true» no se busca, no se cita
ni se abre. Sin el archivo no se muestra ninguno. Sin el paquete, FRI funciona igual y las pantallas lo dicen.

VERIFICACIÓN. Antes de usarlo se comprueba MANIFIESTO.json: contrato, los 19 documentos y el SHA-256 de cada archivo. Si algo difiere, no se usa.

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
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path

CONTRATO = "1.2"
SHA256_PAQUETE = "e89e4ff7fdf75e6500fdc226fa5da8d38df1728cea0034a4236243de9b0a75b2"
# SHA-256 del MANIFIESTO.json de ese paquete: ancla la verificación en el código, no en la carpeta que se verifica.
SHA256_MANIFIESTO = "825799600b7138ff1782f6be9820fb3ac800612d3788151aff04c0fd0fa61a57"

# Qué es cada clase de fuente y cómo se rotula. La metodología interna nunca es evidencia regulatoria.
ETIQUETAS = {
    "normativa_oficial": "Normativa chilena",
    "guia_oficial_extranjera": "Guía de EE. UU.",
    "normativa_extranjera": "Norma de EE. UU.: no rige en Chile",
    "publicacion_banca_central": "Banco central",
    "documentacion_interna_fri": "Metodología interna de FRI: no es evidencia regulatoria",
}


class ConocimientoNoDisponible(RuntimeError):
    """El paquete no está instalado o no pasó la verificación (el mensaje se muestra en pantalla)."""


REPO = Path(__file__).resolve().parents[1]
ZIP = REPO / "vendor" / "fri-knowledge-v1-2.zip"


def _desde_zip() -> Path:
    destino = Path(tempfile.gettempdir()) / f"fri_knowledge_{SHA256_PAQUETE[:12]}"
    if (destino / "MANIFIESTO.json").exists():
        return destino
    if _sha(ZIP) != SHA256_PAQUETE:
        raise ConocimientoNoDisponible("el zip del repositorio no es el paquete fri-knowledge 1.2 aprobado")
    with zipfile.ZipFile(ZIP) as z:
        if any(n.startswith(("/", "\\")) or ".." in Path(n).parts for n in z.namelist()):
            raise ConocimientoNoDisponible("el zip contiene rutas no permitidas")
        provisoria = Path(tempfile.mkdtemp(prefix="fri_knowledge_"))
        z.extractall(provisoria)
    try:
        provisoria.replace(destino)
    except OSError:          # otro proceso ya lo descomprimió
        pass
    return destino


def raiz() -> Path:
    propia = os.environ.get("FRI_CONOCIMIENTO_DIR")
    if propia:
        return Path(propia)
    carpeta = REPO / "vendor" / "fri_knowledge"
    if (carpeta / "MANIFIESTO.json").exists() or not ZIP.exists():
        return carpeta
    return _desde_zip()


def autorizacion() -> dict:
    """{doc_id: {"almacenar_en_git": bool, "mostrar_en_fri": bool}} decidido por la propietaria. Vacío = nada autorizado."""
    ruta = Path(os.environ.get("FRI_CONOCIMIENTO_AUTORIZACION") or REPO / "fri" / "conocimiento_autorizacion.json")
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if datos.get("paquete_sha256") != SHA256_PAQUETE:
        raise ConocimientoNoDisponible("la autorización corresponde a otro paquete")
    return {i: d for i, d in datos.get("documentos", {}).items() if isinstance(d, dict)}


def _sha(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def verificar(carpeta: Path) -> dict:
    """Manifiesto verificado, o ConocimientoNoDisponible con el motivo."""
    ruta = carpeta / "MANIFIESTO.json"
    if not ruta.exists():
        raise ConocimientoNoDisponible("el paquete fri-knowledge 1.2 no está instalado en este servicio")
    if _sha(ruta) != SHA256_MANIFIESTO:
        raise ConocimientoNoDisponible("el manifiesto no corresponde al paquete fri-knowledge 1.2 aprobado")
    m = json.loads(ruta.read_text(encoding="utf-8"))
    malos = [n for n, h in m["archivos"].items() if not (carpeta / n).exists() or _sha(carpeta / n) != h]
    if malos:
        raise ConocimientoNoDisponible(f"archivos que no coinciden con el manifiesto: {', '.join(malos)}")
    return m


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
    from bf.catalogo import cargar
    from bf.contrato import VERSION_CONTRATO, Biblioteca
    if VERSION_CONTRATO != CONTRATO:
        raise ConocimientoNoDisponible(f"contrato {VERSION_CONTRATO}; FRI espera {CONTRATO}")
    aut = autorizacion()
    docs = [d for d in cargar(base / "catalogo" / "catalogo.json") if aut.get(d.id, {}).get("mostrar_en_fri") is True]
    if not docs:
        raise ConocimientoNoDisponible("la propietaria aún no autorizó mostrar documentos del paquete en FRI")
    return Biblioteca(base / "indice_fri.sqlite", docs, modalidad="paquete_fri")


def biblioteca():
    return _cargar(str(raiz()), json.dumps(autorizacion(), sort_keys=True))


def disponible() -> tuple[bool, str]:
    try:
        biblioteca()
        return True, ""
    except ConocimientoNoDisponible as e:
        return False, str(e)


def documentos() -> list[dict]:
    """Ficha de cada documento del paquete, con su clase de fuente ya resuelta por el contrato."""
    docs = biblioteca().cat.values()          # primero: verifica el paquete y deja importable el módulo «bf»
    from bf.contrato import clase_fuente
    return [{"id": d.id, "titulo": d.titulo, "clase": clase_fuente(d), "etiqueta": ETIQUETAS.get(clase_fuente(d), clase_fuente(d)),
             "institucion": d.datos.get("institucion") or ", ".join(d.datos.get("autores") or []) or (d.datos.get("atribucion") or "no registrada").split(",")[0], "jurisdiccion": d.datos.get("jurisdiccion"), "version": d.version,
             "vigencia": d.vigencia, "fecha": d.datos.get("fecha_documento"), "idioma": d.datos.get("idioma"), "paginas": d.datos.get("paginas"),
             "url": (d.fuente or {}).get("url_oficial"), "atribucion": d.datos.get("atribucion"),
             "licencia": (d.datos.get("licencia") or {}).get("tipo"), "motor": d.datos.get("motor"),
             "unidad": "sección" if d.datos.get("formato") == "markdown" else "página",
             "categorias": [d.datos.get("categoria_principal"), *(d.datos.get("categorias_secundarias") or [])]}
            for d in docs]


def _consulta(sql: str, parametros: tuple = ()) -> list[tuple]:
    con = sqlite3.connect(f"file:{(raiz() / 'indice_fri.sqlite').as_posix()}?mode=ro", uri=True)
    try:
        return con.execute(sql, parametros).fetchall()
    finally:
        con.close()


def pagina(doc_id: str, numero: int) -> dict | None:
    """Texto literal de una página o sección, con su cita. Acceso directo: no pasa por el buscador."""
    b = biblioteca()
    if doc_id not in b.cat:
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
    if doc_id not in biblioteca().cat:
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
