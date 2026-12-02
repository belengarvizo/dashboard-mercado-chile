"""Estructuras temporales de tasas: curvas de factores de descuento.

Representación canónica
-----------------------
Toda curva se define por su función de descuento t ↦ DF(t), con DF(0) = 1, donde
t es el tiempo en años **ACT/365F** desde la fecha valor de la curva. Las tasas
cero, forward y equivalentes se derivan de DF; nunca se almacenan en paralelo.
Así se evita la incoherencia de guardar la misma información en dos formas.

  tasa cero continua    z(t) = −ln DF(t) / t
  forward entre T1, T2  a = DF(T1)/DF(T2);  F = tasa en la convención pedida que
                        produce el factor a en τ(T1, T2)

Interpolación (Hagan y West, 2006)
  LOG_LINEAL_DF     ln DF lineal en t entre nodos (con ancla DF(0) = 1). Equivale a
                    forwards instantáneos constantes por tramos; DF positivo y,
                    si las tasas son positivas, decreciente.
  LINEAL_TASA_CERO  z(t) lineal entre nodos; plana antes del primer nodo.
                    Puede generar forwards con saltos; se ofrece por ser común.

Extrapolación: por defecto ERROR. PLANA prolonga el último forward (log-lineal)
o la última tasa cero (lineal en tasa cero); debe pedirse explícitamente.
"""

from __future__ import annotations

import bisect
import math
from abc import ABC, abstractmethod
from datetime import date
from enum import Enum
from typing import Sequence

from .._validacion import validar_fecha, validar_finito, validar_positivo
from ..errores import ErrorConvencion, ErrorDatosMercado, ErrorExtrapolacion
from ..fechas.conteo_dias import ConteoDias, fraccion_anio
from ..tasas.capitalizacion import CONTINUA, SIMPLE, Capitalizacion
from .desplazamientos import Desplazamiento

CONTEO_TIEMPO_CURVA = ConteoDias.ACT_365F


class PropositoCurva(Enum):
    """Para qué fue construida una curva (V-2).

    Una curva de bonos soberanos refleja el riesgo y la liquidez de esos bonos;
    no es una curva de descuento de derivados colateralizados ni de proyección
    de un índice interbancario. Los swaps rechazan curvas SOBERANA.
    """

    GENERICA = "genérica (sin declarar)"
    DESCUENTO_DERIVADOS = "descuento de derivados"
    PROYECCION = "proyección de índice"
    SOBERANA = "soberana (bonos de gobierno)"


class CurvaDescuento(ABC):
    """Interfaz común: toda curva entrega DF(t) desde su fecha valor."""

    def __init__(
        self,
        fecha_valor: date,
        *,
        proposito: "PropositoCurva" = PropositoCurva.GENERICA,
        moneda: str | None = None,
        moneda_colateral: str | None = None,
    ) -> None:
        """``moneda``: moneda de los flujos que descuenta (p. ej. "CLP", "USD", "CLF" para
        la UF). ``moneda_colateral``: moneda del colateral bajo el cual vale la curva
        (V-3B). Ambos son opcionales en V-1/V-2; los CCS y swaps en UF los exigen."""
        self._fecha_valor = validar_fecha("fecha_valor", fecha_valor)
        if not isinstance(proposito, PropositoCurva):
            raise ErrorConvencion(f"propósito de curva inválido: {proposito!r}")
        for nombre, v in (("moneda", moneda), ("moneda_colateral", moneda_colateral)):
            if v is not None and (not isinstance(v, str) or not v):
                raise ErrorConvencion(f"{nombre} debe ser un código no vacío o None")
        self.proposito = proposito
        self.moneda = moneda
        self.moneda_colateral = moneda_colateral

    def metadatos(self) -> dict:
        return {"proposito": self.proposito, "moneda": self.moneda, "moneda_colateral": self.moneda_colateral}

    @property
    def fecha_valor(self) -> date:
        return self._fecha_valor

    @abstractmethod
    def _df_t(self, t: float) -> float: ...

    def df_t(self, t: float) -> float:
        t = validar_finito("t", t)
        if t < 0.0:
            raise ErrorConvencion(f"tiempo negativo: {t}")
        if t == 0.0:
            return 1.0
        valor = self._df_t(t)
        if not (valor > 0.0 and math.isfinite(valor)):
            raise ErrorDatosMercado(f"factor de descuento fuera de dominio en t={t}: {valor!r}")
        return valor

    def tiempo(self, fecha: date) -> float:
        validar_fecha("fecha", fecha)
        if fecha < self._fecha_valor:
            raise ErrorConvencion(f"fecha {fecha} anterior a la fecha valor {self._fecha_valor}")
        return fraccion_anio(self._fecha_valor, fecha, CONTEO_TIEMPO_CURVA)

    def df(self, fecha: date) -> float:
        return self.df_t(self.tiempo(fecha))

    def tasa_cero(
        self, fecha: date, capitalizacion: Capitalizacion = CONTINUA, conteo: ConteoDias = CONTEO_TIEMPO_CURVA
    ) -> float:
        if fecha <= self._fecha_valor:
            raise ErrorConvencion("la tasa cero exige una fecha posterior a la fecha valor")
        t = fraccion_anio(self._fecha_valor, fecha, conteo, vencimiento=fecha)
        return capitalizacion.tasa(1.0 / self.df(fecha), t)

    def tasa_forward(
        self,
        inicio: date,
        fin: date,
        conteo: ConteoDias = ConteoDias.ACT_360,
        capitalizacion: Capitalizacion = SIMPLE,
    ) -> float:
        """Tasa forward implícita en [inicio, fin] en la convención pedida."""
        if inicio < self._fecha_valor or fin <= inicio:
            raise ErrorConvencion("se exige fecha_valor ≤ inicio < fin")
        factor = self.df(inicio) / self.df(fin)
        return capitalizacion.tasa(factor, fraccion_anio(inicio, fin, conteo, vencimiento=fin))

    def desplazada(self, desplazamiento: Desplazamiento) -> "CurvaDesplazada":
        return CurvaDesplazada(self, desplazamiento)


