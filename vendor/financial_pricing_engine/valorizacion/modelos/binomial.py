"""Árbol binomial de Cox-Ross-Rubinstein (1979): opciones europeas y americanas (V-4).

Parámetros con n pasos y Δt = T/n:
  u = e^{σ√Δt},  d = 1/u,  a = e^{(r−q)Δt},  p = (a − d)/(u − d),  descuento e^{−rΔt}.
Se exige 0 < p < 1; si no, Δt es demasiado grande para esos datos y se lanza error.

Ejercicio americano: en cada nodo V = máx(continuación, valor intrínseco). La
frontera de ejercicio se devuelve para inspección.

Dividendos discretos (modelo de dividendo "en custodia", escrowed dividend)
--------------------------------------------------------------------------
El árbol se construye sobre S* = S − VP(dividendos con fecha ex en (0, T]) y en cada
nodo el precio del subyacente es S*·uʲdⁱ⁻ʲ + VP_t(dividendos con fecha ex en (t, T]).
Así el árbol recombina y el precio cae en cada fecha ex. Es una convención de
modelo con limitaciones conocidas (la volatilidad se aplica a S*, no a S). **No es
equivalente a un dividendo continuo q**, aunque ambos den el mismo forward: el momento
del pago importa para el ejercicio anticipado (lo verifican las pruebas).

Supuestos: tasa r y dividendo q constantes durante la vida de la opción (el
instrumento usa la tasa cero al vencimiento); volatilidad constante.

Convergencia: el precio europeo converge al de Black-Scholes-Merton con error de
orden 1/n y oscilación entre n pares e impares; las pruebas lo verifican.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from .._validacion import validar_finito, validar_positivo
from ..errores import ErrorConvencion, ErrorDatosMercado
from .black import TipoOpcion


@dataclass(frozen=True)
class ResultadoArbol:
    precio: float
    pasos: int
    probabilidad: float
    frontera_ejercicio: tuple[tuple[float, float], ...]  # (t, S crítico) por paso, si americana


def crr(
    tipo: TipoOpcion,
    spot: float,
    strike: float,
    t: float,
    r: float,
    q: float,
    sigma: float,
    pasos: int,
    *,
    americana: bool = False,
    dividendos: Sequence[tuple[float, float]] = (),
) -> ResultadoArbol:
    """``dividendos``: (t_ex en años desde hoy, monto en t_ex). Se usan los de t_ex en (0, T]."""
    s0 = validar_positivo("spot", spot)
    k = validar_positivo("strike", strike)
    t = validar_finito("T", t)
    r, q, sigma = validar_finito("r", r), validar_finito("q", q), validar_finito("sigma", sigma)
    if not isinstance(pasos, int) or isinstance(pasos, bool) or pasos < 1:
        raise ErrorConvencion("pasos debe ser entero ≥ 1")
    if t < 0.0 or sigma < 0.0:
        raise ErrorConvencion("T y sigma deben ser no negativos")
    w = tipo.value
    divs = [(validar_finito("t_ex", te), validar_finito("dividendo", d)) for te, d in dividendos]
    if any(d < 0 for _, d in divs):
        raise ErrorConvencion("dividendo negativo")
    divs = [(te, d) for te, d in divs if 0.0 < te <= t]

    def vp_div(desde: float) -> float:
        return math.fsum(d * math.exp(-r * (te - desde)) for te, d in divs if te > desde)

    if t == 0.0:
        return ResultadoArbol(max(w * (s0 - k), 0.0), pasos, float("nan"), ())
    if sigma == 0.0:
        raise ErrorConvencion("el árbol CRR requiere σ > 0 (con σ = 0 use la fórmula cerrada)")
    s_estrella = s0 - vp_div(0.0)
    if s_estrella <= 0.0:
        raise ErrorDatosMercado("el valor presente de los dividendos iguala o supera al spot")

    dt = t / pasos
    u = math.exp(sigma * math.sqrt(dt))
    d = 1.0 / u
    p = (math.exp((r - q) * dt) - d) / (u - d)
    if not 0.0 < p < 1.0:
        raise ErrorDatosMercado(f"probabilidad neutral al riesgo fuera de (0, 1): p = {p}; aumente los pasos")
    desc = math.exp(-r * dt)
    pu, pd = desc * p, desc * (1.0 - p)

    valores = [max(w * (s_estrella * u ** j * d ** (pasos - j) - k), 0.0) for j in range(pasos + 1)]
    frontera = []
    for i in range(pasos - 1, -1, -1):
        ti = i * dt
        extra = vp_div(ti)
        nuevos = []
        critico = None
        for j in range(i + 1):
            cont = pu * valores[j + 1] + pd * valores[j]
            if americana:
                s_nodo = s_estrella * u ** j * d ** (i - j) + extra
                intrinseco = w * (s_nodo - k)
                if intrinseco > cont:
                    cont = intrinseco
                    # put: mayor S en que conviene ejercer; call: menor S
                    if critico is None or (w < 0 and s_nodo > critico) or (w > 0 and s_nodo < critico):
                        critico = s_nodo
            nuevos.append(cont)
        valores = nuevos
        if americana and critico is not None:
            frontera.append((ti, critico))
    return ResultadoArbol(valores[0], pasos, p, tuple(reversed(frontera)))


def sigma_minima_crr(t: float, r: float, q: float, pasos: int) -> float:
    """Menor σ con 0 < p < 1: se requiere |r − q|·Δt < σ·√Δt, es decir σ > |r − q|·√Δt."""
    return abs(r - q) * math.sqrt(t / pasos) * (1.0 + 1e-9) + 1e-12


def volatilidad_implicita_crr(
    tipo: TipoOpcion,
    precio: float,
    spot: float,
    strike: float,
    t: float,
    r: float,
    q: float,
    pasos: int,
    *,
    americana: bool,
    dividendos: Sequence[tuple[float, float]] = (),
    sigma_max: float = 5.0,
    iteraciones: int = 100,
) -> float:
    """Volatilidad implícita **del árbol CRR** (p. ej. para opciones americanas).

    Es la σ con la que este árbol, con estos pasos y este tratamiento de dividendos,
    reproduce el precio. No es la volatilidad implícita de Black-Scholes-Merton ni la de
    Garman-Kohlhagen del mismo precio: cada volatilidad implícita pertenece a su modelo.
    Se resuelve por bisección determinista entre σ_mín (la menor σ con 0 < p < 1) y
    sigma_max; fuera de ese rango de precios se lanza error.
    """
    precio = validar_finito("precio", precio)
    t = validar_positivo("T", t)
    lo = sigma_minima_crr(t, r, q, pasos)

    def f(s: float) -> float:
        return crr(tipo, spot, strike, t, r, q, s, pasos, americana=americana, dividendos=dividendos).precio

    p_lo, p_hi = f(lo), f(validar_positivo("sigma_max", sigma_max))
    if not (p_lo <= precio <= p_hi):
        raise ErrorDatosMercado(
            f"precio {precio} fuera del rango del árbol [{p_lo}, {p_hi}] para σ en [{lo:.3g}, {sigma_max}]")
    a, b = lo, sigma_max
    for _ in range(iteraciones):
        m = 0.5 * (a + b)
        if m == a or m == b:
            break
        if f(m) < precio:
            a = m
        else:
            b = m
    return 0.5 * (a + b)
