"""Forward Rate Agreement (FRA).

Contrato sobre una tasa simple futura L(T1, T2) con fracción τ = τ_c(T1, T2).
El comprador (posición LARGA) paga la tasa pactada K y recibe L; gana si las
tasas suben. Liquidación de mercado estándar: en T1, por diferencias, descontada
con la propia tasa fijada ("FRA discounting"):

  Pago en T1 = N·τ·(L − K) / (1 + τ·L)

Fundamento
----------
Precio de contratación: la tasa FRA justa es la forward simple de la curva de
proyección,  F = (DF_p(T1)/DF_p(T2) − 1)/τ.

Valor de un contrato existente:  V = signo·N·τ·(F − K)/(1 + τ·F)·DF_d(T1)

Con curva única (DF_p = DF_d = DF) se cumple DF(T1)/(1 + τF) = DF(T2), por lo que
V = signo·N·τ·(F − K)·DF(T2) = signo·N·[DF(T1) − (1 + τK)·DF(T2)], que es el valor de
la réplica con bonos cero cupón (prueba independiente en tests).

Con curvas distintas de proyección y descuento, la fórmula reemplaza L por F
dentro del factor 1/(1 + τL); eso omite un ajuste de convexidad pequeño
(declarado en el informe; Henrard 2014). Fijación T1 − n días hábiles: se ignora
el desfase y se fija en T1 (supuesto declarado).

Unidades: N en moneda, K y F tasas decimales simples, V en moneda.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .._validacion import validar_fecha, validar_finito, validar_positivo
from ..errores import ErrorConvencion
from ..fechas.conteo_dias import ConteoDias, fraccion_anio
from ..mercado import Mercado
from ..tasas.capitalizacion import SIMPLE
from .base import Instrumento, Posicion, Valoracion


@dataclass(frozen=True)
class FRA(Instrumento):
    moneda: str
    curva_proyeccion: str
    fecha_inicio: date
    fecha_fin: date
    tasa_pactada: float
    nocional: float
    conteo: ConteoDias = ConteoDias.ACT_360
    posicion: Posicion = Posicion.LARGA
    curva_descuento: str | None = None

    def __post_init__(self) -> None:
        validar_fecha("fecha_inicio", self.fecha_inicio)
        validar_fecha("fecha_fin", self.fecha_fin)
        if self.fecha_fin <= self.fecha_inicio:
            raise ErrorConvencion("fecha_fin debe ser posterior a fecha_inicio")
        object.__setattr__(self, "tasa_pactada", validar_finito("tasa_pactada", self.tasa_pactada))
        object.__setattr__(self, "nocional", validar_positivo("nocional", self.nocional))

    @property
    def tau(self) -> float:
        return fraccion_anio(self.fecha_inicio, self.fecha_fin, self.conteo, vencimiento=self.fecha_fin)

    def descripcion(self) -> str:
        lado = "compra (paga fija)" if self.posicion is Posicion.LARGA else "venta (recibe fija)"
        return (f"FRA {lado} {self.nocional:g} {self.moneda} {self.fecha_inicio}→{self.fecha_fin} "
                f"a {self.tasa_pactada:.4%} {self.conteo.value}")

    def tasa_forward(self, mercado: Mercado) -> float:
        """Precio de contratación: tasa FRA justa (simple, conteo del contrato)."""
        self._exigir_vigente(mercado, self.fecha_inicio, "la fecha de inicio")
        return mercado.curva(self.curva_proyeccion).tasa_forward(
            self.fecha_inicio, self.fecha_fin, self.conteo, SIMPLE
        )

    def valorizar(self, mercado: Mercado) -> Valoracion:
        f = self.tasa_forward(mercado)
        tau = self.tau
        curva_d = mercado.curva(self.curva_descuento or self.curva_proyeccion)
        df_inicio = curva_d.df(self.fecha_inicio)
        liquidacion = self.posicion.signo * self.nocional * tau * (f - self.tasa_pactada) / (1.0 + tau * f)
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=self.moneda,
            valor=liquidacion * df_inicio,
            precio_contratacion=f,
            unidad_precio=f"tasa simple {self.conteo.value}",
            componentes={
                "tau": tau,
                "df_descuento_inicio": df_inicio,
                "liquidacion_esperada_en_inicio": liquidacion,
            },
        )
