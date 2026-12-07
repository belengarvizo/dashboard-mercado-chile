"""Minuta de Riesgo Financiero, A PEDIDO (no hay automatización ni paso del cron). Solo LEE datos; escribe en el archivo local.

    python scripts/generar_minuta_riesgo.py --corte 2026-12-03 --sqlite C:/Users/.../FRI-local/fri2_datos.sqlite
    python scripts/generar_minuta_riesgo.py --aprobar MRF-2026-12-03-v1 --revisora "Nombre"      # revisión manual
    python scripts/generar_minuta_riesgo.py --listar

--sqlite: base local (vista previa). Sin --sqlite, lee la base de DATABASE_URL (solo SELECT). El archivo de ediciones es la carpeta de
FRI_ARCHIVO_MINUTAS (por defecto FRI-local/minutas). Una edición es BORRADOR hasta que una persona la aprueba; aprobar no regenera
ni reescribe el PDF. Nunca imprime URLs ni credenciales."""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")


def _macro(sqlite_path: str | None):
    import pandas as pd
    if sqlite_path:
        con = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
        return pd.read_sql("SELECT nombre, fecha, valor FROM series_macro", con)
    from models import get_engine
    return pd.read_sql("SELECT nombre, fecha, valor FROM series_macro", get_engine())


def _eventos(sqlite_path: str | None):
    """Filas de series_macro_eventos si la tabla existe (solo lectura); None si no existe."""
    import pandas as pd
    sql = "SELECT codigo_serie, fecha, tipo, valor_anterior, valor_nuevo, nota, condicion, detectado_en FROM series_macro_eventos"
    if sqlite_path:
        con = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'series_macro_eventos'").fetchone():
            return None
        return pd.read_sql(sql, con)
    from sqlalchemy import inspect
    from models import get_engine
    e = get_engine()
    return pd.read_sql(sql, e) if inspect(e).has_table("series_macro_eventos") else None


def main() -> None:
    import minuta_riesgo as mr
    a = argparse.ArgumentParser()
    a.add_argument("--corte")
    a.add_argument("--version", type=int, default=1)
    a.add_argument("--sqlite")
    a.add_argument("--aprobar")
    a.add_argument("--revisora", default="")
    a.add_argument("--listar", action="store_true")
    args = a.parse_args()
    archivo = mr.ArchivoMinutas()
    if args.listar:
        for e, integra in archivo.ediciones():
            print(f"{e.id:22s} {e.estado:9s} corte {e.corte} · {e.paginas} p. · {'íntegra' if integra else 'NO COINCIDE CON SU HUELLA'}")
        return
    if args.aprobar:
        if not args.revisora.strip():
            raise SystemExit("La aprobación exige el nombre de quien revisó (--revisora).")
        e = archivo.aprobar(args.aprobar, args.revisora.strip())
        print(f"{e.id} aprobada por {e.aprobada_por} el {e.aprobada_en} (mismo PDF, huella {e.sha256[:12]}…)")
        return
    if not args.corte:
        raise SystemExit("Indica --corte AAAA-MM-DD.")
    m = mr.construir(_macro(args.sqlite), args.corte, args.version, eventos=_eventos(args.sqlite))
    e = archivo.guardar_borrador(m, mr.pdf(m))
    print(f"Borrador {e.id}: {e.paginas} páginas · {archivo.ruta / e.archivo}")
    print(f"Registro de reproducibilidad: {archivo.ruta / e.registro}")


if __name__ == "__main__":
    main()
