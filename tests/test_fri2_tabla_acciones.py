"""FRI 2.0: tabla de acciones del IPSA (solo presentación: vistas, búsqueda, orden, estado de la fecha, sin colores de variación)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)
import re

import pandas as pd

import fri2.tabla_acciones as ta


def _resumen():
    filas = {
        "BCI": {"1D %": -0.29, "1W %": 2.51, "1M %": 9.54, "YTD %": 17.39, "Beta MCO": 0.94, "Beta Blume": 0.96,
                "Volatilidad anualizada (%)": 23.39, "Ke CAPM (%)": 10.31, "Sharpe": 0.12, "Treynor (%)": 47.93,
                "Alfa Jensen (%, anual)": 25.78, "Última actualización": "2026-12-09", "Atraso": "", "_atrasado_bool": False},
        "CAP": {"1D %": -1.65, "1W %": -2.26, "1M %": -11.76, "YTD %": -53.97, "Beta MCO": 0.79, "Beta Blume": 0.86,
                "Volatilidad anualizada (%)": 57.04, "Ke CAPM (%)": 9.54, "Sharpe": -0.99, "Treynor (%)": None,
                "Alfa Jensen (%, anual)": -22.59, "Última actualización": "2026-12-03", "Atraso": "", "_atrasado_bool": False},
        "CCU": {"1D %": 0.0, "1W %": 0.02, "1M %": -1.82, "YTD %": -9.86, "Beta MCO": 0.70, "Beta Blume": 0.80,
                "Volatilidad anualizada (%)": 22.68, "Ke CAPM (%)": 9.07, "Sharpe": -1.0, "Treynor (%)": -9.4,
                "Alfa Jensen (%, anual)": -21.04, "Última actualización": "2026-11-20",
                "Atraso": "Precio congelado — 13 días hábiles", "_atrasado_bool": True},
    }
    return pd.DataFrame.from_dict(filas, orient="index")


def _sin_tooltip(_t, _f):
    return ""


def test_vista_general_agrupa_columnas_y_usa_formato_chileno():
    h = ta.html_tabla(_resumen(), "General", _sin_tooltip, lambda a, b: a)
    for grupo in ("Rentabilidad", "Riesgo", "CAPM", "Desempeño"):
        assert f"<span>{grupo}</span>" in h
    assert "+17,39%" in h and "-53,97%" in h and "10,31%" in h
    assert "—" in h   # Treynor no interpretable queda vacío, no se inventa


def test_vista_retornos_solo_muestra_rentabilidad():
    h = ta.html_tabla(_resumen(), "Retornos", _sin_tooltip, lambda a, b: a)
    assert "β MCO" not in h and "Sharpe" not in h and ">YTD<" in h


def test_variaciones_sin_color_y_barra_del_ytd_en_la_paleta():
    h = ta.html_tabla(_resumen(), "General", _sin_tooltip, lambda a, b: a)
    cuerpo = h.split("<tbody>")[1]
    colores = set(re.findall(r"#[0-9A-Fa-f]{6}", cuerpo))
    assert colores <= {tb.ORANGE, tb.G400}   # solo la barra: naranjo si sube, gris si baja; sin rojo, verde ni azul
    assert "background-color" not in cuerpo


def test_estado_de_la_fecha_sigue_la_regla_unica_de_atraso():
    h = ta.html_tabla(_resumen(), "General", _sin_tooltip, lambda a, b: a)
    assert "fri2-tb-al_dia\"></span>09-12" in h
    assert "fri2-tb-rezago\"></span>03-12" in h
    assert "fri2-tb-atrasado\"></span>20-11" in h and 'class="fri2-tb-atrasada"' in h
    assert "Precio congelado — 13 días hábiles" in h


def test_busqueda_por_ticker_o_nombre_y_orden():
    r = _resumen()
    nombres = {"BCI": "Banco de Crédito e Inversiones", "CAP": "CAP S.A.", "CCU": "Compañía Cervecerías Unidas"}
    assert list(ta.filtrar_y_ordenar(r, "banco", ta.ORDEN_TICKER, nombres.get).index) == ["BCI"]
    assert list(ta.filtrar_y_ordenar(r, "", "YTD", nombres.get).index) == ["BCI", "CCU", "CAP"]
    assert list(ta.filtrar_y_ordenar(r, "", "Treynor", nombres.get).index) == ["BCI", "CCU", "CAP"]   # vacío al final
    assert list(ta.filtrar_y_ordenar(r, "", ta.ORDEN_TICKER, nombres.get).index) == ["BCI", "CAP", "CCU"]


def test_pie_cuenta_las_acciones_visibles():
    r = _resumen()
    assert "2 de 3 acciones visibles" in ta.html_pie(r.iloc[:2], 3)
    assert "Dato más reciente (09-12)" in ta.html_pie(r, 3)


# ---- estilo común de las demás tablas (fri2.tablas, vía tabla_tooltips.tabla_con_tooltips) ----
import fri2.tablas as tb
import tabla_tooltips


def _etf():
    return pd.DataFrame({"Tipo": ["Sensible", "Defensivo"], "1D %": [1.48, -0.13], "YTD %": [10.97, -3.52],
                         "Vol. %": [31.54, 17.25], "Sharpe": [0.15, None], "_atrasado_bool": [False, True]},
                        index=["XLK", "XLV"])


def test_tabla_generica_agrupa_y_no_pinta_fondos():
    h = tb.tabla_generica(_etf(), ["1D %", "YTD %"], ["Vol. %"], {"1D %": "{:+.2f}%", "YTD %": "{:+.2f}%", "Vol. %": "{:.2f}%",
                                                                  "Sharpe": "{:.2f}"}, lambda n, f: "", "ETF")
    assert "<span>Rentabilidad</span>" in h and "<span>Riesgo</span>" in h and "<span>Desempeño</span>" in h
    assert "+1,48%" in h and "31,54%" in h and "—" in h
    cuerpo = h.split("<tbody>")[1]
    assert "background-color" not in cuerpo and set(re.findall(r"#[0-9A-Fa-f]{6}", cuerpo)) <= {tb.ORANGE, tb.G400}
    assert 'class="fri2-tb-atrasada"' in cuerpo
    assert '<td class="fri2-tb-izq">Sensible</td>' in cuerpo   # texto a la izquierda, cifras a la derecha


def test_tabla_sin_columnas_conocidas_no_lleva_fila_de_grupos():
    datos = pd.DataFrame({"Último": ["2,32 %"], "Fuente": ["BCCh"]}, index=["Imacec"])
    h = tb.tabla_generica(datos, [], [], {}, lambda n, f: "", "Indicador")
    assert '<tr class="fri2-tb-grupos">' not in h and "Imacec" in h


def test_tabla_con_tooltips_usa_el_dibujo_de_fri2_solo_si_esta_conectado():
    datos = _etf()
    clasica = tabla_tooltips.tabla_con_tooltips(datos, ["1D %"], ["Vol. %"], {}, lambda n, f: "", "ETF")
    assert "fri2-tb" not in clasica and "background-color" in clasica
    tabla_tooltips.RENDERIZADOR_ALTERNATIVO = tb.tabla_generica   # el fixture de conftest lo restaura
    assert "fri2-tb" in tabla_tooltips.tabla_con_tooltips(datos, ["1D %"], ["Vol. %"], {}, lambda n, f: "", "ETF")


def test_dow_jones_usa_ke_en_dolares():
    r = _resumen().rename(columns={"Ke CAPM (%)": "Ke CAPM USD (%)"})
    h = ta.html_tabla(r, "Riesgo", _sin_tooltip, lambda a, b: a, ta.KE_USD)
    assert ">Ke USD<" in h and "10,31%" in h
