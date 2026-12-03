"""Entrega 1 de FRI: Macroeconomía completa, panorama de riesgo, correlaciones y carteras, explorador e informes originales.

Offline, con datos de PRUEBA construidos aquí (nunca la base). QUÉ SE PRUEBA
    - Cada subpestaña de Macroeconomía se dibuja con datos, sin ellos y con la base vacía, sin «pendiente de implementación».
    - Las series que pide fri/macro.py existen con ese mismo nombre en los scripts de descarga.
    - Riesgo: el VaR coincide con las fórmulas de la sección «Riesgo»; ECH nunca se rotula IPSA; sin datos no hay cifras.
    - Carteras: usan portfolio_lab, no mezclan monedas ni futuros, y no muestran un Treynor con beta casi nula.
    - Los análisis originales se abren desde FRI y el archivo de informes respeta el interruptor de fuentes.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys

import numpy as np
import pandas as pd
import pytest
from scipy import stats
from streamlit.testing.v1 import AppTest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import fri.interfaz as fri  # noqa: E402
import fri.macro as fm  # noqa: E402
import fri.riesgo as fr  # noqa: E402

MACRO = ["Actividad", "Inflación", "Mercado laboral", "Política monetaria", "Sector externo", "Condiciones financieras"]


def _app(seccion, pestaña, caso):
    """caso: completo | vacio. Datos inventados solo para probar la pantalla."""
    import os
    import numpy as np
    import pandas as pd
    import streamlit as st
    import fri.interfaz as fri
    import fri.macro as fm
    import renta_fija_ui as rfui
    os.environ["FRI_INTERFAZ"] = "fri"
    st.query_params["s"] = seccion
    st.session_state.setdefault(f"fri_pestana_{seccion}", pestaña)

    def macro():
        if caso == "vacio":
            return pd.DataFrame(columns=["nombre", "fecha", "valor"])
        rng, partes = np.random.default_rng(1), []
        for n in sorted(fm.SERIES_USADAS | rfui.NOMBRES_USADOS):
            mensual = any(x in n for x in ("IMACEC", "IPC", "desocupación", "UNRATE", "OCDE"))
            f = pd.date_range("2020-01-01", "2026-10-01", freq="MS") if mensual else pd.bdate_range("2020-01-01", "2026-11-20")
            partes.append(pd.DataFrame({"nombre": n, "fecha": f.date, "valor": 5 + np.cumsum(rng.normal(0, .02, len(f)))}))
        return pd.concat(partes)

    def precios(tickers=None, fecha_inicio=None, fecha_fin=None):
        if caso == "vacio":
            return pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])
        rng, f, partes = np.random.default_rng(2), pd.bdate_range("2021-01-01", "2026-11-20"), []
        comun = rng.normal(0, .008, len(f))
        for t in tickers:
            r = .0003 + comun * (0 if t in ("TLT",) else 1) + rng.normal(0, .006, len(f))
            partes.append(pd.DataFrame({"ticker": t, "fecha": f, "precio_cierre": 100 * np.exp(np.cumsum(r)), "volumen": rng.integers(1, 10**6, len(f))}))
        return pd.concat(partes)

    def briefs():
        return pd.DataFrame({"fecha": ["2026-11-19", "2026-11-20"], "contenido": ["uno", "cuesta $5 y $6"], "generado_en": pd.Timestamp("2026-11-20 11:00")})
    meta = pd.DataFrame({"fuente": ["bcch"], "ultima_actualizacion": [pd.Timestamp("2026-11-24 21:00")]})
    st.session_state["_devuelta"] = fri.navegar(lambda: meta, "Autora", cargadores={"macro": macro, "precios": precios, "briefs": briefs})


def _correr(seccion, pestaña, caso="completo") -> AppTest:
    at = AppTest.from_function(_app, args=(seccion, pestaña, caso), default_timeout=120)
    at.run()
    _sin_fallas(at)
    return at


def _sin_fallas(at):
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]


def _texto(at) -> str:
    return " ".join(x.value for tipo in (at.markdown, at.caption, at.info, at.warning) for x in tipo)


# ---------------------------------------------------------------------------
# Macroeconomía
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("pestaña", MACRO)
def test_cada_subpestana_macro_esta_completa(pestaña):
    texto = _texto(_correr("macro", pestaña))
    assert "PENDIENTE" not in texto
    for parte in ("Interpretación económica", "Implicancias para los mercados", "Posibles mecanismos, no causalidad", "glosario-tooltip-texto", "Cambio 12 meses"):
        assert parte in texto, parte


@pytest.mark.parametrize("pestaña", MACRO)
def test_sin_datos_lo_dice_y_no_inventa(pestaña):
    texto = _texto(_correr("macro", pestaña, "vacio"))
    assert "No disponible" in texto and "Faltan datos para interpretar" in texto


def test_las_series_macro_existen_en_los_scripts_de_descarga():
    import actualizar_bcch
    descargadas = {j["nombre"] for j in actualizar_bcch._construir_jobs()}
    assert fm.SERIES_USADAS <= descargadas, fm.SERIES_USADAS - descargadas


def test_tpm_real_usa_la_tasa_de_fin_de_mes_y_la_inflacion_del_mismo_mes():
    tpm = pd.Series([5.0, 5.0, 4.0], index=pd.to_datetime(["2026-01-05", "2026-01-30", "2026-02-27"]))
    ipc = pd.Series([3.5, 3.0, 2.0], index=pd.to_datetime(["2026-01-01", "2026-02-01", "2026-03-01"]))
    real = fm.tpm_real_ex_post(tpm, ipc)
    assert real.to_dict() == {pd.Timestamp("2026-01-01"): 1.5, pd.Timestamp("2026-02-01"): 1.0}     # marzo no tiene TPM: no se arrastra


def test_variacion_mensual_no_cruza_meses_faltantes_y_cambio_anual():
    s = pd.Series([100.0, 101.0, 103.0], index=pd.to_datetime(["2026-01-01", "2026-02-01", "2026-04-01"]))
    v = fm.variacion_mensual(s)
    assert list(v.index) == [pd.Timestamp("2026-02-01")] and v.iloc[0] == pytest.approx(1.0)
    assert fm.hace_un_anio(s) is None
    a = pd.Series([4.0, 5.0], index=pd.to_datetime(["2025-04-01", "2026-04-01"]))
    assert fm.hace_un_anio(a) == 4.0


# ---------------------------------------------------------------------------
# Riesgo
# ---------------------------------------------------------------------------
def test_el_var_usa_las_formulas_de_la_seccion_riesgo():
    r = pd.Series(np.random.default_rng(3).standard_t(4, 500) / 100)
    assert fr.var_historico(r, .95) == pytest.approx(-np.percentile(r, 5) * 100)
    assert fr.var_parametrico(r, .99) == pytest.approx(-(r.mean() + stats.norm.ppf(.01) * r.std()) * 100)
    fuente = open(os.path.join(RAIZ, "app", "dashboard.py"), encoding="utf-8").read()
    assert "-np.percentile(r, 5) * 100" in fuente and "-(mu + stats.norm.ppf(0.05) * sigma) * 100" in fuente


def test_el_drawdown_cuenta_la_caida_desde_el_inicio():
    assert fr.caida(pd.Series([-.1, .05])).min() == pytest.approx(-10)


def test_panorama_de_riesgo_con_datos_y_sin_datos():
    at = _correr("riesgo", "Panorama general")
    texto = _texto(at)
    for x in ("Volatilidad anualizada", "VaR histórico", "Drawdown máximo", "Correlación con", "Moneda", "Benchmark", "Frecuencia"):
        assert x in texto, x
    assert "No disponible" not in texto
    at.selectbox(key="fri_riesgo_activo").set_value("SQM-B.SN").run()
    _sin_fallas(at)
    assert "Monedas distintas" in _texto(at)
    vacio = _texto(_correr("riesgo", "Panorama general", "vacio"))
    assert "se necesitan al menos" in vacio and "Volatilidad anualizada" not in vacio


def test_ech_nunca_se_rotula_ipsa():
    c = fr.catalogo()
    assert "no es el IPSA" in c["ECH"]["nombre"]
    assert not any("IPSA" in d["nombre"] for t, d in c.items() if t != "ECH")


def test_correlaciones_y_cartera_con_restricciones():
    at = _correr("riesgo", "Correlaciones y diversificación")
    texto = _texto(at)
    assert "1. Matrices de correlación" in texto and "2. Construcción de carteras" in texto and "Dentro de la muestra" in texto
    assert "Fuera de la cartera: Cobre, USD/CLP" in texto
    pesos = next(d.value for d in at.dataframe if "Mínima varianza" in d.value.columns)
    assert pesos.sum().to_numpy() == pytest.approx(1.0, abs=2e-3) and (pesos >= -1e-6).all().all()
    metricas = next(d.value for d in at.dataframe if "Treynor" in d.value.columns)
    for _, fila in metricas.iterrows():
        assert (fila["Treynor"] == "n. e.") == (abs(float(fila["Beta vs S&P 500"])) < .1)
    for clave in ("fri_cart_corta", "fri_cart_ing"):
        at.checkbox(key=clave).check().run()
        _sin_fallas(at)
    at.session_state["fri_corr_frec"] = "Diaria"
    at.run()
    _sin_fallas(at)


def test_la_cartera_no_mezcla_monedas_ni_acepta_limites_imposibles():
    at = _correr("riesgo", "Correlaciones y diversificación")
    at.multiselect(key="fri_corr_activos").set_value(["SQM-B.SN", "SPY"]).run()
    _sin_fallas(at)
    assert "pesos y en dólares" in _texto(at) and not any("Mínima varianza" in d.value.columns for d in at.dataframe)
    at.multiselect(key="fri_corr_activos").set_value(["SQM-B.SN", "CHILE.SN"]).run()
    _sin_fallas(at)
    assert "PDBC" in _texto(at)                                        # la tasa libre de riesgo es de la moneda de la cartera
    at.checkbox(key="fri_cart_lim").check().run()
    assert any("no se puede llegar a 100 %" in e.value for e in at.error)     # 2 activos × 40 %


def test_riesgo_respeta_el_interruptor_de_fuentes(monkeypatch):
    monkeypatch.delenv("FRI_YAHOO_AUTORIZADO", raising=False)
    for pestaña in ("Panorama general", "Correlaciones y diversificación"):
        texto = _texto(_correr("riesgo", pestaña))
        assert "Fuente no disponible" in texto and "Volatilidad anualizada" not in texto
    assert "Fuente no disponible" in _texto(_correr("informes", "Archivo de informes"))


# ---------------------------------------------------------------------------
# Originales, explorador e informes
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("clave", list(fri.ORIGINALES))
def test_los_analisis_originales_se_abren_desde_fri(clave):
    at = _correr(*clave)
    assert at.session_state["_devuelta"] is None                        # cerrado por defecto: no pesa en la carga
    at.toggle(key=f"fri_original_{clave[0]}").set_value(True).run()
    _sin_fallas(at)
    assert at.session_state["_devuelta"] == fri.ORIGINALES[clave][1]


def test_el_boton_explorar_graficos_abre_el_explorador_original():
    at = _correr("graficos", "")
    assert at.session_state["_devuelta"] == "Indicadores macro"
    assert 'href="?s=graficos"' in _texto(at)


def test_el_archivo_muestra_las_ediciones_guardadas_sin_alterarlas():
    at = _correr("informes", "Archivo de informes")
    texto = _texto(at)
    assert "2 ediciones guardadas" in texto and "cuesta \\$5" in texto and "Sin ediciones publicadas" in texto


@pytest.mark.parametrize("pedida, esperada", [("derivados", "Derivados"), ("correlaciones", "Correlaciones y diversificación"),
                                              ("", "Panorama general"), ("<script>", "Panorama general")])
def test_enlace_directo_a_una_pestana(pedida, esperada):
    assert fri.pestana_inicial("riesgo", pedida) == esperada


def test_los_enlaces_de_cada_seccion_son_unicos():
    for seccion, pestañas in fri.PESTANAS.items():
        slugs = [fri._slug(n) for n, _ in pestañas]
        assert len(slugs) == len(set(slugs)) or seccion in ("mercados", "informes", "investigacion"), (seccion, slugs)


# ---------------------------------------------------------------------------
# Ajustes previos a publicar la Entrega 1
# ---------------------------------------------------------------------------
def test_carry_trade_advierte_del_look_ahead_antes_de_cada_resultado_historico():
    fuente = open(os.path.join(RAIZ, "fx_carry_ui.py"), encoding="utf-8").read()
    for tabla in ("_tabla_de_carry_html(resumen, macro), unsafe", "_tabla_de_estrategias_html(estadisticas, lados), unsafe"):
        assert f"st.warning(AVISO_LOOKAHEAD)\n    st.markdown({tabla}" in fuente
    import fx_carry_ui
    assert "no son una estimación válida del desempeño" in fx_carry_ui.AVISO_LOOKAHEAD and "look-ahead bias" in fx_carry_ui.AVISO_LOOKAHEAD
    assert "no con datos del futuro" not in fuente


def test_modelo_de_recesion_explica_la_falta_de_historia():
    import modelo_recesion as mr
    def modelo(y):
        return {"y_real": pd.Series(y), "n_obs": len(y), "fecha_min": pd.Timestamp("2023-01-01"), "fecha_max": pd.Timestamp("2025-01-01"),
                "fechas": pd.Series(pd.date_range("2023-01-01", periods=len(y), freq="QS")), "prob_predicha": pd.Series([.1] * len(y))}
    corto, bueno = modelo([0, 0, 0]), modelo([0, 1, 0])
    assert "no hay a la vez" in mr.motivo_historia_insuficiente({"original_restringido": corto, "extendido": corto})
    assert mr.motivo_historia_insuficiente({"original_restringido": bueno, "extendido": bueno}) is None
    assert mr.desglose_por_episodio(corto).empty and len(mr.desglose_por_episodio(bueno)) == 1
    fuente = open(os.path.join(RAIZ, "app", "dashboard.py"), encoding="utf-8").read()
    assert fuente.index("except mr.HistoriaInsuficiente") < fuente.index("No se pudo calcular el modelo de recesión")


def test_analisis_de_riesgo_usa_una_columna_de_beta_que_existe():
    """H3-B renombró «Beta» a «Beta MCO» y el stress test quedó pidiendo la columna antigua (KeyError en producción, B)."""
    fuente = open(os.path.join(RAIZ, "app", "dashboard.py"), encoding="utf-8").read()
    resumen = fuente[fuente.index("def calcular_resumen_ipsa("):fuente.index("def calcular_resumen_dow_jones(")]
    import re
    pedidas = re.findall(r'df_resumen_riesgo\["([^"]+)"\]', fuente)
    assert pedidas == ["Beta MCO"] and all(f'"{c}":' in resumen for c in pedidas)


def _precios_largos(series: dict) -> pd.DataFrame:
    return pd.concat([pd.DataFrame({"ticker": k, "fecha": s.index, "precio_cierre": s.to_numpy(), "volumen": np.arange(1, len(s) + 1)}) for k, s in series.items()])


def test_los_retornos_semanales_usan_las_mismas_fechas_y_no_pierden_dias():
    """Con feriados distintos, cada retorno semanal es el cociente de precios entre dos fechas con dato en AMBOS activos."""
    rng = np.random.default_rng(3)
    f = pd.bdate_range("2021-01-04", periods=600)
    a = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, .01, 600))), index=f).drop(f[rng.choice(590, 25, replace=False)])
    b = pd.Series(900 * np.exp(np.cumsum(rng.normal(0, .01, 600))), index=f).drop(f[rng.choice(590, 40, replace=False)])
    r = fr.retornos_semanales(_precios_largos({"A": a, "B": b}), ["A", "B"])
    comunes = a.index.intersection(b.index)
    cortes = pd.Series(comunes, index=comunes).groupby(comunes.to_period("W-FRI")).last()
    for fin, fila in r.iterrows():
        d1 = cortes[pd.Period(fin, "W-FRI")]
        d0 = cortes[pd.Period(fin, "W-FRI") - 1]
        assert fila["A"] == pytest.approx(a[d1] / a[d0] - 1) and fila["B"] == pytest.approx(b[d1] / b[d0] - 1)
    assert len(r) == len(cortes) - 1


def test_una_semana_sin_dia_comun_no_se_rellena_ni_se_cruza_y_la_semana_en_curso_no_cuenta():
    f = pd.bdate_range("2026-01-05", "2026-03-04")                       # termina un miércoles
    a = pd.Series(np.linspace(100, 130, len(f)), index=f)
    b = pd.Series(np.linspace(50, 80, len(f)), index=f)
    b = b[~((b.index >= "2026-01-26") & (b.index <= "2026-01-30"))]
    r = fr.retornos_semanales(_precios_largos({"A": a, "B": b}), ["A", "B"])
    assert pd.Timestamp("2026-01-30") not in r.index and pd.Timestamp("2026-02-06") not in r.index and r.index.max() == pd.Timestamp("2026-02-27")


def test_usdclp_usa_el_observado_en_su_fecha_de_transaccion_sin_anticipar():
    """Activo que reacciona el mismo día al dólar: con la fecha de publicación parece independiente; con la de transacción, no."""
    rng = np.random.default_rng(5)
    f = pd.bdate_range("2023-01-02", periods=700)
    dolar = pd.Series(900 * np.exp(np.cumsum(rng.normal(0, .008, 700))), index=f)
    activo = pd.Series(100 * np.exp(np.cumsum(-dolar.pct_change().fillna(0) + rng.normal(0, .002, 700))), index=f)
    publicado = pd.Series(dolar.to_numpy()[:-1], index=f[1:])            # lo transado en D se publica el día hábil siguiente
    macro = pd.DataFrame({"nombre": "Tipo de cambio observado", "fecha": publicado.index, "valor": publicado.to_numpy()})
    df = fr.con_dolar_observado(_precios_largos({"X": activo, fr.USDCLP: publicado}), macro)
    usd = df[df["ticker"] == fr.USDCLP].set_index("fecha")["precio_cierre"]
    assert usd.index.max() < publicado.index.max() and (usd == dolar.reindex(usd.index)).all()      # cada valor en el día en que se transó
    diaria = df.pivot_table(index="fecha", columns="ticker", values="precio_cierre").dropna().pct_change().corr().iloc[0, 1]
    assert diaria < -.9 and fr.retornos_semanales(df, ["X", fr.USDCLP]).corr().iloc[0, 1] < -.9
    sin = _precios_largos({"X": activo, fr.USDCLP: publicado})
    assert fr.con_dolar_observado(sin, None) is sin                       # sin la serie oficial no se inventa otra


def test_panorama_con_usdclp_y_aviso_para_otros_pares():
    at = _correr("riesgo", "Panorama general")
    at.selectbox(key="fri_riesgo_activo").set_value("USDCLP=X").run()
    _sin_fallas(at)
    assert "Retornos semanales comunes" in _texto(at)
    at = _correr("riesgo", "Correlaciones y diversificación")
    at.multiselect(key="fri_corr_activos").set_value(["SPY", "ECH", "EURUSD=X"]).run()
    _sin_fallas(at)
    assert "algo **subestimada**" in _texto(at)


def test_la_alineacion_por_fecha_de_transaccion_no_se_reutiliza_fuera_de_las_correlaciones():
    """Fecha económica ≠ fecha de disponibilidad: esta alineación es descriptiva y no debe llegar a backtests ni estrategias."""
    import glob
    usos, raiz = [], os.path.abspath(RAIZ)
    for ruta in glob.glob(os.path.join(raiz, "**", "*.py"), recursive=True):
        relativa = os.path.relpath(ruta, raiz).replace(os.sep, "/")
        if relativa.startswith(("tests/", "vendor/")):
            continue
        texto = open(ruta, encoding="utf-8", errors="ignore").read()
        if "con_dolar_observado(" in texto or "retornos_semanales(" in texto:
            usos.append(relativa)
    assert usos == ["fri/riesgo.py"], usos
    assert "NO para backtesting" in fr.con_dolar_observado.__doc__
