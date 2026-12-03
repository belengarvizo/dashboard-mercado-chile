"""M-Y1: mitigación de la dependencia de Yahoo Finance (politica_fuentes.py).

QUÉ SE PRUEBA (con la variable QUITADA, que es el modo predeterminado de producción)
    - Sin FRI_YAHOO_AUTORIZADO=si no está autorizado; solo valores explícitos lo habilitan.
    - Cron: no se descargan precios de Yahoo, las series de tasas de Yahoo salen de los trabajos, el paso se omite y el
      resumen diario no lee precios_acciones.
    - Web: no se lee precios_acciones, se filtran las series de Yahoo, no hay consultas en vivo (opciones, precios), las
      secciones dependientes muestran el aviso y los panoramas de Mercados y Riesgo no calculan.
    - No se borra nada: ningún archivo de la mitigación contiene DELETE, DROP ni TRUNCATE.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import importlib
import os
import sys

import pandas as pd
import pytest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.append(RAIZ)

import politica_fuentes as pf  # noqa: E402


@pytest.fixture
def sin_autorizacion(monkeypatch):
    monkeypatch.delenv(pf.VARIABLE, raising=False)
    yield


@pytest.mark.parametrize("valor, esperado", [("si", True), ("Sí", True), ("true", True), ("1", True),
                                              ("no", False), ("", False), ("autorizado", False)])
def test_solo_un_valor_explicito_autoriza(monkeypatch, valor, esperado):
    monkeypatch.setenv(pf.VARIABLE, valor)
    assert pf.yahoo_autorizado() is esperado


def test_sin_variable_no_esta_autorizado(sin_autorizacion):
    assert not pf.yahoo_autorizado()
    assert not pf.seccion_disponible("Acciones IPSA")
    assert pf.seccion_disponible("Derivados")   # I-2: con el motor; solo «Mercado y volatilidad» se bloquea
    assert pf.seccion_disponible("Indicadores macro") and pf.seccion_disponible("Renta Fija") and pf.seccion_disponible(None)


def test_filtra_las_series_de_yahoo(sin_autorizacion):
    df = pd.DataFrame({"nombre": ["Tipo de cambio observado", pf.SERIES_MACRO_DE_YAHOO[0], pf.SERIES_MACRO_DE_YAHOO[1]],
                       "fecha": ["2026-11-27"] * 3, "valor": [1.0, 2.0, 3.0]})
    assert list(pf.filtrar_series_macro(df)["nombre"]) == ["Tipo de cambio observado"]


def test_aviso_estandar():
    html = pf.html_no_disponible("Sección: Acciones IPSA.", "ingresa el precio en Valorización")
    assert pf.TITULO in html and "No se usan datos sintéticos" in html and "Parámetros manuales" in html


class _YahooProhibido:
    def __getattr__(self, nombre):
        raise AssertionError(f"se intentó usar yfinance.{nombre} sin autorización")


@pytest.mark.simulada  # yfinance reemplazado por un objeto que falla si se usa (sin red)
def test_derivados_no_consulta_yahoo_en_vivo(sin_autorizacion, monkeypatch):
    monkeypatch.setitem(sys.modules, "yfinance", _YahooProhibido())
    import derivados_ui as d
    for f in (d._vencimientos_disponibles, d._cadena_de_opciones, d._precio_en_vivo_con_hora):
        f.clear()
    assert d._vencimientos_disponibles("SPY") == ()
    assert d._cadena_de_opciones("SPY", "2026-12-18") == (None, None)
    assert d._precio_en_vivo_con_hora("SPY") is None


def test_cron_no_descarga_precios_de_yahoo(sin_autorizacion, monkeypatch):
    sys.path.append(os.path.join(RAIZ, "scripts"))
    import scripts.actualizar_acciones as aa
    monkeypatch.setattr(aa, "get_session", lambda: (_ for _ in ()).throw(AssertionError("no debía abrir la base")))
    assert aa.actualizar_todas_las_acciones() is None


def test_cron_excluye_las_series_de_yahoo_de_los_trabajos(sin_autorizacion):
    import scripts.actualizar_bcch as ab
    assert not [j for j in ab._construir_jobs() if j["kind"] == "yf"]


def test_cron_omite_el_paso_de_yahoo_y_el_brief_no_lee_precios(sin_autorizacion):
    import scripts.actualizar_todo as at
    at = importlib.reload(at)
    assert all(p.fuente != "yfinance" for p in at.PASOS)
    fuente = open(os.path.join(RAIZ, "scripts", "generar_brief.py"), encoding="utf-8").read()
    i = fuente.index("import politica_fuentes as pf")
    tramo = fuente[i:i + 700]
    assert "if pf.yahoo_autorizado():" in tramo and "pf.filtrar_series_macro(" in tramo


def test_la_aplicacion_corta_la_lectura_y_las_secciones():
    fuente = open(os.path.join(RAIZ, "app", "dashboard.py"), encoding="utf-8").read()
    i = fuente.index("def cargar_precios_acciones(")
    assert fuente.index("if not pf.yahoo_autorizado():", i) < fuente.index("pd.read_sql", i)
    assert "if not pf.seccion_disponible(_seccion):" in fuente and "_seccion = None" in fuente
    assert "return pf.filtrar_series_macro(" in fuente
    interfaz = open(os.path.join(RAIZ, "fri", "interfaz.py"), encoding="utf-8").read()
    assert 'if cual in ("riesgo", "mercados", "correlaciones") and not pf.yahoo_autorizado():' in interfaz


def test_la_mitigacion_no_borra_datos():
    for ruta in ("politica_fuentes.py", "scripts/actualizar_todo.py", "scripts/actualizar_acciones.py",
                 "scripts/actualizar_bcch.py", "scripts/generar_brief.py"):
        texto = open(os.path.join(RAIZ, ruta), encoding="utf-8").read().upper()
        assert "DROP TABLE" not in texto and "TRUNCATE" not in texto and "DELETE FROM PRECIOS" not in texto, ruta


def test_derivados_solo_bloquea_mercado_y_volatilidad(sin_autorizacion):
    from streamlit.testing.v1 import AppTest

    def _app():
        import pandas as pd
        import derivados_ui
        derivados_ui.render_derivados(pd.DataFrame(columns=["nombre", "fecha", "valor"]), pd.DataFrame())

    at = AppTest.from_function(_app, default_timeout=120)
    at.session_state["dv_subpestana"] = "Mercado y volatilidad"
    at.run()
    assert not at.exception and any(pf.TITULO in m.value for m in at.markdown)
    at.session_state["dv_subpestana"] = "Valorización"
    at.run()
    assert not at.exception and not any(pf.TITULO in m.value for m in at.markdown)
    assert [s.options for s in at.selectbox if s.label == "Familia"]
