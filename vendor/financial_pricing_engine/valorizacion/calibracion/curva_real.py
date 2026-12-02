"""Calibración de la curva real (descuento de montos en UF) (V-3A).

Parte corta (ComDer, Normas v3.7, Anexo 3, §614–616): con la UF conocida o el
forward de UF F(T) y la curva nominal en pesos,

    DF_real(T) = F(T) / UF(fv) · DF_nominal(T)

(ComDer lo escribe FD_UF(t,s) = F_UF(t,s)/UF(t) · FD_CLP(t,s)). Con UF publicadas, F(T)
es la UF oficial; con forwards de UF, es la cotización.

Parte larga: tasas par de swaps en UF (pata fija real contra ICP Real) resueltas
con la misma bisección de ``curva_ois``. Es válido calibrar la curva real como
curva única que proyecta el ICP Real y descuenta montos en UF, porque bajo tasas
deterministas E[ICPR(e)/ICPR(s)] = [DF_nom(s)/DF_nom(e)]·[UF_fwd(s)/UF_fwd(e)] =
DF_real(s)/DF_real(e).

Supuestos: los de la curva nominal recibida; el desfase de la UF respecto del IPC
(la UF se indexa al IPC con rezago) queda incorporado en los datos de entrada, no
se modela aparte.
"""

from __future__ import annotations

from datetime import date
from typing import Sequence

from .._validacion import validar_fecha, validar_positivo
from ..curvas.curva import CurvaDescuento, CurvaInterpolada, Interpolacion
from ..errores import ErrorDatosMercado
from .curva_ois import CotizacionSwapPar, calibrar_curva_ois


def nodos_reales_desde_uf(
    fecha_valor: date, uf_hoy: float, puntos_uf: Sequence[tuple[date, float]], curva_nominal: CurvaDescuento
) -> list[tuple[date, float]]:
    validar_fecha("fecha_valor", fecha_valor)
    uf0 = validar_positivo("uf_hoy", uf_hoy)
    nodos = []
    for fecha, f in sorted(puntos_uf):
        if fecha <= fecha_valor:
            raise ErrorDatosMercado("los puntos de UF deben ser posteriores a la fecha valor")
        nodos.append((fecha, validar_positivo("UF", f) / uf0 * curva_nominal.df(fecha)))
    return nodos


def calibrar_curva_real(
    fecha_valor: date,
    uf_hoy: float,
    curva_nominal: CurvaDescuento,
    puntos_uf: Sequence[tuple[date, float]] = (),
    cotizaciones_swap_uf: Sequence[CotizacionSwapPar] = (),
    interpolacion: Interpolacion = Interpolacion.LOG_LINEAL_DF,
    **metadatos,
) -> CurvaInterpolada:
    metadatos.setdefault("moneda", "CLF")
    metadatos.setdefault("moneda_colateral", curva_nominal.moneda_colateral)
    if metadatos["moneda"] != "CLF":
        raise ErrorDatosMercado("la curva real descuenta montos en UF: moneda debe ser 'CLF'")
    nodos = nodos_reales_desde_uf(fecha_valor, uf_hoy, puntos_uf, curva_nominal)
    return calibrar_curva_ois(fecha_valor, cotizaciones_swap_uf, interpolacion, nodos_iniciales=nodos, **metadatos)
