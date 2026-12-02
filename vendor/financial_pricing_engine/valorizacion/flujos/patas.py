"""Piernas (patas) de un swap de tasas: fija, flotante a plazo y overnight compuesta.

Cada pata convierte su cronograma en flujos proyectados a la fecha valor fv.
Solo se devuelven flujos con fecha_pago > fv (los pagados hasta fv inclusive se
consideran liquidados; supuesto declarado).

Estados de un flujo
-------------------
FIJADO      el monto ya está determinado por datos históricos.
PARCIAL     parte histórica (fijaciones hasta fv) y parte proyectada (curva).
PROYECTADO  depende solo de la curva de proyección.

Regla central: una fijación histórica faltante produce ErrorFijacionFaltante.
Nunca se reemplaza por una tasa proyectada.

Pata overnight compuesta (tipo ICP)
-----------------------------------
Con I(d) el índice publicado y la curva de proyección P (DF_P), para un período
[s, e] con fracción τ en el conteo de la pata:

  e ≤ fv:       factor = I(e)/I(s)                        (FIJADO)
  s < fv < e:   factor = I(fv)/I(s) · DF_P(fv)/DF_P(e)    (PARCIAL; DF_P(fv) = 1)
  fv ≤ s:       factor = DF_P(s)/DF_P(e)                   (PROYECTADO)

  tasa del período R = (factor − 1)/τ;  monto = N·(R + spread)·τ

La proyección DF_P(a)/DF_P(b) es la esperanza del factor compuesto bajo la medida
forward de la curva P sin ajuste de convexidad (exacto con tasas deterministas).
El devengado a fv de un período en curso es N·(I(fv)/I(s) − 1) + N·spread·τ(s, fv),
la misma forma que usa el Compendio de Normas de la Superintendencia de Pensiones
(Libro IV, Tít. III, Cap. II, II.3.4 c) para los intereses devengados.

Pata flotante a plazo (tipo TAB/IBOR)
-------------------------------------
Tasa simple L fijada en fecha_fijacion f para todo el período:
  f < fv:   L = fijación histórica (obligatoria)
  f = fv:   según ``PoliticaFijacionHoy``: EXIGIR (por defecto) o PROYECTAR_SI_FALTA
  f > fv:   L = forward simple de la curva P en [s, e] con el conteo de la pata
            (supone que el plazo del índice coincide con el período).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Sequence, Union

from .._validacion import validar_finito, validar_positivo
from ..curvas.curva import CurvaDescuento, PropositoCurva
from ..errores import ErrorConvencion, ErrorDatosMercado
from ..fechas.conteo_dias import ConteoDias, fraccion_anio
from ..mercado import Mercado
from ..tasas.capitalizacion import SIMPLE
from .cronograma import Periodo


class EstadoFlujo(Enum):
    FIJADO = "fijado"
    PARCIAL = "parcial"
    PROYECTADO = "proyectado"


class PoliticaFijacionHoy(Enum):
    EXIGIR = "exigir la fijación publicada"
    PROYECTAR_SI_FALTA = "proyectar si aún no se publica"


@dataclass(frozen=True)
class RedondeoTasa:
    """Redondeo contractual de la tasa del período (parámetro; no verificado para SPC).

    decimales se aplican a la tasa expresada en porcentaje si ``en_porcentaje``.
    modo es un modo de ``decimal`` (p. ej. "ROUND_HALF_UP", "ROUND_HALF_DOWN").
    """

    decimales: int
    modo: str = "ROUND_HALF_UP"
    en_porcentaje: bool = True

    def aplicar(self, tasa: float) -> float:
        escala = Decimal(100) if self.en_porcentaje else Decimal(1)
        d = Decimal(repr(tasa)) * escala
        q = d.quantize(Decimal(1).scaleb(-self.decimales), rounding=self.modo)
        return float(q / escala)


@dataclass(frozen=True)
class FlujoProyectado:
    periodo: Periodo
    nocional: float
    tau: float
    tasa: float
    spread: float
    monto: float
    estado: EstadoFlujo
    devengado: float


def _nocionales(nocional: Union[float, Sequence[float]], n: int) -> tuple[float, ...]:
    if isinstance(nocional, (int, float)) and not isinstance(nocional, bool):
        return (validar_positivo("nocional", nocional),) * n
    tupla = tuple(validar_positivo("nocional", x) for x in nocional)
    if len(tupla) != n:
        raise ErrorConvencion(f"se entregaron {len(tupla)} nocionales para {n} períodos")
    return tupla


def _validar_periodos(periodos: Sequence[Periodo]) -> tuple[Periodo, ...]:
    periodos = tuple(periodos)
    if not periodos or not all(isinstance(p, Periodo) for p in periodos):
        raise ErrorConvencion("la pata requiere al menos un Periodo")
    for a, b in zip(periodos, periodos[1:]):
        if b.inicio_devengo != a.fin_devengo:
            raise ErrorConvencion(f"períodos no contiguos: {a.fin_devengo} ≠ {b.inicio_devengo}")
    return periodos


def _curva_proyeccion(mercado: Mercado, nombre: str) -> CurvaDescuento:
    curva = mercado.curva(nombre)
    if curva.proposito is PropositoCurva.SOBERANA:
        raise ErrorDatosMercado(f"la curva {nombre!r} es soberana: no sirve para proyectar un índice interbancario")
    return curva


class _Pata:
    periodos: tuple[Periodo, ...]
    conteo: ConteoDias

    def _tau(self, a, b) -> float:
        return fraccion_anio(a, b, self.conteo, vencimiento=self.periodos[-1].fin_devengo)


@dataclass(frozen=True)
class PataFija(_Pata):
    periodos: tuple[Periodo, ...]
    nocional: Union[float, tuple[float, ...]]
    tasa: float
    conteo: ConteoDias = ConteoDias.ACT_360

    def __post_init__(self) -> None:
        object.__setattr__(self, "periodos", _validar_periodos(self.periodos))
        object.__setattr__(self, "tasa", validar_finito("tasa", self.tasa))
        _nocionales(self.nocional, len(self.periodos))

    def con_tasa(self, tasa: float) -> "PataFija":
        return PataFija(self.periodos, self.nocional, tasa, self.conteo)

    def flujos(self, mercado: Mercado) -> list[FlujoProyectado]:
        fv = mercado.fecha_valor
        salida = []
        for p, n in zip(self.periodos, _nocionales(self.nocional, len(self.periodos))):
            if p.fecha_pago <= fv:
                continue
            tau = self._tau(p.inicio_devengo, p.fin_devengo)
            monto = n * self.tasa * tau
            if p.fin_devengo <= fv:
                dev = monto
            elif p.inicio_devengo < fv:
                dev = n * self.tasa * self._tau(p.inicio_devengo, fv)
            else:
                dev = 0.0
            salida.append(FlujoProyectado(p, n, tau, self.tasa, 0.0, monto, EstadoFlujo.FIJADO, dev))
        return salida


@dataclass(frozen=True)
class PataOvernightCompuesta(_Pata):
    periodos: tuple[Periodo, ...]
    nocional: Union[float, tuple[float, ...]]
    indice: str
    curva_proyeccion: str
    conteo: ConteoDias = ConteoDias.ACT_360
    spread: float = 0.0
    redondeo: RedondeoTasa | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "periodos", _validar_periodos(self.periodos))
        object.__setattr__(self, "spread", validar_finito("spread", self.spread))
        _nocionales(self.nocional, len(self.periodos))

    def flujos(self, mercado: Mercado) -> list[FlujoProyectado]:
        fv = mercado.fecha_valor
        curva = _curva_proyeccion(mercado, self.curva_proyeccion)
        salida = []
        for p, n in zip(self.periodos, _nocionales(self.nocional, len(self.periodos))):
            if p.fecha_pago <= fv:
                continue
            s, e = p.inicio_devengo, p.fin_devengo
            tau = self._tau(s, e)
            dev = 0.0
            if e <= fv:
                factor = mercado.fijacion(self.indice, e) / mercado.fijacion(self.indice, s)
                estado = EstadoFlujo.FIJADO
            elif s < fv:
                historico = mercado.fijacion(self.indice, fv) / mercado.fijacion(self.indice, s)
                factor = historico * curva.df(fv) / curva.df(e)
                estado = EstadoFlujo.PARCIAL
                dev = n * (historico - 1.0) + n * self.spread * self._tau(s, fv)
            else:
                factor = curva.df(s) / curva.df(e)
                estado = EstadoFlujo.PROYECTADO
            tasa = (factor - 1.0) / tau
            if self.redondeo is not None:
                tasa = self.redondeo.aplicar(tasa)
            monto = n * (tasa + self.spread) * tau
            if estado is EstadoFlujo.FIJADO:
                dev = monto
            salida.append(FlujoProyectado(p, n, tau, tasa, self.spread, monto, estado, dev))
        return salida


@dataclass(frozen=True)
class PataFlotantePlazo(_Pata):
    periodos: tuple[Periodo, ...]
    nocional: Union[float, tuple[float, ...]]
    indice: str
    curva_proyeccion: str
    conteo: ConteoDias = ConteoDias.ACT_360
    spread: float = 0.0
    politica_hoy: PoliticaFijacionHoy = PoliticaFijacionHoy.EXIGIR

    def __post_init__(self) -> None:
        object.__setattr__(self, "periodos", _validar_periodos(self.periodos))
        object.__setattr__(self, "spread", validar_finito("spread", self.spread))
        if any(p.fecha_fijacion is None for p in self.periodos):
            raise ErrorConvencion("una pata a plazo requiere fecha_fijacion en cada período")
        _nocionales(self.nocional, len(self.periodos))

    def flujos(self, mercado: Mercado) -> list[FlujoProyectado]:
        fv = mercado.fecha_valor
        curva = _curva_proyeccion(mercado, self.curva_proyeccion)
        salida = []
        for p, n in zip(self.periodos, _nocionales(self.nocional, len(self.periodos))):
            if p.fecha_pago <= fv:
                continue
            s, e, f = p.inicio_devengo, p.fin_devengo, p.fecha_fijacion
            tau = self._tau(s, e)
            publicada = f < fv or (f == fv and (
                self.politica_hoy is PoliticaFijacionHoy.EXIGIR or mercado.tiene_fijacion(self.indice, f)
            ))
            if publicada:
                tasa = mercado.fijacion(self.indice, f)
                estado = EstadoFlujo.FIJADO
            else:
                tasa = curva.tasa_forward(s, e, self.conteo, SIMPLE)
                estado = EstadoFlujo.PROYECTADO
            monto = n * (tasa + self.spread) * tau
            if e <= fv:
                dev = monto
            elif s < fv:
                dev = n * (tasa + self.spread) * self._tau(s, fv)
            else:
                dev = 0.0
            salida.append(FlujoProyectado(p, n, tau, tasa, self.spread, monto, estado, dev))
        return salida


def valor_presente(flujos: Sequence[FlujoProyectado], curva: CurvaDescuento) -> float:
    return math.fsum(f.monto * curva.df(f.periodo.fecha_pago) for f in flujos)
