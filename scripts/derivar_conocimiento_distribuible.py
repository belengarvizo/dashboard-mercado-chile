"""Deriva vendor/fri-knowledge-distribuible/ del paquete ORIGINAL fri-knowledge 1.2, con solo el texto autorizado para el repositorio.

    python scripts/derivar_conocimiento_distribuible.py <fri-knowledge-v1-2.zip> [--autorizacion fri/conocimiento_autorizacion.json]

QUÉ HACE
    1. Comprueba el SHA-256 del zip y de su manifiesto contra los anclados en fri/conocimiento.py. El zip no se modifica.
    2. Copia sin cambios el código (bf/), el catálogo (catalogo/) y el LEEME del paquete: el catálogo original queda intacto.
    3. En una copia del índice borra el texto de todo documento que no tenga «texto_en_repositorio: true», exige que esos documentos
       permitan la redistribución según su propia ficha, reconstruye el índice de búsqueda (optimize) y compacta el archivo (VACUUM)
       para que no queden restos del texto borrado.
    4. Comprueba que ningún fragmento de los documentos excluidos quedó en el archivo (texto literal y vocabulario del índice).
    5. Escribe ATRIBUCIONES.md (mención de fuente que exigen la CMF y el Board) y un MANIFIESTO.json propio, cuyo SHA-256 imprime para
       anclarlo en fri/conocimiento.py.
Sin red. No toca la base de datos. No envía nada a ningún servicio."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from fri import conocimiento as k  # noqa: E402

DESTINO = RAIZ / "vendor" / "fri-knowledge-distribuible"
COPIAR = ("bf/__init__.py", "bf/catalogo.py", "bf/config.py", "bf/contrato.py", "bf/motor.py", "catalogo/catalogo.json", "catalogo/categorias.json",
          "catalogo/glosario_consultas.json", "catalogo/glosario_kb4.json", "LEEME.md")


def sha(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def muestras(con: sqlite3.Connection, doc_id: str, n: int = 40) -> list[str]:
    """Fragmentos literales de 48 caracteres del documento (sin espacios repetidos), para buscarlos después en el archivo."""
    salida = []
    for (texto,) in con.execute("SELECT texto FROM paginas_texto WHERE doc_id=? ORDER BY pagina", (doc_id,)):
        limpio = " ".join(texto.split())
        for i in range(0, max(len(limpio) - 48, 0), 997):
            if len(salida) < n:
                salida.append(limpio[i:i + 48])
    return salida


def derivar(zip_original: Path, ruta_autorizacion: Path, destino: Path = DESTINO) -> str:
    if sha(zip_original) != k.SHA256_PAQUETE:
        raise SystemExit("el zip no es el paquete fri-knowledge 1.2 aprobado")
    aut = json.loads(ruta_autorizacion.read_text(encoding="utf-8"))
    if aut.get("paquete_sha256") != k.SHA256_PAQUETE:
        raise SystemExit("la autorización corresponde a otro paquete")
    k.validar_autorizacion(aut["documentos"])
    with tempfile.TemporaryDirectory() as tmp:
        origen = Path(tmp) / "original"
        with zipfile.ZipFile(zip_original) as z:
            if any(n.startswith(("/", "\\")) or ".." in Path(n).parts for n in z.namelist()):
                raise SystemExit("el zip contiene rutas no permitidas")
            z.extractall(origen)
        if sha(origen / "MANIFIESTO.json") != k.SHA256_MANIFIESTO:
            raise SystemExit("el manifiesto del zip no es el aprobado")
        manifiesto = json.loads((origen / "MANIFIESTO.json").read_text(encoding="utf-8"))
        catalogo = {d["id"]: d for d in json.loads((origen / "catalogo" / "catalogo.json").read_text(encoding="utf-8"))["documentos"]}
        incluidos = sorted(i for i, d in aut["documentos"].items() if d["texto_en_repositorio"])
        for i in incluidos:
            if (catalogo[i].get("usos") or {}).get("redistribucion") != "permitido_con_mencion_de_fuente":
                raise SystemExit(f"{i}: su ficha no permite redistribuir; no puede ir al repositorio")
        excluidos = sorted(set(manifiesto["documentos"]) - set(incluidos))

        if destino.exists():
            shutil.rmtree(destino)
        for rel in COPIAR:
            (destino / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origen / rel, destino / rel)

        indice = destino / "indice_fri.sqlite"
        shutil.copyfile(origen / "indice_fri.sqlite", indice)
        original = sqlite3.connect(origen / "indice_fri.sqlite")
        fragmentos = {i: muestras(original, i) for i in excluidos}
        vocab_incluidos = set()
        con = sqlite3.connect(indice)
        marcas = ",".join("?" * len(incluidos))
        for tabla in ("paginas_texto", "paginas_meta", "documentos", "fts"):
            con.execute(f"DELETE FROM {tabla} WHERE doc_id NOT IN ({marcas})", incluidos)
        paginas = con.execute("SELECT count(*) FROM paginas_texto").fetchone()[0]
        for clave, valor in (("documentos", str(len(incluidos))), ("paginas_indexadas", str(paginas)), ("doc_ids", json.dumps(incluidos)),
                             ("derivado_de", k.SHA256_PAQUETE)):
            con.execute("INSERT OR REPLACE INTO meta (clave, valor) VALUES (?, ?)", (clave, valor))
        con.execute("INSERT INTO fts(fts) VALUES('rebuild')")
        con.execute("INSERT INTO fts(fts) VALUES('optimize')")
        con.commit()
        con.execute("VACUUM")
        con.execute("CREATE VIRTUAL TABLE temp.v USING fts5vocab(main, fts, row)")
        vocab_derivado = {r[0] for r in con.execute("SELECT term FROM temp.v")}
        con.close()

        # Comprobación: ni fragmentos literales ni términos exclusivos de los excluidos.
        crudo = indice.read_bytes()
        restos = [(i, f) for i, fs in fragmentos.items() for f in fs if f.encode("utf-8") in crudo]
        if restos:
            raise SystemExit(f"quedaron {len(restos)} fragmentos de documentos excluidos en el índice: {restos[:2]}")
        original.execute("CREATE VIRTUAL TABLE temp.v USING fts5vocab(main, fts, instance)")
        exclusivos = set()
        por_termino: dict[str, set] = {}
        for term, doc in original.execute("SELECT v.term, f.doc_id FROM temp.v v JOIN fts f ON f.rowid = v.doc"):
            por_termino.setdefault(term, set()).add(doc)
        for term, docs in por_termino.items():
            if docs <= set(excluidos):
                exclusivos.add(term)
            else:
                vocab_incluidos.add(term)
        filtrados = exclusivos & vocab_derivado
        if filtrados:
            raise SystemExit(f"{len(filtrados)} términos que solo existen en documentos excluidos siguen en el índice")
        original.close()

        lineas = ["# Atribuciones del paquete distribuible de FRI", "",
                  "Derivado del paquete fri-knowledge 1.2 (SHA-256 " + k.SHA256_PAQUETE + "). Solo contiene el texto de los documentos de abajo;",
                  "el catálogo se conserva completo y sin cambios (fichas bibliográficas, sin texto).", "", "## Documentos con texto", ""]
        for i in incluidos:
            d = catalogo[i]
            lic = d.get("licencia") or {}
            evid = "; ".join(f"{e.get('ubicacion')}: «{e.get('cita')}»" for e in lic.get("evidencia") or [])
            lineas.append(f"- **{d['titulo']}**. Fuente: {d.get('atribucion') or lic.get('titular')}. Licencia: {lic.get('tipo')} ({lic.get('redistribucion')}). "
                          f"Original: {(d.get('fuente') or {}).get('url_oficial')}. Evidencia: {evid or 'documentación propia de FRI'}.")
        lineas += ["", "## Solo referencia (su texto no está en este paquete)", ""]
        for i in excluidos:
            d = catalogo[i]
            lineas.append(f"- **{d['titulo']}**. {d.get('atribucion') or (d.get('licencia') or {}).get('titular')}. Fuente oficial: {(d.get('fuente') or {}).get('url_oficial')}.")
        (destino / "ATRIBUCIONES.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")

        archivos = {p.relative_to(destino).as_posix(): sha(p) for p in sorted(destino.rglob("*")) if p.is_file()}
        nuevo = {"contrato": manifiesto["contrato"], "paquete": "fri-knowledge-distribuible",
                 "derivado_de": {"paquete_sha256": k.SHA256_PAQUETE, "manifiesto_sha256": k.SHA256_MANIFIESTO},
                 "documentos": {i: manifiesto["documentos"][i] for i in incluidos}, "solo_referencia": excluidos, "archivos": archivos}
        (destino / "MANIFIESTO.json").write_text(json.dumps(nuevo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    huella = sha(destino / "MANIFIESTO.json")
    print(f"Documentos con texto: {len(incluidos)} · solo referencia: {len(excluidos)} · índice: {os.path.getsize(indice) / 1e6:.2f} MB")
    print(f"SHA-256 del MANIFIESTO.json distribuible: {huella}")
    return huella


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("zip_original")
    a.add_argument("--autorizacion", default=str(RAIZ / "fri" / "conocimiento_autorizacion.json"))
    args = a.parse_args()
    derivar(Path(args.zip_original), Path(args.autorizacion))
