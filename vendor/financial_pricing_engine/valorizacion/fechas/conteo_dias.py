"""Convenciones de conteo de días (*day count conventions*).

Una convención de conteo de días define la fracción de año ``τ(d1, d2)`` con que
se devengan intereses entre dos fechas. Es una cláusula del contrato, no una
propiedad de la tasa: la misma tasa nominal produce intereses distintos según la
convención pactada.

Unidades: el resultado es adimensional (años). Las fechas son ``datetime.date``.

Convenciones implementadas
--------------------------
ACT/360        τ = días reales / 360
ACT/365F       τ = días reales / 365 (fijo, también en años bisiestos)
ACT/ACT ISDA   τ = Σ_años días reales en el año / (365 ó 366 según el año)
30/360         "Bond Basis": D1 = min(d1, 30); D2 = 30 si d2 = 31 y D1 > 29
30E/360        "Eurobond Basis": D1 = min(d1, 30); D2 = min(d2, 30)
30E/360 ISDA   D1 = 30 si d1 es 31 o último día de febrero;
               D2 = 30 si d2 es 31 o último día de febrero, salvo que d2 sea la
               fecha de vencimiento del contrato.
Para las tres convenciones 30: τ = [360(A2−A1) + 30(M2−M1) + (D2−D1)] / 360.

Referencia (citada, no reproducida): ISDA, *2006 ISDA Definitions*, sección 4.16.
Es un documento con licencia que no se consultó; las reglas se implementaron a
partir de su descripción pública habitual y deben contrastarse con una copia
licenciada antes de uso productivo (pendiente declarado en el informe V-1).

Fuera de alcance en V-1: ACT/ACT ICMA (requiere calendario de cupones; llega con
bonos/IRS), ACT/365L, BUS/252.
"""

from __future__ import annotations

import calendar
from datetime import date
from enum import Enum

from .._validacion import validar_fecha
from ..errores import ErrorConvencion


class ConteoDias(Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    TREINTA_360 = "30/360"
    TREINTA_E_360 = "30E/360"
    TREINTA_E_360_ISDA = "30E/360 ISDA"


_ACTUALES = (ConteoDias.ACT_360, ConteoDias.ACT_365F, ConteoDias.ACT_ACT_ISDA)


def _es_fin_de_febrero(d: date) -> bool:
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def _validar(inicio: date, fin: date, conteo: ConteoDias) -> None:
    validar_fecha("inicio", inicio)
    validar_fecha("fin", fin)
    if not isinstance(conteo, ConteoDias):
        raise ErrorConvencion(f"convención de conteo desconocida: {conteo!r}")
    if fin < inicio:
        raise ErrorConvencion(f"fin ({fin}) anterior a inicio ({inicio})")


def dias_devengo(inicio: date, fin: date, conteo: ConteoDias, *, vencimiento: date | None = None) -> int:
    """Numerador de la fracción de año (días contados según la convención)."""
    _validar(inicio, fin, conteo)
    if conteo in _ACTUALES:
        return (fin - inicio).days
    if conteo is ConteoDias.TREINTA_360:
        d1 = min(inicio.day, 30)
        d2 = 30 if (fin.day == 31 and d1 > 29) else fin.day
    elif conteo is ConteoDias.TREINTA_E_360:
        d1 = min(inicio.day, 30)
        d2 = min(fin.day, 30)
    elif conteo is ConteoDias.TREINTA_E_360_ISDA:
        if vencimiento is not None:
            validar_fecha("vencimiento", vencimiento)
        d1 = 30 if (inicio.day == 31 or _es_fin_de_febrero(inicio)) else inicio.day
        es_vencimiento = vencimiento is not None and fin == vencimiento
        if fin.day == 31 or (_es_fin_de_febrero(fin) and not es_vencimiento):
            d2 = 30
        else:
            d2 = fin.day
    else:  # pragma: no cover - el Enum es cerrado
        raise ErrorConvencion(f"convención no implementada: {conteo}")
    return 360 * (fin.year - inicio.year) + 30 * (fin.month - inicio.month) + (d2 - d1)


def _act_act_isda(inicio: date, fin: date) -> float:
    total = 0.0
    tramo = inicio
    while tramo < fin:
        fin_tramo = min(date(tramo.year + 1, 1, 1), fin)
        base = 366 if calendar.isleap(tramo.year) else 365
        total += (fin_tramo - tramo).days / base
        tramo = fin_tramo
    return total


def fraccion_anio(inicio: date, fin: date, conteo: ConteoDias, *, vencimiento: date | None = None) -> float:
    """Fracción de año τ(inicio, fin) según ``conteo``. Exige fin ≥ inicio.

    ``vencimiento`` solo afecta a 30E/360 ISDA (regla del último día de febrero).
    """
    _validar(inicio, fin, conteo)
    if conteo is ConteoDias.ACT_360:
        return (fin - inicio).days / 360.0
    if conteo is ConteoDias.ACT_365F:
        return (fin - inicio).days / 365.0
    if conteo is ConteoDias.ACT_ACT_ISDA:
        return _act_act_isda(inicio, fin)
    return dias_devengo(inicio, fin, conteo, vencimiento=vencimiento) / 360.0
