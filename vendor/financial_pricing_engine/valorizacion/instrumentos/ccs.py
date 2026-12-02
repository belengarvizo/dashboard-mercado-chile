"""Cross Currency Swap (CCS) convencional con nocionales constantes (V-3B).

Estructura
----------
Dos patas, cada una en su moneda, con nocional constante. Cada pata puede ser fija,
overnight compuesta (p. ej. ICP, SOFR) o a plazo, y puede incluir intercambio
inicial y final de principal según el contrato.

Desde el punto de vista de quien RECIBE los intereses de una pata:
  intercambio inicial: entrega el nocional N en la fecha de inicio   (−N)
  intercambio final:   recibe el nocional N en el último pago         (+N)
Los flujos con fecha ≤ fv se consideran liquidados (no se incluyen).

Valor presente por pata, en su moneda, con la curva de descuento de ESA moneda
bajo el colateral del contrato:
  VP = Σ interés_i·DF(pago_i) + principal
Valor en la moneda de reporte:  V = conv(VP_recibe) − conv(VP_paga)
Conversión al tipo de cambio "para hoy": S0 = S·DF_c(Ts)/DF_b(Ts) (S liquida en Ts).

Curvas (resguardos)
-------------------
* Toda curva de descuento debe declarar ``moneda`` = moneda de su pata y
  ``moneda_colateral`` = colateral del contrato. Una curva doméstica (colateral en
  pesos) es rechazada para una pata en pesos de un contrato con colateral en USD.
* La proyección de índices (ICP, SOFR) usa la curva de proyección de cada pata;
  el basis entra una sola vez: en la curva de descuento con colateral extranjero
  y, en el contrato, como spread pactado. No se suma a la curva de proyección.

Precio de contratación: spread par (o tasa fija par) de la pata indicada en
``pata_cotizada``; V es lineal en ese spread: x* = x0 − V/(signo·A), con A la
anualidad de esa pata (Σ N·τ·DF, convertida a la moneda de reporte).

Fuera de alcance (etapa posterior): nocional reajustable (MtM reset), nocional
amortizable, pagos con convertibilidad (NDS), ajustes de convexidad por colateral.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Union

from .._validacion import validar_fecha
from ..curvas.curva import CurvaDescuento, PropositoCurva
from ..errores import ErrorConvencion, ErrorDatosMercado
from ..flujos.patas import PataFija, PataFlotantePlazo, PataOvernightCompuesta
from ..mercado import Mercado
from .base import Instrumento, Valoracion

PataTasa = Union[PataFija, PataOvernightCompuesta, PataFlotantePlazo]


class LadoPata(Enum):
    RECIBE = 1
    PAGA = -1


@dataclass(frozen=True)
class PataCCS:
    moneda: str
    pata: PataTasa
    curva_descuento: str
    intercambio_inicial: bool = True
    intercambio_final: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.pata, (PataFija, PataOvernightCompuesta, PataFlotantePlazo)):
            raise ErrorConvencion("pata de tasa inválida")
        if not isinstance(self.pata.nocional, (int, float)) or isinstance(self.pata.nocional, bool):
            raise ErrorConvencion("V-3B solo admite nocional constante (los CCS reajustables quedan para otra etapa)")

    @property
    def nocional(self) -> float:
        return float(self.pata.nocional)

    def con_precio(self, x: float) -> "PataCCS":
        """Misma pata con otra tasa fija (pata fija) u otro spread (pata flotante)."""
        if isinstance(self.pata, PataFija):
            nueva = self.pata.con_tasa(x)
        else:
            if getattr(self.pata, "redondeo", None) is not None:
                raise ErrorConvencion("con redondeo contractual el valor no es lineal en el spread")
            nueva = dataclasses.replace(self.pata, spread=x)
        return dataclasses.replace(self, pata=nueva)

    @property
    def precio(self) -> float:
        return self.pata.tasa if isinstance(self.pata, PataFija) else self.pata.spread


@dataclass(frozen=True)
class DetallePata:
    moneda: str
    vp_intereses: float
    vp_principal: float
    anualidad: float

    @property
    def vp(self) -> float:
        return self.vp_intereses + self.vp_principal


@dataclass(frozen=True)
class CrossCurrencySwap(Instrumento):
    recibe: PataCCS
    paga: PataCCS
    par: str
    moneda_colateral: str
    moneda_reporte: str
    fecha_spot: date | None = None
    pata_cotizada: LadoPata = LadoPata.RECIBE

    def __post_init__(self) -> None:
        partes = self.par.split("/")
        if len(partes) != 2 or partes[0] == partes[1]:
            raise ErrorConvencion(f"par mal formado: {self.par!r}")
        if {self.recibe.moneda, self.paga.moneda} != set(partes):
            raise ErrorConvencion("las monedas de las patas deben ser las dos monedas del par")
        if self.moneda_reporte not in partes:
            raise ErrorConvencion("la moneda de reporte debe ser una de las monedas del par")
        if self.fecha_spot is not None:
            validar_fecha("fecha_spot", self.fecha_spot)

    @property
    def moneda_base(self) -> str:
        return self.par.split("/")[0]

    @property
    def moneda_cotizada(self) -> str:
        return self.par.split("/")[1]

    @staticmethod
    def _texto_pata(p: PataCCS) -> str:
        if isinstance(p.pata, PataFija):
            tasa = f"fija {p.pata.tasa:.4%}"
        else:
            tasa = f"{p.pata.indice}{p.pata.spread * 1e4:+.2f}pb"
        return f"{p.moneda} {p.nocional:,.0f} {tasa}"

    def descripcion(self) -> str:
        per = self.recibe.pata.periodos
        return (f"CCS recibe {self._texto_pata(self.recibe)} / paga {self._texto_pata(self.paga)} "
                f"{per[0].inicio_devengo}→{per[-1].fin_devengo} (colateral {self.moneda_colateral})")

    def con_moneda_reporte(self, moneda: str) -> "CrossCurrencySwap":
        return dataclasses.replace(self, moneda_reporte=moneda)

    def invertido(self) -> "CrossCurrencySwap":
        """El mismo contrato visto por la contraparte."""
        lado = LadoPata.PAGA if self.pata_cotizada is LadoPata.RECIBE else LadoPata.RECIBE
        return dataclasses.replace(self, recibe=self.paga, paga=self.recibe, pata_cotizada=lado)

    # ------------------------------------------------------------------
    def _curva(self, mercado: Mercado, pata: PataCCS) -> CurvaDescuento:
        curva = mercado.curva(pata.curva_descuento)
        if curva.proposito is PropositoCurva.SOBERANA:
            raise ErrorDatosMercado(f"la curva {pata.curva_descuento!r} es soberana")
        if curva.moneda != pata.moneda:
            raise ErrorDatosMercado(
                f"la curva {pata.curva_descuento!r} está en {curva.moneda!r}, la pata en {pata.moneda!r}")
        if curva.moneda_colateral != self.moneda_colateral:
            raise ErrorDatosMercado(
                f"la curva {pata.curva_descuento!r} vale con colateral {curva.moneda_colateral!r}; el contrato tiene "
                f"colateral {self.moneda_colateral!r} (no se presume la curva doméstica)")
        return curva

    def _detalle_pata(self, mercado: Mercado, pata: PataCCS) -> DetallePata:
        curva = self._curva(mercado, pata)
        fv = mercado.fecha_valor
        flujos = pata.pata.flujos(mercado)
        vp_int = math.fsum(f.monto * curva.df(f.periodo.fecha_pago) for f in flujos)
        anualidad = math.fsum(f.nocional * f.tau * curva.df(f.periodo.fecha_pago) for f in flujos)
        n = pata.nocional
        periodos = pata.pata.periodos
        principal = []
        if pata.intercambio_inicial and periodos[0].inicio_devengo > fv:
            principal.append(-n * curva.df(periodos[0].inicio_devengo))
        if pata.intercambio_final and periodos[-1].fecha_pago > fv:
            principal.append(n * curva.df(periodos[-1].fecha_pago))
        return DetallePata(pata.moneda, vp_int, math.fsum(principal), anualidad)

    def tipo_cambio_hoy(self, mercado: Mercado) -> float:
        """S0 = S·DF_c(Ts)/DF_b(Ts), con las curvas de descuento del contrato."""
        s = mercado.spot(self.par)
        ts = mercado.fecha_valor if self.fecha_spot is None else self.fecha_spot
        if ts < mercado.fecha_valor:
            raise ErrorConvencion("fecha_spot anterior a la fecha valor")
        if ts == mercado.fecha_valor:
            return s
        por_moneda = {p.moneda: self._curva(mercado, p) for p in (self.recibe, self.paga)}
        return s * por_moneda[self.moneda_cotizada].df(ts) / por_moneda[self.moneda_base].df(ts)

    def convertir(self, monto: float, de: str, a: str, s0: float) -> float:
        if de == a:
            return monto
        if de == self.moneda_base and a == self.moneda_cotizada:
            return monto * s0
        if de == self.moneda_cotizada and a == self.moneda_base:
            return monto / s0
        raise ErrorConvencion(f"conversión {de}→{a} fuera del par {self.par}")

    def detalle(self, mercado: Mercado) -> tuple[DetallePata, DetallePata, float]:
        return self._detalle_pata(mercado, self.recibe), self._detalle_pata(mercado, self.paga), self.tipo_cambio_hoy(mercado)

    def precio_par(self, mercado: Mercado) -> float:
        dr, dp, s0 = self.detalle(mercado)
        rep = self.moneda_reporte
        v = self.convertir(dr.vp, dr.moneda, rep, s0) - self.convertir(dp.vp, dp.moneda, rep, s0)
        if self.pata_cotizada is LadoPata.RECIBE:
            pata, det, signo = self.recibe, dr, 1.0
        else:
            pata, det, signo = self.paga, dp, -1.0
        a = self.convertir(det.anualidad, det.moneda, rep, s0)
        if a == 0.0:
            raise ErrorConvencion("la pata cotizada no tiene flujos de interés pendientes")
        return pata.precio - v / (signo * a)

    def valorizar(self, mercado: Mercado) -> Valoracion:
        dr, dp, s0 = self.detalle(mercado)
        rep = self.moneda_reporte
        vr = self.convertir(dr.vp, dr.moneda, rep, s0)
        vp = self.convertir(dp.vp, dp.moneda, rep, s0)
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=rep,
            valor=vr - vp,
            precio_contratacion=self.precio_par(mercado),
            unidad_precio=("tasa/spread par de la pata " + self.pata_cotizada.name.lower()),
            componentes={
                "tipo_cambio_hoy": s0,
                f"vp_recibe_{dr.moneda}": dr.vp,
                f"vp_recibe_intereses_{dr.moneda}": dr.vp_intereses,
                f"vp_recibe_principal_{dr.moneda}": dr.vp_principal,
                f"vp_paga_{dp.moneda}": dp.vp,
                f"vp_paga_intereses_{dp.moneda}": dp.vp_intereses,
                f"vp_paga_principal_{dp.moneda}": dp.vp_principal,
                f"vp_recibe_en_{rep}": vr,
                f"vp_paga_en_{rep}": vp,
            },
        )
