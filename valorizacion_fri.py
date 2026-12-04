"""Contrato INTERNO de valorización, sensibilidades y escenarios de FRI (Fase D7). Adaptador delgado sobre fri_motor.api 1.1.

NO RECALCULA NADA. El Financial Pricing Engine ya entrega un contrato uniforme (ok, instrumento, naturaleza, insumos con su
origen, resultado, flujos, traza con el hash de la solicitud, advertencias, versión). Este módulo:
    1. llama UNA vez a valorizar, sensibilidades, escenarios y explicar para la misma solicitud (memo por hash), para que
       Valorización, Sensibilidades, «Comprender esta valorización» e Informes consuman el mismo resultado;
    2. clasifica cada dato de entrada como OBSERVADO, INGRESADO (manual o contractual), SUPUESTO o CALCULADO, usando el
       `origen` que declara el propio motor (no lo adivina);
    3. presenta las griegas en las unidades comunes de FRI (fri/unidades.py) CONSERVANDO el valor del motor.
Los valores numéricos son los del motor, sin transformar: las pruebas exigen igualdad exacta.
No modifica el contrato público del motor, no agrega modelos ni Monte Carlo, y no expone CDS (experimental)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache

CLASE_ORIGEN = {"OBSERVADO": "observado", "CONTRACTUAL": "ingresado", "MANUAL": "ingresado", "CALIBRADO": "calculado",
                "ESCENARIO": "calculado", "SUPUESTO": "supuesto", "NO_DISPONIBLE": "no disponible"}
NO_PUBLICADOS = ("cds",)          # experimental: fuera de la interfaz pública


@dataclass(frozen=True)
class ResultadoValorizacion:
    ok: bool
    instrumento: str
    hash_solicitud: str
    fecha_valor: str
    contrato: dict                     # parámetros contractuales tal como se pidieron (nocional, moneda, posición, fechas…)
    insumos: tuple                     # cada insumo con su origen del motor y su clase FRI (observado/ingresado/supuesto/calculado)
    curvas: tuple                      # claves de las curvas usadas (descuento/proyección), con su tipo y origen
    resultado: dict                    # valor, precio de contratación, unidad, componentes (incl. factores de descuento si el motor los da)
    flujos: tuple                      # flujos contractuales cuando el instrumento los entrega (swaps); vacío si no
    sensibilidades: dict               # medidas del motor sin transformar (pv01_paralelo, pv01_por_curva, griegas…)
    griegas_fri: tuple                 # griegas en unidades comunes de FRI (vega/rho por pp, theta por día) + valor del motor
    escenarios: tuple                  # (nombre, valor, pyg) revaluación completa del motor
    naturaleza: str
    supuestos: tuple                   # insumos con origen SUPUESTO
    advertencias: tuple
    limitaciones: tuple
    version_motor: dict
    metodologia: str                   # modelo declarado por explicar()
    error: dict = field(default_factory=dict)

    @property
    def valor(self):
        return self.resultado.get("valor")


def _clave(solicitud: dict, escenarios: list | None) -> str:
    return json.dumps({"s": solicitud, "e": escenarios or []}, sort_keys=True, ensure_ascii=False, default=str)


@lru_cache(maxsize=64)
def _evaluar_cache(clave: str) -> ResultadoValorizacion:
    from fri import motor, unidades
    datos = json.loads(clave)
    sol, esc_pedidos = datos["s"], datos["e"]
    inst = sol.get("instrumento", "")
    if inst in NO_PUBLICADOS:
        return _error(sol, {"codigo": "NO_PUBLICADO", "mensaje": f"{inst} es experimental y no está disponible en FRI"})
    v = motor.api.valorizar(sol)
    if not v.get("ok"):
        return _error(sol, v.get("error") or {"codigo": "ERROR", "mensaje": "el motor no valorizó"})
    s = motor.api.sensibilidades(sol)
    e = motor.api.escenarios(sol, esc_pedidos) if esc_pedidos else {"ok": True, "escenarios": []}
    ex = motor.api.explicar(inst)
    insumos = tuple(dict(i, clase=CLASE_ORIGEN.get(i.get("origen"), "no registrado")) for i in v.get("insumos", []))
    medidas = s.get("medidas", {}) if s.get("ok") else {}
    moneda = (v.get("resultado") or {}).get("moneda", "")
    return ResultadoValorizacion(
        ok=True, instrumento=inst, hash_solicitud=(v.get("traza") or {}).get("hash_solicitud", ""), fecha_valor=sol.get("fecha_valor", ""),
        contrato=dict(sol.get("contrato", {})), insumos=insumos,
        curvas=tuple({"id": i["id"], "tipo": i["tipo"], "clave": i.get("clave"), "origen": i.get("origen")} for i in insumos if i["tipo"].startswith("curva")),
        resultado=dict(v.get("resultado") or {}), flujos=tuple(v.get("flujos") or ()), sensibilidades=medidas,
        griegas_fri=tuple(unidades.griegas(medidas["griegas"], moneda)) if "griegas" in medidas else (),
        escenarios=tuple((x["nombre"], x["valor"], x["pyg"]) for x in e.get("escenarios", [])) if e.get("ok") else (),
        naturaleza=v.get("naturaleza", ""), supuestos=tuple(i for i in insumos if i.get("origen") == "SUPUESTO"),
        advertencias=tuple(v.get("advertencias") or ()) + (() if s.get("ok") else (f"sensibilidades no disponibles: {(s.get('error') or {}).get('mensaje')}",))
                     + (() if e.get("ok") else (f"escenarios no disponibles: {(e.get('error') or {}).get('mensaje')}",)),
        limitaciones=tuple(v.get("limitaciones") or ()), version_motor=dict(v.get("version_motor") or {}), metodologia=ex.get("modelo", ""))


def _error(sol: dict, error: dict) -> ResultadoValorizacion:
    return ResultadoValorizacion(False, sol.get("instrumento", ""), "", sol.get("fecha_valor", ""), dict(sol.get("contrato", {})), (), (), {}, (), {},
                                 (), (), "", (), (), (), {}, "", error=error)


def evaluar(solicitud: dict, escenarios: list | None = None) -> ResultadoValorizacion:
    """Valorización + sensibilidades + escenarios + metodología de UNA solicitud, calculados una sola vez."""
    return _evaluar_cache(_clave(solicitud, escenarios))
