"""Archivo de las ediciones del informe semanal.

DÓNDE
    Producción: la tabla informes_semanales del PostgreSQL existente (models.InformeSemanal), junto a brief_diario. Sin servicios
    nuevos ni almacenamiento externo; Git no guarda ediciones.
    Vista previa local y pruebas: la carpeta de FRI_ARCHIVO_SEMANAL (PDF + indice.json), nunca la base.
INALTERABLE
    Cada edición guarda su SHA-256. Una edición publicada no se reemplaza: una corrección es una VERSIÓN nueva de la misma semana y
    la anterior queda. En la base, además, un disparador rechaza UPDATE, DELETE y TRUNCATE (scripts/crear_tabla_informes_semanales.py).
    Un PDF que no coincide con su huella no se entrega.
EDICIONES DE PRUEBA
    Solo en la carpeta local. La base guarda únicamente ediciones oficiales."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

GENERADOR = "informe_semanal 1.0"


class SinAlmacenamiento(RuntimeError):
    """No hay dónde leer o guardar ediciones (la tabla aún no existe o no hay base); el mensaje se muestra tal cual."""


@dataclass(frozen=True)
class EdicionArchivada:
    id: str
    lunes: str
    domingo: str
    version: int
    publicado_en: str
    corte: str
    titulo: str
    resumen: tuple[str, ...]
    sha256: str
    paginas: int
    prueba: bool = False

    @property
    def archivo(self) -> str:
        return f"informe_semanal_{self.domingo}_v{self.version}{'_prueba' if self.prueba else ''}.pdf"


def identificador(domingo: str, version: int, prueba: bool = False) -> str:
    return f"IS-{domingo}-v{version}{'-prueba' if prueba else ''}"


def _huella(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


# ---------------------------------------------------------------------------
# Carpeta local (vista previa y pruebas)
# ---------------------------------------------------------------------------
class Carpeta:
    def __init__(self, ruta: Path):
        self.ruta = Path(ruta)

    def _indice(self) -> list[dict]:
        i = self.ruta / "indice.json"
        return json.loads(i.read_text(encoding="utf-8")) if i.exists() else []

    def _edicion(self, d: dict) -> EdicionArchivada:
        return EdicionArchivada(**{**d, "resumen": tuple(d["resumen"])})

    def ediciones(self) -> list[tuple[EdicionArchivada, bool]]:
        salida = []
        for d in self._indice():
            e = self._edicion(d)
            ruta = self.ruta / e.archivo
            salida.append((e, ruta.exists() and _huella(ruta.read_bytes()) == e.sha256))
        return salida

    def pdf(self, e: EdicionArchivada) -> bytes:
        return (self.ruta / e.archivo).read_bytes()

    def guardar(self, e: EdicionArchivada, datos: bytes) -> None:
        self.ruta.mkdir(parents=True, exist_ok=True)
        if (self.ruta / e.archivo).exists() or any(d["id"] == e.id for d in self._indice()):
            raise FileExistsError(f"ya existe {e.id}: las ediciones publicadas no se reemplazan")
        (self.ruta / e.archivo).write_bytes(datos)
        (self.ruta / "indice.json").write_text(json.dumps(self._indice() + [asdict(e)], ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------------------
# PostgreSQL existente (producción)
# ---------------------------------------------------------------------------
class Base:
    COLUMNAS = "id, semana_lunes, semana_domingo, version, publicado_en, corte_datos, titulo, resumen, sha256, paginas"

    def __init__(self, engine):
        self.engine = engine

    def _filas(self, sql: str, **p):
        from sqlalchemy import inspect, text
        if not inspect(self.engine).has_table("informes_semanales"):
            raise SinAlmacenamiento("el archivo de informes semanales aún no está creado en la base (falta la migración autorizada)")
        with self.engine.connect() as c:
            return c.execute(text(sql), p).fetchall()

    @staticmethod
    def _edicion(f) -> EdicionArchivada:
        fecha = lambda x: x.isoformat() if hasattr(x, "isoformat") else str(x)  # noqa: E731
        return EdicionArchivada(f[0], fecha(f[1]), fecha(f[2]), int(f[3]), fecha(f[4]), fecha(f[5]), f[6], tuple(json.loads(f[7])), f[8], int(f[9]))

    def ediciones(self) -> list[tuple[EdicionArchivada, bool]]:
        if self.engine.dialect.name == "postgresql":     # la huella se comprueba en la base, sin traer los PDF
            filas = self._filas(f"SELECT {self.COLUMNAS}, encode(sha256(pdf), 'hex') = sha256 FROM informes_semanales")
            return [(self._edicion(f), bool(f[10])) for f in filas]
        filas = self._filas(f"SELECT {self.COLUMNAS}, pdf FROM informes_semanales")
        return [(self._edicion(f), _huella(bytes(f[10])) == f[8]) for f in filas]

    def pdf(self, e: EdicionArchivada) -> bytes:
        f = self._filas("SELECT pdf FROM informes_semanales WHERE id = :i", i=e.id)
        if not f:
            raise SinAlmacenamiento(f"no existe la edición {e.id}")
        return bytes(f[0][0])

    def guardar(self, e: EdicionArchivada, datos: bytes) -> None:
        from sqlalchemy import text
        from sqlalchemy.exc import IntegrityError
        self._filas("SELECT 1")          # comprueba que la tabla exista
        try:
            with self.engine.begin() as c:
                c.execute(text(f"INSERT INTO informes_semanales ({self.COLUMNAS}, pdf, generador) VALUES "
                               "(:id, :lunes, :domingo, :version, :publicado_en, :corte, :titulo, :resumen, :sha256, :paginas, :pdf, :generador)"),
                          {"id": e.id, "lunes": e.lunes, "domingo": e.domingo, "version": e.version, "publicado_en": e.publicado_en, "corte": e.corte,
                           "titulo": e.titulo, "resumen": json.dumps(list(e.resumen), ensure_ascii=False), "sha256": e.sha256, "paginas": e.paginas,
                           "pdf": datos, "generador": GENERADOR})
        except IntegrityError as x:
            raise FileExistsError(f"ya existe {e.id} o esa versión de la semana: las ediciones publicadas no se reemplazan") from x


def almacen():
    """La carpeta de FRI_ARCHIVO_SEMANAL si está definida (vista previa); si no, la base del dashboard."""
    propia = os.environ.get("FRI_ARCHIVO_SEMANAL")
    if propia:
        return Carpeta(Path(propia))
    if not os.environ.get("DATABASE_URL"):
        raise SinAlmacenamiento("sin base de datos configurada")
    from models import get_engine
    return Base(get_engine())


# ---------------------------------------------------------------------------
# API usada por la interfaz, el generador y el cron
# ---------------------------------------------------------------------------
def ediciones() -> list[tuple[EdicionArchivada, bool]]:
    """[(edición, íntegra)] de la más reciente a la más antigua (semana y versión). Sin almacenamiento: lista vacía."""
    try:
        lista = almacen().ediciones()
    except Exception:  # noqa: BLE001  sin tabla, sin base o base caída: la pantalla lo dice y sigue funcionando
        return []
    return sorted(lista, key=lambda x: (x[0].lunes, x[0].version), reverse=True)


def estado() -> str:
    """Por qué no hay ediciones, si no las hay ("" si el almacenamiento está disponible)."""
    try:
        almacen().ediciones()
        return ""
    except SinAlmacenamiento as e:
        return str(e)
    except Exception as e:  # noqa: BLE001
        return f"no se pudo leer el archivo de informes ({type(e).__name__})"


def leer(e: EdicionArchivada) -> bytes:
    datos = almacen().pdf(e)
    if _huella(datos) != e.sha256:
        raise ValueError("el archivo no coincide con su huella publicada")
    return datos


def existe_semana(lunes: str) -> bool:
    return any(e.lunes == lunes and not e.prueba for e, _ in ediciones())


def publicar(datos: bytes, lunes: str, domingo: str, corte: str, titulo: str, resumen: list[str], paginas: int, prueba: bool,
             correccion: bool = False) -> EdicionArchivada:
    """Agrega una edición. Si la semana ya tiene una: error (evita duplicados), salvo `correccion`, que agrega la versión siguiente.
    Las ediciones de prueba solo se guardan en una carpeta local."""
    a = almacen()
    if prueba and not isinstance(a, Carpeta):
        raise SinAlmacenamiento("las ediciones de prueba no se guardan en la base: usa FRI_ARCHIVO_SEMANAL o --salida")
    previas = [e for e, _ in a.ediciones() if e.lunes == lunes and e.prueba == prueba]
    if previas and not correccion:
        raise FileExistsError(f"ya existe la edición de la semana del {lunes}: las ediciones publicadas no se reemplazan")
    version = max((e.version for e in previas), default=0) + 1
    e = EdicionArchivada(identificador(domingo, version, prueba), lunes, domingo, version, datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         corte, titulo, tuple(resumen), _huella(datos), paginas, prueba)
    a.guardar(e, datos)
    return e


__all__ = ["EdicionArchivada", "SinAlmacenamiento", "Carpeta", "Base", "ediciones", "estado", "leer", "existe_semana", "publicar"]
