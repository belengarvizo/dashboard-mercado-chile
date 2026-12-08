"""H3-B: CAPM en pesos (capm_chile.py), offline y con datos simulados.

QUÉ SE PRUEBA
    - Parámetros de Damodaran (julio 2026) coherentes entre sí y de una sola versión; sin doble conteo del riesgo país.
    - Rf_CLP = BCP10 − spread soberano de la misma versión.
    - MCO contra cálculos independientes (numpy, statsmodels): β, α, errores estándar, R² e intervalo de confianza.
    - Recuperación de β y α conocidos en datos simulados.
    - Calidad de datos: congelados fuera, empates con volumen dentro, nada se rellena; alineación de intervalos;
      dólar observado asignado al día de sus operaciones; PDBC sin mirar al futuro.
    - Casos límite: pocos datos, mercado sin variación, NaN, huecos.
    - Antes/después con los insumos de producción del 27-11-2026.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import capm_chile as c  # noqa: E402

D = c.DAMODARAN


# ---------------------------------------------------------------------------
# Parámetros y modelo
# ---------------------------------------------------------------------------
def test_parametros_de_damodaran_julio_2026_coherentes():
    assert D.fecha_datos.isoformat() == "2026-07-01" and "julio de 2026" in D.version
    assert D.erp_madura == pytest.approx(4.20)
    assert D.crp == pytest.approx(1.05, abs=0.005) and D.erp_chile == pytest.approx(5.25, abs=0.005)
    assert D.erp_chile == pytest.approx(D.erp_total_publicada, abs=1e-12)          # la total publicada = madura + CRP
    assert D.crp == pytest.approx(D.spread_soberano * D.multiplicador, abs=1e-9)    # CRP = spread × volatilidad relativa
    assert "ctrypremJuly26" in D.url_datos                                          # spread y CRP de la MISMA versión


def test_no_hay_doble_conteo_del_riesgo_pais():
    rf = 5.36
    assert c.ke(rf, 0.0) == pytest.approx(rf)                        # β = 0: no se suma ningún CRP aparte
    assert c.ke(rf, 1.0) == pytest.approx(rf + D.erp_madura + D.crp)  # el CRP aparece una sola vez
    for beta in (0.3, 0.8, 1.2):
        assert c.ke(rf, beta) - rf == pytest.approx(beta * D.erp_chile)


def test_tasa_libre_en_pesos_resta_el_spread_de_la_misma_version():
    bcp = pd.Series([6.10, 6.03], index=pd.to_datetime(["2026-11-26", "2026-11-27"]))
    t = c.tasa_libre_clp(bcp)
    assert t["bcp10"] == 6.03 and t["spread"] == D.spread_soberano
    assert t["rf_clp"] == pytest.approx(6.03 - 0.67375, abs=1e-5)
    assert c.tasa_libre_clp(pd.Series(dtype=float)) is None
    assert c.ke(None, 1.0) is None and c.ke(5.0, None) is None and c.ke(5.0, float("nan")) is None


def test_antes_y_despues_con_insumos_de_produccion():
    """Insumos de producción del 27-11-2026: PDBC 4,47; prima histórica 6,46; BCP10 6,03; «CRP» 1,13."""
    antes_local = 4.47 + 0.50 * 6.46
    antes_crp = antes_local + 1.13
    despues = c.ke(6.03 - D.spread_soberano, 0.50)
    assert round(antes_local, 2) == 7.70 and round(antes_crp, 2) == 8.83
    assert round(despues, 2) == 7.98                                              # 5,36 + 0,5 × 5,25
    assert round(c.ke(6.03 - D.spread_soberano, 1.0), 2) == 10.60


def test_textos_de_tooltip():
    reg = c.mco([0.01, -0.02, 0.03, 0.0, 0.02], [0.012, -0.018, 0.025, 0.001, 0.015])
    assert f"Beta MCO = {fmt_cl(reg.beta, '.2f')}" in c.texto_beta(reg) and "n = 5" in c.texto_beta(reg)
    assert "no disponible" in c.texto_beta(None).lower()
    assert "+ (-0,03) ×" in c.texto_ke(5.14, 5.30, -0.03) and "+ 0,80 ×" in c.texto_ke(9.5, 5.3, 0.8)
    assert "no disponible" in c.texto_ke(None, 5.3, 0.8).lower()
    assert "No es distinto de cero" in c.texto_alfa((1.0, 5.0)) and "Es distinto de cero" in c.texto_alfa((12.0, 3.0))


def test_version_superada_despues_de_siete_meses():
    assert not c.version_superada("2026-11-27")
    assert c.version_superada("2027-02-02")


def test_nota_metodologica_declara_aproximacion_contraste_y_fuentes():
    t = {"bcp10": 6.03, "fecha": pd.Timestamp("2026-11-27"), "spread": D.spread_soberano, "rf_clp": 6.03 - D.spread_soberano}
    nota = c.nota_metodologica({"tasa_libre_clp": t, "historica": (12.3, pd.Timestamp("2024-11-27"), pd.Timestamp("2026-11-27"))})
    assert "estimación aproximada, no una corrección exacta" in nota
    assert "una sola vez" in nota and "BCP10 − UST10 ya no se usa como prima de riesgo país" in nota
    assert "no combinable" in nota and "6,75%" in nota and "no se combina ni se promedia" in nota
    assert "no la prima esperada: no entra al Ke" in nota
    assert D.url_datos in nota and "5,25%" in nota and "4,20%" in nota


# ---------------------------------------------------------------------------
# MCO
# ---------------------------------------------------------------------------
def test_mco_coincide_con_calculos_independientes():
    sm = pytest.importorskip("statsmodels.api")
    rng = np.random.default_rng(7)
    x = rng.normal(0, 0.02, 120)
    y = 0.001 + 0.9 * x + rng.normal(0, 0.015, 120)
    r = c.mco(y, x)
    ajuste = sm.OLS(y, sm.add_constant(x)).fit()
    assert r.beta == pytest.approx(ajuste.params[1]) and r.alfa == pytest.approx(ajuste.params[0])
    assert r.ee_beta == pytest.approx(ajuste.bse[1]) and r.ee_alfa == pytest.approx(ajuste.bse[0])
    assert r.r2 == pytest.approx(ajuste.rsquared)
    assert r.ic_beta == pytest.approx(tuple(ajuste.conf_int(0.05)[1]))
    assert r.beta == pytest.approx(np.polyfit(x, y, 1)[0])
    assert r.beta_blume == pytest.approx(2 / 3 * r.beta + 1 / 3)


def test_mco_casos_limite():
    assert c.mco([1.0, 2.0], [1.0, 2.0]) is None                       # menos de 3 observaciones
    assert c.mco([0.1, 0.2, 0.3, 0.4], [0.01] * 4) is None              # mercado sin variación
    perfecta = c.mco([2.0, 4.0, 6.0, 8.0], [1.0, 2.0, 3.0, 4.0])
    assert perfecta.beta == pytest.approx(2.0) and perfecta.ee_beta == pytest.approx(0.0) and perfecta.r2 == pytest.approx(1.0)


def _simular(beta=1.3, alfa_diario=0.0002, n_dias=1100, semilla=1, volumen=True):
    rng = np.random.default_rng(semilla)
    f = pd.bdate_range("2022-09-01", periods=n_dias)
    rm = rng.normal(0.0003, 0.01, n_dias)
    ri = alfa_diario + beta * rm + rng.normal(0, 0.008, n_dias)
    pm = pd.Series(100 * np.cumprod(1 + rm), index=f)
    pi = pd.Series(50 * np.cumprod(1 + ri), index=f)
    vol = pd.Series(1000.0 + np.arange(n_dias), index=f) if volumen else None
    return pi, vol, pm


@pytest.mark.parametrize("beta", [0.4, 1.0, 1.6])
def test_recupera_la_beta_simulada(beta):
    pi, vol, pm = _simular(beta=beta)
    pdbc = pd.Series(0.0, index=pm.index)
    r = c.estimar(pi, vol, pm, pdbc)
    assert r is not None and 95 <= r.n <= 106                           # ~104 semanas de 2 años
    assert r.ic_beta[0] - 0.05 <= beta <= r.ic_beta[1] + 0.05
    assert abs(r.beta - beta) < 4 * r.ee_beta


def test_cobertura_del_intervalo_de_confianza():
    dentro = 0
    for semilla in range(60):
        pi, vol, pm = _simular(beta=0.9, semilla=semilla)
        r = c.estimar(pi, vol, pm, pd.Series(0.0, index=pm.index))
        dentro += r.ic_beta[0] <= 0.9 <= r.ic_beta[1]
    assert 48 <= dentro <= 60                                           # ~95 % de 60 (con holgura muestral)


def test_alfa_de_jensen_por_regresion_de_excesos_y_anualizacion():
    # Rendimiento extra de 0,1 % por semana ≈ 0,02 % por día hábil.
    pi, vol, pm = _simular(beta=1.0, alfa_diario=0.0002, n_dias=1100, semilla=3)
    r = c.estimar(pi, vol, pm, pd.Series(0.0, index=pm.index))
    anual, ee = c.alfa_anual_pct(r)
    assert anual == pytest.approx(r.alfa * 52 * 100) and ee == pytest.approx(r.ee_alfa * 52 * 100)
    assert anual - 3 * ee <= 0.0002 * 5 * 52 * 100 <= anual + 3 * ee
    assert c.alfa_anual_pct(None) is None


def test_los_excesos_usan_la_tasa_de_cada_intervalo():
    """Con Rf alto y constante, β no cambia pero α sí: α = (1 − β) × Rf por intervalo."""
    pi, vol, pm = _simular(beta=0.6, semilla=5)
    sin_rf = c.estimar(pi, vol, pm, pd.Series(0.0, index=pm.index))
    con_rf = c.estimar(pi, vol, pm, pd.Series(10.0, index=pm.index))   # 10 % anual
    assert con_rf.beta == pytest.approx(sin_rf.beta, rel=0.05)
    assert con_rf.alfa != pytest.approx(sin_rf.alfa)


def test_pocos_datos_no_disponible():
    pi, vol, pm = _simular(n_dias=150)
    assert c.estimar(pi, vol, pm, pd.Series(0.0, index=pm.index)) is None          # < 52 semanas
    assert c.estimar(pi, vol, pm, pd.Series(dtype=float)) is None                  # sin PDBC: sin excesos
    assert c.estimar(pi, vol, pm.iloc[:0], pd.Series(0.0, index=pm.index)) is None


# ---------------------------------------------------------------------------
# Calidad de datos y alineación
# ---------------------------------------------------------------------------
def test_congelados_fuera_empates_con_volumen_dentro_sin_rellenar():
    f = pd.to_datetime(["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"])
    precio = pd.Series([10.0, 10.0, 10.0, 11.0, np.nan], index=f)
    volumen = pd.Series([100.0, 250.0, 250.0, 90.0, 80.0], index=f)
    v = c.precios_validos(precio, volumen)
    assert list(v.index) == list(f[[0, 1, 3]])          # 03: empate con volumen propio (retorno 0 legítimo); 04: congelado
    assert v.loc["2026-11-03"] == 10.0 and "2026-11-06" not in v.index   # el NaN no se rellena
    sin_volumen = c.precios_validos(precio, None)
    assert list(sin_volumen.index) == list(f[[0, 3]])    # sin volumen: todo empate se trata como congelado


def test_observado_se_asigna_al_dia_de_sus_operaciones():
    publicado = pd.Series([900.0, 901.0, 902.0, 950.0],
                          index=pd.to_datetime(["2026-11-06", "2026-11-09", "2026-11-10", "2026-11-25"]))
    tx = c.observado_por_fecha_de_transaccion(publicado)
    assert tx.to_dict() == {pd.Timestamp("2026-11-06"): 901.0, pd.Timestamp("2026-11-09"): 902.0}
    # 06-11 no tiene fecha anterior en la serie; el 25-11 sigue a un hueco de 15 días: no se asigna.


def test_ech_en_pesos_usa_el_tipo_del_mismo_dia_y_nunca_uno_posterior():
    f = pd.to_datetime(["2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10"])
    ech = pd.Series([30.0, 31.0, 32.0, 33.0], index=f)
    vol = pd.Series([1.0, 2.0, 3.0, 4.0], index=f)
    publicado = pd.Series([900.0, 910.0, 920.0], index=pd.to_datetime(["2026-11-06", "2026-11-09", "2026-11-10"]))
    clp = c.etf_en_clp(ech, vol, publicado)
    # Operaciones del 06-11 → publicado el 09-11 (910); del 09-11 → publicado el 10-11 (920). El 05-11 y 10-11 sin tipo.
    assert clp.to_dict() == {pd.Timestamp("2026-11-06"): 31.0 * 910.0, pd.Timestamp("2026-11-09"): 32.0 * 920.0}


def test_intervalos_semanales_solo_entre_semanas_consecutivas():
    f = pd.bdate_range("2026-10-05", "2026-11-13")
    p = pd.Series(np.linspace(100, 120, len(f)), index=f)
    m = pd.Series(np.linspace(50, 55, len(f)), index=f)
    sin_semana = p.drop(p.loc["2026-10-19":"2026-10-23"].index)       # una semana completa sin precio válido
    iv = c.intervalos_alineados(sin_semana, m, "semanal")
    assert not ((iv["inicio"] < "2026-10-19") & (iv["fin"] > "2026-10-23")).any()   # no salta el hueco
    assert (iv["fin"].dt.dayofweek == 4).all()                       # último día común de cada semana (viernes)
    assert len(iv) == 3


def test_intervalos_diarios_descartan_huecos_largos_y_usan_solo_dias_comunes():
    f = pd.bdate_range("2026-11-02", "2026-11-20")
    p = pd.Series(np.arange(len(f), dtype=float) + 100, index=f).drop(pd.bdate_range("2026-11-09", "2026-11-13"))
    m = pd.Series(np.arange(len(f), dtype=float) + 10, index=f).drop(pd.Timestamp("2026-11-04"))
    iv = c.intervalos_alineados(p, m, "diaria")
    assert (iv["dias"] <= 5).all()
    assert not ((iv["inicio"] == pd.Timestamp("2026-11-06")) & (iv["fin"] == pd.Timestamp("2026-11-16"))).any()
    assert pd.Timestamp("2026-11-04") not in set(iv["inicio"]) | set(iv["fin"])
    fila = iv[iv["inicio"] == pd.Timestamp("2026-11-03")].iloc[0]   # 03 → 05 (salta el 04, sin precio de mercado)
    assert fila["fin"] == pd.Timestamp("2026-11-05") and fila["r_i"] == pytest.approx(p["2026-11-05"] / p["2026-11-03"] - 1)


def test_pdbc_vigente_al_inicio_sin_mirar_al_futuro():
    iv = pd.DataFrame({"inicio": pd.to_datetime(["2026-11-06", "2026-11-13", "2026-12-04"]),
                       "fin": pd.to_datetime(["2026-11-13", "2026-11-20", "2026-12-11"]), "dias": [7, 7, 7]})
    pdbc = pd.Series([5.0, 4.0], index=pd.to_datetime(["2026-11-05", "2026-11-14"]))
    rf = c.tasa_libre_por_intervalo(iv, pdbc)
    assert rf.iloc[0] == pytest.approx(1.05 ** (7 / 360) - 1)          # tasa anual equivalente base 360 (BCCh)
    assert rf.iloc[1] == pytest.approx(1.05 ** (7 / 360) - 1)  # el 4,0 % se publicó DESPUÉS del inicio (14-11 > 13-11)
    assert np.isnan(rf.iloc[2])                              # la última PDBC tiene más de 10 días: no se rellena


def test_rentabilidad_historica_separada_de_la_prima():
    f = pd.bdate_range("2024-11-27", "2026-11-27")
    s = pd.Series(np.linspace(100, 121, len(f)), index=f)
    valor, desde, hasta = c.rentabilidad_historica_anual_pct(s)
    dias = (hasta - desde).days
    assert valor == pytest.approx(((121 / 100) ** (365 / dias) - 1) * 100)
    assert c.rentabilidad_historica_anual_pct(s.iloc[:10]) is None


def test_metodo_anterior_reproduce_la_formula_reemplazada():
    pi, _, pm = _simular(beta=1.0, semilla=9)
    anterior = c.beta_metodo_anterior(pi, pm)
    ra, rm = pi.pct_change(), pm.pct_change()
    desde = pi.index.max() - pd.Timedelta(days=365)
    conj = pd.concat([ra[ra.index >= desde], rm[rm.index >= desde]], axis=1, join="inner").dropna()
    assert anterior == pytest.approx(conj.iloc[:, 1].cov(conj.iloc[:, 0]) / conj.iloc[:, 1].var())


def test_el_dashboard_ya_no_usa_el_crp_ni_la_prima_historica():
    fuente = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "dashboard.py"), encoding="utf-8").read()
    assert "CAPM + CRP" not in fuente and "calcular_crp_y_prima_mercado" not in fuente
    assert "prima_mercado_local" not in fuente
    assert "capm_chile.ke(rf_clp, beta)" in fuente


def test_calculos_con_precision_completa_y_redondeo_solo_al_mostrar():
    assert D.spread_soberano == 0.6737510594427911 and D.crp == 1.0473430077160405
    assert D.multiplicador == 1.554495526258941 and D.erp_total_publicada == 5.2473430077160405
    assert c.ke(5.0, 1.0) == 5.0 + 4.20 + 1.0473430077160405                 # sin redondear
    t = c.tasa_libre_clp(pd.Series([6.03], index=[pd.Timestamp("2026-11-27")]))
    assert t["rf_clp"] == 6.03 - 0.6737510594427911
    nota = c.nota_metodologica({"tasa_libre_clp": t, "historica": None})
    assert "5,25%" in nota and "1,05%" in nota and "5,247343" not in nota         # el redondeo es de presentación


def test_spread_por_clasificacion_no_de_mercado_y_permiso_pendiente():
    t = {"bcp10": 6.03, "fecha": pd.Timestamp("2026-11-27"), "spread": D.spread_soberano, "rf_clp": 6.03 - D.spread_soberano}
    nota = c.nota_metodologica({"tasa_libre_clp": t, "historica": None})
    assert "ESTIMADO POR CLASIFICACIÓN" in nota and "no un spread de mercado de Chile observado diariamente" in nota
    assert "OPERACIONES de d" in nota and "PUBLICA el día hábil siguiente" in nota and "no un tipo al cierre de ECH" in nota
    assert "base 360" in nota and "no robustos" in nota and "mínimo 52 semanas" in nota
    assert "Rules on using data and spreadsheets" in D.permisos and "no comercial" in D.permisos
    atrib = cl_atrib = __import__("capm_chile").atribucion_damodaran()
    assert "Aswath Damodaran, NYU Stern" in atrib and "julio de 2026" in atrib and D.url_datos in atrib
    assert "01-07-2026" in atrib and "09-07-2026" in atrib and "guide.html" in atrib and "Usage" in atrib
    assert "proxy" in c.ROTULO_PROVISIONAL and "no el IPSA oficial" in c.ROTULO_PROVISIONAL


def test_con_corte_no_se_usa_nada_publicado_despues():
    f = pd.to_datetime(["2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10"])
    ech = pd.Series([30.0, 31.0, 32.0, 33.0], index=f)
    vol = pd.Series([1.0, 2.0, 3.0, 4.0], index=f)
    publicado = pd.Series([900.0, 910.0, 920.0], index=pd.to_datetime(["2026-11-06", "2026-11-09", "2026-11-10"]))
    # Con corte 09-11: el tipo de las operaciones del 09-11 se publica el 10-11 (después del corte): ECH del 09-11 no se usa.
    assert list(c.etf_en_clp(ech, vol, publicado, corte="2026-11-09").index) == [pd.Timestamp("2026-11-06")]
    assert len(c.etf_en_clp(ech, vol, publicado)) == 2


def test_estimar_con_corte_es_reproducible_aunque_lleguen_datos_nuevos():
    pi, vol, pm = _simular(beta=1.1, semilla=11)
    pdbc = pd.Series(4.0, index=pm.index)
    corte = pm.index[900]
    base = c.estimar(pi.loc[:corte], vol.loc[:corte], pm.loc[:corte], pdbc.loc[:corte], corte=corte)
    con_nuevos = c.estimar(pi, vol, pm, pdbc, corte=corte)          # la base ya tiene datos posteriores al corte
    assert con_nuevos.beta == base.beta and con_nuevos.n == base.n and con_nuevos.fin <= corte


def test_treynor_coherente_con_la_beta_e_interpretable_solo_con_beta_positiva_significativa():
    pi, vol, pm = _simular(beta=1.2, semilla=13)
    pdbc = pd.Series(4.0, index=pm.index)
    reg = c.estimar(pi, vol, pm, pdbc)
    valor, motivo = c.treynor_pct(reg)
    # Recalculado aparte con los mismos intervalos y la misma tasa libre que la regresión.
    iv = c.intervalos_alineados(c.precios_validos(pi, vol), pm, "semanal")
    iv = iv[iv["fin"] > iv["fin"].max() - pd.Timedelta(days=730)]
    rf = c.tasa_libre_por_intervalo(iv, pdbc)
    assert valor == pytest.approx((iv["r_i"] - rf).mean() * 52 * 100 / reg.beta) and motivo == ""
    ruido, _, _ = _simular(beta=0.0, semilla=14)
    nula = c.estimar(ruido, vol, pm, pdbc)
    v0, m0 = c.treynor_pct(nula)
    assert v0 is None and m0 in ("beta negativa o cero", "beta no distinta de cero al 95 %")
    assert c.treynor_pct(None) == (None, "beta no estimable")
    assert "no interpretable" in c.texto_treynor(None, "beta negativa o cero").lower()
