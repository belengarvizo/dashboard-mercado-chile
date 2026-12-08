"""Comparación de la volatilidad implícita propia con la que informa Yahoo Finance (offline, sin red).

QUÉ SE PRUEBA
    - La diferencia se muestra en puntos porcentuales, con las cifras que ve el lector (27.5% − 11.2% = 16.3).
    - No se afirma que la diferencia sea «normal» o «leve» ni se le atribuye una causa: se listan causas posibles.
    - La volatilidad de Yahoo se presenta como referencia del proveedor, no como valor verdadero ni validación.
    - Si falta una volatilidad válida (None, NaN, infinito, ≤ 0, fuera del rango del despeje), no se compara.
    - El cálculo no cambia: solo el texto.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import inspect
import os
import sys

import pytest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import derivados_ui as ui  # noqa: E402

PROHIBIDAS = ("normal", "leve", "levemente", "viene de", "se debe a", "se explica por", "valor verdadero de", "correcta")


def test_caso_observado_en_produccion_27_5_contra_11_2():
    texto = ui.comparacion_con_yahoo(0.2750, 0.1120)
    assert "Diferencia: 16,3 puntos porcentuales (27,5% − 11,2%" in texto
    assert "por sobre la del proveedor" in texto


@pytest.mark.parametrize("propia, yahoo, esperado", [
    (0.27504, 0.11196, "16,3"),     # se resta lo que se muestra (27.5 − 11.2), no los valores sin redondear (16.308)
    (0.27449, 0.11151, "16,2"),     # 27.4 − 11.2 = 16.2, aunque sin redondear daría 16.298 → 16.3
    (0.162, 0.150, "1,2"),
    (0.150, 0.162, "1,2"),
])
def test_la_diferencia_coincide_con_las_cifras_mostradas(propia, yahoo, esperado):
    texto = ui.comparacion_con_yahoo(propia, yahoo)
    a, b = round(propia * 100, 1), round(yahoo * 100, 1)
    assert f"{esperado} puntos porcentuales ({fmt_cl(a, '.1f')}% − {fmt_cl(b, '.1f')}%" in texto


def test_por_debajo_y_diferencia_cero():
    assert "por debajo de la del proveedor" in ui.comparacion_con_yahoo(0.150, 0.162)
    assert "Diferencia: 0,0 puntos porcentuales." in ui.comparacion_con_yahoo(0.15001, 0.14999)


@pytest.mark.parametrize("propia, yahoo", [(0.275, 0.112), (0.150, 0.162), (0.15, 0.15), (3.0, 0.01)])
def test_no_juzga_ni_atribuye_una_causa(propia, yahoo):
    texto = ui.comparacion_con_yahoo(propia, yahoo).lower()
    for palabra in PROHIBIDAS:
        assert palabra not in texto, palabra
    assert "referencia del proveedor" in texto
    assert "no es un valor verdadero ni sirve para validar" in texto
    for causa in ("convención de tiempo", "precio de referencia", "dividendos", "modelo", "contemporáneas"):
        assert causa in texto, causa
    assert "no se puede determinar cuál explica" in texto


@pytest.mark.parametrize("propia, yahoo", [
    (0.275, None), (0.275, float("nan")), (0.275, float("inf")), (0.275, 0.0), (0.275, -0.1), (0.275, 0.00001),
    (0.275, 7.5), (0.275, "abc"), (None, 0.112), (float("nan"), 0.112),
])
def test_sin_volatilidad_valida_no_se_compara(propia, yahoo):
    texto = ui.comparacion_con_yahoo(propia, yahoo)
    assert "no se comparan" in texto and "Diferencia" not in texto and "%" not in texto
    assert "criterio operativo del algoritmo de FRI, no un límite financiero universal" in texto


def test_el_rango_valido_es_el_del_despeje_de_black_scholes():
    assert (ui.VOL_VALIDA_MIN, ui.VOL_VALIDA_MAX) == (ui.bs.VOLATILIDAD_MINIMA, ui.bs.VOLATILIDAD_MAXIMA)


def test_la_pantalla_usa_la_comparacion_y_ya_no_el_texto_anterior():
    fuente = inspect.getsource(ui._paso_black_scholes)
    assert "comparacion_con_yahoo(vol_implicita, fila.get(\"impliedVolatility\"))" in fuente
    assert "la diferencia es normal" not in inspect.getsource(ui)
    assert "levemente distinta" not in inspect.getsource(ui)
