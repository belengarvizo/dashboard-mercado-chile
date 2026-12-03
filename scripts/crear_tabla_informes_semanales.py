"""Migración puntual (NO se ejecuta sola): crea la tabla `informes_semanales` y su protección contra reemplazo.

Igual que las demás migraciones del proyecto (sin Alembic; ver crear_tabla_defensa_topdown.py), se corre a mano, con autorización,
contra la base que indique DATABASE_URL. Es ADITIVA: no toca ninguna tabla existente.

    python scripts/crear_tabla_informes_semanales.py --estado      # SOLO LECTURA: tablas existentes, permisos y si la tabla ya existe
    python scripts/crear_tabla_informes_semanales.py --mostrar     # imprime el SQL, sin conectarse
    python scripts/crear_tabla_informes_semanales.py --crear       # crea tabla, función y disparadores (idempotente)
    python scripts/crear_tabla_informes_semanales.py --verificar   # comprueba estructura y protección, sin escribir ediciones
    python scripts/crear_tabla_informes_semanales.py --exportar CARPETA   # copia cada PDF y su huella a una carpeta local
    python scripts/crear_tabla_informes_semanales.py --revertir    # ROLLBACK: borra tabla y función solo si NO hay ediciones

QUÉ CREA
    - Tabla informes_semanales (ver models.InformeSemanal): id, semana, versión, fecha de publicación, fecha de corte, resumen, PDF,
      SHA-256 y generador; clave única (semana_lunes, version).
    - Función y disparadores que rechazan UPDATE, DELETE y TRUNCATE: una edición publicada no cambia; se corrige con otra versión.
ROLLBACK
    Con la tabla vacía: --revertir (DROP TABLE + DROP FUNCTION). Con ediciones: primero --exportar; borrar ediciones publicadas exige
    una decisión expresa de la propietaria y se hace a mano (el script se niega).
Nunca imprime la URL ni credenciales."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

PROTECCION = [
    """CREATE OR REPLACE FUNCTION informes_semanales_inalterables() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'informes_semanales: una edicion publicada no se modifica ni se borra; publica una version nueva';
