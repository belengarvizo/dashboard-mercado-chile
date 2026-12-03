"""Archivo de las ediciones del informe semanal: informes/semanal/ en el repositorio (sin tabla nueva ni almacenamiento pagado).

INALTERABLE. indice.json guarda el SHA-256 de cada PDF. Publicar una edición nunca sobrescribe otra; si un archivo ya no coincide
con su huella, no se muestra y se dice por qué. Las correcciones van en una edición nueva.
DÓNDE. Por defecto informes/semanal/ del repositorio; FRI_ARCHIVO_SEMANAL apunta a otra carpeta (vista previa local)."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent


def carpeta() -> Path:
    propia = os.environ.get("FRI_ARCHIVO_SEMANAL")
    return Path(propia) if propia else REPO / "informes" / "semanal"


@dataclass(frozen=True)
class EdicionArchivada:
    archivo: str
    lunes: str
    domingo: str
    corte: str
    titulo: str
    resumen: tuple[str, ...]
    sha256: str
    paginas: int
    prueba: bool


def ediciones() -> list[tuple[EdicionArchivada, bool]]:
    """[(edición, íntegra)] de la más reciente a la más antigua. Íntegra = el PDF existe y coincide con su huella."""
    indice = carpeta() / "indice.json"
    if not indice.exists():
        return []
    salida = []
    for d in json.loads(indice.read_text(encoding="utf-8")):
        e = EdicionArchivada(**{**d, "resumen": tuple(d["resumen"])})
        ruta = carpeta() / e.archivo
        salida.append((e, ruta.exists() and hashlib.sha256(ruta.read_bytes()).hexdigest() == e.sha256))
    return sorted(salida, key=lambda x: x[0].lunes, reverse=True)


def leer(e: EdicionArchivada) -> bytes:
    datos = (carpeta() / e.archivo).read_bytes()
    if hashlib.sha256(datos).hexdigest() != e.sha256:
        raise ValueError("el archivo no coincide con su huella publicada")
    return datos


def publicar(datos: bytes, lunes: str, domingo: str, corte: str, titulo: str, resumen: list[str], paginas: int, prueba: bool) -> EdicionArchivada:
    """Agrega una edición. Error si ya hay una para esa semana: una edición publicada no se reemplaza."""
    base = carpeta()
    base.mkdir(parents=True, exist_ok=True)
    archivo = f"informe_semanal_{lunes}{'_prueba' if prueba else ''}.pdf"
    actuales = [asdict(e) for e, _ in ediciones()]
    if any(e["lunes"] == lunes and e["prueba"] == prueba for e in actuales) or (base / archivo).exists():
        raise FileExistsError(f"ya existe la edición de la semana del {lunes}: las ediciones publicadas no se reemplazan")
    (base / archivo).write_bytes(datos)
    nueva = EdicionArchivada(archivo, lunes, domingo, corte, titulo, tuple(resumen), hashlib.sha256(datos).hexdigest(), paginas, prueba)
    actuales.append(asdict(nueva))
    (base / "indice.json").write_text(json.dumps(actuales, ensure_ascii=False, indent=1), encoding="utf-8")
    return nueva
