"""Registro versionado de publicaciones institucionales: proyecciones (IPoM, Cochilco…) y cifras observadas que esas
publicaciones informan (p. ej., inventarios del informe semanal de Cochilco).

DÓNDE. datos_referencia/institucional/: un archivo JSON por documento y un indice.json con el SHA-256 de cada archivo.
REGLAS
    - Cada documento registra institución, título, fecha de publicación, versión, fuente, enlace (si se conoce), huella del
      archivo de origen (si se descargó), quién lo cargó y cómo se validó.
    - AGREGAR, NUNCA SOBRESCRIBIR: un documento nuevo es un archivo nuevo. `verificar()` rechaza el registro si un archivo
      cambió respecto de su huella; `agregar()` se niega a reemplazar un id existente. Una corrección es una versión nueva.
    - Proyección ≠ observación: cada cifra lleva `naturaleza` («Proyección institucional» u «Observado (fuente)»).
    - Aquí no se calcula ni se interpreta nada: es la ficha de lo que publicó la institución.
CONSUMIDORES. informe_perspectivas.py (capítulos de perspectivas y del cobre) y el Daily Brief (agenda institucional)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

CARPETA = Path(__file__).resolve().parent / "datos_referencia" / "institucional"
INDICE = "indice.json"
NATURALEZAS = ("Proyección institucional", "Supuesto institucional", "Observado")


class RegistroAlterado(RuntimeError):
    """Un archivo del registro no coincide con su huella: no se usa."""


@dataclass(frozen=True)
class Cifra:
    variable: str
    horizonte: str
    valor: float | None
    unidad: str
    naturaleza: str
    texto: str = ""        # cuando la institución publica un rango («0,25–0,75»), se guarda tal cual; `valor` = punto medio
    nota: str = ""


@dataclass(frozen=True)
class Documento:
    id: str
    institucion: str
    titulo: str
    fecha_publicacion: date
    version: str
    fuente: str
    url: str | None
    sha256_fuente: str | None
    carga: str
    cifras: tuple[Cifra, ...]
    notas: str = ""


def _sha(ruta: Path) -> str:
    """Huella del CONTENIDO con saltos de línea normalizados: Git convierte CRLF/LF según la plataforma (Windows local, Linux en
    producción) y eso no debe parecer una alteración."""
    return hashlib.sha256(ruta.read_bytes().replace(b"
", b"
")).hexdigest()


def verificar(carpeta: Path = CARPETA) -> dict[str, str]:
    idx = json.loads((carpeta / INDICE).read_text(encoding="utf-8"))
    for nombre, huella in idx["archivos"].items():
        ruta = carpeta / nombre
        if not ruta.exists() or _sha(ruta) != huella:
            raise RegistroAlterado(f"{nombre}: no coincide con su huella del índice")
    return idx["archivos"]


def _leer(ruta: Path) -> Documento:
    d = json.loads(ruta.read_text(encoding="utf-8"))
    cifras = tuple(Cifra(**c) for c in d.pop("cifras"))
    for c in cifras:
        if c.naturaleza not in NATURALEZAS:
            raise ValueError(f"{ruta.name}: naturaleza desconocida {c.naturaleza!r}")
    d["fecha_publicacion"] = date.fromisoformat(d["fecha_publicacion"])
    return Documento(cifras=cifras, **d)


def documentos(carpeta: Path = CARPETA) -> tuple[Documento, ...]:
    archivos = verificar(carpeta)
    docs = [_leer(carpeta / n) for n in archivos]
    return tuple(sorted(docs, key=lambda d: (d.institucion, d.fecha_publicacion, d.id)))


def agregar(doc: dict, carpeta: Path = CARPETA) -> Path:
    """Registra un documento NUEVO (dict con los campos de Documento; fechas en ISO). No reemplaza ninguno existente."""
    verificar(carpeta)
    nombre = f"{doc['id']}.json"
    ruta = carpeta / nombre
    if ruta.exists():
        raise FileExistsError(f"{nombre} ya existe: una corrección se registra como versión nueva con otro id")
    _leer_dict = dict(doc)
    for c in _leer_dict["cifras"]:
        if c["naturaleza"] not in NATURALEZAS:
            raise ValueError(f"naturaleza desconocida {c['naturaleza']!r}")
    ruta.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    idx = json.loads((carpeta / INDICE).read_text(encoding="utf-8"))
    idx["archivos"][nombre] = _sha(ruta)
    (carpeta / INDICE).write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    return ruta


def vigente(institucion: str, al: date, prefijo_titulo: str = "", carpeta: Path = CARPETA) -> tuple[Documento | None, Documento | None]:
    """(documento vigente a la fecha, el anterior a él) de una institución; sirve para mostrar cambios entre ediciones."""
    docs = [d for d in documentos(carpeta) if d.institucion == institucion and d.fecha_publicacion <= al
            and d.titulo.startswith(prefijo_titulo)]
    docs.sort(key=lambda d: d.fecha_publicacion)
    if not docs:
        return None, None
    return docs[-1], (docs[-2] if len(docs) > 1 else None)


def cifra(doc: Documento | None, variable: str, horizonte: str) -> Cifra | None:
    if doc is None:
        return None
    return next((c for c in doc.cifras if c.variable == variable and c.horizonte == horizonte), None)


def cita(doc: Documento) -> str:
    return f"{doc.institucion}, {doc.titulo} (publicado el {doc.fecha_publicacion:%d-%m-%Y}; versión {doc.version})"
