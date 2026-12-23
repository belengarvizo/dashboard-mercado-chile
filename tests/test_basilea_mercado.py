"""Riesgo de mercado (Etapa 2b): Modelo Estándar simplificado de la RAN 21-7. Casos HIPOTÉTICOS calculados a mano con las tablas
de la norma (no hay ejemplo numérico oficial en el capítulo). Offline."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys

import pytest

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

from basilea import mercado as m  # noqa: E402


def test_bandas_y_tablas_de_la_norma():
    assert m.banda(0.05) == 0 and m.banda(1.5) == 4 and m.banda(7) == 8 and m.banda(8) == 9 and m.banda(30) == 12
    assert m.PRM["CLP"][9] == 3.92 and m.PRM["UR"][0] == 0.38 and m.PRM["MX"][12] == 8.10
    assert len(m.BANDAS) == len(m.ZONA) == 13


def test_una_posicion_larga_solo_paga_la_posicion_neta_ponderada():
    r = m.riesgo_general_tasa([m.PosicionTasa("CLP", 8, 1_000)])          # banda 7–10 años, PRM 3,92 %
    x = r["por_moneda"]["CLP"]
    assert x["posicion_neta_ponderada"] == pytest.approx(39.2) and x["ajuste_vertical"] == 0 and x["ajustes_horizontales"] == 0
    assert r["apr"] == pytest.approx(12.5 * 39.2)


def test_calce_en_una_banda_paga_el_ajuste_vertical():
    r = m.riesgo_general_tasa([m.PosicionTasa("CLP", 8, 1_000), m.PosicionTasa("CLP", 9, -1_000)])
    x = r["por_moneda"]["CLP"]
    assert x["posicion_neta_ponderada"] == pytest.approx(0) and x["ajuste_vertical"] == pytest.approx(0.10 * 39.2)


def test_ajustes_horizontales_dentro_y_entre_zonas():
    # Zona 2 larga (1–2 años: 1,25 % × 1.000 = 12,5) contra zona 3 corta (5–7 años: 3,29 % × 1.000 = 32,9)
    r = m.riesgo_general_tasa([m.PosicionTasa("CLP", 1.5, 1_000), m.PosicionTasa("CLP", 6, -1_000)])
    x = r["por_moneda"]["CLP"]
    assert x["calces_horizontales"]["entre zonas 2-3"] == pytest.approx(12.5)
    assert x["ajustes_horizontales"] == pytest.approx(0.40 * 12.5)
    assert x["cargo"] == pytest.approx(abs(12.5 - 32.9) + 0.40 * 12.5)
    # dentro de la zona 1: banda 1–3 meses larga (0,21 %) y 3–6 meses corta (0,51 %)
    z = m.riesgo_general_tasa([m.PosicionTasa("CLP", 0.2, 1_000), m.PosicionTasa("CLP", 0.4, -1_000)])["por_moneda"]["CLP"]
    assert z["calces_horizontales"]["dentro zona 1"] == pytest.approx(2.1) and z["ajustes_horizontales"] == pytest.approx(0.40 * 2.1)


def test_moneda_extranjera_canastas_y_oro():
    r = m.riesgo_moneda({"USD": 1_000, "EUR": -300, "BRL": 200}, oro=100)
    assert r["prm"] == {"USD": 8.0, "EUR": 8.0, "BRL": 12.0}
    assert r["ponderada_activa"] == pytest.approx(80 + 24) and r["ponderada_pasiva"] == pytest.approx(24)
    assert r["cargo"] == pytest.approx(104 + 8) and r["apr"] == pytest.approx(12.5 * 112)


def test_materias_primas_y_especifico():
    r = m.riesgo_materias_primas({"cobre": (500, 200)})
    assert r["cargo"] == pytest.approx(0.15 * 300 + 0.03 * 700)
    assert m.prm_especifico("soberano", "AAA-AA") == 0 and m.prm_especifico("soberano", "A-BBB", 3) == 1.60
    assert m.prm_especifico("grado_inversion", "", 0.3) == 0.35 and m.prm_especifico("otro", "bajo_BB") == 12.0
