"""Desplazamientos de curva para sensibilidades y escenarios.

Un desplazamiento es una función s(t) (tasa decimal) que se suma a la tasa cero
continua ACT/365F de la curva: z'(t) = z(t) + s(t), es decir
DF'(t) = DF(t)·exp(−s(t)·t).

Se desplaza la tasa cero (no las cotizaciones de mercado). Ambas medidas difieren
y el informe V-1 lo declara; desplazar cotizaciones y reconstruir la curva queda
como extensión.

Funciones "sombrero" (*key-rate*, Ho 1992): para nodos t_0 < … < t_n,
h_i vale 1 en t_i, decrece linealmente a 0 en los nodos vecinos, y los extremos
se prolongan planos (h_0 = 1 para t ≤ t_0; h_n = 1 para t ≥ t_n). Por
construcción Σ_i h_i(t) = 1 para todo t ≥ 0, de modo que la suma de las
sensibilidades por nodo iguala (a primer orden) la sensibilidad paralela.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Sequence

from .._validacion import validar_finito
from ..errores import ErrorConvencion
from ..unidades import PB


class Desplazamiento(ABC):
    @abstractmethod
    def __call__(self, t: float) -> float:
        """Desplazamiento en tasa decimal aplicado en el tiempo t (años ACT/365F)."""

    @property
    @abstractmethod
    def descripcion(self) -> str: ...


@dataclass(frozen=True)
class DesplazamientoParalelo(Desplazamiento):
    pb: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "pb", validar_finito("pb", self.pb))

    def __call__(self, t: float) -> float:
        return self.pb * PB

    @property
    def descripcion(self) -> str:
        return f"paralelo {self.pb:+g} pb"


@dataclass(frozen=True)
class DesplazamientoPendiente(Desplazamiento):
    """pb_corto hasta t_corto, pb_largo desde t_largo, lineal entre ambos."""

    pb_corto: float
    pb_largo: float
    t_corto: float
    t_largo: float

    def __post_init__(self) -> None:
        for nombre in ("pb_corto", "pb_largo", "t_corto", "t_largo"):
            object.__setattr__(self, nombre, validar_finito(nombre, getattr(self, nombre)))
        if not 0.0 <= self.t_corto < self.t_largo:
            raise ErrorConvencion("se exige 0 ≤ t_corto < t_largo")

    def __call__(self, t: float) -> float:
        if t <= self.t_corto:
            pb = self.pb_corto
        elif t >= self.t_largo:
            pb = self.pb_largo
        else:
            w = (t - self.t_corto) / (self.t_largo - self.t_corto)
            pb = self.pb_corto + w * (self.pb_largo - self.pb_corto)
        return pb * PB

    @property
    def descripcion(self) -> str:
        return (f"pendiente {self.pb_corto:+g} pb (t≤{self.t_corto:g}) → "
                f"{self.pb_largo:+g} pb (t≥{self.t_largo:g})")


def peso_sombrero(nodos: Sequence[float], i: int, t: float) -> float:
    """Peso h_i(t) de la función sombrero del nodo i."""
    n = len(nodos)
    ti = nodos[i]
    if t == ti:
        return 1.0
    if t < ti:
        if i == 0:
            return 1.0
        izq = nodos[i - 1]
        return 0.0 if t <= izq else (t - izq) / (ti - izq)
    if i == n - 1:
        return 1.0
    der = nodos[i + 1]
    return 0.0 if t >= der else (der - t) / (der - ti)


@dataclass(frozen=True)
class DesplazamientoNodo(Desplazamiento):
    """Desplazamiento de pb puntos básicos concentrado en el nodo ``indice`` (sombrero)."""

    nodos: tuple[float, ...]
    indice: int
    pb: float

    def __post_init__(self) -> None:
        nodos = tuple(validar_finito("nodo", x) for x in self.nodos)
        if not nodos or nodos[0] < 0.0 or any(b <= a for a, b in zip(nodos, nodos[1:])):
            raise ErrorConvencion("los nodos deben ser no negativos y estrictamente crecientes")
        if not 0 <= self.indice < len(nodos):
            raise ErrorConvencion("índice de nodo fuera de rango")
        object.__setattr__(self, "nodos", nodos)
        object.__setattr__(self, "pb", validar_finito("pb", self.pb))

    def __call__(self, t: float) -> float:
        return self.pb * PB * peso_sombrero(self.nodos, self.indice, t)

    @property
    def descripcion(self) -> str:
        return f"nodo t={self.nodos[self.indice]:g} {self.pb:+g} pb"
