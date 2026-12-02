"""Calibración de curvas de crédito y medidas de riesgo de CDS (V-6).

Tres "spreads" que NO deben confundirse
---------------------------------------
* **Spread par (de equilibrio)**: s* con el cual el valor limpio de un CDS nuevo es cero
  (``CDS.spread_par``). Depende de toda la curva de crédito y de descuento.
* **Spread convencional cotizado**: número de mercado que se convierte a upfront con una
  curva de intensidad PLANA calibrada a ese único spread (``upfront_desde_spread_cotizado``).
  Es una convención de cotización, no la curva verdadera.
* **Cupón contractual**: tasa fija pactada (en contratos estandarizados, un valor fijo); la
  diferencia de valor frente al spread de mercado se paga como upfront.

Calibración por tramos: cotizaciones de spread par ordenadas por vencimiento; en cada una
se agrega un nodo y se resuelve su intensidad con el método de Illinois (regula falsi
modificada, determinista y acotada) para que el CDS a
la par valga cero, sin alterar los tramos anteriores (que ya reprecian sus cotizaciones).

Triángulo de crédito h ≈ s/(1 − R): solo una APROXIMACIÓN, razonable con intensidad y tasas
planas, primas pagadas en forma continua (o con prima devengada en default) y spreads bajos.
No se usa en la calibración: ``aproximacion_triangulo_credito`` existe para comparar.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .._validacion import validar_finito, validar_positivo
from ..errores import ErrorConvencion, ErrorDatosMercado
from ..fechas.conteo_dias import ConteoDias
from ..flujos.cronograma import Periodo
from ..mercado import Mercado
from .cds import CDS
from .supervivencia import CurvaSupervivencia, MedidaProbabilidad

_TEMP = "__credito_calibracion__"


@dataclass(frozen=True)
class CotizacionCDS:
    periodos: tuple[Periodo, ...]
    spread: float  # spread par cotizado (decimal anual)

    def __post_init__(self) -> None:
        object.__setattr__(self, "periodos", tuple(self.periodos))
        object.__setattr__(self, "spread", validar_finito("spread", self.spread))

    @property
    def vencimiento(self) -> date:
        return self.periodos[-1].fin_devengo


def _cds(cot: CotizacionCDS, curva_descuento: str, recuperacion: float, conteo: ConteoDias, devengo: bool) -> CDS:
    return CDS(curva_descuento, _TEMP, cot.periodos, 1.0, cot.spread, recuperacion, conteo=conteo,
               prima_devengada_en_default=devengo)


def calibrar_curva_credito(
    mercado: Mercado,
    cotizaciones: Sequence[CotizacionCDS],
    curva_descuento: str,
    recuperacion: float,
    *,
    conteo: ConteoDias = ConteoDias.ACT_360,
    prima_devengada_en_default: bool = True,
    extrapolar: bool = False,
    h_max: float = 10.0,
    iteraciones: int = 200,
) -> CurvaSupervivencia:
    fv = mercado.fecha_valor
    cots = sorted(cotizaciones, key=lambda c: c.vencimiento)
    if not cots:
        raise ErrorDatosMercado("no hay cotizaciones de CDS")
    if len({c.vencimiento for c in cots}) != len(cots):
        raise ErrorDatosMercado("dos cotizaciones comparten vencimiento")
    fechas, hs = [], []
    for cot in cots:
        cds = _cds(cot, curva_descuento, recuperacion, conteo, prima_devengada_en_default)

        def error(h: float) -> float:
            c = CurvaSupervivencia(fv, fechas + [cot.vencimiento], hs + [h], medida=MedidaProbabilidad.NEUTRAL_AL_RIESGO)
            return cds.spread_par(mercado.con_curva_credito(_TEMP, c)) - cot.spread

        a, b = 0.0, validar_positivo("h_max", h_max)
        ea, eb = error(a), error(b)
        if ea > 0:
            raise ErrorDatosMercado(f"spread {cot.spread} inferior al implícito con intensidad nula en el tramo hasta {cot.vencimiento}")
        if eb < 0:
            raise ErrorDatosMercado(f"spread {cot.spread} exige intensidad mayor que {h_max}")
        # Illinois (regula falsi modificada): determinista y siempre acotada en [a, b]
        lado = 0
        h = a
        for _ in range(iteraciones):
            h = b - eb * (b - a) / (eb - ea)
            eh = error(h)
            if abs(eh) < 1e-15 or b - a < 1e-14:
                break
            if (eh < 0) == (ea < 0):
                a, ea = h, eh
                if lado == -1:
                    eb *= 0.5
                lado = -1
            else:
                b, eb = h, eh
                if lado == 1:
                    ea *= 0.5
                lado = 1
        fechas.append(cot.vencimiento)
        hs.append(h)
    return CurvaSupervivencia(fv, fechas, hs, medida=MedidaProbabilidad.NEUTRAL_AL_RIESGO, extrapolar=extrapolar)


def upfront_desde_spread_cotizado(cds: CDS, spread_cotizado: float, mercado: Mercado) -> float:
    """Upfront limpio por unidad (comprador) de ``cds`` (con su cupón contractual), usando la
    convención de curva PLANA calibrada al spread cotizado para el vencimiento del contrato."""
    cot = CotizacionCDS(cds.periodos, spread_cotizado)
    plana = calibrar_curva_credito(mercado, [cot], cds.curva_descuento, cds.recuperacion, conteo=cds.conteo,
                                   prima_devengada_en_default=cds.prima_devengada_en_default)
    return cds.upfront(mercado.con_curva_credito(cds.curva_credito, plana))


def cs01(cds: CDS, mercado: Mercado, cotizaciones: Sequence[CotizacionCDS], pb: float = 1.0) -> float:
    """Cambio de valor por +1 pb en TODAS las cotizaciones de spread, recalibrando la curva (diferencia central)."""
    b = validar_positivo("pb", pb)

    def valor(desp: float) -> float:
        cots = [dataclasses.replace(c, spread=c.spread + desp * 1e-4) for c in cotizaciones]
        curva = calibrar_curva_credito(mercado, cots, cds.curva_descuento, cds.recuperacion, conteo=cds.conteo,
                                       prima_devengada_en_default=cds.prima_devengada_en_default)
        return cds.valorizar(mercado.con_curva_credito(cds.curva_credito, curva)).valor

    return (valor(b) - valor(-b)) / (2 * b)


def hazard01(cds: CDS, mercado: Mercado, pb: float = 1.0) -> float:
    """Cambio de valor por +1 pb en todas las intensidades (curva NO recalibrada)."""
    b = validar_positivo("pb", pb)
    curva = mercado.curva_credito(cds.curva_credito)
    arriba = cds.valorizar(mercado.con_curva_credito(cds.curva_credito, curva.desplazada(b))).valor
    abajo = cds.valorizar(mercado.con_curva_credito(cds.curva_credito, curva.desplazada(-b))).valor
    return (arriba - abajo) / (2 * b)


def sensibilidad_recuperacion(cds: CDS, mercado: Mercado, cotizaciones: Sequence[CotizacionCDS] | None = None,
                              delta: float = 0.01) -> float:
    """Cambio de valor por +1 punto porcentual de recuperación (diferencia central).

    Sin ``cotizaciones``: curva de intensidad FIJA (solo cambia el pago en default).
    Con ``cotizaciones``: spreads FIJOS y la curva se recalibra con la nueva recuperación (la
    sensibilidad es mucho menor, porque intensidad y recuperación se compensan).
    """
    d = validar_positivo("delta", delta)

    def valor(r: float) -> float:
        if not 0.0 <= r < 1.0:
            raise ErrorConvencion("recuperación desplazada fuera de [0, 1)")
        c = dataclasses.replace(cds, recuperacion=r)
        m = mercado
        if cotizaciones is not None:
            curva = calibrar_curva_credito(mercado, cotizaciones, cds.curva_descuento, r, conteo=cds.conteo,
                                           prima_devengada_en_default=cds.prima_devengada_en_default)
            m = mercado.con_curva_credito(cds.curva_credito, curva)
        return c.valorizar(m).valor

    return (valor(cds.recuperacion + d) - valor(cds.recuperacion - d)) / (2 * d) * 0.01


def aproximacion_triangulo_credito(spread: float, recuperacion: float) -> float:
    """h ≈ s/(1 − R). APROXIMACIÓN (no igualdad): ver condiciones en el docstring del módulo."""
    r = validar_finito("recuperacion", recuperacion)
    if not 0.0 <= r < 1.0:
        raise ErrorConvencion("la recuperación debe estar en [0, 1)")
    return validar_finito("spread", spread) / (1.0 - r)
