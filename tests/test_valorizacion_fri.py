"""Contrato interno de valorización (FRI 2.0, Fase D7). Offline, con los ejemplos OFICIALES del contrato 1.1 del motor
(pricing_ejemplos: insumos sintéticos rotulados «EJEMPLO SINTÉTICO de demostración»).

QUÉ SE PRUEBA
    - Equivalencia EXACTA con el motor: resultado, flujos, sensibilidades, escenarios y griegas (no se transforma nada).
    - Una sola evaluación por solicitud: Valorización, Sensibilidades, Comprender e Informes no recalculan.
    - Origen de cada dato según el motor: observado, ingresado, supuesto o calculado.
    - Unidades de las griegas: vega y rho por punto porcentual y theta por día en FRI, conservando el valor del motor.
    - CDS (experimental) no se expone; un error del motor se informa, no se rellena."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys

import pytest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import pricing_ejemplos as pe  # noqa: E402
import valorizacion_fri as vf  # noqa: E402
from fri import motor, unidades  # noqa: E402

def _escenarios(sol):
    curvas = sorted({i["clave"] for i in sol["mercado"]["insumos"] if i["tipo"].startswith("curva")})
    return [{"nombre": "curvas +100 pb", "curva": {c: 100 for c in curvas}}, {"nombre": "curvas −50 pb", "curva": {c: -50 for c in curvas}}]


@pytest.mark.parametrize("clave", list(pe.EJEMPLOS))
def test_el_adaptador_entrega_exactamente_lo_que_calcula_el_motor(clave):
    sol = pe.EJEMPLOS[clave]["solicitud"]
    esc = _escenarios(sol)
    r = vf.evaluar(sol, esc)
    v, s, e = motor.api.valorizar(sol), motor.api.sensibilidades(sol), motor.api.escenarios(sol, esc)
    assert r.ok and r.resultado == v["resultado"] and list(r.flujos) == v["flujos"]
    assert r.sensibilidades == s["medidas"]
    assert list(r.escenarios) == [(x["nombre"], x["valor"], x["pyg"]) for x in e["escenarios"]]
    assert r.version_motor == v["version_motor"] and r.naturaleza == v["naturaleza"] and r.hash_solicitud == v["traza"]["hash_solicitud"]
    assert r.metodologia == motor.api.explicar(sol["instrumento"])["modelo"]


def test_una_sola_evaluacion_por_solicitud(monkeypatch):
    sol = pe.EJEMPLOS["fra"]["solicitud"]
    vf._evaluar_cache.cache_clear()
    llamadas = []
    original = motor.api.valorizar
    monkeypatch.setattr(motor.api, "valorizar", lambda x: llamadas.append(1) or original(x))
    a, b = vf.evaluar(sol), vf.evaluar(dict(sol))
    assert a is b and len(llamadas) == 1


def test_cada_insumo_conserva_su_origen_del_motor():
    r = vf.evaluar(pe.EJEMPLOS["opcion_divisa_europea"]["solicitud"])
    clases = {i["origen"]: i["clase"] for i in r.insumos}
    assert clases == {"MANUAL": "ingresado", "SUPUESTO": "supuesto"}
    assert r.supuestos and all(i["origen"] == "SUPUESTO" for i in r.supuestos)
    s = vf.evaluar(pe.EJEMPLOS["swap_uf"]["solicitud"])
    assert {i["clase"] for i in s.insumos} == {"ingresado", "observado"} and {c["clave"] for c in s.curvas} == {"NOM", "REAL"}


def test_griegas_en_unidades_de_fri_sin_perder_el_valor_del_motor():
    sol = pe.EJEMPLOS["opcion_divisa_europea"]["solicitud"]                     # put VENDIDA
    r = vf.evaluar(sol)
    g = r.sensibilidades["griegas"]
    assert g["unidad"] == unidades.UNIDADES_MOTOR_GRIEGAS                        # vega y rho por 1,00; theta por año
    assert list(r.griegas_fri) == unidades.griegas(g, r.resultado["moneda"])
    v = g["valor"]
    assert v["delta"] > 0 and v["gamma"] < 0 and v["vega"] < 0 and v["theta"] > 0   # signos de una put corta
    assert "rho" in v and "pv01_por_curva" in r.sensibilidades                    # derivada de tasa ≠ escenario de tasa


def test_cds_experimental_no_se_expone_y_los_errores_no_se_rellenan():
    r = vf.evaluar({"version_contrato": "1.1", "instrumento": "cds", "contrato": {}, "mercado": {"insumos": []}})
    assert not r.ok and r.error["codigo"] == "NO_PUBLICADO" and r.valor is None
    malo = vf.evaluar({"version_contrato": "1.1", "contrato": {}})
    assert not malo.ok and malo.error and malo.resultado == {} and malo.sensibilidades == {}
