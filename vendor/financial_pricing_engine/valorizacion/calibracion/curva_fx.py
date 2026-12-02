"""Curva de descuento implícita en forwards FX (V-3B).

Problema: un contrato en pesos con colateral en dólares no debe descontarse con la
curva doméstica de pesos (colateral en pesos). La curva adecuada es la de pesos
bajo colateral en dólares, que se deduce de los forwards FX y de la curva del
dólar con colateral en dólares, imponiendo no arbitraje (paridad cubierta). Es la
misma condición que ComDer (Anexo 3, §609) usa en sentido inverso.

Con par BASE/COTIZADA (p. ej. USD/CLP), spot S para liquidación en Ts y forwards
F(T):

    DF_c(T) = DF_c(Ts) · (S / F(T)) · DF_b(T) / DF_b(Ts)

* DF_b: curva de la moneda base bajo el colateral del contrato (p. ej. USD/SOFR).
* DF_c: curva implícita de la moneda cotizada bajo ESE MISMO colateral.
* DF_c(Ts): factor de descuento de la cotizada entre fv y Ts. Si Ts = fv vale 1; si
  no, debe entregarse explícitamente (no se presume con la curva doméstica).

El "basis" de monedas cruzadas queda contenido en la diferencia entre esta curva y
la curva doméstica: ``basis_implicito_pb``. Por eso NO se agrega además como spread
a la curva de proyección (se contaría dos veces). En un contrato, el basis es el
spread pactado de una pata; en el mercado, está en la curva de descuento.
"""

from __future__ import annotations

from datetime import date
from typing import Sequence

from .._validacion import validar_fecha, validar_positivo
from ..curvas.curva import CurvaDescuento, CurvaInterpolada, Interpolacion, PropositoCurva
from ..errores import ErrorConvencion, ErrorDatosMercado


def calibrar_curva_implicita_fx(
    fecha_valor: date,
    spot: float,
    forwards: Sequence[tuple[date, float]],
    curva_base: CurvaDescuento,
    *,
    moneda: str,
    moneda_colateral: str,
    fecha_spot: date | None = None,
    df_cotizada_spot: float | None = None,
    interpolacion: Interpolacion = Interpolacion.LOG_LINEAL_DF,
) -> CurvaInterpolada:
    validar_fecha("fecha_valor", fecha_valor)
    s = validar_positivo("spot", spot)
    if curva_base.moneda_colateral != moneda_colateral:
        raise ErrorDatosMercado(
            f"la curva base tiene colateral {curva_base.moneda_colateral!r}, se pidió {moneda_colateral!r}"
        )
    ts = fecha_valor if fecha_spot is None else validar_fecha("fecha_spot", fecha_spot)
    if ts < fecha_valor:
        raise ErrorConvencion("fecha_spot anterior a la fecha valor")
    if ts == fecha_valor:
        dfc_s = 1.0
    elif df_cotizada_spot is None:
        raise ErrorDatosMercado("con fecha spot posterior a fv debe entregarse DF de la moneda cotizada hasta la fecha spot")
    else:
        dfc_s = validar_positivo("df_cotizada_spot", df_cotizada_spot)
    dfb_s = curva_base.df(ts)
    fechas, dfs = ([ts], [dfc_s]) if ts > fecha_valor else ([], [])
    for t, f in sorted(forwards):
        if t <= ts:
            raise ErrorDatosMercado("los forwards deben vencer después de la fecha spot")
        fechas.append(t)
        dfs.append(dfc_s * (s / validar_positivo("forward", f)) * curva_base.df(t) / dfb_s)
    return CurvaInterpolada(
        fecha_valor, fechas, dfs, interpolacion,
        proposito=PropositoCurva.DESCUENTO_DERIVADOS, moneda=moneda, moneda_colateral=moneda_colateral,
    )


def basis_implicito_pb(curva_colateral_extranjero: CurvaDescuento, curva_domestica: CurvaDescuento, fecha: date) -> float:
    """Diferencia de tasas cero continuas (pb): z(colateral extranjero) − z(doméstica) a la fecha dada.

    Es una medida diagnóstica del basis contenido en la curva; no es una cotización de
    spread de CCS (que depende de la estructura del contrato).
    """
    return (curva_colateral_extranjero.tasa_cero(fecha) - curva_domestica.tasa_cero(fecha)) * 1e4
