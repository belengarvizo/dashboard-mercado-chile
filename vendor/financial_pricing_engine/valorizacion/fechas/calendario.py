"""Calendarios de días hábiles y convenciones de ajuste.

La biblioteca NO incluye feriados de ningún país: los feriados vencen y cambian
por ley, y no deben quedar fijos en el código. Quien usa la biblioteca entrega el
conjunto de feriados (con su fuente) al construir el ``Calendario``.

Convenciones de ajuste (*business day conventions*):
  SIN_AJUSTE            la fecha no se mueve
  SIGUIENTE             primer día hábil posterior (*Following*)
  SIGUIENTE_MODIFICADO  como SIGUIENTE, salvo que cambie de mes: entonces ANTERIOR
                        (*Modified Following*)
  ANTERIOR              primer día hábil anterior (*Preceding*)
  ANTERIOR_MODIFICADO   como ANTERIOR, salvo que cambie de mes: entonces SIGUIENTE
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum

from .._validacion import validar_fecha
from ..errores import ErrorConvencion


class AjusteDiaHabil(Enum):
    SIN_AJUSTE = "sin ajuste"
    SIGUIENTE = "siguiente"
    SIGUIENTE_MODIFICADO = "siguiente modificado"
    ANTERIOR = "anterior"
    ANTERIOR_MODIFICADO = "anterior modificado"


_UN_DIA = timedelta(days=1)


@dataclass(frozen=True)
class Calendario:
    """Calendario = días de fin de semana + feriados explícitos (sin datos incorporados)."""

    nombre: str
    feriados: frozenset[date] = field(default_factory=frozenset)
    fines_de_semana: frozenset[int] = frozenset({5, 6})  # 5 = sábado, 6 = domingo

    def __post_init__(self) -> None:
        feriados = frozenset(self.feriados)
        for f in feriados:
            validar_fecha("feriado", f)
        fines = frozenset(self.fines_de_semana)
        if not fines <= set(range(7)) or len(fines) >= 7:
            raise ErrorConvencion("fines_de_semana debe ser un subconjunto propio de {0..6}")
        object.__setattr__(self, "feriados", feriados)
        object.__setattr__(self, "fines_de_semana", fines)

    def es_habil(self, d: date) -> bool:
        validar_fecha("fecha", d)
        return d.weekday() not in self.fines_de_semana and d not in self.feriados

    def _siguiente(self, d: date) -> date:
        while not self.es_habil(d):
            d += _UN_DIA
        return d

    def _anterior(self, d: date) -> date:
        while not self.es_habil(d):
            d -= _UN_DIA
        return d

    def ajustar(self, d: date, convencion: AjusteDiaHabil) -> date:
        validar_fecha("fecha", d)
        if convencion is AjusteDiaHabil.SIN_AJUSTE:
            return d
        if convencion is AjusteDiaHabil.SIGUIENTE:
            return self._siguiente(d)
        if convencion is AjusteDiaHabil.ANTERIOR:
            return self._anterior(d)
        if convencion is AjusteDiaHabil.SIGUIENTE_MODIFICADO:
            s = self._siguiente(d)
            return s if s.month == d.month else self._anterior(d)
        if convencion is AjusteDiaHabil.ANTERIOR_MODIFICADO:
            a = self._anterior(d)
            return a if a.month == d.month else self._siguiente(d)
        raise ErrorConvencion(f"convención de ajuste desconocida: {convencion!r}")

    def sumar_dias_habiles(self, d: date, n: int) -> date:
        """Avanza (n > 0) o retrocede (n < 0) n días hábiles. Con n = 0 devuelve d."""
        validar_fecha("fecha", d)
        if not isinstance(n, int) or isinstance(n, bool):
            raise ErrorConvencion("n debe ser entero")
        paso = _UN_DIA if n >= 0 else -_UN_DIA
        restantes = abs(n)
        while restantes:
            d += paso
            if self.es_habil(d):
                restantes -= 1
        return d


def sumar_meses(d: date, n: int, *, fin_de_mes: bool = False) -> date:
    """Suma n meses calendario. Si el día no existe se usa el último del mes.

    Con ``fin_de_mes=True`` y d igual al último día de su mes, el resultado es el
    último día del mes de destino (regla *end-of-month*).
    """
    validar_fecha("fecha", d)
    if not isinstance(n, int) or isinstance(n, bool):
        raise ErrorConvencion("n debe ser entero")
    anio, mes0 = divmod(d.year * 12 + (d.month - 1) + n, 12)
    mes = mes0 + 1
    ultimo = calendar.monthrange(anio, mes)[1]
    if fin_de_mes and d.day == calendar.monthrange(d.year, d.month)[1]:
        return date(anio, mes, ultimo)
    return date(anio, mes, min(d.day, ultimo))
