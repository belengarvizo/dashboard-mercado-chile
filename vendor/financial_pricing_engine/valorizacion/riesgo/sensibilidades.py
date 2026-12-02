"""Sensibilidades por revaluación completa (diferencias finitas centrales).

Definiciones (todas en la moneda del instrumento)
-------------------------------------------------
delta spot   Δ = ∂V/∂S ≈ [V(S(1+h)) − V(S(1−h))] / (2·S·h)
gamma spot   Γ = ∂²V/∂S² ≈ [V(S(1+h)) − 2V(S) + V(S(1−h))] / (S·h)²
PV01         cambio de V por +1 pb paralelo en la tasa cero continua ACT/365F de
             una o varias curvas a la vez: [V(+b) − V(−b)] / (2b), b en pb
             (error O(b²)). Con varias curvas se desplazan simultáneamente.
DV01         convención de mesa: −PV01 (ganancia por −1 pb). Ver ``dv01``.
Key-rate     PV01 por nodo usando funciones sombrero (Ho 1992); su suma iguala el
             PV01 paralelo a primer orden.

Se desplaza la tasa cero de la curva ya construida, no las cotizaciones de
mercado; ambas medidas difieren y el informe lo declara. Las fijaciones
históricas nunca se desplazan.
Las funciones solo usan ``valorizar``: valen para cualquier instrumento futuro.
"""

from __future__ import annotations

from typing import Sequence

from .._validacion import validar_positivo
from ..curvas.desplazamientos import Desplazamiento, DesplazamientoNodo, DesplazamientoParalelo
from ..instrumentos.base import Instrumento
from ..mercado import Mercado


def _valor(instrumento: Instrumento, mercado: Mercado) -> float:
    return instrumento.valorizar(mercado).valor


def _nombres(curvas: str | Sequence[str]) -> tuple[str, ...]:
    nombres = (curvas,) if isinstance(curvas, str) else tuple(curvas)
    if not nombres or len(set(nombres)) != len(nombres):
        raise ValueError("se requiere al menos una curva y sin repetir")
    return nombres


def _desplazar(mercado: Mercado, curvas: tuple[str, ...], d: Desplazamiento) -> Mercado:
    for nombre in curvas:
        mercado = mercado.con_curva(nombre, mercado.curva(nombre).desplazada(d))
    return mercado


def delta_gamma_spot(
    instrumento: Instrumento, mercado: Mercado, clave: str, salto_relativo: float = 1e-4
) -> tuple[float, float]:
    h = validar_positivo("salto_relativo", salto_relativo)
    s = mercado.spot(clave)
    ds = s * h
    v_arriba = _valor(instrumento, mercado.con_spot(clave, s + ds))
    v_abajo = _valor(instrumento, mercado.con_spot(clave, s - ds))
    v0 = _valor(instrumento, mercado)
    return (v_arriba - v_abajo) / (2.0 * ds), (v_arriba - 2.0 * v0 + v_abajo) / (ds * ds)


def vega(instrumento: Instrumento, mercado: Mercado, clave: str, salto: float = 1e-4) -> float:
    """∂V/∂σ por 1,00 de volatilidad (diferencia central con salto absoluto). Dividir por 100 para 1 punto."""
    h = validar_positivo("salto", salto)
    s = mercado.volatilidad(clave)
    if s - h < 0.0:
        raise ValueError("la volatilidad es menor que el salto; use un salto más pequeño")
    v_arriba = _valor(instrumento, mercado.con_volatilidad(clave, s + h))
    v_abajo = _valor(instrumento, mercado.con_volatilidad(clave, s - h))
    return (v_arriba - v_abajo) / (2.0 * h)


def _pv01_con(
    instrumento: Instrumento, mercado: Mercado, curvas: tuple[str, ...],
    arriba: Desplazamiento, abajo: Desplazamiento, pb: float,
) -> float:
    v_arriba = _valor(instrumento, _desplazar(mercado, curvas, arriba))
    v_abajo = _valor(instrumento, _desplazar(mercado, curvas, abajo))
    return (v_arriba - v_abajo) / (2.0 * pb)


def pv01_paralelo(
    instrumento: Instrumento, mercado: Mercado, curva: str | Sequence[str], salto_pb: float = 1.0
) -> float:
    b = validar_positivo("salto_pb", salto_pb)
    return _pv01_con(instrumento, mercado, _nombres(curva), DesplazamientoParalelo(b), DesplazamientoParalelo(-b), b)


def dv01(instrumento: Instrumento, mercado: Mercado, curva: str | Sequence[str], salto_pb: float = 1.0) -> float:
    """Ganancia por una baja de 1 pb (= −PV01). Positivo si el instrumento gana cuando bajan las tasas."""
    return -pv01_paralelo(instrumento, mercado, curva, salto_pb)


def pv01_por_nodo(
    instrumento: Instrumento, mercado: Mercado, curva: str | Sequence[str], nodos: Sequence[float],
    salto_pb: float = 1.0,
) -> dict[float, float]:
    b = validar_positivo("salto_pb", salto_pb)
    nombres = _nombres(curva)
    nodos = tuple(nodos)
    return {
        nodos[i]: _pv01_con(
            instrumento, mercado, nombres, DesplazamientoNodo(nodos, i, b), DesplazamientoNodo(nodos, i, -b), b
        )
        for i in range(len(nodos))
    }
