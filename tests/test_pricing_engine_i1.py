"""Integración I-1 del Financial Pricing Engine en Derivados (actualizada a la copia 1.1 en I-2). Datos SINTÉTICOS salvo que se diga otra cosa.

Comprueba: integridad del paquete fijado, contrato API, equivalencia con el motor (sin otra implementación),
equivalencia con black_scholes.py en su dominio válido, procedencia de los insumos, ausencia de datos restringidos,
que el CDS (experimental) no se publique y que las tres subpestañas se dibujen sin red ni servicios adicionales.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import pytest
from streamlit.testing.v1 import AppTest

import black_scholes as bs
import pricing_ui as pu
from fri import motor

RAIZ = Path(__file__).resolve().parents[1]
VENDOR = RAIZ / "vendor" / "financial_pricing_engine"
COMMIT_MOTOR = "0649a77171e1b8955e1ba695410df2ce90f97369"   # I-2: paquete fri_motor_1.1.0_0649a77


# ------------------------------- paquete -------------------------------
def test_paquete_integro_y_fijado_al_commit_del_motor():
    ok, salida = motor.verificar_paquete()
    assert ok, salida
    man = json.loads((VENDOR / "fri_motor" / "MANIFIESTO.json").read_text(encoding="utf-8"))
    assert man["commit_origen"] == COMMIT_MOTOR and man["version_motor"] == "1.1.0" and man["version_contrato"] == "1.1"
    assert motor.version()["commit"] == COMMIT_MOTOR


def test_sin_datos_restringidos_ni_archivos_fuera_del_manifiesto():
    man = json.loads((VENDOR / "fri_motor" / "MANIFIESTO.json").read_text(encoding="utf-8"))
    for f in VENDOR.rglob("*"):
        if f.is_dir() or "__pycache__" in f.parts:
            continue
        rel = f.relative_to(VENDOR).as_posix()
        assert rel in man["archivos"] or rel == "fri_motor/MANIFIESTO.json" or rel == "LEEME_FRI.md", rel
        assert f.suffix in (".py", ".json", ".md"), rel
    for prohibido in ("datos_restringidos", "validacion_externa", "tests", "resultados"):
        assert not (VENDOR / prohibido).exists()


# ------------------------------- contrato -------------------------------
def test_contrato_y_solo_instrumentos_estables_publicados():
    c = motor.api.catalogo("1.1")
    assert c["version_contrato"] == "1.1"
    for nombre in motor.INSTRUMENTOS_PUBLICADOS:
        assert c["instrumentos"][nombre]["estado"] == "ESTABLE"
    assert c["instrumentos"]["cds"]["estado"] == "EXPERIMENTAL"
    assert "cds" not in motor.INSTRUMENTOS_PUBLICADOS and "cds" not in pu.NOMBRES
    assert not any("cds" in v for variantes in pu.FAMILIAS.values() for v in variantes)
    with pytest.raises(ValueError):
        pu.solicitud("cds", date(2025, 1, 15), {}, [])


def _sol_opcion(S, K, dias, r, sig, tipo, origen="MANUAL"):
    fv = date(2025, 1, 15)
    return pu.solicitud("opcion_accion", fv, {"subyacente": "SPY", "moneda": "USD", "curva_descuento": "USD",
                                               "fecha_vencimiento": (fv + timedelta(days=dias)).isoformat(), "strike": K,
                                               "tipo": tipo, "cantidad": 1},
                        [pu.insumo("spot", "SPY", origen, "SINTÉTICO", valor=S),
                         pu.insumo("volatilidad", "SPY", "MANUAL", "SINTÉTICO", valor=sig),
                         pu.insumo("curva_plana", "USD", "MANUAL", "SINTÉTICO", tasa_continua=r)])


# ------------------------------- equivalencias -------------------------------
@pytest.mark.parametrize("S,K,dias,r,sig,tipo", [(100, 100, 365, 0.05, 0.25, "CALL"), (450, 470, 30, 0.043, 0.18, "PUT"),
                                                 (50, 40, 200, 0.0, 0.4, "CALL"), (100, 130, 700, 0.06, 0.3, "PUT"),
                                                 (10, 10, 1, 0.02, 0.6, "CALL"), (110, 100, 0, 0.05, 0.25, "CALL")])
def test_equivalencia_con_black_scholes_en_su_dominio_valido(S, K, dias, r, sig, tipo):
    """Mismo precio, delta y gamma; vega y rho del motor por 1,00 (BS de FRI: por punto, ×100); theta del motor por
    año (BS de FRI: por día, ×365). Dominio: σ > 0 (con σ = 0 y T > 0, ver INFORME de I-1: BS de FRI no descuenta)."""
    sol = _sol_opcion(S, K, dias, r, sig, tipo)
    v = motor.api.valorizar(sol)["resultado"]["valor"]
    T = dias / 365.0
    assert v == pytest.approx(bs.precio(S, K, T, r, sig, tipo.lower()), abs=1e-10)
    if dias == 0:
        return
    g = motor.api.sensibilidades(sol)["medidas"]["griegas"]["valor"]
    G = bs.griegas(S, K, T, r, sig, tipo.lower())
    assert g["delta"] == pytest.approx(G.delta, abs=1e-12) and g["gamma"] == pytest.approx(G.gamma, rel=1e-12)
    assert g["vega"] / 100 == pytest.approx(G.vega, rel=1e-12) and g["rho"] / 100 == pytest.approx(G.rho, rel=1e-12)
    assert g["theta"] / 365 == pytest.approx(G.theta, rel=1e-12)


def test_la_api_no_tiene_otra_implementacion_que_el_motor():
    sys.path.insert(0, str(VENDOR))
    from valorizacion.curvas import CurvaPlana
    from valorizacion.instrumentos import ForwardAccion, Posicion
    from valorizacion.mercado import Mercado
    fv = date(2025, 1, 15)
    sol = pu.solicitud("forward_accion", fv, {"subyacente": "SPY", "moneda": "USD", "curva_descuento": "USD",
                                              "fecha_vencimiento": "2026-01-15", "precio_pactado": 600.0, "cantidad": 2,
                                              "posicion": "CORTA"},
                       [pu.insumo("spot", "SPY", "MANUAL", "SINTÉTICO", valor=590.0),
                        pu.insumo("curva_plana", "USD", "MANUAL", "SINTÉTICO", tasa_continua=0.04)])
    m = Mercado(fv, curvas={"USD": CurvaPlana(fv, 0.04)}, spots={"SPY": 590.0})
    directo = ForwardAccion("SPY", "USD", "USD", date(2026, 1, 15), 600.0, 2, Posicion.CORTA).valorizar(m).valor
    assert motor.api.valorizar(sol)["resultado"]["valor"] == directo


# ------------------------------- procedencia -------------------------------
def test_procedencia_individual_y_naturaleza():
    r = motor.api.valorizar(_sol_opcion(100, 100, 90, 0.04, 0.2, "CALL", origen="OBSERVADO"))
    assert [i["origen"] for i in r["insumos"]] == ["OBSERVADO", "MANUAL", "MANUAL"]
    assert r["naturaleza"] == "ESTIMACION_CONDICIONADA" and set(r["condicionado_por"]) == {"volatilidad.SPY", "curva_plana.USD"}
    sw = pu.solicitud("swap_ois", date(2025, 1, 15),
                      {"moneda": "USD", "nocional": 1e7, "tasa_fija": 0.035, "inicio": "2025-01-17", "vencimiento": "2030-01-17",
                       "frecuencia_meses": 12, "calendario": "FDS", "curva": "OIS", "posicion": "PAGADOR_FIJA"},
                      [pu.insumo("calendario", "FDS", "SUPUESTO", "solo fines de semana", feriados=[]),
                       pu.insumo("curva_swaps_isda_rfr", "OIS", "CALIBRADO", "desde tasas MANUALES", calibrado_desde="MANUAL",
                                 calendario="FDS", tasas=[["1Y", 0.03], ["5Y", 0.034]])])
    r = motor.api.valorizar(sw)
    assert r["ok"] and r["naturaleza"] == "ESTIMACION_CONDICIONADA" and len(r["flujos"]) == 10
    assert "curva_swaps_isda_rfr.OIS" in r["condicionado_por"]


def test_rendimiento_de_las_llamadas():
    sol = _sol_opcion(100, 100, 90, 0.04, 0.2, "CALL")
    t0 = time.perf_counter()
    for _ in range(50):
        motor.api.valorizar(sol)
    assert (time.perf_counter() - t0) / 50 < 0.05          # < 50 ms por valorización (medido: ~0,2 ms)


# ------------------------------- interfaz -------------------------------
def _datos():
    """SINTÉTICOS: precios de SPY y vacíos para la curva (la pantalla debe ofrecer solo ingreso manual)."""
    import pandas as pd
    fechas = pd.bdate_range(end="2026-11-18", periods=300)
    precios = pd.DataFrame([{"ticker": "SPY", "fecha": f, "precio_cierre": 500.0 + i * 0.1, "volumen": 1}
                            for i, f in enumerate(fechas)])
    macro = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    return macro, precios


def _app(macro, precios):
    import derivados_ui
    derivados_ui.render_derivados(macro, precios)


def _abrir(subpestana: str) -> AppTest:
    at = AppTest.from_function(_app, args=_datos(), default_timeout=120)
    at.session_state["dv_subpestana"] = subpestana
    at.run()
    assert not at.exception, at.exception
    return at


def test_valorizacion_se_dibuja_sin_valores_de_mercado_inventados():
    at = _abrir("Valorización")
    assert [s.options for s in at.selectbox if s.label == "Familia"][0] == list(pu.FAMILIAS)
    mercado = [n for n in at.number_input if "ingreso manual" in n.label or "pactado" in n.label or "Strike" in n.label]
    assert all(n.value is None for n in mercado)                   # campos de mercado y precio pactado: vacíos
    assert any("Complete los campos obligatorios" in i.value for i in at.info)


def test_sensibilidades_sin_contrato_pide_definirlo():
    at = _abrir("Sensibilidades y escenarios")
    assert any("Defina y complete un instrumento" in i.value for i in at.info)


def test_flujo_completo_con_ingresos_manuales_rotulados():
    at = _abrir("Valorización")
    at.selectbox(key="pe_familia").set_value("Opciones").run()
    at.selectbox(key="pe_variante_Opciones").set_value("opcion_accion").run()
    at.radio(key="pe_modo_op_spot").set_value("Ingreso manual").run()
    at.number_input(key="pe_op_k").set_value(100.0)
    at.number_input(key="pe_val_op_spot").set_value(100.0)
    if at.radio(key="pe_modo_op_vol").value != "Ingreso manual":
        at.radio(key="pe_modo_op_vol").set_value("Ingreso manual")
    at.run()
    at.number_input(key="pe_val_op_vol").set_value(20.0)          # % anual
    if at.radio(key="pe_modo_op_tasa").value != "Ingreso manual":
        at.radio(key="pe_modo_op_tasa").set_value("Ingreso manual")
    at.run()
    at.number_input(key="pe_val_op_tasa").set_value(4.0).run()   # % anual
    assert not at.exception, at.exception
    assert any("Estimación condicionada" in w.value for w in at.warning)
    assert any(m.label.startswith("Valor de la posición") for m in at.metric)
    at.session_state["dv_subpestana"] = "Sensibilidades y escenarios"
    at.run()
    assert not at.exception, at.exception
    assert len(at.dataframe) >= 2
