"""Construcción secuencial (*bootstrap*) de una curva desde depósitos y FRA.

Fundamento
----------
Depósito desde la fecha valor hasta T a tasa simple r con conteo c:
    DF(T) = 1 / (1 + r·τ_c(fv, T))
FRA cotizado a tasa simple K en [T1, T2] con conteo c (curva única):
    DF(T2) = DF(T1) / (1 + K·τ_c(T1, T2))
Los instrumentos se procesan por fecha final creciente. DF(T1) se obtiene de la
curva ya construida; por eso se exige que T1 no supere el último nodo conocido.
Con ambas interpolaciones disponibles, agregar un nodo posterior no altera la
curva en tramos anteriores, de modo que la curva final **reprecia exactamente**
todas las cotizaciones de entrada (lo verifican las pruebas).

Supuestos declarados (V-1)
  * Curva única: la misma curva proyecta y descuenta (sin base entre curvas).
  * El depósito empieza en la fecha valor (se ignora el desfase spot T+n).
  * Las cotizaciones son tasas medias (sin bid/ask) y libres de riesgo de crédito.
  * No se ajusta por convexidad futuros/FRA (no hay futuros en V-1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .._validacion import validar_fecha, validar_finito
from ..errores import ErrorDatosMercado
from ..fechas.conteo_dias import ConteoDias, fraccion_anio
from .curva import CurvaInterpolada, Extrapolacion, Interpolacion


@dataclass(frozen=True)
class CotizacionDeposito:
    fecha_fin: date
    tasa: float
    conteo: ConteoDias = ConteoDias.ACT_360

    def __post_init__(self) -> None:
        validar_fecha("fecha_fin", self.fecha_fin)
        object.__setattr__(self, "tasa", validar_finito("tasa", self.tasa))


@dataclass(frozen=True)
class CotizacionFRA:
    fecha_inicio: date
    fecha_fin: date
    tasa: float
    conteo: ConteoDias = ConteoDias.ACT_360

    def __post_init__(self) -> None:
        validar_fecha("fecha_inicio", self.fecha_inicio)
        validar_fecha("fecha_fin", self.fecha_fin)
        if self.fecha_fin <= self.fecha_inicio:
            raise ErrorDatosMercado("FRA con fecha_fin ≤ fecha_inicio")
        object.__setattr__(self, "tasa", validar_finito("tasa", self.tasa))


def construir_curva(
    fecha_valor: date,
    depositos: Sequence[CotizacionDeposito] = (),
    fras: Sequence[CotizacionFRA] = (),
    interpolacion: Interpolacion = Interpolacion.LOG_LINEAL_DF,
    extrapolacion: Extrapolacion = Extrapolacion.ERROR,
    **metadatos,
) -> CurvaInterpolada:
    validar_fecha("fecha_valor", fecha_valor)
    instrumentos = sorted([*depositos, *fras], key=lambda x: x.fecha_fin)
    if not instrumentos:
        raise ErrorDatosMercado("no hay cotizaciones para construir la curva")
    finales = [x.fecha_fin for x in instrumentos]
    if len(set(finales)) != len(finales):
        raise ErrorDatosMercado("dos cotizaciones comparten fecha final; la curva quedaría sobredeterminada")

    fechas: list[date] = []
    dfs: list[float] = []
    for inst in instrumentos:
        if inst.fecha_fin <= fecha_valor:
            raise ErrorDatosMercado(f"cotización vencida o sin plazo: {inst}")
        if isinstance(inst, CotizacionDeposito):
            df_inicio = 1.0
            tau = fraccion_anio(fecha_valor, inst.fecha_fin, inst.conteo, vencimiento=inst.fecha_fin)
        else:
            if inst.fecha_inicio < fecha_valor:
                raise ErrorDatosMercado(f"FRA con inicio anterior a la fecha valor: {inst}")
            if inst.fecha_inicio == fecha_valor:
                df_inicio = 1.0
            elif fechas and inst.fecha_inicio <= fechas[-1]:
                parcial = CurvaInterpolada(fecha_valor, fechas, dfs, interpolacion, Extrapolacion.ERROR)
                df_inicio = parcial.df(inst.fecha_inicio)
            else:
                raise ErrorDatosMercado(
                    f"el FRA {inst.fecha_inicio}→{inst.fecha_fin} empieza después del último nodo conocido; "
                    "falta una cotización que cubra su fecha de inicio"
                )
            tau = fraccion_anio(inst.fecha_inicio, inst.fecha_fin, inst.conteo, vencimiento=inst.fecha_fin)
        crecimiento = 1.0 + inst.tasa * tau
        if crecimiento <= 0.0:
            raise ErrorDatosMercado(f"1 + r·τ ≤ 0 para {inst}")
        fechas.append(inst.fecha_fin)
        dfs.append(df_inicio / crecimiento)
    return CurvaInterpolada(fecha_valor, fechas, dfs, interpolacion, extrapolacion, **metadatos)
