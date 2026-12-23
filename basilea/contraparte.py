"""Riesgo de contraparte en derivados: equivalente de crédito de la CMF (RAN 21-6, numeral 2.3) y SA-CCR del Comité de Basilea.

QUÉ ES CADA UNO
    - CMF (exigido en Chile): «equivalente de crédito» = valor razonable positivo + factor × nocional (monto adicional), contrato
      por contrato, con la tabla de factores de la RAN 21-6 (Circular N° 2.281, 01-12-2020; texto en el Knowledge Brain, hojas 2–3).
      La compensación (numeral 5 de mitigación) NO está implementada aquí. La consulta de la CMF de octubre de 2025 reemplaza
      el primer párrafo del numeral 2.3 (equivalente de crédito cero para los derivados de crédito contratados) y no adopta SA-CCR.
    - BIS (estándar internacional, BCBS 279, marzo 2014; consolidado en CRE52): EAD = α × (RC + multiplicador × AddOn), α = 1,4,
      por conjunto de compensación, con delta supervisora, duración supervisora y buckets de plazo. Implementado para tasas de
      interés y monedas SIN margen; validado con el Ejemplo 1 del anexo del BCBS 279 (EAD = 569).
NATURALEZA: calculadoras EDUCATIVAS con resultados intermedios. No son una evaluación de cumplimiento de ningún banco: faltan
    garantías, compensación CMF, márgenes, la asignación de ponderadores por contraparte y el resto de los APR."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

ALPHA = 1.4
FACTOR_SUPERVISOR = {"tasa": 0.005, "moneda": 0.04}          # BCBS 279, tabla 2 (tasas 0,5 %; monedas 4 %)
VOL_SUPERVISORA = {"tasa": 0.50, "moneda": 0.15}              # para la delta de opciones
REF_BIS = "BCBS 279 (marzo 2014), Anexo 4, párr. 128–187; ejemplo 1 del anexo (EAD = 569); consolidado en el marco de Basilea, CRE52"
REF_CMF = "CMF, RAN Capítulo 21-6, numeral 2.3 «Equivalentes de créditos» (Circular N° 2.281, 01-12-2020), hojas 2–3"

# RAN 21-6, numeral 2.3: factor sobre el nocional según vencimiento residual (hasta 1 año / 1 a 5 años / más de 5 años)
FACTORES_CMF = {
    "tasa": (0.0, 0.005, 0.015),
    "moneda_canasta_1": (0.015, 0.07, 0.13),
    "moneda_canasta_2": (0.045, 0.20, 0.30),
    "acciones": (0.06, 0.08, 0.10),
}


# ---------------------------------------------------------------------------- CMF
@dataclass
class ContratoCMF:
    tipo: str                    # tasa | moneda_canasta_1 | moneda_canasta_2 | acciones
    nocional: float
    vencimiento_residual: float  # años
    valor_razonable: float
    flotante_flotante: bool = False            # swap de dos tasas flotantes en la misma moneda: monto adicional cero
    liquida_valor_razonable: bool = False      # liquida el valor razonable acumulado (piso de 0,5 % en tasas > 1 año)
    pagos_nocional_restantes: int = 1          # múltiples intercambios de nocional: el factor se multiplica


def _tramo(anios: float) -> int:
    return 0 if anios <= 1 else 1 if anios <= 5 else 2


def equivalente_credito_cmf(c: ContratoCMF) -> dict:
    """Resultados intermedios y equivalente de crédito de UN contrato (RAN 21-6, numeral 2.3)."""
    factor = FACTORES_CMF[c.tipo][_tramo(c.vencimiento_residual)]
    notas = []
    if c.flotante_flotante and c.tipo == "tasa":
        factor = 0.0
        notas.append("swap flotante-flotante en la misma moneda: monto adicional cero")
    if c.liquida_valor_razonable and c.tipo == "tasa" and c.vencimiento_residual > 1:
        factor = max(factor, 0.005)
        notas.append("liquida el valor razonable: piso de 0,5 % para tasas con vencimiento residual mayor a un año")
    factor_total = factor * max(1, c.pagos_nocional_restantes)
    if c.pagos_nocional_restantes > 1:
        notas.append(f"{c.pagos_nocional_restantes} intercambios de nocional restantes: factor × {c.pagos_nocional_restantes}")
    monto_adicional = factor_total * abs(c.nocional)
    valor_positivo = max(c.valor_razonable, 0.0)
    return {"factor": factor, "factor_aplicado": factor_total, "monto_adicional": monto_adicional, "valor_razonable_positivo": valor_positivo,
            "equivalente_credito": valor_positivo + monto_adicional, "notas": notas, "referencia": REF_CMF,
            "naturaleza": "Metodología exigida por la CMF (cálculo educativo, sin compensación)"}


# ---------------------------------------------------------------------------- SA-CCR (BIS)
@dataclass
class OperacionSACCR:
    clase: str                   # tasa | moneda
    nocional: float              # en moneda de reporte
    valor_mercado: float
    vencimiento: float           # E: fin del período de la operación (años)
    inicio: float = 0.0          # S: inicio (años; > 0 para operaciones forward-start o swaptions)
    largo_factor: bool = True    # largo en el factor de riesgo primario
    conjunto: str = ""           # moneda (tasas) o par de monedas (FX)
    opcion: str | None = None    # "call" | "put" (opción comprada) o None
    precio_subyacente: float | None = None
    precio_ejercicio: float | None = None
    ejercicio: float | None = None   # años hasta el ejercicio de la opción


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def delta_supervisora(o: OperacionSACCR) -> float:
    if o.opcion is None:
        return 1.0 if o.largo_factor else -1.0
    sig = VOL_SUPERVISORA[o.clase]
    t = o.ejercicio
    d1 = (math.log(o.precio_subyacente / o.precio_ejercicio) + 0.5 * sig ** 2 * t) / (sig * math.sqrt(t))
    return _phi(d1) if o.opcion == "call" else -_phi(-d1)       # opciones COMPRADAS (párr. 159)


def duracion_supervisora(s: float, e: float) -> float:
    return (math.exp(-0.05 * s) - math.exp(-0.05 * e)) / 0.05


def _bucket(e: float) -> int:
    return 1 if e < 1 else 2 if e <= 5 else 3


def sa_ccr(operaciones: list[OperacionSACCR], garantia: float = 0.0) -> dict:
    """EAD de un conjunto de compensación SIN margen (tasas y monedas), con todos los resultados intermedios."""
    v = sum(o.valor_mercado for o in operaciones)
    rc = max(v - garantia, 0.0)
    detalle, addon_clase = [], {"tasa": 0.0, "moneda": 0.0}
    efectivo = {}
    for o in operaciones:
        mf = math.sqrt(min(max(o.vencimiento, 10 / 250), 1.0))      # factor de vencimiento sin margen (piso de 10 días hábiles)
        delta = delta_supervisora(o)
        if o.clase == "tasa":
            sd = duracion_supervisora(o.inicio, o.vencimiento)
            d = o.nocional * sd
            clave = (o.conjunto, _bucket(o.vencimiento))
        else:
            sd, d, clave = None, o.nocional, (o.conjunto, 0)
        efectivo[(o.clase,) + clave] = efectivo.get((o.clase,) + clave, 0.0) + delta * d * mf
        detalle.append({"clase": o.clase, "conjunto": o.conjunto, "duracion_supervisora": sd, "nocional_ajustado": d, "delta": delta,
                        "factor_vencimiento": mf, "bucket": clave[1]})
    por_conjunto = {}
    for (clase, conjunto, bucket), valor in efectivo.items():
        por_conjunto.setdefault((clase, conjunto), {})[bucket] = valor
    notional_efectivo = {}
    for (clase, conjunto), b in por_conjunto.items():
        if clase == "tasa":
            d1, d2, d3 = b.get(1, 0.0), b.get(2, 0.0), b.get(3, 0.0)
            en = math.sqrt(d1 ** 2 + d2 ** 2 + d3 ** 2 + 1.4 * d1 * d2 + 1.4 * d2 * d3 + 0.6 * d1 * d3)
        else:
            en = abs(sum(b.values()))
        notional_efectivo[(clase, conjunto)] = en
        addon_clase[clase] += FACTOR_SUPERVISOR[clase] * en
    addon = sum(addon_clase.values())
    multiplicador = 1.0 if v - garantia >= 0 or addon == 0 else min(1.0, 0.05 + 0.95 * math.exp((v - garantia) / (2 * 0.95 * addon)))
    pfe = multiplicador * addon
    return {"valor_neto": v, "costo_reposicion": rc, "operaciones": detalle, "nocional_efectivo": {f"{k[0]}:{k[1]}": x for k, x in notional_efectivo.items()},
            "addon_por_clase": addon_clase, "addon_agregado": addon, "multiplicador": multiplicador, "pfe": pfe, "alpha": ALPHA,
            "ead": ALPHA * (rc + pfe), "referencia": REF_BIS,
            "naturaleza": "Estándar del BIS (cálculo educativo; Chile no ha adoptado SA-CCR)"}


def ejemplo_bcbs_1() -> list[OperacionSACCR]:
    """Ejemplo 1 del anexo del BCBS 279 (miles de USD): dos swaps USD y una swaption EUR comprada (1 en 10 años)."""
    return [OperacionSACCR("tasa", 10_000, 30, 10, 0, True, "USD"),
            OperacionSACCR("tasa", 10_000, -20, 4, 0, False, "USD"),
            OperacionSACCR("tasa", 5_000, 50, 11, 1, False, "EUR", opcion="put", precio_subyacente=0.06, precio_ejercicio=0.05, ejercicio=1)]
