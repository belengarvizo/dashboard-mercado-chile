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

from formato_numerico import leer  # Fase H: cifras en formato chileno
import pricing_ejemplos as pe
import pricing_formularios as pform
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
            assert (v[3:] in pform.VARIANTES) if v.startswith("pf:") else (v in pu.FORMULARIOS)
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
def test_escenarios_genericos_desde_los_insumos():
    esc = pu.escenarios_genericos(pe.EJEMPLOS["opcion_divisa_europea"]["solicitud"])
    nombres = [e["nombre"] for e in esc]
    assert "USD/CLP +5 %" in nombres and "curva USD +100 pb" in nombres and "volatilidad USD/CLP +5 pp" in nombres
    r = motor.api.escenarios(pe.EJEMPLOS["opcion_divisa_europea"]["solicitud"], esc)
    assert r["ok"] and r["naturaleza"] == "RESULTADO_HIPOTETICO"      # hipotético tiene prioridad sobre SIMULACION


def test_errores_estructurados_sin_rellenar_datos():
    sol = {**pe.EJEMPLOS["swap_uf"]["solicitud"]}
    sol = {**sol, "mercado": {"insumos": [i for i in sol["mercado"]["insumos"] if i["tipo"] != "fijaciones"]}}
    r = motor.api.valorizar(sol)
    assert not r["ok"] and r["error"]["codigo"] in ("FIJACION_FALTANTE", "DATO_MERCADO", "DATO_FALTANTE")


def test_resultados_con_nombres_financieros():
    fut = pe.EJEMPLOS["futuro_accion"]["solicitud"]
    etiquetas = [e for e, _, _ in pform.metricas("futuro", fut, motor.api.valorizar(fut)["resultado"])]
    assert etiquetas[0].startswith("Margen pendiente") and "Precio justo (teórico)" in etiquetas
    assert "Precio de la última liquidación" in etiquetas
    op = pe.EJEMPLOS["opcion_divisa_europea"]["solicitud"]
    etiquetas = [e for e, _, _ in pform.metricas("opcion_divisa", op, motor.api.valorizar(op)["resultado"])]
    assert etiquetas == ["Valor de la posición (CLP)", "Precio unitario (prima justa por unidad)", "Strike (precio contractual)"]
    sw = pe.EJEMPLOS["swap_uf"]["solicitud"]
    etiquetas = [e for e, _, _ in pform.metricas("swap_uf", sw, motor.api.valorizar(sw)["resultado"])]
    assert "Tasa justa (de equilibrio)" in etiquetas and "Tasa contractual" in etiquetas


def _macro_bcch():
    import pandas as pd
    return pd.DataFrame({"nombre": [pform.NOMBRE_UF, pform.NOMBRE_DOLAR_OBSERVADO], "fecha": ["2026-12-01", "2026-12-01"],
                         "valor": [40000.0, 950.0]})


def _app():
    """SINTÉTICO: UF y dólar observado con los nombres oficiales de la base (definidos aquí: AppTest aísla la función)."""
    import pandas as pd
    import pricing_ui
    macro = pd.DataFrame({"nombre": ["Unidad de fomento (UF)", "Tipo de cambio observado"], "fecha": ["2026-12-01", "2026-12-01"],
                          "valor": [40000.0, 950.0]})
    pricing_ui.render_valorizacion(macro, pd.DataFrame())


@pytest.mark.parametrize("familia, variante", [("Swaps", "pf:swap_uf"), ("Futuros", "pf:futuro"), ("Opciones", "pf:opcion_divisa"),
                                               ("Forwards y FRA", "pf:fra"), ("Swaps", "pf:ccs"), ("Swaps", "pf:swap_tab"),
                                               ("Opciones", "pf:opcion_dividendos")])
