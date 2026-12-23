"""Migración puntual: agrega la columna `resumen` (TEXT, nullable)
a la tabla `noticias` en la BD de producción (Railway).

El proyecto no usa Alembic; las tablas se crean con create_all (aditivo, no
altera columnas), así que una columna nueva sobre una tabla existente hay que
agregarla a mano una vez. Idempotente: si la columna ya existe, no hace nada.

Uso (con el .env apuntando a Railway):
    python scripts/agregar_columna_resumen_noticias.py

Debe correr ANTES de desplegar el código del Daily Brief (models.Noticia ya declara la columna).
"""
import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

from sqlalchemy import text
from models import get_engine

DDL = "ALTER TABLE noticias ADD COLUMN IF NOT EXISTS resumen TEXT"


def main() -> None:
    engine = get_engine()
    url = str(engine.url)
    if "rlwy.net" not in url and "railway" not in url:       # dirección pública (*.proxy.rlwy.net) o interna de Railway
        print(f"AVISO: DATABASE_URL no parece de Railway (no se muestra: lleva la credencial). Abortando por seguridad.")
        sys.exit(1)

    with engine.begin() as conn:
        conn.execute(text(DDL))
        cols = conn.execute(text(
            "SELECT column_name, data_type, is_nullable "
            "FROM information_schema.columns "
            "WHERE table_name = 'noticias' ORDER BY ordinal_position"
        )).fetchall()

    print("Columnas de noticias ahora:")
    for nombre, tipo, nullable in cols:
        print(f"  - {nombre}: {tipo} (nullable={nullable})")
    if any(c[0] == "resumen" for c in cols):
        print("OK: la columna resumen está presente.")
    else:
        print("ERROR: la columna resumen NO aparece tras el ALTER.")
        sys.exit(1)


if __name__ == "__main__":
    main()
