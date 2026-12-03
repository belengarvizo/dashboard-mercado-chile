"""Genera y archiva la edición semanal del informe de mercados con los datos de la base del dashboard.

    python scripts/generar_informe_semanal.py [--corte AAAA-MM-DD] [--prueba] [--correccion] [--salida revision.pdf]
    python scripts/generar_informe_semanal.py --publicar revision.pdf      (archiva el PDF ya revisado, sin regenerarlo)

Generación A MANO (la automática es scripts/publicar_informe_semanal.py, paso del cron apagado por defecto).
Lee la base con las mismas consultas que el dashboard y guarda la edición en el archivo (archivo_semanal: la tabla
informes_semanales, o la carpeta de FRI_ARCHIVO_SEMANAL en la vista previa). Nunca reemplaza una edición: --correccion agrega una
versión nueva de la semana. --prueba solo se guarda en una carpeta local o con --salida. Respeta FRI_YAHOO_AUTORIZADO: sin él, la
edición no usa precios de Yahoo y lo dice."""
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


def publicar_revisado(ruta: str, correccion: bool = False):
    """Archiva EXACTAMENTE el PDF que la propietaria revisó (el de --salida), comprobando su huella contra la ficha que lo acompaña."""
    import hashlib
    import json
    ficha = json.loads(open(ruta + ".json", encoding="utf-8").read())
    datos = open(ruta, "rb").read()
    if hashlib.sha256(datos).hexdigest() != ficha["sha256"]:
        raise SystemExit("El PDF no coincide con el que se generó para revisión: no se publica.")
    if ficha["prueba"]:
        raise SystemExit("Es una edición de prueba: no se publica en el archivo oficial.")
    return archivo_semanal.publicar(datos, ficha["lunes"], ficha["domingo"], ficha["corte"], "Informe semanal de mercados", ficha["resumen"],
                                    ficha["paginas"], False, correccion=correccion)


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--corte", default=reloj.hoy_santiago().isoformat())
    a.add_argument("--prueba", action="store_true")
    a.add_argument("--correccion", action="store_true", help="agrega una versión nueva de una semana que ya tiene edición")
    a.add_argument("--salida", help="solo escribe el PDF (y su ficha .json) en esta ruta, para revisarlo; no lo archiva")
    a.add_argument("--publicar", metavar="PDF", help="archiva el PDF ya revisado que generó --salida, sin volver a generarlo")
    args = a.parse_args()
    if args.publicar:
        e = publicar_revisado(args.publicar, args.correccion)
        print(f"Edición archivada: {e.id} · SHA-256 {e.sha256}")
        return
    macro, precios, briefs = cargar()
    ed = informe_semanal.construir(macro, precios, briefs, args.corte, prueba=args.prueba)
    datos = informe_semanal.pdf(ed)
    if args.salida:
        import hashlib
        import json
        open(args.salida, "wb").write(datos)
        ficha = {"lunes": ed.lunes.isoformat(), "domingo": ed.domingo.isoformat(), "corte": ed.corte.date().isoformat(), "resumen": ed.resumen,
                 "paginas": informe_semanal.paginas(datos), "prueba": args.prueba, "sha256": hashlib.sha256(datos).hexdigest()}
        open(args.salida + ".json", "w", encoding="utf-8").write(json.dumps(ficha, ensure_ascii=False, indent=1))
        print(f"PDF para revisión en {args.salida} ({ficha['paginas']} páginas; no archivado). Para publicarlo tal cual: --publicar {args.salida}")
        return
    e = archivo_semanal.publicar(datos, ed.lunes.isoformat(), ed.domingo.isoformat(), ed.corte.date().isoformat(), "Informe semanal de mercados",
                                 ed.resumen, informe_semanal.paginas(datos), args.prueba, correccion=args.correccion)
    print(f"Edición archivada: {e.archivo} · SHA-256 {e.sha256}")


if __name__ == "__main__":
    main()
