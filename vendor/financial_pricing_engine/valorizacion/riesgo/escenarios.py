"""Escenarios deterministas por revaluación completa.

Un escenario combina choques relativos de spot (S' = S·(1 + c)) y desplazamientos
de curva (ver ``curvas.desplazamientos``). Se aplica sobre una copia del
``Mercado``; el original no cambia. La pérdida/ganancia es V(escenario) − V(base)
en la moneda de cada instrumento; los totales se agrupan por moneda (no se
convierte entre monedas de forma implícita).

Los escenarios son hipótesis del usuario, no pronósticos; la biblioteca no trae
escenarios "históricos" incorporados.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Iterable, Mapping

from .._validacion import validar_finito
from ..curvas.desplazamientos import Desplazamiento
from ..errores import ErrorConvencion
from ..instrumentos.base import Instrumento
from ..mercado import Mercado


@dataclass(frozen=True, eq=False)
class Escenario:
    nombre: str
    choques_spot: Mapping[str, float] = field(default_factory=dict)
    choques_curva: Mapping[str, Desplazamiento] = field(default_factory=dict)
    choques_volatilidad: Mapping[str, float] = field(default_factory=dict)  # suma absoluta (0,05 = +5 puntos)

    def __post_init__(self) -> None:
        spots = {}
        for k, c in self.choques_spot.items():
            c = validar_finito(f"choque {k}", c)
            if c <= -1.0:
                raise ErrorConvencion(f"choque relativo {k} ≤ −100 %")
            spots[k] = c
        for k, d in self.choques_curva.items():
            if not isinstance(d, Desplazamiento):
                raise ErrorConvencion(f"choque de curva {k!r} no es un Desplazamiento")
        object.__setattr__(self, "choques_spot", MappingProxyType(spots))
        object.__setattr__(self, "choques_curva", MappingProxyType(dict(self.choques_curva)))
        object.__setattr__(self, "choques_volatilidad", MappingProxyType(
            {k: validar_finito(f"choque de volatilidad {k}", v) for k, v in self.choques_volatilidad.items()}))

    def aplicar(self, mercado: Mercado) -> Mercado:
        m = mercado
        for clave, c in self.choques_spot.items():
            m = m.con_spot(clave, m.spot(clave) * (1.0 + c))
        for nombre, d in self.choques_curva.items():
            m = m.con_curva(nombre, m.curva(nombre).desplazada(d))
        for clave, c in self.choques_volatilidad.items():
            nueva = m.volatilidad(clave) + c
            if nueva < 0.0:
                raise ErrorConvencion(f"el choque deja negativa la volatilidad de {clave!r}")
            m = m.con_volatilidad(clave, nueva)
        return m

    @property
    def descripcion(self) -> str:
        partes = [f"{k} {c:+.2%}" for k, c in self.choques_spot.items()]
        partes += [f"{k}: {d.descripcion}" for k, d in self.choques_curva.items()]
        partes += [f"vol {k} {c * 100:+.2f} pts" for k, c in self.choques_volatilidad.items()]
        return "; ".join(partes) or "sin choques"


def escenario_inflacion(
    nombre: str, pb_inflacion: float, curva_real: str, curva_nominal: str | None = None, pb_nominal: float = 0.0,
    choques_spot: Mapping[str, float] | None = None,
) -> Escenario:
    """Escenario de inflación y tasas (V-3A).

    Con tasas cero continuas, la inflación implícita (breakeven) es b(t) = z_nom(t) − z_real(t).
    Mover la inflación en ``pb_inflacion`` y la tasa nominal en ``pb_nominal`` implica
    mover la tasa real en (pb_nominal − pb_inflacion). Es una identidad contable entre
    curvas, no un modelo de inflación.
    """
    from ..curvas.desplazamientos import DesplazamientoParalelo

    choques = {curva_real: DesplazamientoParalelo(pb_nominal - pb_inflacion)}
    if curva_nominal is not None:
        choques[curva_nominal] = DesplazamientoParalelo(pb_nominal)
    elif pb_nominal:
        raise ErrorConvencion("pb_nominal ≠ 0 requiere indicar la curva nominal")
    return Escenario(nombre, choques_spot=dict(choques_spot or {}), choques_curva=choques)


@dataclass(frozen=True)
class ResultadoEscenario:
    escenario: str
    instrumento: str
    moneda: str
    valor_base: float
    valor_escenario: float

    @property
    def pyg(self) -> float:
        return self.valor_escenario - self.valor_base


def evaluar_escenarios(
    instrumentos: Iterable[Instrumento], mercado: Mercado, escenarios: Iterable[Escenario]
) -> list[ResultadoEscenario]:
    instrumentos = list(instrumentos)
    bases = [i.valorizar(mercado) for i in instrumentos]
    resultados = []
    for esc in escenarios:
        m = esc.aplicar(mercado)
        for inst, base in zip(instrumentos, bases):
            v = inst.valorizar(m)
            resultados.append(ResultadoEscenario(esc.nombre, base.instrumento, base.moneda, base.valor, v.valor))
    return resultados


def totales_por_moneda(resultados: Iterable[ResultadoEscenario]) -> dict[tuple[str, str], float]:
    acumulado: dict[tuple[str, str], list[float]] = {}
    for r in resultados:
        acumulado.setdefault((r.escenario, r.moneda), []).append(r.pyg)
    return {k: math.fsum(v) for k, v in acumulado.items()}
