"""Genera y archiva la edición semanal del informe de mercados con los datos de la base del dashboard.

    python scripts/generar_informe_semanal.py [--corte AAAA-MM-DD] [--prueba] [--salida archivo.pdf]

Se ejecuta a mano. NO forma parte del cron: programarlo los domingos 10:00 requiere la autorización de la propietaria.
Lee la base en solo lectura (mismas consultas que el dashboard). Escribe el PDF en informes/semanal/ y su huella en el índice;
nunca reemplaza una edición existente. Respeta FRI_YAHOO_AUTORIZADO: sin autorización, la edición no usa precios de Yahoo."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from sqlalchemy import text

import archivo_semanal
import informe_semanal
import politica_fuentes as pf
import reloj


def cargar():
    from models import get_engine
    motor = get_engine()
    macro = pd.read_sql("SELECT nombre, fecha, valor FROM series_macro", motor)
    tickers = [t for t, _ in informe_semanal.INDICES]
    precios = (pd.read_sql(text("SELECT ticker, fecha, precio_cierre, volumen FROM precios_acciones WHERE ticker = ANY(:t)"), motor, params={"t": tickers})
               if pf.yahoo_autorizado() else pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"]))
    briefs = pd.read_sql("SELECT fecha, contenido, generado_en FROM brief_diario ORDER BY fecha DESC", motor)
    return pf.filtrar_series_macro(macro), precios, briefs


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--corte", default=reloj.hoy_santiago().isoformat())
    a.add_argument("--prueba", action="store_true")
    a.add_argument("--salida", help="solo escribe el PDF en esta ruta, sin archivarlo")
    args = a.parse_args()
    macro, precios, briefs = cargar()
    ed = informe_semanal.construir(macro, precios, briefs, args.corte, prueba=args.prueba)
    datos = informe_semanal.pdf(ed)
    if args.salida:
        open(args.salida, "wb").write(datos)
        print(f"PDF escrito en {args.salida} (no archivado)")
        return
    e = archivo_semanal.publicar(datos, ed.lunes.isoformat(), ed.domingo.isoformat(), ed.corte.date().isoformat(), "Informe semanal de mercados",
                                 ed.resumen, informe_semanal.paginas(datos), args.prueba)
    print(f"Edición archivada: {e.archivo} · SHA-256 {e.sha256}")


if __name__ == "__main__":
    main()
