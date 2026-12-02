"""Convenciones de capitalización y objeto ``TasaInteres``.

Una tasa de interés solo tiene sentido junto con (i) su convención de
capitalización y (ii) su convención de conteo de días. Este módulo modela ambas.

Fundamento
----------
Sea τ la fracción de año. El factor de capitalización a(τ) (valor futuro de 1) es:

  simple        a = 1 + r·τ
  compuesta m   a = (1 + r/m)^(m·τ)        (m = períodos por año; τ no entero se
                                            acepta por extensión estándar)
  continua      a = exp(r·τ)

El factor de descuento es DF = 1/a. Dos tasas son *equivalentes* en un período
si producen el mismo a sobre ese período; la equivalencia depende del período
(salvo entre compuesta y continua con el mismo conteo de días).

Dominio: a > 0 (si 1 + r·τ ≤ 0 o 1 + r/m ≤ 0 se lanza error; tasas negativas
moderadas están permitidas).

Referencias: Brigo y Mercurio (2006), cap. 1; Hull (2022), cap. 4.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from enum import Enum

from .._validacion import validar_finito
from ..errores import ErrorConvencion
from ..fechas.conteo_dias import ConteoDias, fraccion_anio


class TipoCapitalizacion(Enum):
    SIMPLE = "simple"
    COMPUESTA = "compuesta"
    CONTINUA = "continua"


def _validar_tiempo(t: float, *, estricto: bool) -> float:
    t = validar_finito("tiempo", t)
    if t < 0.0 or (estricto and t == 0.0):
        raise ErrorConvencion(f"tiempo fuera de dominio: {t!r}")
    return t


@dataclass(frozen=True)
class Capitalizacion:
    tipo: TipoCapitalizacion
    frecuencia: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.tipo, TipoCapitalizacion):
            raise ErrorConvencion(f"tipo de capitalización desconocido: {self.tipo!r}")
        if self.tipo is TipoCapitalizacion.COMPUESTA:
            f = self.frecuencia
            if not isinstance(f, int) or isinstance(f, bool) or f < 1:
                raise ErrorConvencion("la capitalización compuesta exige frecuencia entera ≥ 1")
        elif self.frecuencia is not None:
            raise ErrorConvencion("solo la capitalización compuesta lleva frecuencia")

    def factor(self, tasa: float, t: float) -> float:
        """Factor de capitalización a(τ) de una tasa ``tasa`` en τ = ``t`` años."""
        r = validar_finito("tasa", tasa)
        t = _validar_tiempo(t, estricto=False)
        if self.tipo is TipoCapitalizacion.SIMPLE:
            a = 1.0 + r * t
        elif self.tipo is TipoCapitalizacion.COMPUESTA:
            base = 1.0 + r / self.frecuencia
            if base <= 0.0:
                raise ErrorConvencion(f"1 + r/m ≤ 0 (r = {r}, m = {self.frecuencia})")
            a = base ** (self.frecuencia * t)
        else:
            a = math.exp(r * t)
        if not (a > 0.0 and math.isfinite(a)):
            raise ErrorConvencion(f"factor de capitalización fuera de dominio: {a!r}")
        return a

    def tasa(self, factor: float, t: float) -> float:
        """Inversa de ``factor``: tasa que produce el factor dado en τ = ``t`` > 0."""
        a = validar_finito("factor", factor)
        if a <= 0.0:
            raise ErrorConvencion(f"factor de capitalización no positivo: {a!r}")
        t = _validar_tiempo(t, estricto=True)
        if self.tipo is TipoCapitalizacion.SIMPLE:
            return (a - 1.0) / t
        if self.tipo is TipoCapitalizacion.COMPUESTA:
            m = self.frecuencia
            return m * (a ** (1.0 / (m * t)) - 1.0)
        return math.log(a) / t

    def __str__(self) -> str:
        if self.tipo is TipoCapitalizacion.COMPUESTA:
            return f"compuesta {self.frecuencia} vez/veces al año"
        return self.tipo.value


SIMPLE = Capitalizacion(TipoCapitalizacion.SIMPLE)
CONTINUA = Capitalizacion(TipoCapitalizacion.CONTINUA)
ANUAL = Capitalizacion(TipoCapitalizacion.COMPUESTA, 1)
SEMESTRAL = Capitalizacion(TipoCapitalizacion.COMPUESTA, 2)
TRIMESTRAL = Capitalizacion(TipoCapitalizacion.COMPUESTA, 4)
MENSUAL = Capitalizacion(TipoCapitalizacion.COMPUESTA, 12)


@dataclass(frozen=True)
class TasaInteres:
    """Tasa completamente especificada: valor + conteo de días + capitalización."""

    valor: float
    conteo: ConteoDias
    capitalizacion: Capitalizacion

    def __post_init__(self) -> None:
        object.__setattr__(self, "valor", validar_finito("valor", self.valor))
        if not isinstance(self.conteo, ConteoDias):
            raise ErrorConvencion(f"conteo de días inválido: {self.conteo!r}")
        if not isinstance(self.capitalizacion, Capitalizacion):
            raise ErrorConvencion(f"capitalización inválida: {self.capitalizacion!r}")

    def fraccion(self, inicio: date, fin: date) -> float:
        return fraccion_anio(inicio, fin, self.conteo, vencimiento=fin)

    def factor_capitalizacion(self, inicio: date, fin: date) -> float:
        return self.capitalizacion.factor(self.valor, self.fraccion(inicio, fin))

    def factor_descuento(self, inicio: date, fin: date) -> float:
        return 1.0 / self.factor_capitalizacion(inicio, fin)

    @classmethod
    def desde_factor(
        cls, factor: float, inicio: date, fin: date, conteo: ConteoDias, capitalizacion: Capitalizacion
    ) -> "TasaInteres":
        t = fraccion_anio(inicio, fin, conteo, vencimiento=fin)
        return cls(capitalizacion.tasa(factor, t), conteo, capitalizacion)

    def equivalente(
        self, inicio: date, fin: date, conteo: ConteoDias, capitalizacion: Capitalizacion
    ) -> "TasaInteres":
        """Tasa en otra convención que produce el mismo factor en [inicio, fin]."""
        return TasaInteres.desde_factor(self.factor_capitalizacion(inicio, fin), inicio, fin, conteo, capitalizacion)

    def __str__(self) -> str:
        return f"{self.valor:.10%} {self.conteo.value}, {self.capitalizacion}"
