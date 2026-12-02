"""Contrato común de todo instrumento valorizable.

Distinción central de la biblioteca
-----------------------------------
* **Precio de contratación** (``precio_contratacion``): el precio forward, tipo de
  cambio forward o tasa FRA que, pactado HOY, hace que el contrato valga cero.
  Es un precio (CLP por acción, CLP por USD, tasa), no un valor.
* **Valor de mercado** (``valor``): lo que vale HOY un contrato YA EXISTENTE cuyo
  precio pactado K se fijó en el pasado. Es un monto en moneda, con signo según
  la posición. Vale cero solo si K coincide con el precio de contratación de hoy.

Todo instrumento implementa ``valorizar(mercado) -> Valoracion``; las
sensibilidades y escenarios usan solo esa interfaz (revaluación completa), por
lo que funcionarán sin cambios con IRS, CCS, opciones, futuros o CDS.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from ..errores import ErrorConvencion
from ..mercado import Mercado


class Posicion(Enum):
    LARGA = 1   # compra el subyacente a plazo (o, en un FRA, paga tasa fija)
    CORTA = -1  # vende el subyacente a plazo (o, en un FRA, recibe tasa fija)

    @property
    def signo(self) -> int:
        return self.value


@dataclass(frozen=True)
class Valoracion:
    instrumento: str
    moneda: str
    valor: float
    precio_contratacion: float
    unidad_precio: str
    componentes: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "componentes", MappingProxyType(dict(self.componentes)))


class Instrumento(ABC):
    @abstractmethod
    def valorizar(self, mercado: Mercado) -> Valoracion: ...

    @abstractmethod
    def descripcion(self) -> str: ...

    @staticmethod
    def _exigir_vigente(mercado: Mercado, fecha: date, que: str) -> None:
        if fecha <= mercado.fecha_valor:
            raise ErrorConvencion(
                f"{que} ({fecha}) no es posterior a la fecha valor ({mercado.fecha_valor}); "
                "V-1 no valoriza contratos ya fijados o liquidados"
            )
