"""I-2: Financial Pricing Engine 1.1 en Derivados, unidades comunes y adaptador de Black-Scholes. DATOS SINTÉTICOS.

QUÉ SE PRUEBA
    - Paquete 1.1 íntegro; contrato 1.1; todas las familias estables publicadas y el CDS fuera.
    - Cada ejemplo de demostración valoriza, es hipotético, declara su fuente sintética y la API devuelve exactamente lo
      mismo que la llamada directa con la misma solicitud (FRI no altera la solicitud).
    - Unidades de presentación: conversiones exactas y PV01 paralelo distinto de la suma por curva cuando corresponde.
    - Formularios dinámicos: opciones del catálogo, escenarios genéricos, errores estructurados del motor.
    - Rendimiento de las familias nuevas.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import time
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

import pricing_ejemplos as pe
import pricing_ui as pu
from fri import motor, unidades


def test_contrato_11_y_familias_estables():
    c = motor.api.catalogo("1.1")
    assert c["version_contrato"] == "1.1" and motor.VERSION_CONTRATO == "1.1"
    assert set(motor.INSTRUMENTOS_PUBLICADOS) == {"forward_accion", "forward_divisa", "opcion_accion", "swap_ois", "fra",
                                                   "swap_uf", "ccs", "opcion_divisa", "futuro"}
    assert all(c["instrumentos"][i]["estado"] == "ESTABLE" for i in motor.INSTRUMENTOS_PUBLICADOS)
    assert "cds" not in motor.INSTRUMENTOS_PUBLICADOS
    assert set(pu.FAMILIAS) == {"Forwards y FRA", "Swaps", "Opciones", "Futuros"}


@pytest.mark.parametrize("clave", list(pe.EJEMPLOS))
def test_cada_ejemplo_valoriza_rotulado_e_identico_a_la_api(clave):
    sol = pe.EJEMPLOS[clave]["solicitud"]
    r = motor.api.valorizar(sol)
    assert r["ok"], r
    assert r["naturaleza"] == "RESULTADO_HIPOTETICO" and sol["hipotetico"] is True
    assert all(i["fuente"] == pe.ROTULO for i in r["insumos"])
    assert pu.llamar("valorizar", sol)["resultado"]["valor"] == r["resultado"]["valor"]
    s = motor.api.sensibilidades(sol)
    assert s["ok"] and "pv01_por_curva" in s["medidas"]


def test_todas_las_variantes_tienen_ejemplo_o_formulario():
    for variantes in pu.FAMILIAS.values():
        for v in variantes:
            assert (v[3:] in pe.EJEMPLOS) if v.startswith("ej:") else (v in pu.FORMULARIOS)
            assert pu.nombre_variante(v)


def test_futuros_swap_uf_y_ccs_muestran_lo_que_el_motor_entrega():
    fut = motor.api.valorizar(pe.EJEMPLOS["futuro_accion"]["solicitud"])["resultado"]
    assert {"precio_teorico", "precio_ultima_liquidacion", "margen_variacion_pendiente"} <= set(fut["componentes"])
    assert fut["valor"] == fut["componentes"]["margen_variacion_pendiente"]
    uf = motor.api.valorizar(pe.EJEMPLOS["swap_uf"]["solicitud"])
    assert {"monto_uf", "monto_clp", "valor_presente_clp"} <= set(uf["flujos"][0])
    ccs = motor.api.valorizar(pe.EJEMPLOS["ccs"]["solicitud"])["resultado"]["componentes"]
    assert {"vp_recibe_principal_USD", "vp_paga_principal_CLP", "tipo_cambio_hoy"} <= set(ccs)


# ------------------------------- unidades -------------------------------
def test_conversion_de_griegas_exacta_y_con_unidades():
    medida = {"valor": {"precio": 1.0, "delta": 0.5, "gamma": 0.02, "vega": 40.0, "theta": -7.3, "rho": 25.0, "rho_q": None},
              "metodo": "analíticas", "unidad": unidades.UNIDADES_MOTOR_GRIEGAS}
    filas = {f["Medida"]: f for f in unidades.griegas(medida, "CLP")}
    assert filas["Vega"]["Valor"] == pytest.approx(0.40) and "punto porcentual de volatilidad" in filas["Vega"]["Unidad"]
    assert filas["Theta"]["Valor"] == pytest.approx(-7.3 / 365) and "día calendario" in filas["Theta"]["Unidad"]
    assert filas["Rho"]["Valor"] == pytest.approx(0.25) and filas["Delta"]["Valor"] == 0.5
    assert filas["Rho (moneda base / dividendo)"]["Valor"] is None                  # no disponible: no se aproxima
    assert filas["Vega"]["Valor del motor"] == 40.0
    with pytest.raises(ValueError):
        unidades.griegas({"valor": {"vega": 1.0}, "unidad": "otra"}, "CLP")


def test_pv01_paralelo_y_por_curva_no_se_igualan():
    s = motor.api.sensibilidades(pe.EJEMPLOS["ccs"]["solicitud"])
    filas, comp = unidades.pv01(s["medidas"], "CLP")
    assert any("paralelo" in f["Medida"] for f in filas) and sum(f["Medida"].startswith("PV01 curva") for f in filas) == 3
    assert all(f["Unidad"] == "CLP por +1 pb" for f in filas)
    assert comp["diferencia"] == pytest.approx(comp["paralelo"] - comp["suma_por_curva"])


# ------------------------------- formularios -------------------------------
def test_opciones_desde_el_catalogo():
    assert pu._opciones_de("fra", "posicion") == ["LARGA", "CORTA"]
    assert pu._opciones_de("futuro", "tipo_futuro") == ["ACCION", "DIVISA", "MATERIA_PRIMA", "TASA_COMPUESTA", "TASA_PLAZO"]
    assert pu._opciones_de("fra", "nocional") is None


def test_escenarios_genericos_desde_los_insumos():
    esc = pu.escenarios_genericos(pe.EJEMPLOS["opcion_divisa_europea"]["solicitud"])
    nombres = [e["nombre"] for e in esc]
    assert "USD/CLP +5 %" in nombres and "curva USD +100 pb" in nombres and "vol USD/CLP +5 pts" in nombres
    r = motor.api.escenarios(pe.EJEMPLOS["opcion_divisa_europea"]["solicitud"], esc)
    assert r["ok"] and r["naturaleza"] == "RESULTADO_HIPOTETICO"      # hipotético tiene prioridad sobre SIMULACION


def test_errores_estructurados_sin_rellenar_datos():
    sol = {**pe.EJEMPLOS["swap_uf"]["solicitud"]}
    sol = {**sol, "mercado": {"insumos": [i for i in sol["mercado"]["insumos"] if i["tipo"] != "fijaciones"]}}
    r = motor.api.valorizar(sol)
    assert not r["ok"] and r["error"]["codigo"] in ("FIJACION_FALTANTE", "DATO_MERCADO", "DATO_FALTANTE")


def _app_dinamica():
    import pricing_ui
    import pandas as pd
    pricing_ui.render_valorizacion(pd.DataFrame(columns=["nombre", "fecha", "valor"]), pd.DataFrame())


@pytest.mark.parametrize("familia, variante", [("Swaps", "ej:swap_uf"), ("Futuros", "ej:futuro_sr3_iniciado"),
                                               ("Opciones", "ej:opcion_divisa_americana"), ("Forwards y FRA", "ej:fra"),
                                               ("Swaps", "ej:ccs")])
def test_formulario_dinamico_valoriza_con_el_motor(familia, variante):
    at = AppTest.from_function(_app_dinamica, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value(familia).run()
    at.selectbox(key=f"pe_variante_{familia}").set_value(variante).run()
    assert not at.exception, at.exception
    assert any("ejemplo sintético" in w.value for w in at.warning)
    assert any("Resultado hipotético" in w.value for w in at.warning)
    assert any(m.label.startswith("Valor de mercado") for m in at.metric)


def test_rendimiento_familias_nuevas():
    t0 = time.perf_counter()
    for clave in pe.EJEMPLOS:
        motor.api.valorizar(pe.EJEMPLOS[clave]["solicitud"])
    assert (time.perf_counter() - t0) / len(pe.EJEMPLOS) < 1.0       # < 1 s por valorización (árboles de 300 pasos)
