"""Curvas de supervivencia con intensidad de default constante por tramos (V-6).

Q(t) = P(τ > t) = exp(−∫₀ᵗ h(u) du), con h constante en cada tramo (t_{k−1}, t_k] (t_{−1} = 0).
El tiempo es ACT/365F desde la fecha valor (el mismo reloj que las curvas de descuento).

Medida de probabilidad (obligatoria y declarada)
------------------------------------------------
* NEUTRAL_AL_RIESGO: la implícita en precios de mercado (spreads de CDS). Es la única que
  sirve para VALORIZAR: incorpora la prima por riesgo de crédito y de liquidez.
* FISICA: frecuencias históricas o estimaciones estadísticas de default. Sirve para gestión
  de riesgo o provisiones, NO para valorizar. Los CDS la rechazan.
Las probabilidades neutrales al riesgo suelen ser mayores que las físicas; no se convierten
una en otra sin un modelo de prima por riesgo (fuera de alcance).

Extrapolación: por defecto ERROR más allá del último nodo; la intensidad plana del último
tramo debe pedirse explícitamente.
"""

from __future__ import annotations

import bisect
import math
from datetime import date
from enum import Enum
from typing import Sequence

from .._validacion import validar_fecha, validar_finito
from ..errores import ErrorConvencion, ErrorDatosMercado, ErrorExtrapolacion
from ..fechas.conteo_dias import ConteoDias, fraccion_anio


class MedidaProbabilidad(Enum):
    NEUTRAL_AL_RIESGO = "neutral al riesgo (implícita en precios)"
    FISICA = "física / histórica (no apta para valorizar)"


class CurvaSupervivencia:
    def __init__(
        self,
        fecha_valor: date,
        fechas_nodo: Sequence[date],
        intensidades: Sequence[float],
        *,
        medida: MedidaProbabilidad,
        extrapolar: bool = False,
    ) -> None:
        self.fecha_valor = validar_fecha("fecha_valor", fecha_valor)
        if not isinstance(medida, MedidaProbabilidad):
            raise ErrorConvencion("debe declararse la medida de probabilidad de la curva")
        fechas = tuple(validar_fecha("nodo", f) for f in fechas_nodo)
        hs = tuple(validar_finito("intensidad", h) for h in intensidades)
        if not fechas or len(fechas) != len(hs):
            raise ErrorDatosMercado("se requieren nodos e intensidades de igual largo")
        if fechas[0] <= fecha_valor or any(b <= a for a, b in zip(fechas, fechas[1:])):
            raise ErrorDatosMercado("los nodos deben ser posteriores a la fecha valor y estrictamente crecientes")
        if any(h < 0 for h in hs):
            raise ErrorDatosMercado("intensidad de default negativa")
        self.medida = medida
        self.extrapolar = extrapolar
        self.fechas = fechas
        self.intensidades = hs
        self.tiempos = tuple(self.tiempo(f) for f in fechas)
        acum, prev, total = [], 0.0, 0.0
        for t, h in zip(self.tiempos, hs):
            total += h * (t - prev)
            acum.append(total)
            prev = t
        self._acum = tuple(acum)

    @classmethod
    def constante(cls, fecha_valor: date, intensidad: float, hasta: date, *, medida: MedidaProbabilidad,
                  extrapolar: bool = False) -> "CurvaSupervivencia":
        return cls(fecha_valor, [hasta], [intensidad], medida=medida, extrapolar=extrapolar)

    def tiempo(self, fecha: date) -> float:
        if fecha < self.fecha_valor:
            raise ErrorConvencion("fecha anterior a la fecha valor")
        return fraccion_anio(self.fecha_valor, fecha, ConteoDias.ACT_365F)

    def intensidad_t(self, t: float) -> float:
        """h en el tramo que contiene t (tramos abiertos a la izquierda: (t_{k−1}, t_k])."""
        if t > self.tiempos[-1]:
            if not self.extrapolar:
                raise ErrorExtrapolacion(f"t={t:.6f} supera el último nodo de la curva de crédito")
            return self.intensidades[-1]
        return self.intensidades[bisect.bisect_left(self.tiempos, t)] if t > 0 else self.intensidades[0]

    def integral_t(self, t: float) -> float:
        t = validar_finito("t", t)
        if t < 0:
            raise ErrorConvencion("tiempo negativo")
        if t > self.tiempos[-1]:
            if not self.extrapolar:
                raise ErrorExtrapolacion(f"t={t:.6f} supera el último nodo de la curva de crédito")
            return self._acum[-1] + self.intensidades[-1] * (t - self.tiempos[-1])
        k = bisect.bisect_left(self.tiempos, t)
        previo_t = self.tiempos[k - 1] if k > 0 else 0.0
        previo_a = self._acum[k - 1] if k > 0 else 0.0
        return previo_a + self.intensidades[k] * (t - previo_t)

    def supervivencia_t(self, t: float) -> float:
        return math.exp(-self.integral_t(t))

    def supervivencia(self, fecha: date) -> float:
        return self.supervivencia_t(self.tiempo(fecha))

    def probabilidad_default(self, fecha: date) -> float:
        return 1.0 - self.supervivencia(fecha)

    def desplazada(self, pb: float) -> "CurvaSupervivencia":
        """Intensidades + pb·1e-4 en todos los tramos (sensibilidad "hazard01")."""
        nuevas = [h + validar_finito("pb", pb) * 1e-4 for h in self.intensidades]
        return CurvaSupervivencia(self.fecha_valor, self.fechas, nuevas, medida=self.medida, extrapolar=self.extrapolar)
