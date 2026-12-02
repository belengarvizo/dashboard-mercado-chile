"""Cronogramas de flujos: fechas de fijación, devengo y pago (V-2).

Tres fechas distintas por período
---------------------------------
* **Devengo** [inicio_devengo, fin_devengo): intervalo en que corren intereses;
  define la fracción de año τ.
* **Pago** (fecha_pago): día en que se liquida el flujo. Puede ir n días hábiles
  después de fin_devengo (desfase de pago).
* **Fijación** (fecha_fijacion): día en que se observa la tasa de un período a
  plazo (tipo TAB o IBOR), normalmente n días hábiles antes de inicio_devengo.
  Las patas overnight compuestas (tipo ICP) no tienen una fijación única: se
  observan en las fechas de devengo, y fecha_fijacion queda en None.

Generación
----------
Las fechas no ajustadas se generan desde un ancla (el vencimiento, hacia atrás,
si el período irregular va al inicio; el inicio, hacia adelante, si va al final),
siempre como ancla ± k·frecuencia meses, para no acumular deriva de días. El
período irregular puede ser corto o largo (fusionado con el regular vecino).
Luego se ajustan por día hábil. ``frecuencia_meses = 0`` produce un único período
(cero cupón).

Las convenciones concretas de cada mercado (frecuencia, ajuste, desfases) son
parámetros: este módulo no presume ninguna.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from .._validacion import validar_fecha
from ..errores import ErrorConvencion
from ..fechas.calendario import AjusteDiaHabil, Calendario, sumar_meses


class PeriodoIrregular(Enum):
    CORTO_INICIAL = "corto inicial"
    LARGO_INICIAL = "largo inicial"
    CORTO_FINAL = "corto final"
    LARGO_FINAL = "largo final"


@dataclass(frozen=True)
class Periodo:
    inicio_devengo: date
    fin_devengo: date
    fecha_pago: date
    fecha_fijacion: date | None = None

    def __post_init__(self) -> None:
        validar_fecha("inicio_devengo", self.inicio_devengo)
        validar_fecha("fin_devengo", self.fin_devengo)
        validar_fecha("fecha_pago", self.fecha_pago)
        if self.fin_devengo <= self.inicio_devengo:
            raise ErrorConvencion(f"período sin devengo: {self.inicio_devengo} → {self.fin_devengo}")
        # Con devengo no ajustado, el pago ajustado puede caer antes del fin de devengo
        # (p. ej. fin sábado 31, pago viernes 30 por "siguiente modificado"). Se exige
        # solo que el pago sea posterior al inicio (V-2 no modela pago anticipado).
        if self.fecha_pago <= self.inicio_devengo:
            raise ErrorConvencion("el pago debe ser posterior al inicio del devengo")
        if self.fecha_fijacion is not None:
            validar_fecha("fecha_fijacion", self.fecha_fijacion)
            if self.fecha_fijacion > self.inicio_devengo:
                raise ErrorConvencion("la fijación de una tasa a plazo no puede ser posterior al inicio del devengo")


@dataclass(frozen=True)
class ReglasCronograma:
    frecuencia_meses: int
    calendario: Calendario
    ajuste: AjusteDiaHabil = AjusteDiaHabil.SIGUIENTE_MODIFICADO
    irregular: PeriodoIrregular = PeriodoIrregular.CORTO_INICIAL
    fin_de_mes: bool = False
    desfase_pago: int = 0
    desfase_fijacion: int | None = None
    ajustar_devengo: bool = True

    def __post_init__(self) -> None:
        for nombre in ("frecuencia_meses", "desfase_pago"):
            v = getattr(self, nombre)
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise ErrorConvencion(f"{nombre} debe ser entero ≥ 0")
        if self.desfase_fijacion is not None and (
            not isinstance(self.desfase_fijacion, int) or self.desfase_fijacion < 0
        ):
            raise ErrorConvencion("desfase_fijacion debe ser entero ≥ 0 o None")


def _fechas_no_ajustadas(inicio: date, fin: date, r: ReglasCronograma) -> list[date]:
    if r.frecuencia_meses == 0:
        return [inicio, fin]
    f = r.frecuencia_meses
    if r.irregular in (PeriodoIrregular.CORTO_INICIAL, PeriodoIrregular.LARGO_INICIAL):
        internas, k = [], 1
        while (d := sumar_meses(fin, -k * f, fin_de_mes=r.fin_de_mes)) > inicio:
            internas.append(d)
            k += 1
        irregular = d != inicio
        fechas = [inicio, *reversed(internas), fin]
        if irregular and r.irregular is PeriodoIrregular.LARGO_INICIAL and len(fechas) > 2:
            del fechas[1]
        return fechas
    internas, k = [], 1
    while (d := sumar_meses(inicio, k * f, fin_de_mes=r.fin_de_mes)) < fin:
        internas.append(d)
        k += 1
    irregular = d != fin
    fechas = [inicio, *internas, fin]
    if irregular and r.irregular is PeriodoIrregular.LARGO_FINAL and len(fechas) > 2:
        del fechas[-2]
    return fechas


def generar_cronograma(inicio: date, fin: date, reglas: ReglasCronograma) -> tuple[Periodo, ...]:
    validar_fecha("inicio", inicio)
    validar_fecha("fin", fin)
    if fin <= inicio:
        raise ErrorConvencion("el vencimiento debe ser posterior al inicio")
    cal = reglas.calendario
    brutas = _fechas_no_ajustadas(inicio, fin, reglas)
    ajustadas = [cal.ajustar(d, reglas.ajuste) for d in brutas]
    devengo = ajustadas if reglas.ajustar_devengo else brutas
    if any(b <= a for a, b in zip(devengo, devengo[1:])):
        raise ErrorConvencion("el ajuste de días hábiles colapsó dos fechas de devengo; revise el calendario")
    periodos = []
    for i in range(len(brutas) - 1):
        pago = cal.sumar_dias_habiles(ajustadas[i + 1], reglas.desfase_pago)
        fijacion = None
        if reglas.desfase_fijacion is not None:
            fijacion = cal.sumar_dias_habiles(ajustadas[i], -reglas.desfase_fijacion)
        periodos.append(Periodo(devengo[i], devengo[i + 1], pago, fijacion))
    return tuple(periodos)
