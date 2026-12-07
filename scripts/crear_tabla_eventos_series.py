"""Migración puntual (NO se ejecuta sola): crea la tabla `series_macro_eventos` (revisiones y notas oficiales de las series).

Igual que crear_tabla_informes_semanales.py: sin Alembic, se corre a mano, con autorización, contra la base de DATABASE_URL.
Es ADITIVA: no toca series_macro ni ninguna otra tabla. Producción requiere autorización expresa de la propietaria.

    python scripts/crear_tabla_eventos_series.py --estado      # SOLO LECTURA: permisos y si la tabla existe
    python scripts/crear_tabla_eventos_series.py --mostrar     # imprime el SQL, sin conectarse
    python scripts/crear_tabla_eventos_series.py --crear       # crea tabla e índice (idempotente)
    python scripts/crear_tabla_eventos_series.py --verificar   # estructura y conteo, sin escribir
    python scripts/crear_tabla_eventos_series.py --revertir    # ROLLBACK: borra la tabla solo si está VACÍA
Nunca imprime la URL ni credenciales."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

TABLA = "series_macro_eventos"
COLUMNAS = {"id", "codigo_serie", "fecha", "tipo", "valor_anterior", "valor_nuevo", "nota", "condicion", "detectado_en"}


def sql(engine=None) -> list[str]:
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateIndex, CreateTable
    from models import SerieMacroEvento
    d = engine.dialect if engine is not None else postgresql.dialect()
    t = SerieMacroEvento.__table__
    return [str(CreateTable(t, if_not_exists=True).compile(dialect=d)).strip()] + \
           [str(CreateIndex(i, if_not_exists=True).compile(dialect=d)).strip() for i in t.indexes]


def estado(engine) -> bool:
    from sqlalchemy import inspect, text
    with engine.connect() as c:
        usuario = c.execute(text("SELECT current_user")).scalar()
        crear = c.execute(text("SELECT has_schema_privilege('public', 'CREATE')")).scalar()
    existe = inspect(engine).has_table(TABLA)
    print(f"Usuario conectado: {usuario} · ¿existe {TABLA}?: {'SÍ' if existe else 'no'} · permiso CREATE: {'sí' if crear else 'NO'}")
    return bool(crear)


def crear(engine) -> None:
    from sqlalchemy import text
    with engine.begin() as c:
        for s in sql(engine):
            c.execute(text(s))
    print(f"Tabla {TABLA} e índice: listos.")


def verificar(engine) -> list[str]:
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    if not insp.has_table(TABLA):
        return ["la tabla no existe"]
    faltan = COLUMNAS - {c["name"] for c in insp.get_columns(TABLA)}
    problemas = [f"faltan columnas: {sorted(faltan)}"] if faltan else []
    with engine.connect() as c:
        n = c.execute(text(f"SELECT tipo, count(*) FROM {TABLA} GROUP BY tipo")).fetchall()
    print(f"Eventos por tipo: {dict(n) or 'ninguno'}")
    return problemas


def revertir(engine) -> None:
    from sqlalchemy import inspect, text
    if inspect(engine).has_table(TABLA):
        with engine.connect() as c:
            n = c.execute(text(f"SELECT count(*) FROM {TABLA}")).scalar()
        if n:
            raise SystemExit(f"La tabla tiene {n} eventos registrados: no se borra sin una decisión expresa.")
    with engine.begin() as c:
        c.execute(text(f"DROP TABLE IF EXISTS {TABLA}"))
    print("Revertido: tabla eliminada (estaba vacía).")


def main() -> None:
    a = argparse.ArgumentParser()
    g = a.add_mutually_exclusive_group(required=True)
    for op in ("--estado", "--mostrar", "--crear", "--verificar", "--revertir"):
        g.add_argument(op, action="store_true")
    args = a.parse_args()
    if args.mostrar:
        print(";\n".join(sql()) + ";")
        return
    from models import get_engine
    engine = get_engine()
    if args.estado:
        estado(engine)
    elif args.crear:
        if not estado(engine):
            raise SystemExit("Sin permiso CREATE: no se crea nada.")
        crear(engine)
        print("Verificación:", verificar(engine) or "OK")
    elif args.verificar:
        p = verificar(engine)
        print("Verificación:", p or "OK")
        if p:
            raise SystemExit(1)
    elif args.revertir:
        revertir(engine)


if __name__ == "__main__":
    main()
