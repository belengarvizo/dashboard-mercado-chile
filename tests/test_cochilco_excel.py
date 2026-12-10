"""Cochilco: lector del Excel de producción chilena de cobre, paso semanal del cron y bloque en Materias primas. Offline."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import io
import os
import sys
from datetime import date, datetime

import pytest

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import fuente_cochilco as fc  # noqa: E402


@pytest.fixture(autouse=True)
def _entorno_aislado():
    """La app de prueba fija FRI_INTERFAZ y FRI_YAHOO_AUTORIZADO en el proceso: se restauran al terminar cada prueba para no
    contaminar las suites que corren después (las de FRI 1.0 esperan su propio entorno)."""
    claves = ("FRI_INTERFAZ", "FRI_YAHOO_AUTORIZADO")
    antes = {k: os.environ.get(k) for k in claves}
    yield
    for k, v in antes.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _xlsx(filas):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    for f in filas:
        wb.active.append(f)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_lee_la_columna_por_encabezado_y_corta_ceros_futuros():
    datos = _xlsx([["Comisión Chilena del Cobre"], ["MES - AÑO", "CODELCO", "TOTAL CHILE"],
                   [datetime(2026, 8, 1), 120.0, 410.5], [datetime(2026, 9, 1), "N.D.", 385.11],
                   [datetime(2026, 10, 1), 0, 0], [datetime(2026, 11, 1), 0, 0]])
    serie = fc.leer_serie_excel(datos, "TOTAL CHILE")
    assert [o["fecha"] for o in serie] == [date(2026, 8, 1), date(2026, 9, 1)] and serie[-1]["valor"] == pytest.approx(385.11)
    assert len(fc.leer_serie_excel(datos, "CODELCO")) == 1                          # «N.D.» se omite, no se rellena
    with pytest.raises(ValueError):
        fc.leer_serie_excel(datos, "Columna inexistente")


def test_enlace_por_titulo_tolera_acentos_descompuestos():
    html = '<a href="https://x/produccion.xlsx"><span>Produccio\u0301n de Cobre Mina por Empresa Mensual</span></a>'
    assert fc.enlace_por_titulo(html, "Producción de Cobre Mina por Empresa Mensual") == "https://x/produccion.xlsx"


def test_solo_produccion_y_sin_los_precios_que_cochilco_dejo_de_actualizar():
    """10-12-2026: los Excel de precios e inventarios llegan a dic-2024; solo se carga la producción (al día)."""
    assert list(fc.SERIES_EXCEL) == ["COCHILCO.PROD.CU.CHILE.M"]


def test_paso_semanal_no_critico():
    import scripts.actualizar_cochilco as ac
    import scripts.actualizar_todo as at
    assert ac.toca(date(2026, 12, 7)) and not ac.toca(date(2026, 12, 8))           # lunes sí, martes no
    paso = next(p for p in at.PASOS if p.fuente == "cochilco")
    assert paso.critico is False and at.LIMITE_SEGUNDOS_POR_FUENTE["cochilco"] > 0


def _app(con_datos):
    """Solo el bloque de Cochilco (fri2.nacional._produccion_cobre): no corre la interfaz completa, que cambia la paleta
    compartida de FRI 1.0 (fri.estilos) y contaminaría la prueba de su hoja de estilos."""
    import pandas as pd
    import fuente_cochilco as fc
    from fri2 import nacional
    f = pd.date_range("2024-01-01", "2026-09-01", freq="MS")
    macro = pd.DataFrame({"nombre": fc.NOMBRE_PRODUCCION, "fecha": f.date, "valor": [400.0 + i for i in range(len(f))]}) if con_datos         else pd.DataFrame(columns=["nombre", "fecha", "valor"])
    nacional._produccion_cobre({"macro": lambda: macro})


def test_materias_primas_incluye_el_bloque_de_cochilco_antes_de_lo_de_siempre():
    import inspect
    from fri2 import nacional
    assert 'varias(_produccion_cobre, clasica("Commodities"))' in inspect.getsource(nacional.pestanas)


@pytest.mark.parametrize("con_datos", [True, False])
def test_materias_primas_muestra_la_produccion_de_cochilco(con_datos):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_function(_app, args=(con_datos,), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    texto = " ".join(m.value for m in at.markdown)
    assert "Producción chilena de cobre" in texto
    if con_datos:
        assert "Producción de cobre de mina" in texto and "432,0" in texto and at.get("plotly_chart")   # sep-2026 = 400 + 32
    else:
        assert "el cron los carga los lunes" in texto