class CurvaPlana(CurvaDescuento):
    """DF(t) = exp(−r·t), r tasa continua ACT/365F."""

    def __init__(self, fecha_valor: date, tasa_continua: float, **metadatos) -> None:
        super().__init__(fecha_valor, **metadatos)
        self.tasa_continua = validar_finito("tasa_continua", tasa_continua)

    def _df_t(self, t: float) -> float:
        return math.exp(-self.tasa_continua * t)


class Interpolacion(Enum):
    LOG_LINEAL_DF = "log-lineal en factor de descuento"
    LINEAL_TASA_CERO = "lineal en tasa cero continua"


class Extrapolacion(Enum):
    ERROR = "error"
    PLANA = "plana"


class CurvaInterpolada(CurvaDescuento):
    """Curva definida por nodos (fecha, DF) e interpolación explícita."""

    def __init__(
        self,
        fecha_valor: date,
        fechas: Sequence[date],
        factores_descuento: Sequence[float],
        interpolacion: Interpolacion = Interpolacion.LOG_LINEAL_DF,
        extrapolacion: Extrapolacion = Extrapolacion.ERROR,
        **metadatos,
    ) -> None:
        super().__init__(fecha_valor, **metadatos)
        fechas = tuple(validar_fecha("fecha de nodo", f) for f in fechas)
        dfs = tuple(validar_positivo("factor de descuento", x) for x in factores_descuento)
        if not fechas or len(fechas) != len(dfs):
            raise ErrorDatosMercado("se requieren nodos no vacíos y de igual largo (fechas, DF)")
        if fechas[0] <= fecha_valor or any(b <= a for a, b in zip(fechas, fechas[1:])):
            raise ErrorDatosMercado("las fechas de nodo deben ser posteriores a la fecha valor y estrictamente crecientes")
        if not isinstance(interpolacion, Interpolacion) or not isinstance(extrapolacion, Extrapolacion):
            raise ErrorConvencion("interpolación o extrapolación inválida")
        self.interpolacion = interpolacion
        self.extrapolacion = extrapolacion
        self._fechas = fechas
        self._dfs = dfs
        self._t = tuple(self.tiempo(f) for f in fechas)
        self._ln = tuple(math.log(x) for x in dfs)
        self._z = tuple(-ln / t for ln, t in zip(self._ln, self._t))

    @classmethod
    def desde_tasas_cero(
        cls,
        fecha_valor: date,
        fechas: Sequence[date],
        tasas_continuas: Sequence[float],
        interpolacion: Interpolacion = Interpolacion.LOG_LINEAL_DF,
        extrapolacion: Extrapolacion = Extrapolacion.ERROR,
        **metadatos,
    ) -> "CurvaInterpolada":
        """Nodos dados como tasas cero continuas ACT/365F."""
        fechas = tuple(fechas)
        tasas = tuple(validar_finito("tasa cero", z) for z in tasas_continuas)
        if len(fechas) != len(tasas):
            raise ErrorDatosMercado("fechas y tasas de distinto largo")
        dfs = [math.exp(-z * fraccion_anio(fecha_valor, f, CONTEO_TIEMPO_CURVA)) for f, z in zip(fechas, tasas)]
        return cls(fecha_valor, fechas, dfs, interpolacion, extrapolacion, **metadatos)

    @property
    def fechas(self) -> tuple[date, ...]:
        return self._fechas

    @property
    def tiempos(self) -> tuple[float, ...]:
        return self._t

    @property
    def factores_descuento(self) -> tuple[float, ...]:
        return self._dfs

    def _df_t(self, t: float) -> float:
        ts = self._t
        if t > ts[-1] and self.extrapolacion is Extrapolacion.ERROR:
            raise ErrorExtrapolacion(
                f"t={t:.6f} supera el último nodo ({ts[-1]:.6f}, {self._fechas[-1]}); extrapolación no autorizada"
            )
        if self.interpolacion is Interpolacion.LOG_LINEAL_DF:
            xs = (0.0,) + ts
            ys = (0.0,) + self._ln
            if t >= xs[-1]:
                pendiente = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
                return math.exp(ys[-1] + pendiente * (t - xs[-1]))
            i = bisect.bisect_right(xs, t)
            w = (t - xs[i - 1]) / (xs[i] - xs[i - 1])
            return math.exp(ys[i - 1] + w * (ys[i] - ys[i - 1]))
        zs = self._z
        if t <= ts[0]:
            z = zs[0]
        elif t >= ts[-1]:
            z = zs[-1]
        else:
            i = bisect.bisect_right(ts, t)
            w = (t - ts[i - 1]) / (ts[i] - ts[i - 1])
            z = zs[i - 1] + w * (zs[i] - zs[i - 1])
        return math.exp(-z * t)


class CurvaDesplazada(CurvaDescuento):
    """Curva base con su tasa cero continua desplazada: DF'(t) = DF(t)·exp(−s(t)·t)."""

    def __init__(self, base: CurvaDescuento, desplazamiento: Desplazamiento) -> None:
        super().__init__(base.fecha_valor, **base.metadatos())
        if not isinstance(desplazamiento, Desplazamiento):
            raise ErrorConvencion("se esperaba un Desplazamiento")
        self.base = base
        self.desplazamiento = desplazamiento

    def _df_t(self, t: float) -> float:
        return self.base.df_t(t) * math.exp(-self.desplazamiento(t) * t)
