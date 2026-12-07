"""Lecturas financieras comunes (FRI 2.0, Fase C6). Offline.

QUÉ SE PRUEBA
    - Equivalencia exacta con las implementaciones anteriores: fri2.datos (antes de la Fase C), informe_semanal.serie y la
      tasa real ex post de Síntesis. Preservar las cifras es la condición de la refactorización.
    - Corte reproducible: nada posterior al corte entra en la lectura ni en su estado.
    - Sin datos no hay cero: valor None y estado «no disponible».
    - Identidad completa de cada lectura (unidad, fuentes, fechas, metodología, advertencias de licencia).
    - Las dos tasas reales conservan su método y la diferencia entre ambos queda a la vista (no se unifican en silencio)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
from datetime import date

import numpy as np
import pandas as pd

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import lecturas as L  # noqa: E402

FED = "Tasa de política monetaria de EEUU (Effective Federal Funds Rate)"
CPI = "IPC de EEUU (CPIAUCSL, índice 1982-84=100, desestacionalizado)"
TPM = "Tasa de política monetaria (TPM)"
IPC12 = "IPC variación 12 meses (inflación anual, empalme base 2023=100)"


def _macro():
    rng = np.random.default_rng(11)
    dias = pd.bdate_range("2019-01-01", "2026-11-30")
    meses = pd.date_range("2019-01-01", "2026-10-01", freq="MS")
    fed = np.repeat(np.cumsum(rng.choice([0, 0, 0.25, -0.25], len(meses))) + 2, 1)
    partes = [
        pd.DataFrame({"nombre": FED, "fecha": dias.date, "valor": np.interp(np.arange(len(dias)), np.linspace(0, len(dias), len(meses)), fed)}),
        pd.DataFrame({"nombre": CPI, "fecha": meses.date, "valor": 250 * np.cumprod(1 + rng.normal(0.003, 0.002, len(meses)))}),
        pd.DataFrame({"nombre": TPM, "fecha": dias.date, "valor": np.round(np.interp(np.arange(len(dias)), [0, len(dias)], [2.5, 4.75]) * 4) / 4}),
        pd.DataFrame({"nombre": IPC12, "fecha": meses.date, "valor": 3 + rng.normal(0, 1, len(meses))}),
    ]
    m = pd.concat(partes, ignore_index=True)
    dup = m.iloc[[5]].assign(valor=999.0)               # una fecha repetida: debe quedar la última carga
    return pd.concat([m, dup], ignore_index=True)


def _serie_antes(macro, nombre):                         # fri2.datos.serie antes de la Fase C (copia literal)
    f = macro[macro["nombre"] == nombre]
    s = pd.Series(pd.to_numeric(f["valor"], errors="coerce").to_numpy(dtype=float), index=pd.to_datetime(f["fecha"]))
    return s[~s.index.duplicated(keep="last")].sort_index().dropna()


def test_la_lectura_es_identica_a_las_implementaciones_anteriores():
    import informe_semanal
    m = _macro()
    for n in (FED, CPI, TPM, IPC12):
        pd.testing.assert_series_equal(L.serie(m, n), _serie_antes(m, n))
        corte = pd.Timestamp("2025-06-30")
        pd.testing.assert_series_equal(L.serie(m, n, corte), informe_semanal.serie(m, n, corte))
    assert L.serie(m, FED).loc[pd.Timestamp(m.iloc[5]["fecha"])] == 999.0
    from fri2 import datos
    pd.testing.assert_series_equal(datos.serie(m, CPI), _serie_antes(m, CPI))


def test_las_tasas_reales_son_las_de_antes_de_la_refactorizacion():
    from fri.macro import tpm_real_ex_post
    m = _macro()
    tpm, ipc, fed, cpi = (L.serie(m, n) for n in (TPM, IPC12, FED, CPI))
    antes_cl = tpm_real_ex_post(tpm, ipc)
    antes_cl = antes_cl.set_axis(pd.to_datetime(antes_cl.index))
    pd.testing.assert_series_equal(L.real_ex_post_chile(tpm, ipc, metodo="cierre_mes"), antes_cl)   # el método anterior se conserva
    infl = L.variacion_anual(cpi)
    antes_us = (fed.resample("MS").mean().reindex(infl.index) - infl).dropna()          # código literal de Síntesis antes de C6
    pd.testing.assert_series_equal(L.real_ex_post_eeuu(fed, cpi), antes_us)


def test_convencion_homogenea_promedio_mensual_en_ambos_paises():
    """Decisión 2026-12-07: comparación mensual con promedios mensuales en Chile y EE. UU.; el cierre de mes queda como método anterior."""
    m = _macro()
    tpm, ipc = L.serie(m, TPM), L.serie(m, IPC12)
    r = L.real_ex_post_chile(tpm, ipc)
    infl = ipc.copy()
    infl.index = infl.index.to_period("M").to_timestamp()
    esperado = (tpm.resample("MS").mean().reindex(infl.index) - infl).dropna()
    pd.testing.assert_series_equal(r, esperado, check_freq=False, check_names=False)
    assert "PROMEDIO mensual" in L.METODOLOGIAS["real_ex_post_chile"] and "PROMEDIO mensual" in L.METODOLOGIAS["real_ex_post_eeuu"]
    assert "CIERRE" in L.METODOLOGIAS["real_ex_post_chile_cierre_mes"]
    fuente = open(os.path.join(RAIZ, "fri2", "sintesis.py"), encoding="utf-8").read()
    assert "igual en ambos países" in fuente and "mantienen la TPM al cierre de mes" in fuente


def test_tasas_vigentes_en_una_fecha_de_corte_comun():
    m = _macro()
    m = m[~((m["nombre"] == FED) & (pd.to_datetime(m["fecha"]) > "2026-11-20"))]     # la Fed «llega» hasta el 20-nov
    corte, vig = L.vigentes_al_corte(m, {"tpm": TPM, "fed": FED})
    assert corte <= date(2026, 11, 20) and vig["tpm"].fecha_observacion <= corte and vig["fed"].fecha_observacion <= corte
    vacio = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    corte2, vig2 = L.vigentes_al_corte(vacio, {"tpm": TPM})
    assert corte2 is None and vig2["tpm"].valor is None


def test_el_corte_es_reproducible_y_no_usa_datos_posteriores():
    m = _macro()
    corte = date(2024, 3, 15)
    lec = L.ultima(m, FED, corte)
    assert lec.fecha_corte == corte and lec.fecha_observacion <= corte
    assert lec.valor == float(L.serie(m, FED)[lambda s: s.index <= pd.Timestamp(corte)].iloc[-1])
    m2 = pd.concat([m, pd.DataFrame({"nombre": [FED], "fecha": [date(2024, 3, 20)], "valor": [123.0]})])
    assert L.ultima(m2, FED, corte) == lec                                            # un dato posterior no cambia nada


def test_sin_datos_no_hay_cero():
    vacio = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    lec = L.ultima(vacio, FED, date(2026, 12, 4))
    assert lec.valor is None and not lec.disponible and lec.estado == "no disponible"
    assert L.variacion_anual(pd.Series(dtype=float)).empty and L.diferencia(pd.Series(dtype=float), 30) is None


def test_cada_lectura_tiene_identidad_completa():
    m = _macro()
    lec = L.ultima(m, CPI, date(2026, 12, 4), transformacion="variacion_anual")
    assert lec.id == "FRED.CPIAUCSL|variacion_anual" and lec.unidad == "pct" and lec.dependencias == ("FRED.CPIAUCSL",)
    assert "Bureau of Labor Statistics" in lec.fuente and lec.metodologia == L.METODOLOGIAS["variacion_anual"]
    nivel = L.ultima(m, FED, date(2026, 12, 4))
    assert nivel.unidad == "pct" and nivel.id == "FRED.DFF"
    fuera = L.ultima(pd.DataFrame({"nombre": ["X"], "fecha": [date(2026, 1, 1)], "valor": [1.0]}), "X")
    assert any("fuera del catálogo" in a for a in fuera.advertencias)


def test_la_ficha_de_fri_2_toma_las_condiciones_de_la_auditoria_de_licencias():
    from fri2 import datos
    s = pd.Series([1.0], index=pd.to_datetime(["2026-11-01"]))
    assert "Moody's" in datos.ficha("Spread bonos corporativos Baa vs Treasury 10 años (BAA10Y)", s)["condiciones"]
    der = next(x for x in __import__("catalogo_series").catalogo() if x.licencia == "bcch_siid")
    assert "Clase C" in datos.ficha(der.nombre, s)["condiciones"] and "SIID" in datos.ficha(der.nombre, s)["condiciones"]
    assert "Clase A" in datos.ficha("CMF · Activos totales · Sistema Bancario", s)["condiciones"]
    assert datos.ficha("serie inexistente", s)["fuente"] == "no informada"
