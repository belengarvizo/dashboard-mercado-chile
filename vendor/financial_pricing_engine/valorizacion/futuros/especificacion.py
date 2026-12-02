"""Especificaciones de contratos de futuros (V-5).

Principio: no hay convenciones universales. Cada contrato trae su multiplicador,
tick y convención de cotización desde una fuente identificada. La biblioteca no
incorpora especificaciones de acciones, índices, divisas ni materias primas: quien la
usa debe entregarlas con su fuente. Solo se incluye la especificación del futuro SOFR a
tres meses de CME, con la procedencia de cada elemento declarada (docs/FUENTES_V5.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from enum import Enum

from .._validacion import validar_fecha, validar_finito, validar_positivo
from ..errores import ErrorConvencion
from ..fechas.calendario import AjusteDiaHabil, Calendario, sumar_meses


class Cotizacion(Enum):
    PRECIO = "precio del subyacente (en moneda por unidad de subyacente o puntos de índice)"
    INDICE_100_MENOS_TASA = "índice = 100 − tasa en % anual"


_MODOS_REDONDEO = {ROUND_HALF_UP, ROUND_HALF_DOWN, ROUND_HALF_EVEN}


@dataclass(frozen=True)
class EspecificacionContrato:
    """``multiplicador``: moneda por 1,00 punto de precio cotizado.

    Tick: ``tick_cercano`` aplica cerca del último día de negociación; ``tick_otros`` en
    los demás casos (si solo hay un tick, use ``tick_otros``). El inicio del tramo cercano
    se define por ``meses_tick_cercano`` (aproximación por meses calendario) o, si
    ``inicio_tick_cercano_por_regla`` es True, por una fecha exacta que entrega quien llama
    (``tick(..., inicio_tick_cercano=...)``), calculada con la regla del contrato.

    Liquidación final: ``precision_liquidacion`` y ``modo_redondeo_liquidacion`` (modo de
    ``decimal``; None si no está verificado: entonces se rehúsa redondear). Si
    ``redondeo_sobre_tasa`` es True (contratos 100 − R cuya regla redondea R), la precisión
    se aplica a R en % anual y el precio es 100 − R redondeada; redondear el precio en su
    lugar invierte el sentido de los empates.
    """

    nombre: str
    moneda: str
    multiplicador: float
    cotizacion: Cotizacion
    fuente: str
    tick_otros: float | None = None
    tick_cercano: float | None = None
    meses_tick_cercano: int | None = None
    precision_liquidacion: float | None = None
    modo_redondeo_liquidacion: str | None = None
    redondeo_sobre_tasa: bool = False
    inicio_tick_cercano_por_regla: bool = False
    elementos_verificados: tuple[str, ...] = ()
    elementos_reportados_no_verificados: tuple[str, ...] = ()
    elementos_no_verificados: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "multiplicador", validar_positivo("multiplicador", self.multiplicador))
        for nombre in ("tick_otros", "tick_cercano", "precision_liquidacion"):
            v = getattr(self, nombre)
            if v is not None:
                object.__setattr__(self, nombre, validar_positivo(nombre, v))
        if self.inicio_tick_cercano_por_regla:
            if self.tick_cercano is None or self.meses_tick_cercano is not None:
                raise ErrorConvencion("con inicio por regla: tick_cercano sí, meses_tick_cercano no")
        elif (self.tick_cercano is None) != (self.meses_tick_cercano is None):
            raise ErrorConvencion("tick_cercano y meses_tick_cercano van juntos")
        if self.redondeo_sobre_tasa and self.cotizacion is not Cotizacion.INDICE_100_MENOS_TASA:
            raise ErrorConvencion("redondeo_sobre_tasa solo aplica a contratos cotizados como 100 − tasa")
        if self.modo_redondeo_liquidacion is not None and self.modo_redondeo_liquidacion not in _MODOS_REDONDEO:
            raise ErrorConvencion("modo de redondeo no reconocido")
        if not self.fuente:
            raise ErrorConvencion("toda especificación de contrato debe declarar su fuente")

    def valor_por_punto_basico(self) -> float:
        """Para contratos cotizados como 100 − tasa: valor de 0,01 punto (= 1 pb de tasa)."""
        if self.cotizacion is not Cotizacion.INDICE_100_MENOS_TASA:
            raise ErrorConvencion("el valor por punto básico solo aplica a contratos cotizados como 100 − tasa")
        return self.multiplicador * 0.01

    def tick(self, fecha_valor: date, ultimo_dia_negociacion: date, *, inicio_tick_cercano: date | None = None) -> float:
        """Tick vigente en ``fecha_valor`` (hasta el último día de negociación, inclusive)."""
        validar_fecha("fecha_valor", fecha_valor)
        validar_fecha("ultimo_dia_negociacion", ultimo_dia_negociacion)
        if self.tick_otros is None:
            raise ErrorConvencion(f"{self.nombre}: tick no especificado")
        if fecha_valor > ultimo_dia_negociacion:
            raise ErrorConvencion(f"{self.nombre}: el contrato ya no se negocia en {fecha_valor}")
        if self.tick_cercano is None:
            return self.tick_otros
        if self.inicio_tick_cercano_por_regla:
            if inicio_tick_cercano is None:
                raise ErrorConvencion(f"{self.nombre}: el inicio del tick reducido se define por regla; entréguelo")
            return self.tick_cercano if fecha_valor >= validar_fecha("inicio_tick_cercano", inicio_tick_cercano) \
                else self.tick_otros
        if inicio_tick_cercano is not None:
            raise ErrorConvencion(f"{self.nombre}: el tick cercano se define por meses, no por fecha")
        if ultimo_dia_negociacion <= sumar_meses(fecha_valor, self.meses_tick_cercano):
            return self.tick_cercano
        return self.tick_otros

    def valor_tick(self, fecha_valor: date, ultimo_dia_negociacion: date, *, inicio_tick_cercano: date | None = None) -> float:
        return self.tick(fecha_valor, ultimo_dia_negociacion, inicio_tick_cercano=inicio_tick_cercano) * self.multiplicador

    def _cuanto(self) -> Decimal:
        if self.precision_liquidacion is None or self.modo_redondeo_liquidacion is None:
            raise ErrorConvencion(f"{self.nombre}: precisión o regla de redondeo de la liquidación no especificada")
        return Decimal(repr(self.precision_liquidacion))

    def redondear_liquidacion(self, precio: float) -> float:
        """Redondea el PRECIO de liquidación final (contratos cuya regla redondea el precio)."""
        precio = validar_finito("precio", precio)
        q = self._cuanto()
        if self.redondeo_sobre_tasa:
            raise ErrorConvencion(f"{self.nombre}: la regla redondea la tasa R, no el precio; use precio_liquidacion_desde_tasa")
        return float(Decimal(repr(precio)).quantize(q, rounding=self.modo_redondeo_liquidacion))

    def precio_liquidacion_desde_tasa(self, tasa: float) -> float:
        """Precio final = 100 − R, con R (en % anual) redondeada según la regla del contrato.

        ``tasa`` en decimal anual. Se usa la representación decimal más corta del float
        (``repr``), de modo que 0,0271235 es exactamente 2,71235 % y su empate se resuelve
        con la regla declarada.
        """
        tasa = validar_finito("tasa", tasa)
        q = self._cuanto()
        if not self.redondeo_sobre_tasa:
            raise ErrorConvencion(f"{self.nombre}: la regla de este contrato redondea el precio, no la tasa")
        r_pct = (Decimal(repr(tasa)) * 100).quantize(q, rounding=self.modo_redondeo_liquidacion)
        return float(Decimal(100) - r_pct)


def tercer_miercoles(anio: int, mes: int) -> date:
    """Fecha IMM: tercer miércoles del mes."""
    primero = date(anio, mes, 1)
    return date(anio, mes, 1 + (2 - primero.weekday()) % 7 + 14)


def trimestre_referencia_sofr_3m(anio: int, mes: int) -> tuple[date, date]:
    """Trimestre de referencia del SR3 nombrado por (anio, mes), mes ∈ {3, 6, 9, 12}.

    Regla 46003.A.1 (rulebook CME cap. 460): el trimestre termina (excluido) el tercer
    miércoles del "mes de entrega" y empieza (incluido) el tercer miércoles del tercer mes
    anterior. En la nomenclatura de listado de CME (CME 19-366, nota 1) el contrato se nombra
    por el mes en que COMIENZA el trimestre: (anio, mes) es ese mes de inicio y el mes de
    entrega es tres meses después.
    """
    if mes not in (3, 6, 9, 12):
        raise ErrorConvencion("el ciclo trimestral del SR3 usa marzo, junio, septiembre y diciembre")
    fin = sumar_meses(date(anio, mes, 1), 3)
    return tercer_miercoles(anio, mes), tercer_miercoles(fin.year, fin.month)


def _mes_entrega_sr3(anio: int, mes: int) -> date:
    if mes not in (3, 6, 9, 12):
        raise ErrorConvencion("el ciclo trimestral del SR3 usa marzo, junio, septiembre y diciembre")
    return sumar_meses(date(anio, mes, 1), 3)


def ultimo_dia_negociacion_sr3(anio: int, mes: int, calendario: Calendario) -> date:
    """Regla 46002.G: día hábil inmediatamente anterior al tercer miércoles del mes de entrega.

    (anio, mes) con la nomenclatura de listado (mes de inicio del trimestre). ``calendario``:
    días hábiles de la bolsa (dato del usuario; la biblioteca no incorpora feriados).
    """
    entrega = _mes_entrega_sr3(anio, mes)
    return calendario.ajustar(tercer_miercoles(entrega.year, entrega.month) - timedelta(days=1), AjusteDiaHabil.ANTERIOR)


def inicio_tick_reducido_sr3(anio: int, mes: int, calendario: Calendario) -> date:
    """Regla 46002.C: el tramo de "cuatro meses o menos" comienza el día hábil siguiente al
    viernes anterior al tercer miércoles del cuarto mes previo al mes en que termina la
    negociación."""
    ultimo = ultimo_dia_negociacion_sr3(anio, mes, calendario)
    cuarto = sumar_meses(date(ultimo.year, ultimo.month, 1), -4)
    viernes = tercer_miercoles(cuarto.year, cuarto.month) - timedelta(days=5)
    return calendario.ajustar(viernes + timedelta(days=1), AjusteDiaHabil.SIGUIENTE)


def tick_sr3(fecha: date, anio: int, mes: int, calendario: Calendario,
             especificacion: EspecificacionContrato | None = None) -> float:
    """Tick del SR3 (anio, mes) en ``fecha`` según las Reglas 46002.C y 46002.G."""
    esp = especificacion or sofr_tres_meses_cme()
    return esp.tick(fecha, ultimo_dia_negociacion_sr3(anio, mes, calendario),
                    inicio_tick_cercano=inicio_tick_reducido_sr3(anio, mes, calendario))


def sofr_tres_meses_cme() -> EspecificacionContrato:
    """CME Three-Month SOFR Futures (SR3), verificado contra el rulebook CME, capítulo 460
    (PDF descargado por la usuaria el 28-nov-2026; SHA-256 f27d4d8b…9788c81; ver
    docs/FUENTES_V5.md). Referencias: 46002.B (ACT/360, USD 25 por pb), 46002.C (índice
    100 − R; tick 0,005 = USD 12,50 y 0,0025 = USD 6,25 en el tramo final), 46002.G (último
    día de negociación), 46003.A.1 (trimestre), 46003.A.2 (composición, d_i, días hábiles
    SIFMA), 46003.A.3 (R redondeada a 0,0001 % con empates hacia arriba; último SOFR "as
    first published").

    Siguen siendo DATOS del usuario, no incorporados: el calendario de días hábiles de la
    bolsa (46002.C/G), el de feriados SIFMA para la composición (46003.A.2) y la serie SOFR
    con la primera publicación del último día del trimestre (46003.A.3).
    """
    return EspecificacionContrato(
        nombre="CME Three-Month SOFR Futures (SR3)",
        moneda="USD",
        multiplicador=2_500.0,
        cotizacion=Cotizacion.INDICE_100_MENOS_TASA,
        fuente="CME Rulebook, Chapter 460 (Rules 46002.B/C/G, 46003.A.1/A.2/A.3), PDF local SHA-256 "
               "f27d4d8b2a2060fde0ca5dadc397d74798a0e9a8181ecddbfccc277929788c81; nomenclatura de listado: CME 19-366",
        tick_otros=0.005,
        tick_cercano=0.0025,
        meses_tick_cercano=None,
        inicio_tick_cercano_por_regla=True,
        precision_liquidacion=0.0001,
        modo_redondeo_liquidacion=ROUND_HALF_UP,
        redondeo_sobre_tasa=True,
        elementos_verificados=(
            "USD 25 por pb por contrato (46002.B)", "ACT/360 sobre los días del trimestre (46002.B)",
            "precio = 100 − R (46002.C)", "tick 0,005 = USD 12,50 (46002.C)",
            "tick 0,0025 = USD 6,25 desde el día hábil siguiente al viernes previo al tercer miércoles del cuarto "
            "mes anterior al mes de término (46002.C)",
            "último día de negociación: día hábil anterior al tercer miércoles del mes de entrega (46002.G)",
            "trimestre de referencia (46003.A.1)", "composición diaria con d_i días corridos y D = Σ d_i (46003.A.2)",
            "R redondeada a 0,0001 % con empates hacia arriba, antes de 100 − R (46003.A.3)",
            "último SOFR del trimestre: primera publicación de la FRBNY (46003.A.3)",
        ),
        elementos_reportados_no_verificados=(),
        elementos_no_verificados=(
            "calendario de días hábiles de la bolsa (dato del usuario)",
            "feriados SIFMA para la composición (dato del usuario)",
        ),
    )
