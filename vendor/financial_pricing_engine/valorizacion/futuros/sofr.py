"""Tasa compuesta del trimestre de referencia desde tasas overnight diarias (V-5).

R = [ Π_i (1 + r_i·d_i/360) − 1 ] · 360 / D

* i recorre los días hábiles del calendario en [inicio, fin);
* r_i es la tasa publicada para el día hábil i (decimal);
* d_i son los días CORRIDOS desde el día hábil i hasta el siguiente día hábil (o hasta
  ``fin``): así la tasa del viernes cubre sábado y domingo, y la de la víspera de un
  feriado cubre el feriado (tratamiento de días no hábiles);
* D = fin − inicio en días corridos (ACT/360).

Composición ACT/360 durante el trimestre: reportada por la usuaria desde la página de
especificaciones de CME (no verificada por Claude, ver docs/FUENTES_V5.md). Es la misma
aritmética que un índice compuesto (I(fin)/I(inicio)): ambas rutas se comparan en las pruebas.
Si falta la tasa de un día hábil, se lanza ErrorFijacionFaltante (no se rellena).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Mapping

from .._validacion import validar_fecha, validar_finito
from ..errores import ErrorConvencion, ErrorFijacionFaltante
from ..fechas.calendario import Calendario


def factor_compuesto_diario(tasas: Mapping[date, float], calendario: Calendario, inicio: date, fin: date) -> float:
    validar_fecha("inicio", inicio)
    validar_fecha("fin", fin)
    if fin <= inicio:
        raise ErrorConvencion("período vacío")
    habiles = []
    d = inicio
    while d < fin:
        if calendario.es_habil(d):
            habiles.append(d)
        d += timedelta(days=1)
    if not habiles or habiles[0] != inicio:
        raise ErrorConvencion("el período debe comenzar en un día hábil del calendario")
    factor = 1.0
    for k, dia in enumerate(habiles):
        siguiente = habiles[k + 1] if k + 1 < len(habiles) else fin
        if dia not in tasas:
            raise ErrorFijacionFaltante(f"falta la tasa overnight del día hábil {dia}; no se rellena")
        factor *= 1.0 + validar_finito("tasa", tasas[dia]) * (siguiente - dia).days / 360.0
    return factor


def tasa_compuesta_diaria(tasas: Mapping[date, float], calendario: Calendario, inicio: date, fin: date) -> float:
    return (factor_compuesto_diario(tasas, calendario, inicio, fin) - 1.0) * 360.0 / (fin - inicio).days


def pesos_por_dia(calendario: Calendario, inicio: date, fin: date) -> dict[date, int]:
    """d_i de cada día hábil (para inspección): días corridos que cubre su tasa."""
    habiles = [inicio + timedelta(days=k) for k in range((fin - inicio).days)
               if calendario.es_habil(inicio + timedelta(days=k))]
    return {dia: ((habiles[k + 1] if k + 1 < len(habiles) else fin) - dia).days for k, dia in enumerate(habiles)}
