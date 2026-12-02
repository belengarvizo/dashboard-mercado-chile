"""Precios teóricos de futuros: costo de financiamiento y ajuste de convexidad (V-5).

Costo de financiamiento (cost of carry), tasas DETERMINISTAS
------------------------------------------------------------
Con tasas de interés deterministas el precio futuro es igual al precio forward
(Cox, Ingersoll y Ross, 1981): la liquidación diaria solo cambia el calendario de los
flujos, y una cobertura con ajuste de cola (tailing) replica exactamente al forward.

  F = (S − VP(ingresos) + VP(costos)) · e^{(u − y − q)·T} / DF(T)

* VP(ingresos): dividendos o cupones discretos que recibe quien tiene el subyacente.
* VP(costos): costos de almacenamiento discretos (materias primas).
* q: rendimiento continuo (dividendo continuo o tasa extranjera).
* u: costo de almacenamiento continuo (proporción del valor por año).
* y: rendimiento de conveniencia continuo (beneficio de tener la materia prima física).
* DF(T): factor de descuento del costo de financiamiento hasta T.

El rendimiento de conveniencia no se observa: se deduce del precio futuro observado
(``rendimiento_conveniencia_implicito``). Para materias primas de consumo solo existe
la cota superior de arbitraje F ≤ (S + VP(costos))·e^{u·T}/DF (comprar y almacenar); la
cota inferior exige poder vender en corto el físico, lo que no siempre es posible.

Tasas ESTOCÁSTICAS
------------------
Si las tasas son aleatorias, F_futuro − F_forward depende de la covarianza entre el
subyacente y las tasas. Para futuros de tasa de interés el sesgo es sistemático: la
tasa implícita del futuro supera a la tasa forward (ajuste de convexidad).
La biblioteca NO calibra ningún modelo de tasas. Solo ofrece:
* ``ajuste_convexidad_ho_lee``: fórmula cerrada del modelo de Ho-Lee para un futuro
  sobre una tasa a plazo FIJADA AL INICIO del período [t1, t2] (estilo Eurodólar):
      tasa_futuro_continua − tasa_forward_continua = ½·σ²·t1·t2
  (Hull, Options, Futures, and Other Derivatives, cap. de futuros de tasas). σ es la
  volatilidad de la tasa corta en Ho-Lee (absoluta, por año); la entrega el usuario.
* Para futuros sobre tasa overnight compuesta durante el período (SOFR a 3 meses) la
  estructura es distinta (la tasa se va fijando dentro del período) y la fórmula
  anterior NO aplica tal cual; solo se admite un ajuste explícito en puntos básicos
  declarado por el usuario como supuesto.
"""

from __future__ import annotations

import math

from .._validacion import validar_finito, validar_positivo
from ..errores import ErrorConvencion


def precio_teorico_carry(
    spot: float, t: float, df: float, *, q: float = 0.0, u: float = 0.0, y: float = 0.0,
    vp_ingresos: float = 0.0, vp_costos: float = 0.0,
) -> float:
    s = validar_positivo("spot", spot)
    t = validar_finito("T", t)
    if t < 0.0:
        raise ErrorConvencion("T negativo")
    df = validar_positivo("DF", df)
    neto = s - validar_finito("vp_ingresos", vp_ingresos) + validar_finito("vp_costos", vp_costos)
    if neto <= 0.0:
        raise ErrorConvencion("el valor presente de los ingresos iguala o supera al spot más costos")
    return neto * math.exp((validar_finito("u", u) - validar_finito("y", y) - validar_finito("q", q)) * t) / df


def rendimiento_conveniencia_implicito(
    futuro: float, spot: float, t: float, df: float, *, u: float = 0.0, vp_costos: float = 0.0
) -> float:
    """y tal que precio_teorico_carry(S, T, DF, u=u, y=y, vp_costos) = futuro observado."""
    f, s, t, df = (validar_positivo("futuro", futuro), validar_positivo("spot", spot),
                   validar_positivo("T", t), validar_positivo("DF", df))
    return validar_finito("u", u) - math.log(f * df / (s + validar_finito("vp_costos", vp_costos))) / t


def cota_superior_carry(spot: float, t: float, df: float, *, u: float = 0.0, vp_costos: float = 0.0) -> float:
    """Cota de arbitraje "comprar, almacenar y vender a futuro": F ≤ (S + VP(costos))·e^{uT}/DF."""
    return precio_teorico_carry(spot, t, df, u=u, vp_costos=vp_costos)


def ajuste_convexidad_ho_lee(sigma: float, t1: float, t2: float) -> float:
    """½·σ²·t1·t2 (tasas continuas): tasa futuro − tasa forward, modelo de Ho-Lee, tasa fijada en t1."""
    sigma = validar_finito("sigma", sigma)
    t1, t2 = validar_finito("t1", t1), validar_finito("t2", t2)
    if sigma < 0 or not 0.0 <= t1 < t2:
        raise ErrorConvencion("se exige σ ≥ 0 y 0 ≤ t1 < t2")
    return 0.5 * sigma * sigma * t1 * t2
