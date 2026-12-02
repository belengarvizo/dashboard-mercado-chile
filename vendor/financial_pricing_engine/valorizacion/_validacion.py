"""Validaciones comunes (uso interno)."""

from __future__ import annotations

import math
from datetime import date, datetime

from .errores import ErrorConvencion


def validar_fecha(nombre: str, valor: object) -> date:
    """Exige un ``datetime.date`` puro (sin componente horario)."""
    if isinstance(valor, datetime) or not isinstance(valor, date):
        raise ErrorConvencion(f"{nombre} debe ser datetime.date (sin hora); se recibió {valor!r}")
    return valor


def validar_finito(nombre: str, valor: object) -> float:
    """Exige un número real finito y lo devuelve como float."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ErrorConvencion(f"{nombre} debe ser numérico; se recibió {valor!r}")
    x = float(valor)
    if not math.isfinite(x):
        raise ErrorConvencion(f"{nombre} debe ser finito; se recibió {valor!r}")
    return x


def validar_positivo(nombre: str, valor: object) -> float:
    x = validar_finito(nombre, valor)
    if x <= 0.0:
        raise ErrorConvencion(f"{nombre} debe ser estrictamente positivo; se recibió {valor!r}")
    return x
