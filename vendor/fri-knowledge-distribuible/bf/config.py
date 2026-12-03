"""Rutas de la biblioteca.

Separación física (FRI_MASTER_SPEC §4.1):

- Zona pública: ``<repo>/publico/``. Solo documentos con ``desplegar_indice``.
  Sus originales, textos e índice siguen ignorados por Git mientras el
  documento no tenga además ``guardar_texto_en_git``.
- Zona restringida: FUERA del repositorio (por defecto
  ``%USERPROFILE%/biblioteca-financiera-restringida``). Así un ``git add -f``
  o un despliegue de la carpeta del repo no puede arrastrarla.
- Nivel ``solo_catalogo`` (p. ej. ISO 31000:2018): no se copia, no se extrae
  y no se indexa. Solo existe su ficha en el catálogo.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

RAIZ_REPO = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ_REPO / "catalogo" / "catalogo.json"
CATEGORIAS = RAIZ_REPO / "catalogo" / "categorias.json"
RELACIONES = RAIZ_REPO / "catalogo" / "relaciones.json"
GLOSARIO = RAIZ_REPO / "catalogo" / "glosario_consultas.json"
PREGUNTAS = RAIZ_REPO / "evaluacion" / "preguntas_referencia.json"


@dataclass(frozen=True)
class Zona:
    nombre: str
    raiz: Path

    @property
    def originales(self) -> Path:
        return self.raiz / "originales"

    @property
    def texto(self) -> Path:
        return self.raiz / "texto"

    @property
    def indice(self) -> Path:
        return self.raiz / f"indice_{self.nombre}.sqlite"


def _dir_restringido() -> Path:
    env = os.environ.get("BF_DIR_RESTRINGIDO")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / "biblioteca-financiera-restringida").resolve()


def _dir_publico() -> Path:
    env = os.environ.get("BF_DIR_PUBLICO")
    return Path(env).expanduser().resolve() if env else RAIZ_REPO / "publico"


def zona_publica() -> Zona:
    return Zona("publico", _dir_publico())


def zona_local() -> Zona:
    z = Zona("local", _dir_restringido())
    verificar_fuera_del_repo(z.raiz)
    return z


def verificar_fuera_del_repo(ruta: Path) -> None:
    """La zona restringida nunca puede quedar dentro del repositorio."""
    ruta = ruta.resolve()
    if ruta == RAIZ_REPO or RAIZ_REPO in ruta.parents:
        raise RuntimeError(
            f"La zona restringida ({ruta}) no puede estar dentro del repositorio"
        )


def zona_para(nivel_acceso: str) -> Zona | None:
    if nivel_acceso == "publico":
        return zona_publica()
    if nivel_acceso == "local":
        return zona_local()
    return None  # solo_catalogo: sin almacenamiento
