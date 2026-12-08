"""H3-B2: CAPM en dólares del Dow Jones (capm_eeuu.py), offline y con datos simulados.

QUÉ SE PRUEBA
    - Ke_USD = DGS10 + β × 4,20 (sin restar spread); la alternativa documentada y su diferencia exacta.
    - Prima madura de la MISMA versión que el CAPM chileno.
    - EFFR ex post: capitalización diaria ACT/360 con la tasa de cada día (fines de semana con la última observada),
      sin pasar de 5 días sin dato y sin usar datos posteriores al corte.
    - Betas negativas se conservan; Treynor solo cuando es interpretable; reutilización sin cambiar el CAPM chileno.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import capm_chile as cl  # noqa: E402
import capm_eeuu as u  # noqa: E402


def test_formula_principal_sin_spread_y_prima_madura_de_la_misma_version():
    assert u.ERP_MADURA == cl.DAMODARAN.erp_madura == 4.20
    assert u.ke(4.10, 0.0) == pytest.approx(4.10)                     # sin restar spread soberano
    assert u.ke(4.10, 1.0) == pytest.approx(8.30) and u.ke(4.10, -0.45) == pytest.approx(4.10 - 0.45 * 4.20)
    assert u.ke(None, 1.0) is None and u.ke(4.1, None) is None


def test_alternativa_documentada_y_su_diferencia():
    assert u.SPREAD_EEUU_ALTERNATIVA == pytest.approx(0.2186, abs=1e-4) and u.ERP_EEUU_ALTERNATIVA == 4.42
    for beta in (-0.45, 0.0, 0.5, 1.0, 1.8):
        dif = u.ke_alternativa(4.10, beta) - u.ke(4.10, beta)
        assert dif == pytest.approx(beta * (4.42 - 4.20) - u.SPREAD_EEUU_ALTERNATIVA)
    assert abs(u.ke_alternativa(4.10, 1.0) - u.ke(4.10, 1.0)) < 0.01        # casi iguales con β = 1


def test_effr_ex_post_capitaliza_cada_dia_con_fin_de_semana():
    iv = pd.DataFrame({"inicio": pd.to_datetime(["2026-11-06"]), "fin": pd.to_datetime(["2026-11-13"]), "dias": [7]})
    effr = pd.Series([3.60, 3.61, 3.62, 3.63, 3.64],
                     index=pd.to_datetime(["2026-11-06", "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12"]))
    esperado = (1 + 3.60 / 36000) ** 3 * (1 + 3.61 / 36000) * (1 + 3.62 / 36000) * (1 + 3.63 / 36000) * (1 + 3.64 / 36000) - 1
    assert u.tasa_effr_por_intervalo(iv, effr).iloc[0] == pytest.approx(esperado, rel=1e-12)


def test_effr_usa_la_tasa_realizada_de_cada_dia_no_la_del_inicio():
    iv = pd.DataFrame({"inicio": pd.to_datetime(["2026-11-09"]), "fin": pd.to_datetime(["2026-11-16"]), "dias": [7]})
    plana = pd.Series(4.0, index=pd.bdate_range("2026-11-02", "2026-11-16"))
    sube = plana.copy()
    sube.loc["2026-11-12":] = 5.0                                     # la Fed sube a mitad de semana
    assert u.tasa_effr_por_intervalo(iv, sube).iloc[0] > u.tasa_effr_por_intervalo(iv, plana).iloc[0]


def test_effr_sin_dato_reciente_no_se_rellena():
    iv = pd.DataFrame({"inicio": pd.to_datetime(["2026-11-09"]), "fin": pd.to_datetime(["2026-11-16"]), "dias": [7]})
    vieja = pd.Series([4.0], index=pd.to_datetime(["2026-11-02"]))  # 7+ días antes de parte del intervalo
    assert np.isnan(u.tasa_effr_por_intervalo(iv, vieja).iloc[0])
    assert np.isnan(u.tasa_effr_por_intervalo(iv, pd.Series(dtype=float)).iloc[0])


def _simular(beta, semilla=1, n=1100):
    rng = np.random.default_rng(semilla)
    f = pd.bdate_range("2022-09-01", periods=n)
    rm = rng.normal(0.0003, 0.01, n)
    ri = beta * rm + rng.normal(0, 0.008, n)
    return (pd.Series(50 * np.cumprod(1 + ri), index=f), pd.Series(1000.0 + np.arange(n), index=f),
            pd.Series(100 * np.cumprod(1 + rm), index=f), pd.Series(4.0, index=pd.date_range(f[0], f[-1])))


@pytest.mark.parametrize("beta", [-0.45, 0.9, 1.7])
def test_recupera_betas_incluidas_las_negativas(beta):
    pi, vol, spy, effr = _simular(beta)
    reg = u.estimar(pi, vol, spy, effr)
    assert reg is not None and reg.ic_beta[0] - 0.05 <= beta <= reg.ic_beta[1] + 0.05
    valor, motivo = cl.treynor_pct(reg)
    if beta < 0:
        assert reg.beta < 0 and valor is None and motivo                   # se muestra la beta; Treynor no interpretable
    else:
        assert valor is not None


def test_corte_no_usa_effr_ni_precios_posteriores():
    pi, vol, spy, effr = _simular(1.0, semilla=4)
    corte = spy.index[800]
    a = u.estimar(pi.loc[:corte], vol.loc[:corte], spy.loc[:corte], effr.loc[:corte], corte=corte)
    effr_con_cambio = effr.copy()
    effr_con_cambio.loc[effr.index > corte] = 20.0                        # datos posteriores que no deben influir
    b = u.estimar(pi, vol, spy, effr_con_cambio, corte=corte)
    assert a.beta == b.beta and a.alfa == b.alfa and b.fin <= corte


def test_el_capm_chileno_no_cambia_con_la_reutilizacion():
    rng = np.random.default_rng(2)
    f = pd.bdate_range("2023-01-02", periods=900)
    rm = rng.normal(0, 0.01, 900)
    pm = pd.Series(100 * np.cumprod(1 + rm), index=f)
    pi = pd.Series(50 * np.cumprod(1 + 0.8 * rm + rng.normal(0, 0.008, 900)), index=f)
    vol = pd.Series(1000.0 + np.arange(900), index=f)
    pdbc = pd.Series(4.5, index=f)
    por_defecto = cl.estimar(pi, vol, pm, pdbc)
    explicito = cl.estimar(pi, vol, pm, pdbc, tasa_por_intervalo=cl.tasa_libre_por_intervalo)
    assert por_defecto == explicito


def test_textos():
    pi, vol, spy, effr = _simular(-0.45, semilla=8)
    reg = u.estimar(pi, vol, spy, effr)
    assert "Beta negativa: se muestra tal cual" in u.texto_beta(reg)
    assert "+ (-0,45) ×" in u.texto_ke(2.21, 4.10, -0.45)
    assert "no interpretable" in u.texto_treynor(None, "beta negativa o cero").lower()
    nota = u.nota_metodologica({"dgs10": 4.10, "fecha": pd.Timestamp("2026-11-25")}, None)
    assert "sin restar spread soberano" in nota and "ex post" in nota and "Base ACT/360: SUPUESTO explícito" in nota
    assert "SPY" in nota and "Aswath Damodaran, NYU Stern" in nota and "Alternativa documentada" in nota
    assert "SUPUESTO explícito" in nota and "SOFR" in nota and "no de la NYSE" in nota


def test_el_dashboard_usa_el_nuevo_capm_del_dow_jones():
    fuente = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "dashboard.py"), encoding="utf-8").read()
    seccion = fuente[fuente.index("def calcular_resumen_dow_jones("):]
    seccion = seccion[:seccion.index('return pd.DataFrame(filas).set_index("Ticker")')]
    assert "capm_eeuu.ke(dgs10, beta)" in seccion and "prima_mercado" not in seccion and '"CAPM (%)"' not in seccion


def test_devengo_con_el_calendario_de_la_effr_y_no_el_de_la_nyse():
    """Veterans Day (11-11-2026): la NYSE abre, la Fed de Nueva York no publica EFFR. El 10-11 devenga 2 días."""
    iv = pd.DataFrame({"inicio": pd.to_datetime(["2026-11-09"]), "fin": pd.to_datetime(["2026-11-16"]), "dias": [7]})
    obs = pd.Series([4.0, 4.1, 4.2, 4.3], index=pd.to_datetime(["2026-11-09", "2026-11-10", "2026-11-12", "2026-11-13"]))
    f = lambda r: 1 + r / 36000
    esperado = f(4.0) * f(4.1) ** 2 * f(4.2) * f(4.3) ** 3 - 1          # 9; 10 y 11; 12; 13, 14 y 15
    assert u.tasa_effr_por_intervalo(iv, obs).iloc[0] == pytest.approx(esperado, rel=1e-12)
    import calendarios_financieros as calf
    assert calf.es_sesion("fed_nueva_york", pd.Timestamp("2026-11-11").date()) is False
    assert calf.es_sesion("nyse", pd.Timestamp("2026-11-11").date()) is True


def test_serie_de_siete_dias_y_serie_de_dias_habiles_dan_lo_mismo():
    """FRED DFF repite el viernes en sábado y domingo; con o sin esas filas, el devengo es idéntico."""
    iv = pd.DataFrame({"inicio": pd.to_datetime(["2026-11-06"]), "fin": pd.to_datetime(["2026-11-13"]), "dias": [7]})
    habiles = pd.Series([3.60, 3.61, 3.62, 3.63, 3.64],
                        index=pd.to_datetime(["2026-11-06", "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12"]))
    siete = habiles.reindex(pd.date_range("2026-11-06", "2026-11-12")).ffill()
    assert u.tasa_effr_por_intervalo(iv, siete).iloc[0] == pytest.approx(u.tasa_effr_por_intervalo(iv, habiles).iloc[0], rel=1e-15)
