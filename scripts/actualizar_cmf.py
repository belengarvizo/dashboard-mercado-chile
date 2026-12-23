"""Paso del cron (FRI 2.0 · Banca): descarga los reportes mensuales públicos de la CMF que aún no están en la base.

Solo pide los meses que faltan (normalmente uno al mes por tipo), con una pausa entre descargas. Guarda en series_macro con
la misma función idempotente que las demás series (actualizar_bcch.guardar_observaciones). Ver fuente_cmf.py.
    python scripts/actualizar_cmf.py [--meses 25]"""
from __future__ import annotations

import argparse
import os
import sys
import time
from collections import defaultdict

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import requests

import fuente_cmf as cmf

ENCABEZADOS = {"User-Agent": "FRI-dashboard (estadisticas publicas CMF)"}
PAUSA_SEG = 1.5
MESES_POR_DEFECTO = 25
DIAS_SIN_CONSULTAR = 40      # la CMF publica un mes por vez: si el último guardado es reciente, no se consulta nada


def hay_que_consultar(ya: dict[str, set], hoy=None) -> bool:
    from datetime import date
    hoy = hoy or date.today()
    ultimos = [max(f) for f in ya.values() if f]
    return len(ultimos) < len(cmf.LISTADOS) or (hoy - min(ultimos)).days > DIAS_SIN_CONSULTAR


def meses_guardados(session) -> dict[str, set]:
    from sqlalchemy import text
    salida = {}
    for tipo, lista in cmf.INDICADORES.items():
        cod = cmf.codigo(lista[0][0], cmf.SISTEMA)
        salida[tipo] = {r[0] for r in session.execute(text("SELECT fecha FROM series_macro WHERE codigo_serie = :c"), {"c": cod})}
    return salida


def obtener(meses: int, ya: dict[str, set], descargar=None) -> tuple[list[dict], list[str]]:
    """Filas nuevas y avisos. `descargar(url) -> bytes` se puede reemplazar en pruebas."""
    descargar = descargar or (lambda u: requests.get(u, headers=ENCABEZADOS, timeout=60).content)
    filas, avisos = [], []
    for tipo, listado in cmf.LISTADOS.items():
        html = descargar(f"{cmf.BASE}w4-propertyvalue-{listado}.html").decode("utf-8", errors="replace")
        publicados = cmf.reportes(html, tipo)
        if not publicados:      # el listado nunca está vacío: si no se reconoce ninguno, cambió el sitio y hay que avisar
            raise RuntimeError(f"CMF: no se reconoció ningún reporte en el listado «{tipo}»; pudo cambiar el formato del sitio")
        for fecha, aid in publicados[:meses]:
            if fecha in ya.get(tipo, set()):
                continue
            nuevas, faltan = cmf.parsear(descargar(cmf.url_archivo(aid)), tipo, fecha)
            filas += nuevas
            avisos += sorted({f"{tipo} {fecha:%Y-%m}: {f['nombre']}: {f['nota']}" for f in nuevas if f.get("nota")})
            if faltan:
                avisos.append(f"{tipo} {fecha:%Y-%m}: indicadores no encontrados {faltan}")
            time.sleep(PAUSA_SEG)
    return filas, avisos


def actualizar_estadisticas_cmf(meses: int = MESES_POR_DEFECTO) -> None:
    try:
        from scripts.actualizar_bcch import guardar_observaciones
    except ImportError:
        from actualizar_bcch import guardar_observaciones
    from models import get_session
    session = get_session()
    try:
        ya = meses_guardados(session)
        if not hay_que_consultar(ya):
            print("CMF: el último mes guardado es reciente; no se consulta la CMF hoy.")
            return
        filas, avisos = obtener(meses, ya)
        por_codigo, notas = defaultdict(list), defaultdict(dict)
        for f in filas:
            por_codigo[(f["codigo"], f["nombre"])].append({"fecha": f["fecha"], "valor": f["valor"]})
            if f.get("nota"):
                notas[f["codigo"]][f["fecha"]] = f["nota"]          # notas oficiales de la CMF (p. ej. «Información en revisión.»)
        for (cod, nom), obs in por_codigo.items():
            guardar_observaciones(session, cod, nom, "mensual", obs, notas.get(cod))
        session.commit()
        print(f"CMF: {len(filas)} observaciones nuevas en {len(por_codigo)} series.")
        for a in avisos:
            print("  aviso:", a)
    finally:
        session.close()


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--meses", type=int, default=MESES_POR_DEFECTO)
    actualizar_estadisticas_cmf(a.parse_args().meses)
