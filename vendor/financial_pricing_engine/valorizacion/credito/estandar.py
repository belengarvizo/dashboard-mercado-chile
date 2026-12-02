"""Convenciones estándar de CDS single-name y conversión de spread convencional (V-6, cierre).

Cada configuración declara la procedencia de cada campo. Fuentes (copias locales
restringidas; ver docs/FUENTES_VALIDACION_ISDA.md):
* FEE: "ISDA Standard Model Settings for Fee Computations" (cdsmodel.com, impresa el 28-nov-2026).
* SCE: "Standard CDS Examples" (ISDA/Markit).
* GRID: RFR Test Grids USD SOFR del 21 y 22-jun-2022 (observación, no regla escrita).

Lo que no está verificado para una configuración queda en None y la función lo EXIGE como
argumento. Nunca se rellena con otra región.

Dos recuperaciones que no se mezclan:
* ``recuperacion_convencional``: número de la convención de cotización. Solo sirve para
  convertir un spread cotizado en upfront.
* Recuperación económica: estimación del usuario para valorizar (``CDS.recuperacion``).
  Nunca se toma de esta tabla.
El 25 % latinoamericano NO es una predicción de la recuperación efectiva de ninguna empresa
chilena ni del soberano.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from .._validacion import validar_fecha, validar_finito, validar_positivo
from ..curvas.curva import CurvaInterpolada, CurvaPlana, Interpolacion
from ..errores import ErrorConvencion, ErrorDatosMercado
from ..fechas.calendario import AjusteDiaHabil, Calendario, sumar_meses
from ..fechas.conteo_dias import ConteoDias
from ..flujos.cronograma import Periodo
from ..mercado import Mercado
from .cds import CDS, ConvencionTiempo, DevengoEnDefault, LadoProteccion
from .supervivencia import CurvaSupervivencia, MedidaProbabilidad

ADVERTENCIA_RECUPERACION = (
    "La recuperación convencional es un número de la convención de cotización de ISDA para convertir "
    "spreads en upfront. No es una estimación de la recuperación efectiva de ninguna empresa o soberano "
    "(depende de la prelación, las garantías, la jurisdicción y el proceso de quiebra).")


class Subordinacion(Enum):
    SENIOR = "sénior / Tier 1"
    SUBORDINADA = "subordinada"


@dataclass(frozen=True)
class ConvencionCDS:
    nombre: str
    tipo_transaccion_isda: str | None
    cupones_pb: tuple[int, ...] | None
    recuperacion_convencional: Mapping[Subordinacion, float]
    nombre_calendario: str | None          # None = no verificado: el usuario debe entregar el calendario
    dias_liquidacion: int | None           # None = no verificado
    conteo: ConteoDias = ConteoDias.ACT_360
    convencion_tiempo: ConvencionTiempo = ConvencionTiempo.FIN_DE_DIA
    devengo_en_default: DevengoEnDefault = DevengoEnDefault.MEDIO_DIA_ISDA
    procedencia: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "recuperacion_convencional", MappingProxyType(dict(self.recuperacion_convencional)))
        object.__setattr__(self, "procedencia", MappingProxyType(dict(self.procedencia)))


_COMUN = {
    "fechas": "SCE §1-2: vencimientos el 20 de mar/jun/sep/dic sin ajustar; pagos ajustados al siguiente día hábil",
    "devengo": "SCE §3: ACT/360; del pago anterior al pago − 1; el último período incluye el vencimiento",
    "primer_pago": "SCE §5: primera fecha de pago posterior a T+1 corrido",
    "tiempo": "SCE, supuestos del conversor 2: el riesgo empieza al fin de T; reproducción de GRID",
    "devengo_en_default": "fórmula 'original ISDA' (ω = 1/730), OpenGamma Strata (secundaria); reproducción de GRID",
    "curva_credito": "FEE: Constant Hazard Rate; instrumento de ajuste idéntico al valorizado",
}

NORTEAMERICA_CORPORATIVO = ConvencionCDS(
    "CDS corporativo norteamericano", "Standard North American Corporate", (100, 500),
    {Subordinacion.SENIOR: 0.40, Subordinacion.SUBORDINADA: 0.20}, "NYM", 3,
    procedencia={**_COMUN, "cupones_y_recuperacion": "FEE (tabla de tipos de transacción)",
                 "calendario": "FEE: NYM desde el 20-jun-2022; antes solo fines de semana",
                 "liquidacion": "OBSERVADO en GRID USD (T+3 hábiles NYM); no aparece como regla en los documentos leídos"})

_LATAM_PROC = {**_COMUN, "cupones_y_recuperacion": "FEE (tabla de tipos de transacción)",
               "calendario": "NO VERIFICADO: FEE no dice qué calendario usa este tipo; debe entregarlo el usuario",
               "liquidacion": "NO VERIFICADO: debe entregarla el usuario"}
LATAM_CORPORATIVO_B = ConvencionCDS(
    "CDS corporativo latinoamericano (B)", "Standard Latin America Corporate B", (100, 500),
    {Subordinacion.SENIOR: 0.25, Subordinacion.SUBORDINADA: 0.25}, None, None, procedencia=_LATAM_PROC)
LATAM_CORPORATIVO_BL = ConvencionCDS(
    "CDS corporativo latinoamericano (BL)", "Standard Latin America Corporate BL", (100, 500),
    {Subordinacion.SENIOR: 0.25, Subordinacion.SUBORDINADA: 0.25}, None, None, procedencia=_LATAM_PROC)
LATAM_SOBERANO = ConvencionCDS(
    "CDS soberano latinoamericano", "Standard Latin America Sovereign", (100, 500),
    {Subordinacion.SENIOR: 0.25, Subordinacion.SUBORDINADA: 0.25}, None, None, procedencia=_LATAM_PROC)


def personalizada(nombre: str, recuperacion_convencional: Mapping[Subordinacion, float], *,
                  cupones_pb: tuple[int, ...] | None = None, conteo: ConteoDias = ConteoDias.ACT_360,
                  convencion_tiempo: ConvencionTiempo = ConvencionTiempo.INICIO_DE_DIA,
                  devengo_en_default: DevengoEnDefault = DevengoEnDefault.CONTINUO) -> ConvencionCDS:
    """Configuración del usuario: todo declarado por él; calendario y liquidación se entregan al usar."""
    for r in recuperacion_convencional.values():
        if not 0.0 <= validar_finito("recuperación", r) < 1.0:
            raise ErrorConvencion("recuperación fuera de [0, 1)")
    return ConvencionCDS(nombre, None, cupones_pb, recuperacion_convencional, None, None, conteo, convencion_tiempo,
                         devengo_en_default, {"todo": "declarado por el usuario"})


CONVENCIONES = MappingProxyType({c.tipo_transaccion_isda: c for c in (
    NORTEAMERICA_CORPORATIVO, LATAM_CORPORATIVO_B, LATAM_CORPORATIVO_BL, LATAM_SOBERANO)})


# ----------------------------------------------------------------------------- cronograma
def cronograma_cds_estandar(fecha_operacion: date, vencimiento: date, calendario: Calendario) -> tuple[Periodo, ...]:
    """SCE §1-3 y §5. ``vencimiento``: día 20 de mar/jun/sep/dic, sin ajustar."""
    validar_fecha("fecha_operacion", fecha_operacion)
    validar_fecha("vencimiento", vencimiento)
    if vencimiento.day != 20 or vencimiento.month not in (3, 6, 9, 12):
        raise ErrorConvencion("el vencimiento estándar es el 20 de marzo, junio, septiembre o diciembre (sin ajustar)")
    paso = fecha_operacion + timedelta(days=1)
    sig = AjusteDiaHabil.SIGUIENTE
    imm, d = [], date(fecha_operacion.year - 1, 12, 20)
    while d <= vencimiento:
        imm.append(d)
        d = sumar_meses(d, 3)
    try:
        k = next(i for i, x in enumerate(imm) if calendario.ajustar(x, sig) > paso)
    except StopIteration:
        raise ErrorConvencion("el contrato vence antes del primer pago posterior a T+1") from None
    nodos = imm[k - 1:]
    return tuple(Periodo(calendario.ajustar(a, sig),
                         b + timedelta(days=1) if b == vencimiento else calendario.ajustar(b, sig),
                         calendario.ajustar(b, sig)) for a, b in zip(nodos, nodos[1:]))


# ----------------------------------------------------------------------------- conversión
@dataclass(frozen=True)
class ResultadoConversion:
    convencion: str
    intensidad_plana: float
    recuperacion_convencional: float
    upfront_limpio: float            # fracción del nocional, la paga el comprador si es positiva
    precio_limpio: float             # 100·(1 − upfront limpio)
    devengado: float                 # monto (moneda) que el vendedor paga al comprador en la liquidación
    dias_devengo: int
    importe_liquidacion_comprador: float  # monto que PAGA el comprador (negativo: recibe)
    fecha_inicio_riesgo: date
    fecha_liquidacion: date
    advertencias: tuple[str, ...]


def _paso_exacto(curva) -> int:
    exacta = isinstance(curva, CurvaPlana) or (isinstance(curva, CurvaInterpolada)
                                               and curva.interpolacion is Interpolacion.LOG_LINEAL_DF)
    return 100_000 if exacta else 1


def convertir_spread_convencional(
    convencion: ConvencionCDS, subordinacion: Subordinacion, mercado: Mercado, curva_descuento: str,
    vencimiento: date, cupon_pb: float, spread_cotizado_pb: float, nocional: float, calendario: Calendario,
    *, dias_liquidacion: int | None = None, moneda: str = "USD",
) -> ResultadoConversion:
    """Spread convencional cotizado → upfront limpio, precio limpio, devengado e importe en la liquidación.

    Fecha de operación = fecha de curva = fecha valor del mercado (FEE). Intensidad PLANA
    calibrada para que el mismo contrato con cupón = spread cotizado tenga upfront limpio 0.
    """
    t = mercado.fecha_valor
    if convencion.cupones_pb is not None and cupon_pb not in convencion.cupones_pb:
        raise ErrorConvencion(f"{convencion.nombre}: cupón {cupon_pb} pb no estandarizado {convencion.cupones_pb}")
    try:
        rec = convencion.recuperacion_convencional[subordinacion]
    except KeyError:
        raise ErrorConvencion(f"{convencion.nombre}: sin recuperación convencional para {subordinacion.value}") from None
    n_liq = dias_liquidacion if dias_liquidacion is not None else convencion.dias_liquidacion
    if n_liq is None:
        raise ErrorConvencion(f"{convencion.nombre}: días de liquidación no verificados; entréguelos")
    validar_positivo("nocional", nocional)
    liq = calendario.sumar_dias_habiles(t, n_liq)
    per = cronograma_cds_estandar(t, vencimiento, calendario)
    paso = _paso_exacto(mercado.curva(curva_descuento))
    plantilla = CDS(curva_descuento, "__conv__", per, nocional, spread_cotizado_pb * 1e-4, rec,
                    LadoProteccion.COMPRADOR, t + timedelta(days=1), convencion.conteo, True, moneda, paso,
                    convencion.convencion_tiempo, convencion.devengo_en_default)
    fin = vencimiento + timedelta(days=400)

    def upfront(h: float, cupon: float) -> float:
        m = mercado.con_curva_credito("__conv__", CurvaSupervivencia.constante(t, h, fin, medida=MedidaProbabilidad.NEUTRAL_AL_RIESGO))
        return plantilla.con_cupon(cupon).upfront_limpio_en_liquidacion(m, liq)

    s = spread_cotizado_pb * 1e-4
    a, b = 0.0, 10.0
    fa, fb = upfront(a, s), upfront(b, s)
    if not fa <= 0.0 <= fb:
        raise ErrorDatosMercado("el spread cotizado no admite una intensidad plana en [0, 10]")
    h, lado = a, 0
    for _ in range(300):  # Illinois
        h = b - fb * (b - a) / (fb - fa) if fb != fa else 0.5 * (a + b)
        fh = upfront(h, s)
        if abs(fh) < 1e-16 or b - a < 1e-15:
            break
        if fh < 0:
            a, fa = h, fh
            if lado == -1:
                fb *= 0.5
            lado = -1
        else:
            b, fb = h, fh
            if lado == 1:
                fa *= 0.5
            lado = 1
    m = mercado.con_curva_credito("__conv__", CurvaSupervivencia.constante(t, h, fin, medida=MedidaProbabilidad.NEUTRAL_AL_RIESGO))
    contrato = plantilla.con_cupon(cupon_pb * 1e-4)
    u = contrato.upfront_limpio_en_liquidacion(m, liq)
    dias = (contrato._corte_devengado(t) - per[0].inicio_devengo).days
    adv = [ADVERTENCIA_RECUPERACION]
    if convencion.nombre_calendario is None:
        adv.append("Calendario y liquidación de este tipo de transacción no verificados: los entregó el usuario.")
    return ResultadoConversion(
        convencion.nombre, h, rec, u, 100.0 * (1.0 - u), nocional * contrato.cupon * contrato.fraccion_devengada(m), dias,
        -contrato.importe_liquidacion(m, liq), t + timedelta(days=1), liq, tuple(adv))
