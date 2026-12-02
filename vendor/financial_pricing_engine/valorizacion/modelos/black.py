"""Modelo de Black sobre el forward: BSM con dividendo continuo y Garman-Kohlhagen (V-4).

Núcleo común
------------
Bajo la medida forward al vencimiento T, el subyacente forward F es lognormal con
volatilidad σ. Con DF el factor de descuento de la moneda del pago:

  d1 = [ln(F/K) + ½σ²T] / (σ√T),   d2 = d1 − σ√T
  call = DF·[F·N(d1) − K·N(d2)]
  put  = DF·[K·N(−d2) − F·N(−d1)]

Casos particulares (r, q continuas ACT/365F; T en años ACT/365F):
* Black-Scholes-Merton con dividendo continuo q (Merton 1973): F = S·e^{(r−q)T}, DF = e^{−rT}.
* Garman-Kohlhagen (1983), opciones FX sobre el par BASE/COTIZADA: q = r_base
  (tasa de la moneda extranjera), r = r_cotizada; el precio queda en moneda cotizada
  por unidad de base.
* Dividendos discretos: NO se representan con q. Ver ``binomial`` y el modelo de
  dividendo "en custodia" (escrowed) en ``instrumentos.opciones``.

Límites tratados explícitamente
  σ√T = 0 (vencimiento inmediato o volatilidad nula): el precio es DF·máx(±(F − K), 0).
  Las griegas de segundo orden y la vega son 0 y la theta queda indefinida al vencimiento.

Unidades de las griegas (por unidad de subyacente)
  delta ∂V/∂S; gamma ∂²V/∂S²; vega ∂V/∂σ por 1,00 de volatilidad (dividir por 100 para
  1 punto); theta ∂V/∂t por año calendario (dividir por 365 para un día; t es el tiempo
  transcurrido, así que theta = −∂V/∂T); rho ∂V/∂r por 1,00; rho_q ∂V/∂q por 1,00.

Referencias: Black y Scholes (1973); Merton (1973); Black (1976); Garman y Kohlhagen
(1983). Ver docs/FUNDAMENTOS_V4.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from .._validacion import validar_finito, validar_positivo
from ..errores import ErrorConvencion, ErrorDatosMercado

_RAIZ2 = math.sqrt(2.0)
_RAIZ2PI = math.sqrt(2.0 * math.pi)


class TipoOpcion(Enum):
    CALL = 1
    PUT = -1


def normal_cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / _RAIZ2)


def normal_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / _RAIZ2PI


def _validar(k: float, t: float, sigma: float) -> tuple[float, float, float]:
    k = validar_positivo("strike", k)
    t = validar_finito("T", t)
    sigma = validar_finito("sigma", sigma)
    if t < 0.0:
        raise ErrorConvencion("T negativo: la opción ya venció")
    if sigma < 0.0:
        raise ErrorConvencion("volatilidad negativa")
    return k, t, sigma


def black_forward(tipo: TipoOpcion, forward: float, strike: float, t: float, sigma: float, df: float) -> float:
    """Precio de Black: DF·E[máx(ω(F_T − K), 0)], ω = +1 call, −1 put."""
    f = validar_positivo("forward", forward)
    k, t, sigma = _validar(strike, t, sigma)
    df = validar_positivo("DF", df)
    w = tipo.value
    s = sigma * math.sqrt(t)
    if s == 0.0:
        return df * max(w * (f - k), 0.0)
    d1 = (math.log(f / k) + 0.5 * s * s) / s
    d2 = d1 - s
    return df * w * (f * normal_cdf(w * d1) - k * normal_cdf(w * d2))


@dataclass(frozen=True)
class Griegas:
    precio: float
    delta: float
    gamma: float
    vega: float
    theta: float
    rho: float
    rho_q: float


def griegas_en_unidades_de_mercado(g: Griegas) -> dict[str, float]:
    """Convierte las griegas (por 1,00 y por año) a las unidades usuales de mesa.

    vega_por_punto   ∂V por +1 punto de volatilidad (σ de 0,20 a 0,21) = vega/100
    theta_por_dia    ∂V por un día calendario que pasa = theta/365 (ACT/365F)
    rho_por_pb       ∂V por +1 pb de la tasa de descuento = rho/10 000
    rho_q_por_pb     ∂V por +1 pb del dividendo continuo o de la tasa extranjera = rho_q/10 000
    delta y gamma no cambian (por unidad de subyacente y por unidad²).
    """
    return {
        "precio": g.precio, "delta": g.delta, "gamma": g.gamma,
        "vega_por_punto": g.vega / 100.0, "theta_por_dia": g.theta / 365.0,
        "rho_por_pb": g.rho / 1e4, "rho_q_por_pb": g.rho_q / 1e4,
    }


def bsm(tipo: TipoOpcion, spot: float, strike: float, t: float, r: float, q: float, sigma: float) -> Griegas:
    """Black-Scholes-Merton con dividendo (o tasa extranjera) continuo q. Devuelve precio y griegas."""
    s0 = validar_positivo("spot", spot)
    k, t, sigma = _validar(strike, t, sigma)
    r, q = validar_finito("r", r), validar_finito("q", q)
    w = tipo.value
    dq, dr = math.exp(-q * t), math.exp(-r * t)
    f = s0 * dq / dr
    precio = black_forward(tipo, f, k, t, sigma, dr)
    sv = sigma * math.sqrt(t)
    if sv == 0.0:
        en_dinero = w * (f - k) > 0.0
        if t == 0.0:
            return Griegas(precio, w * dq * en_dinero, 0.0, 0.0, float("nan"), 0.0, 0.0)
        # volatilidad nula con T > 0: valor determinista DF·máx(ω(F − K), 0)
        return Griegas(precio, w * dq * en_dinero, 0.0, 0.0,
                       en_dinero * w * (q * s0 * dq - r * k * dr),
                       en_dinero * w * k * t * dr, -en_dinero * w * t * s0 * dq)
    d1 = (math.log(f / k) + 0.5 * sv * sv) / sv
    d2 = d1 - sv
    nd1, nd2, pd1 = normal_cdf(w * d1), normal_cdf(w * d2), normal_pdf(d1)
    delta = w * dq * nd1
    gamma = dq * pd1 / (s0 * sv)
    vega = s0 * dq * pd1 * math.sqrt(t)
    theta = -s0 * dq * pd1 * sigma / (2.0 * math.sqrt(t)) - w * r * k * dr * nd2 + w * q * s0 * dq * nd1
    rho = w * k * t * dr * nd2
    rho_q = -w * t * s0 * dq * nd1
    return Griegas(precio, delta, gamma, vega, theta, rho, rho_q)


def garman_kohlhagen(
    tipo: TipoOpcion, spot: float, strike: float, t: float, r_cotizada: float, r_base: float, sigma: float
) -> Griegas:
    """Opción FX (Garman-Kohlhagen 1983): BSM con q = tasa de la moneda base. rho_q = ∂V/∂r_base."""
    return bsm(tipo, spot, strike, t, r_cotizada, r_base, sigma)


def limites_arbitraje(tipo: TipoOpcion, forward: float, strike: float, df: float) -> tuple[float, float]:
    """Cotas sin arbitraje de una opción europea: (mínimo, máximo)."""
    if tipo is TipoOpcion.CALL:
        return df * max(forward - strike, 0.0), df * forward
    return df * max(strike - forward, 0.0), df * strike


def volatilidad_implicita(
    tipo: TipoOpcion, precio: float, forward: float, strike: float, t: float, df: float,
    *, sigma_max: float = 10.0, iteraciones: int = 200,
) -> float:
    """σ tal que black_forward(σ) = precio, por bisección determinista en [0, sigma_max].

    El precio de Black es estrictamente creciente en σ (vega > 0) cuando T > 0, así que
    la solución es única si el precio está estrictamente dentro de las cotas de arbitraje.
    """
    precio = validar_finito("precio", precio)
    t = validar_positivo("T", t)
    minimo, maximo = limites_arbitraje(tipo, forward, strike, df)
    if not (minimo <= precio < maximo):
        raise ErrorDatosMercado(f"precio {precio} fuera de las cotas de arbitraje [{minimo}, {maximo})")
    if precio == minimo:
        return 0.0
    a, b = 0.0, validar_positivo("sigma_max", sigma_max)
    if black_forward(tipo, forward, strike, t, b, df) < precio:
        raise ErrorDatosMercado(f"la volatilidad implícita supera {sigma_max}")
    for _ in range(iteraciones):
        m = 0.5 * (a + b)
        if m == a or m == b:
            break
        if black_forward(tipo, forward, strike, t, m, df) < precio:
            a = m
        else:
            b = m
    return 0.5 * (a + b)
