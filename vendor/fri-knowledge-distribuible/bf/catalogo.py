"""Catálogo documental: carga, permisos por defecto denegados y validación."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config

PERMISOS = (
    "guardar_texto_en_git",
    "desplegar_indice",
    "mostrar_extractos",
    "enviar_a_gemini_gratis",
    "indexar_local",
)
NIVELES = ("publico", "local", "solo_catalogo")
# referencia_externa: obra identificada que NO está en la biblioteca (p. ej. el
# marco COSO ERM 2017 o Merton 1973). Solo ficha bibliográfica, sin archivo.
ESTADOS = ("catalogado", "pendiente_ingesta", "faltante", "referencia_externa")
# Naturaleza de la copia concreta (KB-2): distingue la obra de la versión que se tiene.
VERSIONES_DOCUMENTO = (
    "publicada_editorial",              # PDF tipográfico de la editorial
    "publicada_editorial_digitalizada", # escaneo de archivo (p. ej. JSTOR) de la versión publicada
    "manuscrito_autor",                 # working paper o manuscrito revisado distribuido por el autor
    "presentacion_autor",               # diapositivas del autor sobre su artículo
    "borrador_consulta_publica",        # proyecto normativo sin fuerza obligatoria
    "texto_oficial_vigente",            # texto normativo publicado por el emisor
    "norma_tecnica_traduccion_oficial",
    "presentacion_docente",             # material de clase (sobre una norma o tema)
    "programa_curso",
    "apunte_docente",
    "obra_no_disponible",               # referencia_externa
    "documentacion_interna_fri",        # documentación propia de FRI, fijada a un commit del motor
    "publicacion_oficial",              # publicación del emisor (banco central, BIS, Fed)
)
TIPOS = (
    "apunte_clase",
    "programa_curso",
    "norma_tecnica",
    "normativa_regulatoria",
    "articulo_academico",
    "presentacion_articulo",
    "documento_banca_central",
    "estandar_internacional",
    "guia_supervisora",
    "documento_trabajo",
    "documentacion_interna_fri",      # metodología propia del Financial Pricing Engine: nunca es evidencia regulatoria
)
RE_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RE_SHA = re.compile(r"^[0-9a-f]{64}$")


def sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


@dataclass
class Documento:
    datos: dict[str, Any]
    permisos: dict[str, bool] = field(init=False)

    def __post_init__(self) -> None:
        dados = self.datos.get("permisos") or {}
        # Denegado por defecto: solo True explícito concede un permiso.
        self.permisos = {p: dados.get(p) is True for p in PERMISOS}

    def __getattr__(self, nombre: str) -> Any:
        try:
            return self.__dict__["datos"][nombre]
        except KeyError as e:
            raise AttributeError(nombre) from e

    def puede(self, permiso: str) -> bool:
        if permiso not in PERMISOS:
            raise KeyError(f"Permiso desconocido: {permiso}")
        return self.permisos[permiso]

    @property
    def indexable_publico(self) -> bool:
        return self.datos["nivel_acceso"] == "publico" and self.puede("desplegar_indice")

    @property
    def indexable_local(self) -> bool:
        return self.datos["nivel_acceso"] == "local" and self.puede("indexar_local")


def cargar_json(ruta: Path) -> Any:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


def guardar_json(ruta: Path, datos: Any) -> None:
    Path(ruta).write_text(
        json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def cargar(ruta: Path | None = None) -> list[Documento]:
    datos = cargar_json(ruta or config.CATALOGO)
    return [Documento(d) for d in datos["documentos"]]


def categorias(ruta: Path | None = None) -> dict[str, dict]:
    datos = cargar_json(ruta or config.CATEGORIAS)
    return {c["id"]: c for c in datos["categorias"]}


def validar(docs: list[Documento], cats: dict[str, dict]) -> list[str]:
    """Devuelve la lista de errores (vacía si el catálogo es coherente)."""
    errores: list[str] = []
    vistos: set[str] = set()
    for doc in docs:
        d = doc.datos
        i = d.get("id", "?")
        if not RE_ID.match(i):
            errores.append(f"{i}: id no canónico")
        if i in vistos:
            errores.append(f"{i}: id repetido")
        vistos.add(i)
        for campo in ("titulo", "categoria_principal", "nivel_acceso", "estado",
                      "tipo_documental", "licencia", "fuente"):
            if not d.get(campo):
                errores.append(f"{i}: falta {campo}")
        if d.get("nivel_acceso") not in NIVELES:
            errores.append(f"{i}: nivel_acceso inválido")
        if d.get("estado") not in ESTADOS:
            errores.append(f"{i}: estado inválido")
        if d.get("tipo_documental") not in TIPOS:
            errores.append(f"{i}: tipo_documental inválido")
        for c in [d.get("categoria_principal"), *d.get("categorias_secundarias", [])]:
            if c not in cats:
                errores.append(f"{i}: categoría desconocida {c}")
        for p in (d.get("permisos") or {}):
            if p not in PERMISOS:
                errores.append(f"{i}: permiso desconocido {p}")
        # Coherencia nivel ↔ permisos
        if doc.puede("desplegar_indice") and d.get("nivel_acceso") != "publico":
            errores.append(f"{i}: desplegar_indice exige nivel publico")
        if d.get("nivel_acceso") == "publico" and not doc.puede("desplegar_indice"):
            errores.append(f"{i}: nivel publico sin permiso desplegar_indice")
        if d.get("nivel_acceso") == "publico":
            if not (d.get("atribucion") or "").strip():
                errores.append(f"{i}: nivel publico exige atribucion")
            if not isinstance(d.get("despliegue_externo_autorizado"), bool):
                errores.append(f"{i}: nivel publico exige declarar despliegue_externo_autorizado")
        if d.get("nivel_acceso") == "solo_catalogo" and any(doc.permisos.values()):
            errores.append(f"{i}: solo_catalogo no admite permisos")
        if doc.puede("guardar_texto_en_git") and not doc.puede("desplegar_indice"):
            errores.append(f"{i}: guardar_texto_en_git exige desplegar_indice")
        if d.get("version_documento") is not None and d["version_documento"] not in VERSIONES_DOCUMENTO:
            errores.append(f"{i}: version_documento inválida")
        # Todo permiso concedido exige un fundamento escrito (KB-2).
        fund = d.get("permisos_fundamento") or {}
        for p, ok in doc.permisos.items():
            if ok and not (isinstance(fund.get(p), str) and fund[p].strip()):
                errores.append(f"{i}: permiso {p} concedido sin permisos_fundamento")
        if d.get("estado") == "referencia_externa":
            if d.get("nivel_acceso") != "solo_catalogo":
                errores.append(f"{i}: referencia_externa exige nivel solo_catalogo")
            if d.get("sha256"):
                errores.append(f"{i}: referencia_externa no puede tener archivo (sha256)")
        if d.get("estado") == "catalogado":
            if not RE_SHA.match(d.get("sha256") or ""):
                errores.append(f"{i}: catalogado sin sha256 válido")
            if not isinstance(d.get("paginas"), int) or d["paginas"] < 1:
                errores.append(f"{i}: catalogado sin número de páginas")
    ids = {doc.datos.get("id") for doc in docs}
    for doc in docs:
        d = doc.datos
        for campo in ("norma_referida", "version_definitiva", "version_de"):
            ref = d.get(campo)
            if ref is not None and ref not in ids:
                errores.append(f"{d.get('id')}: {campo} apunta a un id inexistente ({ref})")
    return errores


def por_id(docs: list[Documento]) -> dict[str, Documento]:
    return {d.id: d for d in docs}
