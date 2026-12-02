"""Calibración de una curva única (tipo OIS) desde tasas swap par (V-2).

Fundamento
----------
Cada cotización es un swap nuevo (todos sus períodos empiezan en o después de la
fecha valor) con pata fija a la tasa cotizada K y pata overnight compuesta, cuya
tasa par debe ser K. Con una sola curva que proyecta y descuenta, se agrega un
nodo por cotización (en su última fecha de pago, en orden creciente) y se resuelve
el DF de ese nodo para que el swap valga cero.

Si el pago coincide con el fin de devengo, la pata flotante vale
N·[DF(inicio) − DF(fin)] (suma telescópica), y la condición de par es la de
ComDer (Anexo 3, §631): Σ K·Δ_i·DF(t_i) = DF(t_0) − DF(t_N). Aquí se usa el
valorizador completo, que además admite desfase de pago.

Resolución: bisección sobre la tasa cero continua del nodo nuevo en un intervalo
fijo. Es determinista (mismo número de iteraciones siempre) y no depende de una
semilla ni de derivadas numéricas. Se exige cambio de signo; si no lo hay, error.

Supuestos: curva única; sin ajuste de convexidad; cotizaciones medias.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .._validacion import validar_fecha, validar_finito
from ..curvas.curva import CONTEO_TIEMPO_CURVA, CurvaInterpolada, Extrapolacion, Interpolacion, PropositoCurva
from ..errores import ErrorDatosMercado
from ..fechas.conteo_dias import ConteoDias, fraccion_anio
from ..flujos.cronograma import Periodo
from ..flujos.patas import PataFija, PataOvernightCompuesta
from ..instrumentos.swap import PosicionSwap, Swap
from ..mercado import Mercado

_NOMBRE = "__calibracion__"


@dataclass(frozen=True)
class CotizacionSwapPar:
    periodos: tuple[Periodo, ...]
    tasa: float
    conteo: ConteoDias = ConteoDias.ACT_360

    def __post_init__(self) -> None:
        object.__setattr__(self, "periodos", tuple(self.periodos))
        object.__setattr__(self, "tasa", validar_finito("tasa", self.tasa))

    @property
    def fecha_nodo(self) -> date:
        return max(p.fecha_pago for p in self.periodos)

    def swap(self) -> Swap:
        fija = PataFija(self.periodos, 1.0, self.tasa, self.conteo)
        flot = PataOvernightCompuesta(self.periodos, 1.0, "__sin_fijaciones__", _NOMBRE, self.conteo)
        return Swap("N/A", fija, flot, _NOMBRE, PosicionSwap.RECEPTOR_FIJA)


def calibrar_curva_ois(
    fecha_valor: date,
    cotizaciones: Sequence[CotizacionSwapPar],
    interpolacion: Interpolacion = Interpolacion.LOG_LINEAL_DF,
    *,
    nodos_iniciales: Sequence[tuple[date, float]] = (),
    iteraciones: int = 200,
    z_min: float = -0.5,
    z_max: float = 1.0,
    **metadatos,
) -> CurvaInterpolada:
    """``nodos_iniciales``: (fecha, DF) ya determinados por otra vía (p. ej. la parte
    corta de una curva real desde UF publicadas, V-3A). Las cotizaciones deben tener
    nodos posteriores al último nodo inicial. ``metadatos``: proposito, moneda,
    moneda_colateral (proposito por defecto: DESCUENTO_DERIVADOS)."""
    validar_fecha("fecha_valor", fecha_valor)
    metadatos.setdefault("proposito", PropositoCurva.DESCUENTO_DERIVADOS)
    cots = sorted(cotizaciones, key=lambda c: c.fecha_nodo)
    iniciales = sorted(nodos_iniciales)
    if not cots and not iniciales:
        raise ErrorDatosMercado("no hay cotizaciones ni nodos")
    nodos = [f for f, _ in iniciales] + [c.fecha_nodo for c in cots]
    if len(set(nodos)) != len(nodos):
        raise ErrorDatosMercado("dos cotizaciones o nodos comparten fecha")
    if iniciales and cots and cots[0].fecha_nodo <= iniciales[-1][0]:
        raise ErrorDatosMercado("las cotizaciones deben terminar después del último nodo inicial")
    for c in cots:
        if c.periodos[0].inicio_devengo < fecha_valor:
            raise ErrorDatosMercado("la calibración solo admite swaps que empiezan en o después de la fecha valor")

    fechas: list[date] = [f for f, _ in iniciales]
    dfs: list[float] = [validar_finito("DF inicial", x) for _, x in iniciales]

    def valor(c: CotizacionSwapPar, z: float) -> float:
        t = fraccion_anio(fecha_valor, c.fecha_nodo, CONTEO_TIEMPO_CURVA)
        curva = CurvaInterpolada(fecha_valor, fechas + [c.fecha_nodo], dfs + [math.exp(-z * t)], interpolacion,
                                 Extrapolacion.ERROR, **metadatos)
        return c.swap().valorizar(Mercado(fecha_valor, curvas={_NOMBRE: curva})).valor

    for c in cots:
        a, b = z_min, z_max
        va, vb = valor(c, a), valor(c, b)
        if va == 0.0:
            b = a
        elif vb == 0.0:
            a = b
        elif (va > 0) == (vb > 0):
            raise ErrorDatosMercado(f"no hay solución en [{z_min}, {z_max}] para la cotización con nodo {c.fecha_nodo}")
        for _ in range(iteraciones):
            m = 0.5 * (a + b)
            if m == a or m == b:
                break
            vm = valor(c, m)
            if (vm > 0) == (va > 0):
                a, va = m, vm
            else:
                b = m
        z = 0.5 * (a + b)
        t = fraccion_anio(fecha_valor, c.fecha_nodo, CONTEO_TIEMPO_CURVA)
        fechas.append(c.fecha_nodo)
        dfs.append(math.exp(-z * t))
    return CurvaInterpolada(fecha_valor, fechas, dfs, interpolacion, Extrapolacion.ERROR, **metadatos)