def test_modo_ejemplo_legible_y_rotulado(familia, variante):
    at = AppTest.from_function(_app, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value(familia).run()
    at.selectbox(key=f"pe_variante_{familia}").set_value(variante).run()
    at.radio(key=f"pe_modo_{variante[3:]}").set_value("Ejemplo de demostración (sintético)").run()
    assert not at.exception, at.exception
    assert not any("JSON" in t.label for t in at.text_area)                       # sin estructura técnica
    assert any("datos sintéticos" in w.value for w in at.warning) and any("Resultado hipotético" in w.value for w in at.warning)
    assert any(m.label.startswith(("Valor de la posición", "Margen pendiente")) for m in at.metric)


def test_modo_manual_empieza_vacio_y_usa_datos_oficiales_del_bcch():
    at = AppTest.from_function(_app, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value("Swaps").run()
    at.selectbox(key="pe_variante_Swaps").set_value("pf:swap_uf").run()
    assert not at.metric and any("Complete los campos obligatorios" in i.value for i in at.info)
    at.number_input(key="pf_uf_k").set_value(2.1)
    at.number_input(key="pf_uf_real").set_value(2.0)
    at.number_input(key="pf_uf_nom").set_value(5.0).run()
    assert not at.exception, at.exception
    assert any(m.label.startswith("Valor de la posición") for m in at.metric)
    assert any("Estimación condicionada" in w.value for w in at.warning)             # curvas MANUAL; UF OBSERVADO (BCCh)
    sol = at.session_state["pe_solicitud"]
    uf = next(i for i in sol["mercado"]["insumos"] if i["tipo"] == "fijaciones")
    assert uf["origen"] == "OBSERVADO" and uf["fuente"].startswith("Banco Central de Chile") and uf["valores"][0][1] == 40000.0


def test_rendimiento_familias_nuevas():
    t0 = time.perf_counter()
    for clave in pe.EJEMPLOS:
        motor.api.valorizar(pe.EJEMPLOS[clave]["solicitud"])
    assert (time.perf_counter() - t0) / len(pe.EJEMPLOS) < 1.0       # < 1 s por valorización (árboles de 300 pasos)


# ---------------------------------------------------------------------------
# Unidades y lenguaje de presentación (tasas y volatilidades en %, spreads en pb, etiquetas en español)
# ---------------------------------------------------------------------------
def _app_i1():
    """SINTÉTICO, sin datos de mercado: solo ingresos manuales."""
    import pandas as pd
    import pricing_ui
    pricing_ui.render_valorizacion(pd.DataFrame(columns=["nombre", "fecha", "valor"]), pd.DataFrame())


def _manual(at, clave):
    if at.radio(key=f"pe_modo_{clave}").value != "Ingreso manual":
        at.radio(key=f"pe_modo_{clave}").set_value("Ingreso manual").run()


def test_swap_ois_en_porcentaje_llega_en_decimal_al_motor_y_sin_codigos_crudos(monkeypatch):
    monkeypatch.delenv("FRI_DATOS_LOCALES_SINTETICOS", raising=False)
    at = AppTest.from_function(_app_i1, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value("Swaps").run()
    at.selectbox(key="pe_variante_Swaps").set_value("swap_ois").run()
    pos = at.radio(key="pe_sw_pos")
    assert pos.options == ["Pagador de tasa fija", "Receptor de tasa fija"]       # no «PAGADOR_FIJA»
    pos.set_value("Receptor de tasa fija")
    at.number_input(key="pe_sw_k").set_value(5.25)                                  # % anual
    import pandas as pd
    at.session_state["pe_sw_tasas"] = {"edited_rows": {0: {"Tasa par (% anual)": 5.0}, 3: {"Tasa par (% anual)": 5.5}},
                                       "added_rows": [], "deleted_rows": []}
    at.run()
    assert not at.exception, at.exception
    sol = at.session_state["pe_solicitud"]
    assert sol["contrato"]["tasa_fija"] == pytest.approx(0.0525) and sol["contrato"]["posicion"] == "RECEPTOR_FIJA"
    tasas = next(i for i in sol["mercado"]["insumos"] if i["tipo"] == "curva_swaps_isda_rfr")["tasas"]
    assert [t for _, t in tasas] == pytest.approx([0.05, 0.055])                    # % → decimal, sin error de escala
    assert 0.03 < sol["contrato"]["tasa_fija"] < 0.08


def test_opcion_volatilidad_y_tasa_en_porcentaje(monkeypatch):
    at = AppTest.from_function(_app_i1, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value("Opciones").run()
    at.selectbox(key="pe_variante_Opciones").set_value("opcion_accion").run()
    assert at.radio(key="pe_op_tipo").options == ["Call (derecho a comprar)", "Put (derecho a vender)"]
    assert at.radio(key="pe_op_ej").options == ["Europeo", "Americano"]
    for c in ("op_spot", "op_vol", "op_tasa"):
        _manual(at, c)
    at.number_input(key="pe_op_k").set_value(100.0)
    at.number_input(key="pe_val_op_spot").set_value(100.0)
    at.number_input(key="pe_val_op_vol").set_value(25.0)
    at.number_input(key="pe_val_op_tasa").set_value(4.0).run()
    assert not at.exception, at.exception
    ins = {i["tipo"]: i for i in at.session_state["pe_solicitud"]["mercado"]["insumos"]}
    assert ins["volatilidad"]["valor"] == pytest.approx(0.25) and ins["curva_plana"]["tasa_continua"] == pytest.approx(0.04)
    assert any("(% anual" in n.label for n in at.number_input if n.key == "pe_val_op_vol")


def test_formularios_nuevos_usan_pagador_y_receptor_de_tasa_fija():
    at = AppTest.from_function(_app, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value("Swaps").run()
    for variante, clave in (("pf:swap_tab", "pf_tab_pos"), ("pf:swap_uf", "pf_uf_pos")):
        at.selectbox(key="pe_variante_Swaps").set_value(variante).run()
        assert set(at.radio(key=clave).options) == {"Pagador de tasa fija", "Receptor de tasa fija"}
    at.selectbox(key="pe_familia").set_value("Forwards y FRA").run()
    at.selectbox(key="pe_variante_Forwards y FRA").set_value("pf:fra").run()
    assert all("tasa fija" in o for o in at.radio(key="pf_fra_pos").options)
    assert not at.exception, at.exception


def test_ho_lee_en_porcentaje_llega_en_decimal():
    at = AppTest.from_function(_app, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value("Futuros").run()
    at.selectbox(key="pf_fut_tipo").set_value("Tasa a plazo (por ejemplo, TAB)").run()
    at.number_input(key="pf_fut_liq").set_value(95.0)
    at.number_input(key="pf_fut_sigma").set_value(1.0)                              # 1 % = 100 pb
    at.number_input(key="pf_fut_cclp").set_value(5.0)
    at.text_input(key="pf_fut_esp_n_TASA_PLAZO").input("Futuro TAB 90")
    at.number_input(key="pf_fut_esp_x_TASA_PLAZO").set_value(2500.0)
    at.text_input(key="pf_fut_esp_f_TASA_PLAZO").input("reglamento de ejemplo").run()
    assert not at.exception, at.exception
    sol = at.session_state["pe_solicitud"]
    assert sol["contrato"]["sigma_ho_lee"] == pytest.approx(0.01)
    assert next(i for i in sol["mercado"]["insumos"] if i["tipo"] == "curva_plana")["tasa_continua"] == pytest.approx(0.05)


def test_uf_de_la_base_sintetica_no_se_presenta_como_observada(monkeypatch):
    monkeypatch.setenv("FRI_DATOS_LOCALES_SINTETICOS", "1")
    at = AppTest.from_function(_app, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value("Swaps").run()
    at.selectbox(key="pe_variante_Swaps").set_value("pf:swap_uf").run()
    at.number_input(key="pf_uf_k").set_value(2.1)
    at.number_input(key="pf_uf_real").set_value(2.0)
    at.number_input(key="pf_uf_nom").set_value(5.0).run()
    assert not at.exception, at.exception
    uf = next(i for i in at.session_state["pe_solicitud"]["mercado"]["insumos"] if i["tipo"] == "fijaciones")
    assert uf["origen"] == "SUPUESTO" and "SINTÉTICA" in uf["fuente"] and uf["fecha"] == "2026-12-01"


def test_uf_observada_declara_serie_oficial_y_fecha(monkeypatch):
    monkeypatch.delenv("FRI_DATOS_LOCALES_SINTETICOS", raising=False)
    at = AppTest.from_function(_app, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value("Swaps").run()
    at.selectbox(key="pe_variante_Swaps").set_value("pf:swap_uf").run()
    at.number_input(key="pf_uf_k").set_value(2.1)
    at.number_input(key="pf_uf_real").set_value(2.0)
    at.number_input(key="pf_uf_nom").set_value(5.0).run()
    uf = next(i for i in at.session_state["pe_solicitud"]["mercado"]["insumos"] if i["tipo"] == "fijaciones")
    assert uf["origen"] == "OBSERVADO" and "F073.UFF.PRE.Z.D" in uf["fuente"] and uf["fecha"] == "2026-12-01"


@pytest.mark.parametrize("clave", list(pe.EJEMPLOS))
def test_ejemplo_legible_sin_codigos_ni_decimales_ni_observado(clave, monkeypatch):
    tablas = []
    monkeypatch.setattr(pform.st, "dataframe", lambda df, **_: tablas.append(df))
    monkeypatch.setattr(pform.st, "caption", lambda *a, **k: None)
    pform.ejemplo_legible(clave)
    contrato, datos = tablas
    texto = " ".join(contrato["Valor"].astype(str)) + " " + " ".join(datos["Valor"].astype(str))
    for crudo in ("PAGADOR_FIJA", "RECEPTOR_FIJA", "LARGA", "CORTA", "EUROPEO", "AMERICANO", "[["):
        assert crudo not in texto, (clave, crudo)
    assert set(datos["Origen"]) == {pform.ORIGEN_EJEMPLO}                            # nunca OBSERVADO en un ejemplo
    sol = pe.EJEMPLOS[clave]["solicitud"]
    for k in pform.CAMPOS_TASA & set(sol["contrato"]):
        fila = contrato[contrato["Campo"] == pform._campo(k).capitalize()]["Valor"].iloc[0]
        assert fila.endswith(" %") and abs(leer(fila[:-2]) - sol["contrato"][k] * 100) < 1e-3


def test_valor_legible_escala():
    assert pform.valor_legible("tasa_fija", 0.0525) == "5,2500 %"
    assert pform.valor_legible("spread", 0.0015) == "15,00 pb"
    assert pform.valor_legible("ajuste_convexidad_pb", 0.5) == "0,50 pb"
    assert pform.valor_legible("posicion", "PAGADOR_FIJA") == "Pagador de tasa fija"
    assert pform.dato_legible({"tipo": "volatilidad", "valor": 0.2}) == "20,00 % anual"
    assert pform.dato_legible({"tipo": "curva_plana", "tasa_continua": 0.05}) == "5,0000 % (cero continua)"


def test_nocionales_sin_notacion_cientifica():
    assert pform.valor_legible("nocional_uf", 1_000_000.0) == "1.000.000,00"
    assert pform.dato_legible({"tipo": "fijaciones", "valores": [["2025-01-15", 38000.0]]}) == "2025-01-15: 38.000,00"
