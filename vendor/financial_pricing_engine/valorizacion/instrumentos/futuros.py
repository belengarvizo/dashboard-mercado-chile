"""Futuros financieros: contratos y posiciones (V-5).

Precio de futuros frente a valor de mercado de un forward
---------------------------------------------------------
* El **precio de contratación** de un futuro es su precio teórico F (o el cotizado):
  el precio al que hoy se abre una posición sin pagar nada.
* Una posición en futuros se liquida a diario: tras cada liquidación su valor vuelve a
  cero y la ganancia o pérdida ya se cobró o pagó (margen de variación, resultado
  realizado). Su **valor de mercado** entre liquidaciones es el margen de variación
  pendiente: V = signo·n·m·(F_hoy − P_última liquidación), SIN descontar (se paga en la
  próxima liquidación, no al vencimiento).
* Un forward existente vale N·(F − K)·DF(T): la ganancia no se ha cobrado y se descuenta
  hasta el vencimiento. Con tasas deterministas F_futuro = F_forward, pero el VALOR de
  ambas posiciones difiere por el calendario de los flujos.

Tipos de subyacente
-------------------
FuturoAccion         acción o índice: S, dividendos discretos o rendimiento continuo q.
FuturoDivisa         par BASE/COTIZADA; F = S·DF_base/DF_cotizada; cotización inversa opcional.
FuturoMateriaPrima   S, costo de almacenamiento (continuo u y/o discreto) y rendimiento de
                     conveniencia y, declarados como supuestos (``CarryMateriaPrima``).
FuturoTasaCompuesta  tasa overnight compuesta en un período de referencia (estructura del
                     SOFR a 3 meses): precio = 100 − 100·R; ajuste de convexidad solo si el
                     usuario lo declara (pb).
FuturoTasaPlazo      tasa a plazo fijada al inicio del período (estructura tipo Eurodólar):
                     precio = 100 − 100·R; ajuste de convexidad Ho-Lee con σ declarada.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .._validacion import validar_fecha, validar_finito, validar_positivo
from ..errores import ErrorConvencion, ErrorDatosMercado
from ..fechas.conteo_dias import ConteoDias, fraccion_anio
from ..futuros.especificacion import Cotizacion, EspecificacionContrato
from ..mercado import Mercado
from ..modelos.futuros import ajuste_convexidad_ho_lee, precio_teorico_carry
from ..tasas.capitalizacion import SIMPLE
from .base import Instrumento, Posicion, Valoracion


def tasa_desde_precio(precio: float) -> float:
    """Contratos 100 − tasa: R (decimal) = (100 − P)/100."""
    return (100.0 - validar_finito("precio", precio)) / 100.0


def precio_desde_tasa(tasa: float) -> float:
    return 100.0 - 100.0 * validar_finito("tasa", tasa)


class Futuro(ABC):
    especificacion: EspecificacionContrato
    fecha_vencimiento: date

    @abstractmethod
    def precio_teorico(self, mercado: Mercado) -> float: ...

    @abstractmethod
    def descripcion(self) -> str: ...

    def _plazo(self, mercado: Mercado, curva) -> tuple[float, float]:
        if self.fecha_vencimiento < mercado.fecha_valor:
            raise ErrorConvencion("el futuro ya venció")
        return curva.tiempo(self.fecha_vencimiento), curva.df(self.fecha_vencimiento)


@dataclass(frozen=True)
class FuturoAccion(Futuro):
    subyacente: str
    curva_financiamiento: str
    fecha_vencimiento: date
    especificacion: EspecificacionContrato

    def descripcion(self) -> str:
        return f"futuro {self.subyacente} vto {self.fecha_vencimiento} ({self.especificacion.nombre})"

    def precio_teorico(self, mercado: Mercado) -> float:
        curva = mercado.curva(self.curva_financiamiento)
        t, df = self._plazo(mercado, curva)
        s = mercado.spot(self.subyacente)
        if t == 0.0:
            return s  # convergencia al spot al vencimiento
        q = mercado.rendimiento_dividendo_de(self.subyacente)
        divs = [d for d in mercado.dividendos_de(self.subyacente)
                if mercado.fecha_valor < d.fecha_ex <= self.fecha_vencimiento]
        if q is not None and mercado.dividendos_de(self.subyacente):
            raise ErrorDatosMercado(f"{self.subyacente}: dividendos discretos y rendimiento continuo a la vez")
        vpd = math.fsum(d.monto * curva.df(d.fecha_pago) for d in divs)
        return precio_teorico_carry(s, t, df, q=q or 0.0, vp_ingresos=vpd)


@dataclass(frozen=True)
class FuturoDivisa(Futuro):
    par: str
    curva_base: str
    curva_cotizada: str
    fecha_vencimiento: date
    especificacion: EspecificacionContrato
    cotizacion_inversa: bool = False  # True: el futuro cotiza unidades de BASE por 1 de COTIZADA

    def descripcion(self) -> str:
        sentido = "inversa" if self.cotizacion_inversa else "directa"
        return f"futuro {self.par} (cotización {sentido}) vto {self.fecha_vencimiento}"

    def precio_teorico(self, mercado: Mercado) -> float:
        cc, cb = mercado.curva(self.curva_cotizada), mercado.curva(self.curva_base)
        _, dfc = self._plazo(mercado, cc)
        f = mercado.spot(self.par) * cb.df(self.fecha_vencimiento) / dfc
        return 1.0 / f if self.cotizacion_inversa else f


@dataclass(frozen=True)
class CarryMateriaPrima:
    """Supuestos de carry (no son datos de mercado observables directamente)."""

    costo_almacenamiento_continuo: float = 0.0          # u, proporción del valor por año
    costos_almacenamiento: tuple[tuple[date, float], ...] = ()  # (fecha de pago, monto por unidad)
    rendimiento_conveniencia: float = 0.0               # y, continuo por año

    def __post_init__(self) -> None:
        validar_finito("u", self.costo_almacenamiento_continuo)
        validar_finito("y", self.rendimiento_conveniencia)
        for f, c in self.costos_almacenamiento:
            validar_fecha("fecha de costo", f)
            validar_finito("costo", c)


@dataclass(frozen=True)
class FuturoMateriaPrima(Futuro):
    subyacente: str
    curva_financiamiento: str
    fecha_vencimiento: date
    especificacion: EspecificacionContrato
    carry: CarryMateriaPrima = CarryMateriaPrima()

    def descripcion(self) -> str:
        return f"futuro {self.subyacente} vto {self.fecha_vencimiento} ({self.especificacion.nombre})"

    def vp_costos(self, mercado: Mercado) -> float:
        curva = mercado.curva(self.curva_financiamiento)
        return math.fsum(c * curva.df(f) for f, c in self.carry.costos_almacenamiento
                         if mercado.fecha_valor < f <= self.fecha_vencimiento)

    def precio_teorico(self, mercado: Mercado) -> float:
        curva = mercado.curva(self.curva_financiamiento)
        t, df = self._plazo(mercado, curva)
        s = mercado.spot(self.subyacente)
        if t == 0.0:
            return s
        return precio_teorico_carry(s, t, df, u=self.carry.costo_almacenamiento_continuo,
                                    y=self.carry.rendimiento_conveniencia, vp_costos=self.vp_costos(mercado))


@dataclass(frozen=True)
class FuturoTasaCompuesta(Futuro):
    """Futuro sobre tasa overnight compuesta en [inicio, fin) (estructura del SOFR a 3 meses)."""

    indice: str
    curva_proyeccion: str
    inicio_referencia: date
    fin_referencia: date
    especificacion: EspecificacionContrato
    conteo: ConteoDias = ConteoDias.ACT_360
    ajuste_convexidad_pb: float = 0.0  # supuesto declarado por el usuario; 0 = tasas deterministas

    def __post_init__(self) -> None:
        if self.fin_referencia <= self.inicio_referencia:
            raise ErrorConvencion("período de referencia vacío")
        if self.especificacion.cotizacion is not Cotizacion.INDICE_100_MENOS_TASA:
            raise ErrorConvencion("un futuro de tasa requiere cotización 100 − tasa")
        validar_finito("ajuste_convexidad_pb", self.ajuste_convexidad_pb)

    @property
    def fecha_vencimiento(self) -> date:
        return self.fin_referencia

    def descripcion(self) -> str:
        return f"futuro tasa compuesta {self.indice} {self.inicio_referencia}→{self.fin_referencia}"

    def tasa_compuesta(self, mercado: Mercado) -> float:
        """R del período: fijaciones del índice donde ya ocurrió, proyección de la curva donde no."""
        fv, s, e = mercado.fecha_valor, self.inicio_referencia, self.fin_referencia
        tau = fraccion_anio(s, e, self.conteo, vencimiento=e)
        curva = mercado.curva(self.curva_proyeccion)
        if e <= fv:
            factor = mercado.fijacion(self.indice, e) / mercado.fijacion(self.indice, s)
        elif s < fv:
            factor = mercado.fijacion(self.indice, fv) / mercado.fijacion(self.indice, s) * curva.df(fv) / curva.df(e)
        else:
            factor = curva.df(s) / curva.df(e)
        return (factor - 1.0) / tau

    def tasa_implicita_teorica(self, mercado: Mercado) -> float:
        return self.tasa_compuesta(mercado) + self.ajuste_convexidad_pb * 1e-4

    def precio_teorico(self, mercado: Mercado) -> float:
        return precio_desde_tasa(self.tasa_implicita_teorica(mercado))

    def precio_liquidacion_final(self, mercado: Mercado) -> float:
        """100 − 100·R con R solo de fijaciones (trimestre terminado), redondeado según la especificación.

        Sin ajuste de convexidad (es un precio de liquidación, no una proyección). Exige que la
        especificación declare precisión y regla de desempate; si no, se lanza error.

        Dato exigido (no verificable por el motor): para el SR3, el SOFR del último día del
        trimestre debe ser el de la PRIMERA publicación de la FRBNY (Regla 46003.A.3); la
        biblioteca no guarda versiones de publicación y usa la fijación que se le entrega.
        """
        return _precio_liquidacion_final(self, mercado)


def _precio_liquidacion_final(futuro: "FuturoTasaCompuesta", mercado: Mercado) -> float:
    if futuro.fin_referencia > mercado.fecha_valor:
        raise ErrorConvencion("el trimestre de referencia aún no termina: no hay precio de liquidación final")
    esp = futuro.especificacion
    if esp.redondeo_sobre_tasa:  # p. ej. SR3, Regla 46003.A.3: se redondea R y luego 100 − R
        return esp.precio_liquidacion_desde_tasa(futuro.tasa_compuesta(mercado))
    return esp.redondear_liquidacion(precio_desde_tasa(futuro.tasa_compuesta(mercado)))


@dataclass(frozen=True)
class FuturoTasaPlazo(Futuro):
    """Futuro sobre una tasa a plazo fijada al inicio del período (estructura tipo Eurodólar)."""

    indice: str
    curva_proyeccion: str
    inicio_referencia: date
    fin_referencia: date
    especificacion: EspecificacionContrato
    conteo: ConteoDias = ConteoDias.ACT_360
    sigma_ho_lee: float | None = None  # volatilidad de la tasa corta declarada por el usuario

    def __post_init__(self) -> None:
        if self.fin_referencia <= self.inicio_referencia:
            raise ErrorConvencion("período de referencia vacío")
        if self.especificacion.cotizacion is not Cotizacion.INDICE_100_MENOS_TASA:
            raise ErrorConvencion("un futuro de tasa requiere cotización 100 − tasa")

    @property
    def fecha_vencimiento(self) -> date:
        return self.inicio_referencia

    def descripcion(self) -> str:
        return f"futuro tasa a plazo {self.indice} {self.inicio_referencia}→{self.fin_referencia}"

    def tasa_forward(self, mercado: Mercado) -> float:
        return mercado.curva(self.curva_proyeccion).tasa_forward(
            self.inicio_referencia, self.fin_referencia, self.conteo, SIMPLE)

    def tasa_implicita_teorica(self, mercado: Mercado) -> float:
        fv, s, e = mercado.fecha_valor, self.inicio_referencia, self.fin_referencia
        if s <= fv:
            return mercado.fijacion(self.indice, s)  # ya fijada: no se proyecta
        f = self.tasa_forward(mercado)
        if not self.sigma_ho_lee:
            return f
        curva = mercado.curva(self.curva_proyeccion)
        t1, t2 = curva.tiempo(s), curva.tiempo(e)
        tau = fraccion_anio(s, e, self.conteo, vencimiento=e)
        f_cont = math.log(1.0 + f * tau) / (t2 - t1)
        fut_cont = f_cont + ajuste_convexidad_ho_lee(self.sigma_ho_lee, t1, t2)
        return (math.exp(fut_cont * (t2 - t1)) - 1.0) / tau

    def precio_teorico(self, mercado: Mercado) -> float:
        return precio_desde_tasa(self.tasa_implicita_teorica(mercado))


@dataclass(frozen=True)
class PosicionFuturo(Instrumento):
    """Posición abierta. Cinco magnitudes distintas (ver docs/FUNDAMENTOS_V5.md §3):

    * precio cotizado / teórico del futuro F (un precio, no un valor);
    * resultado acumulado realizado = signo·n·m·(P_última − P_entrada): ya cobrado o pagado
      vía márgenes; NO es valor del contrato;
    * margen de variación pendiente = signo·n·m·(F − P_última): lo único que el contrato
      "vale" entre liquidaciones (``valor``); es cero justo después de liquidar;
    * valor económico de los flujos de liquidación: caja ya recibida, capitalizada
      (``futuros.capitalizar``); no es un activo del contrato;
    * valor presente de un forward equivalente: N·(F − K)·DF(T) (otro instrumento).
    """

    futuro: Futuro
    contratos: float
    posicion: Posicion
    precio_ultima_liquidacion: float
    precio_entrada: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "contratos", validar_positivo("contratos", self.contratos))
        object.__setattr__(self, "precio_ultima_liquidacion", validar_finito("precio", self.precio_ultima_liquidacion))
        if self.precio_entrada is not None:
            object.__setattr__(self, "precio_entrada", validar_finito("precio_entrada", self.precio_entrada))

    def resultado_acumulado(self) -> float:
        """Resultado ya realizado por las liquidaciones (no forma parte de ``valor``)."""
        if self.precio_entrada is None:
            raise ErrorConvencion("sin precio de entrada no se puede calcular el resultado acumulado")
        return self.posicion.signo * self.contratos * self.futuro.especificacion.multiplicador * (
            self.precio_ultima_liquidacion - self.precio_entrada)

    def descripcion(self) -> str:
        lado = "larga" if self.posicion is Posicion.LARGA else "corta"
        return f"posición {lado} {self.contratos:g} × {self.futuro.descripcion()}"

    def valorizar(self, mercado: Mercado) -> Valoracion:
        f = self.futuro.precio_teorico(mercado)
        m = self.futuro.especificacion.multiplicador
        pendiente = self.posicion.signo * self.contratos * m * (f - self.precio_ultima_liquidacion)
        comp = {"precio_teorico": f, "precio_ultima_liquidacion": self.precio_ultima_liquidacion,
                "margen_variacion_pendiente": pendiente, "multiplicador": m}
        if self.precio_entrada is not None:
            comp["resultado_acumulado_realizado"] = self.resultado_acumulado()  # informativo; no es parte del valor
        if self.futuro.especificacion.cotizacion is Cotizacion.INDICE_100_MENOS_TASA:
            comp["tasa_implicita"] = tasa_desde_precio(f)
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=self.futuro.especificacion.moneda,
            valor=pendiente,
            precio_contratacion=f,
            unidad_precio=self.futuro.especificacion.cotizacion.value,
            componentes=comp,
        )
