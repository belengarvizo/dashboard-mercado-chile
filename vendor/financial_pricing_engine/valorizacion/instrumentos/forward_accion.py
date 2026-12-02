"""Forward sobre una acción (con dividendos discretos o rendimiento continuo).

Fundamento (no arbitraje por réplica, Hull 2022 cap. 5)
-------------------------------------------------------
Comprar hoy la acción en S y financiarla hasta T replica la compra a plazo,
salvo los dividendos que se cobran en el camino. Con curva de descuento DF:

  Dividendos discretos:  F = (S − VP(D)) / DF(T),   VP(D) = Σ D_i·DF(t_pago,i)
                          con fecha_valor < t_ex,i ≤ T
  Rendimiento continuo q: F = S·exp(−q·T) / DF(T)

Valor de un contrato existente (posición larga, cantidad N, precio pactado K):
  V = N·(F − K)·DF(T)
Equivalente, en dividendos discretos: V = N·(S − VP(D) − K·DF(T)), que es el valor
de la cartera réplica (acción − dividendos − préstamo de K·DF(T)).

Unidades: S, K, F y D en moneda por acción; N en acciones; V en moneda.

Supuestos: sin costos de transacción ni de préstamo de la acción (repo), sin
impuestos, dividendos conocidos (no aleatorios), mismo riesgo de crédito que la
curva de descuento, liquidación física o por diferencias en T, sin margen.
No se admiten a la vez dividendos discretos y rendimiento continuo para la misma
acción (sería ambiguo); se lanza error.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from .._validacion import validar_fecha, validar_finito, validar_positivo
from ..errores import ErrorDatosMercado
from ..mercado import Mercado
from .base import Instrumento, Posicion, Valoracion


@dataclass(frozen=True)
class ForwardAccion(Instrumento):
    subyacente: str
    moneda: str
    curva_descuento: str
    fecha_vencimiento: date
    precio_pactado: float
    cantidad: float
    posicion: Posicion = Posicion.LARGA

    def __post_init__(self) -> None:
        validar_fecha("fecha_vencimiento", self.fecha_vencimiento)
        object.__setattr__(self, "precio_pactado", validar_positivo("precio_pactado", self.precio_pactado))
        object.__setattr__(self, "cantidad", validar_positivo("cantidad", self.cantidad))

    def descripcion(self) -> str:
        lado = "compra" if self.posicion is Posicion.LARGA else "venta"
        return (f"Forward {lado} {self.cantidad:g} {self.subyacente} a {self.precio_pactado:g} "
                f"{self.moneda} vto {self.fecha_vencimiento}")

    def valor_presente_dividendos(self, mercado: Mercado) -> float:
        curva = mercado.curva(self.curva_descuento)
        return math.fsum(
            d.monto * curva.df(d.fecha_pago)
            for d in mercado.dividendos_de(self.subyacente)
            if mercado.fecha_valor < d.fecha_ex <= self.fecha_vencimiento
        )

    def _factor_dividendos(self, mercado: Mercado) -> float | None:
        """exp(−q·T) si hay rendimiento continuo; None si se usan dividendos discretos."""
        q = mercado.rendimiento_dividendo_de(self.subyacente)
        if q is None:
            return None
        if mercado.dividendos_de(self.subyacente):
            raise ErrorDatosMercado(
                f"{self.subyacente}: hay dividendos discretos y rendimiento continuo a la vez; elija uno"
            )
        t = mercado.curva(self.curva_descuento).tiempo(self.fecha_vencimiento)
        return math.exp(-validar_finito("q", q) * t)

    def precio_forward(self, mercado: Mercado) -> float:
        """Precio de contratación: F que hace V = 0 hoy."""
        self._exigir_vigente(mercado, self.fecha_vencimiento, "el vencimiento")
        s = mercado.spot(self.subyacente)
        df = mercado.curva(self.curva_descuento).df(self.fecha_vencimiento)
        factor_q = self._factor_dividendos(mercado)
        if factor_q is not None:
            return s * factor_q / df
        neto = s - self.valor_presente_dividendos(mercado)
        if neto <= 0.0:
            raise ErrorDatosMercado("el valor presente de los dividendos iguala o supera al spot")
        return neto / df

    def valorizar(self, mercado: Mercado) -> Valoracion:
        f = self.precio_forward(mercado)
        df = mercado.curva(self.curva_descuento).df(self.fecha_vencimiento)
        valor = self.posicion.signo * self.cantidad * (f - self.precio_pactado) * df
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=self.moneda,
            valor=valor,
            precio_contratacion=f,
            unidad_precio=f"{self.moneda} por acción",
            componentes={
                "spot": mercado.spot(self.subyacente),
                "df_vencimiento": df,
                "vp_dividendos_por_accion": self.valor_presente_dividendos(mercado),
                "tiempo_act365f": mercado.curva(self.curva_descuento).tiempo(self.fecha_vencimiento),
            },
        )

    def delta_analitica(self, mercado: Mercado) -> float:
        """∂V/∂S en moneda por unidad de spot: N·signo (discretos) o N·signo·exp(−qT)."""
        self._exigir_vigente(mercado, self.fecha_vencimiento, "el vencimiento")
        factor_q = self._factor_dividendos(mercado)
        return self.posicion.signo * self.cantidad * (1.0 if factor_q is None else factor_q)
