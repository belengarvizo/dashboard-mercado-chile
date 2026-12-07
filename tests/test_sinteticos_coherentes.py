"""Comprobación INDEPENDIENTE del generador de datos sintéticos coherentes (tests/sinteticos_coherentes.py). Offline.

Las pruebas de integración usan estos datos; aquí se verifica, sin la aplicación ni la base, que el generador cumple las relaciones
financieras que dice cumplir. Si el generador cambiara para «hacer pasar» una prueba, estas comprobaciones lo detectarían."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys

import numpy as np
import pandas as pd
import pytest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import renta_fija as rf  # noqa: E402
import sinteticos_coherentes as sc  # noqa: E402

FIN = "2026-12-04"


@pytest.fixture(scope="module")
def datos():
    marco, precios, macro = sc.generar(FIN)
    d = pd.DatetimeIndex(marco["fecha"])
    return d, {k: pd.Series(v, index=d) for k, v in precios.items()}, macro


def test_triangulacion_exacta_de_los_cruces(datos):
    _, p, _ = datos
    assert np.allclose(p["EURGBP=X"], p["EURUSD=X"] / p["GBPUSD=X"]) and np.allclose(p["EURJPY=X"], p["EURUSD=X"] * p["USDJPY=X"])
    assert np.allclose(p["GBPJPY=X"], p["GBPUSD=X"] * p["USDJPY=X"])


def test_los_etf_indexados_replican_su_indice(datos):
    _, p, _ = datos
    for etf, (indice, _) in sc.REPLICAS.items():
        r_e, r_i = p[etf].pct_change().dropna(), p[indice].pct_change().dropna()
        assert r_e.corr(r_i) > 0.99, etf
        assert (r_e - r_i).std() * np.sqrt(252) * 100 < 3, etf                     # error de seguimiento anual < 3 %


def test_la_duracion_medida_recupera_la_duracion_del_modelo(datos):
    _, p, macro = datos
    plazos = {"SHY": "2 años", "IEI": "5 años", "IEF": "7 años", "TLT": "20 años"}
    medidas = {}
    for t, plazo in plazos.items():
        r = rf.duracion_empirica(p[t], macro[f"tesoro {plazo}"] / 100)
        medidas[t] = r
        assert r["duracion"] == pytest.approx(sc.DURACIONES[t], rel=0.15), t
    assert medidas["SHY"]["duracion"] < medidas["IEI"]["duracion"] < medidas["IEF"]["duracion"] < medidas["TLT"]["duracion"]
    assert medidas["IEF"]["r2"] > 0.8
    hyg = rf.duracion_empirica(p["HYG"], macro["tesoro 5 años"] / 100)
    assert hyg["r2"] < medidas["IEF"]["r2"]                                         # el riesgo de crédito baja el R²


def test_las_tasas_de_politica_se_mueven_por_escalones(datos):
    _, _, macro = datos
    for clave in ("fed", "tpm", "ecb"):
        cambios = macro[clave].diff().dropna()
        cambios = cambios[cambios != 0]
        assert len(cambios) > 0 and np.allclose(np.abs(cambios), 0.25), clave
        assert (macro[clave].diff().fillna(0) != 0).mean() < 0.02, clave          # casi siempre constante


def test_el_cobre_comex_y_el_del_bcch_estan_en_la_misma_unidad_y_su_maxima_divergencia_es_julio_2025(datos):
    _, p, macro = datos
    prima = (p["HG=F"] / macro["cobre"] - 1) * 100
    assert 1.5 < macro["cobre"].min() and macro["cobre"].max() < 8                  # USD por libra, en un rango históricamente posible
    assert 3.5 < macro["cobre"].iloc[-60:].mean() < 7                               # y en un nivel reciente realista
    assert sc.JULIO_2025[0] <= prima.idxmax() <= sc.JULIO_2025[1]
    assert prima[~prima.index.to_series().between(*sc.JULIO_2025)].abs().max() < 5


def test_el_dolar_observado_es_el_del_dia_habil_anterior(datos):
    _, p, macro = datos
    assert np.allclose(macro["dolar"].values, p["USDCLP=X"].shift(1).dropna().values)


def test_ech_en_pesos_es_el_mercado_chileno_y_las_betas_de_las_acciones_se_recuperan(datos):
    """El CAPM local estima β contra ECH convertido a pesos: con datos coherentes, ECH en CLP sigue al factor de Chile y
    una regresión semanal (MCO a mano, sin la aplicación) recupera la β verdadera de cada acción, distinta de cero."""
    d, p, _ = datos
    ech_clp = p["ECH"] * p["USDCLP=X"]
    r_ech, r_ipsa = np.log(ech_clp).diff().dropna(), np.log(p["^IPSA"]).diff().dropna()
    assert r_ech.corr(r_ipsa) > 0.95
    m_us = np.log(p["^GSPC"]).diff().fillna(0).values
    m_cl = np.log(p["^IPSA"]).diff().fillna(0).values
    precios, betas = sc.acciones([f"ACC{i}.SN" for i in range(8)], d, m_us, m_cl, np.random.default_rng(7))
    x = np.log(ech_clp.resample("W-FRI").last()).diff().dropna()
    for t, beta in betas.items():
        y = np.log(pd.Series(precios[t], index=d).resample("W-FRI").last()).diff().dropna()
        y, xx = y.align(x, join="inner")
        b, a = np.polyfit(xx, y, 1)
        ee = np.sqrt(((y - a - b * xx) ** 2).sum() / (len(y) - 2) / ((xx - xx.mean()) ** 2).sum())
        assert abs(b - beta) < 3 * ee, t                                            # β verdadera dentro de 3 errores
        assert b - 1.96 * ee > 0, t                                                 # y significativamente positiva