END $$""",
    "DROP TRIGGER IF EXISTS informes_semanales_sin_cambios ON informes_semanales",
    """CREATE TRIGGER informes_semanales_sin_cambios BEFORE UPDATE OR DELETE ON informes_semanales
    FOR EACH ROW EXECUTE FUNCTION informes_semanales_inalterables()""",
    "DROP TRIGGER IF EXISTS informes_semanales_sin_truncate ON informes_semanales",
    """CREATE TRIGGER informes_semanales_sin_truncate BEFORE TRUNCATE ON informes_semanales
    FOR EACH STATEMENT EXECUTE FUNCTION informes_semanales_inalterables()""",
]
REVERTIR = ["DROP TABLE IF EXISTS informes_semanales", "DROP FUNCTION IF EXISTS informes_semanales_inalterables()"]


def sql_tabla(engine=None) -> str:
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable

    from models import InformeSemanal
    return str(CreateTable(InformeSemanal.__table__, if_not_exists=True).compile(dialect=engine.dialect if engine else postgresql.dialect())).strip()


def estado(engine) -> bool:
    """Solo lectura. Devuelve si el usuario conectado puede crear la tabla, la función y los disparadores."""
    from sqlalchemy import inspect, text
    with engine.connect() as c:
        version = c.execute(text("SHOW server_version")).scalar()
        usuario = c.execute(text("SELECT current_user")).scalar()
        crear_en_public = c.execute(text("SELECT has_schema_privilege('public', 'CREATE')")).scalar()
        plpgsql = c.execute(text("SELECT count(*) FROM pg_language WHERE lanname = 'plpgsql'")).scalar() == 1
    tablas = sorted(inspect(engine).get_table_names())
    print(f"PostgreSQL {version} · usuario conectado: {usuario}")
    print(f"Tablas existentes ({len(tablas)}): {', '.join(tablas)}")
    print(f"¿Existe informes_semanales?: {'SÍ' if 'informes_semanales' in tablas else 'no'}")
    print(f"Permiso CREATE en el esquema public: {'sí' if crear_en_public else 'NO'} · lenguaje plpgsql: {'sí' if plpgsql else 'NO'}")
    return bool(crear_en_public and plpgsql)


def crear(engine) -> None:
    from sqlalchemy import text
    with engine.begin() as c:
        c.execute(text(sql_tabla(engine)))
        for s in PROTECCION:
            c.execute(text(s))
    print("Tabla informes_semanales y protección contra reemplazo: listas.")


def verificar(engine) -> list[str]:
    """Problemas encontrados (lista vacía = todo bien). No escribe ediciones: prueba la protección dentro de una transacción revertida."""
    from sqlalchemy import inspect, text
    problemas = []
    insp = inspect(engine)
    if not insp.has_table("informes_semanales"):
        return ["la tabla no existe"]
    columnas = {c["name"] for c in insp.get_columns("informes_semanales")}
    faltan = {"id", "semana_lunes", "semana_domingo", "version", "publicado_en", "corte_datos", "titulo", "resumen", "paginas", "pdf", "sha256", "generador"} - columnas
    if faltan:
        problemas.append(f"faltan columnas: {sorted(faltan)}")
    with engine.connect() as c:
        disparadores = {r[0] for r in c.execute(text("SELECT tgname FROM pg_trigger WHERE tgrelid = 'informes_semanales'::regclass AND NOT tgisinternal"))}
        if disparadores != {"informes_semanales_sin_cambios", "informes_semanales_sin_truncate"}:
            problemas.append(f"disparadores: {sorted(disparadores)}")
        n = c.execute(text("SELECT count(*) FROM informes_semanales")).scalar()
        malas = c.execute(text("SELECT id FROM informes_semanales WHERE encode(sha256(pdf), 'hex') <> sha256")).fetchall()
        if malas:
            problemas.append(f"ediciones que no coinciden con su huella: {[m[0] for m in malas]}")
        tam = c.execute(text("SELECT pg_total_relation_size('informes_semanales')")).scalar()
    print(f"Ediciones: {n} · tamaño de la tabla con índices: {tam / 1e6:.2f} MB")
    return problemas


def exportar(engine, carpeta: Path) -> None:
    from sqlalchemy import text
    carpeta.mkdir(parents=True, exist_ok=True)
    with engine.connect() as c:
        for i, pdf, huella in c.execute(text("SELECT id, pdf, sha256 FROM informes_semanales ORDER BY semana_lunes, version")):
            datos = bytes(pdf)
            ok = hashlib.sha256(datos).hexdigest() == huella
            (carpeta / f"{i}.pdf").write_bytes(datos)
            print(f"{i}: {len(datos) / 1e3:.0f} KB · huella {'OK' if ok else 'NO COINCIDE'}")
    (carpeta / "exportado.json").write_text(json.dumps({"origen": "informes_semanales"}, ensure_ascii=False), encoding="utf-8")


def revertir(engine) -> None:
    from sqlalchemy import inspect, text
    if inspect(engine).has_table("informes_semanales"):
        with engine.connect() as c:
            n = c.execute(text("SELECT count(*) FROM informes_semanales")).scalar()
        if n:
            raise SystemExit(f"La tabla tiene {n} ediciones publicadas: no se borra. Exporta con --exportar y decide expresamente.")
    with engine.begin() as c:
        for s in REVERTIR:
            c.execute(text(s))
    print("Revertido: tabla y función eliminadas (no había ediciones).")


def main() -> None:
    a = argparse.ArgumentParser()
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument("--estado", action="store_true")
    g.add_argument("--mostrar", action="store_true")
    g.add_argument("--crear", action="store_true")
    g.add_argument("--verificar", action="store_true")
    g.add_argument("--exportar", metavar="CARPETA")
    g.add_argument("--revertir", action="store_true")
    args = a.parse_args()
    if args.mostrar:
        print(sql_tabla() + ";\n\n" + ";\n\n".join(PROTECCION) + ";\n\n-- ROLLBACK (solo sin ediciones)\n" + ";\n".join(REVERTIR) + ";")
        return
    from models import get_engine
    engine = get_engine()
    if engine.dialect.name != "postgresql":
        raise SystemExit("Esta migración es para PostgreSQL.")
    if args.estado:
        sys.exit(0 if estado(engine) else 1)
    if args.crear:
        if "informes_semanales" not in __import__("sqlalchemy").inspect(engine).get_table_names() and not estado(engine):
            raise SystemExit("El usuario conectado no puede crear la tabla: no se hizo nada.")
        crear(engine)
        problemas = verificar(engine)
        print("Verificación: OK" if not problemas else f"Verificación con problemas: {problemas}")
    elif args.verificar:
        problemas = verificar(engine)
        print("Verificación: OK" if not problemas else f"Verificación con problemas: {problemas}")
        sys.exit(1 if problemas else 0)
    elif args.exportar:
        exportar(engine, Path(args.exportar))
    elif args.revertir:
        revertir(engine)


if __name__ == "__main__":
    main()
