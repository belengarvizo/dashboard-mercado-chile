"""Swap de tasas de interés (IRS) fija contra flotante (V-2).

Fundamento
----------
Con curva de descuento D y flujos proyectados de cada pata (ver flujos/patas.py):

  VP_fija     = Σ_i N_i·K·τ_i·DF_D(pago_i)
  VP_flotante = Σ_j monto_j·DF_D(pago_j)
  Anualidad A = Σ_i N_i·τ_i·DF_D(pago_i)                 (flujos fijos aún no pagados)

  Valor (pagador de fija)  V = VP_flotante − VP_fija
  Valor (receptor de fija) V = VP_fija − VP_flotante

Es la forma φ·(VF − VV) del Compendio de la Superintendencia de Pensiones
(II.3.4 c) y δ1·δ2·(VF − VV) del Anexo 3 de ComDer, con el signo según la posición.

**Precio de contratación (tasa par)**: K* = VP_flotante / A. Es la tasa fija que
hace V = 0 con los flujos restantes del contrato. En un contrato nuevo es la tasa
swap par; en uno existente es la "tasa de quiebre" de lo que falta.
**Valor de mercado** del contrato existente: V con su K pactada.

Intereses devengados y valor limpio
  Devengado neto = signo·(dev_flotante − dev_fija), con los devengados a fv de los
  períodos iniciados y no pagados (sin descontar, convención de mercado).
  Valor limpio = V − devengado neto. Solo separa la parte "ya ganada"; no cambia V.

Curvas: la curva de descuento y la de proyección son independientes (pueden ser
la misma). Se rechaza explícitamente una curva marcada como SOBERANA para
descontar o proyectar.

Supuestos: sin intercambio de nocionales (IRS de una moneda), sin colateral
explícito, ni ajuste de convexidad por desfase de pago, ni riesgo de contraparte
(CVA/DVA), ni margen (PAA).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Union

from ..curvas.curva import CurvaDescuento, PropositoCurva
from ..errores import ErrorConvencion, ErrorDatosMercado
from ..flujos.patas import FlujoProyectado, PataFija, PataFlotantePlazo, PataOvernightCompuesta, valor_presente
from ..mercado import Mercado
from .base import Instrumento, Valoracion

PataFlotante = Union[PataOvernightCompuesta, PataFlotantePlazo]


class PosicionSwap(Enum):
    PAGADOR_FIJA = 1    # paga fija, recibe flotante: gana si suben las tasas
    RECEPTOR_FIJA = -1  # recibe fija, paga flotante: gana si bajan las tasas

    @property
    def signo(self) -> int:
        return self.value


@dataclass(frozen=True)
class DetalleSwap:
    flujos_fijos: tuple[FlujoProyectado, ...]
    flujos_flotantes: tuple[FlujoProyectado, ...]
    vp_fija: float
    vp_flotante: float
    anualidad: float
    devengado_fija: float
    devengado_flotante: float


@dataclass(frozen=True)
class Swap(Instrumento):
    moneda: str
    pata_fija: PataFija
    pata_flotante: PataFlotante
    curva_descuento: str
    posicion: PosicionSwap = PosicionSwap.PAGADOR_FIJA

    def __post_init__(self) -> None:
        if not isinstance(self.pata_fija, PataFija):
            raise ErrorConvencion("pata_fija debe ser PataFija")
        if not isinstance(self.pata_flotante, (PataOvernightCompuesta, PataFlotantePlazo)):
            raise ErrorConvencion("pata_flotante debe ser overnight compuesta o a plazo")
        if not isinstance(self.posicion, PosicionSwap):
            raise ErrorConvencion("posición de swap inválida")

    def descripcion(self) -> str:
        lado = "pagador" if self.posicion is PosicionSwap.PAGADOR_FIJA else "receptor"
        p = self.pata_fija.periodos
        return (f"IRS {lado} fija {self.pata_fija.tasa:.4%} {self.moneda} "
                f"{p[0].inicio_devengo}→{p[-1].fin_devengo} vs {self.pata_flotante.indice}")

    def con_tasa_fija(self, tasa: float) -> "Swap":
        return Swap(self.moneda, self.pata_fija.con_tasa(tasa), self.pata_flotante, self.curva_descuento, self.posicion)

    def _curva_descuento(self, mercado: Mercado) -> CurvaDescuento:
        curva = mercado.curva(self.curva_descuento)
        if curva.proposito is PropositoCurva.SOBERANA:
            raise ErrorDatosMercado(
                f"la curva {self.curva_descuento!r} es soberana: no es una curva de descuento de derivados"
            )
        return curva

    def detalle(self, mercado: Mercado) -> DetalleSwap:
        curva = self._curva_descuento(mercado)
        fijos = tuple(self.pata_fija.flujos(mercado))
        flotantes = tuple(self.pata_flotante.flujos(mercado))
        if not fijos and not flotantes:
            raise ErrorConvencion("el swap no tiene flujos pendientes a la fecha valor")
        anualidad = math.fsum(f.nocional * f.tau * curva.df(f.periodo.fecha_pago) for f in fijos)
        return DetalleSwap(
            fijos, flotantes, valor_presente(fijos, curva), valor_presente(flotantes, curva), anualidad,
            math.fsum(f.devengado for f in fijos), math.fsum(f.devengado for f in flotantes),
        )

    def tasa_par(self, mercado: Mercado) -> float:
        d = self.detalle(mercado)
        if d.anualidad == 0.0:
            raise ErrorConvencion("no quedan flujos fijos: la tasa par no está definida")
        return d.vp_flotante / d.anualidad

    def valorizar(self, mercado: Mercado) -> Valoracion:
        d = self.detalle(mercado)
        s = self.posicion.signo
        valor = s * (d.vp_flotante - d.vp_fija)
        devengado = s * (d.devengado_flotante - d.devengado_fija)
        par = d.vp_flotante / d.anualidad if d.anualidad else float("nan")
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=self.moneda,
            valor=valor,
            precio_contratacion=par,
            unidad_precio=f"tasa fija simple {self.pata_fija.conteo.value}",
            componentes={
                "vp_pata_fija": d.vp_fija,
                "vp_pata_flotante": d.vp_flotante,
                "anualidad": d.anualidad,
                "devengado_pata_fija": d.devengado_fija,
                "devengado_pata_flotante": d.devengado_flotante,
                "devengado_neto": devengado,
                "valor_limpio": valor - devengado,
                "flujos_fijos_pendientes": float(len(d.flujos_fijos)),
                "flujos_flotantes_pendientes": float(len(d.flujos_flotantes)),
            },
        )
