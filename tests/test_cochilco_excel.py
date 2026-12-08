"""Cochilco (Etapa 3): lectores de los históricos en Excel y paso semanal del cron. Offline (planillas sintéticas en memoria)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import io
import os
import sys
from datetime import date, datetime

import pytest

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import fuente_cochilco as fc  # noqa: E402


def _xlsx(filas):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    for f in filas:
        wb.active.append(f)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_lee_la_columna_por_encabezado_convierte_unidades_y_corta_ceros_futuros():
    datos = _xlsx([["Comisión Chilena del Cobre"], ["MES - AÑO", "BML (cUS$/lb)", "COMEX (cUS$/lb)"],
                   [datetime(2024, 11, 1), 410.0, 415.0], [datetime(2024, 12, 1), 404.583, "N.D."],
                   [datetime(2025, 1, 1), 0, 0], [datetime(2025, 2, 1), 0, 0]])
    bml = fc.leer_serie_excel(datos, "BML (cUS$/lb)", 0.01)
    assert [o["fecha"] for o in bml] == [date(2024, 11, 1), date(2024, 12, 1)] and bml[-1]["valor"] == pytest.approx(4.04583)
    assert len(fc.leer_serie_excel(datos, "COMEX (cUS$/lb)", 0.01)) == 1            # «N.D.» se omite
    with pytest.raises(ValueError):
        fc.leer_serie_excel(datos, "Columna inexistente")


def test_enlace_por_titulo_tolera_acentos_descompuestos():
    html = '<a href="https://x/produccion.xlsx"><span>Producción de Cobre Mina por Empresa Mensual</span></a>'
    assert fc.enlace_por_titulo(html, "Producción de Cobre Mina por Empresa Mensual") == "https://x/produccion.xlsx"


def test_paso_semanal_no_critico_y_no_duplica_al_bcch():
    import scripts.actualizar_cochilco as ac
    import scripts.actualizar_todo as at
    assert ac.toca(date(2026, 12, 7)) and not ac.toca(date(2026, 12, 8))
    paso = next(p for p in at.PASOS if p.fuente == "cochilco")
    assert paso.critico is False and at.LIMITE_SEGUNDOS_POR_FUENTE["cochilco"] > 0
    assert all(c.startswith("COCHILCO.") for c in fc.SERIES_EXCEL)                 # el cobre diario sigue siendo el del BCCh
