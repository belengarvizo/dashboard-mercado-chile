"""Riesgo de contraparte (Etapa 2a): SA-CCR validado con el Ejemplo 1 del BCBS 279 y equivalente de crédito de la RAN 21-6.
Offline. Las cifras esperadas son las publicadas por el BIS (redondeadas como en el documento)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys

import pytest

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

from basilea import contraparte as cc  # noqa: E402


def test_sa_ccr_reproduce_el_ejemplo_1_del_bcbs_279():
    r = cc.sa_ccr(cc.ejemplo_bcbs_1())
    ops = r["operaciones"]
    assert [round(o["duracion_supervisora"], 2) for o in ops] == [7.87, 3.63, 7.49]
    assert [round(o["nocional_ajustado"]) for o in ops] == [78_694, 36_254, 37_428]
    assert round(ops[2]["delta"], 2) == -0.27 and [o["bucket"] for o in ops] == [3, 2, 3]
    assert round(r["nocional_efectivo"]["tasa:USD"]) == 59_270 and round(r["nocional_efectivo"]["tasa:EUR"]) == 10_083
    assert r["costo_reposicion"] == 60 and r["multiplicador"] == 1.0
    assert round(r["addon_agregado"]) == 347 and round(r["ead"]) == 569


def test_sa_ccr_multiplicador_reduce_la_pfe_con_valor_negativo_y_fx_usa_4_por_ciento():
    ops = [cc.OperacionSACCR("moneda", 1_000, -80, 0.5, conjunto="USD/CLP")]
    r = cc.sa_ccr(ops)
    assert r["costo_reposicion"] == 0 and r["multiplicador"] < 1
    assert r["addon_por_clase"]["moneda"] == pytest.approx(0.04 * 1_000 * (0.5 ** 0.5))


def test_equivalente_de_credito_cmf_segun_la_tabla_de_la_ran_21_6():
    fx = cc.equivalente_credito_cmf(cc.ContratoCMF("moneda_canasta_1", 1_000, 2, 12))
    assert (fx["factor"], fx["monto_adicional"], fx["equivalente_credito"]) == (0.07, 70, 82)
    negativo = cc.equivalente_credito_cmf(cc.ContratoCMF("moneda_canasta_2", 1_000, 0.5, -30))
    assert negativo["equivalente_credito"] == pytest.approx(45)                    # valor negativo: solo el monto adicional
    assert cc.equivalente_credito_cmf(cc.ContratoCMF("tasa", 1_000, 7, 0))["monto_adicional"] == pytest.approx(15)
    assert cc.equivalente_credito_cmf(cc.ContratoCMF("tasa", 1_000, 3, 5, flotante_flotante=True))["equivalente_credito"] == 5
    piso = cc.equivalente_credito_cmf(cc.ContratoCMF("tasa", 1_000, 0.5, 0, liquida_valor_razonable=True))
    assert piso["monto_adicional"] == 0                                             # el piso aplica solo sobre 1 año
    ccs = cc.equivalente_credito_cmf(cc.ContratoCMF("moneda_canasta_1", 1_000, 3, 0, pagos_nocional_restantes=2))
    assert ccs["monto_adicional"] == pytest.approx(140)


def test_las_calculadoras_declaran_su_naturaleza_y_referencia():
    assert "Chile no ha adoptado SA-CCR" in cc.sa_ccr(cc.ejemplo_bcbs_1())["naturaleza"]
    assert "21-6" in cc.REF_CMF and "BCBS 279" in cc.REF_BIS
