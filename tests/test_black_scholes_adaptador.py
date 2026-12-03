"""I-2: black_scholes.py como ADAPTADOR del Financial Pricing Engine (una sola implementación por metodología).

QUÉ SE PRUEBA
    - Misma fórmula en la ruta del motor (T en días enteros) y en la excepción local (T fraccionario): ≤ 1e-10.
    - Corrección de σ = 0 con plazo positivo (valor presente determinista).
    - Vencimiento inmediato, calls y puts, unidades de las griegas (por punto porcentual y por día) y volatilidad implícita.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import math

import pytest

import black_scholes as bs
from fri import motor


@pytest.mark.parametrize("S,K,dias,r,sig,tipo", [(100, 100, 365, 0.05, 0.25, "call"), (450, 470, 30, 0.043, 0.18, "put"),
                                                 (50, 40, 200, 0.0, 0.4, "call"), (100, 130, 700, 0.06, 0.3, "put"),
                                                 (10, 10, 1, 0.02, 0.6, "call")])
def test_una_sola_formula_en_ambas_rutas(S, K, dias, r, sig, tipo):
    """El motor (días enteros) y la forma cerrada local (excepción para T fraccionario) dan lo mismo donde ambas existen."""
    T = dias / 365
    assert bs.precio(S, K, T, r, sig, tipo) == pytest.approx(bs._precio_local(S, K, T, r, sig, tipo), abs=1e-10)


def test_volatilidad_cero_descuenta_el_strike():
    T, r = 1.0, 0.05
    esperado = 100 - 100 * math.exp(-r * T)
    assert bs.precio(100, 100, T, r, 0.0, "call") == pytest.approx(esperado, abs=1e-10)              # ruta del motor
    assert bs.precio(100, 100, T + 0.5 / 365, r, 0.0, "call") == pytest.approx(
        100 - 100 * math.exp(-r * (T + 0.5 / 365)), abs=1e-12)                                         # ruta local
    assert bs.precio(100, 90, T, r, 0.0, "put") == 0.0


def test_vencimiento_inmediato_y_unidades_de_las_griegas():
    assert bs.precio(110, 100, 0.0, 0.05, 0.25, "call") == 10.0 and bs.precio(90, 100, 0.0, 0.05, 0.25, "put") == 10.0
    g = bs.griegas(100, 100, 90 / 365, 0.04, 0.2, "call")
    s = motor.api.sensibilidades(bs._solicitud_motor(100, 100, 90, 0.04, 0.2, "call"))["medidas"]["griegas"]["valor"]
    assert g.vega == pytest.approx(s["vega"] / 100) and g.theta == pytest.approx(s["theta"] / 365)
    assert g.rho == pytest.approx(s["rho"] / 100) and g.delta == pytest.approx(s["delta"])
    assert math.isnan(bs.griegas(100, 100, 0.0, 0.04, 0.2, "call").delta)


def test_volatilidad_implicita_recupera_la_volatilidad():
    p = bs.precio(100, 105, 120 / 365, 0.03, 0.27, "call")
    assert bs.volatilidad_implicita(p, 100, 105, 120 / 365, 0.03, "call") == pytest.approx(0.27, abs=1e-5)
    assert bs.volatilidad_implicita(0.0001, 100, 50, 120 / 365, 0.03, "call") is None              # bajo la cota descontada


