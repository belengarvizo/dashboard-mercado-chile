"""Liquidación diaria, margen de variación y cuenta de margen (V-5).

Conceptos (no confundir)
------------------------
* **Margen de variación (MV)**: pago diario de ganancias y pérdidas. Es resultado
  REALIZADO: el día t la posición cobra o paga signo·n·m·(P_t − P_{t−1}), con P_0 el precio
  de entrada. Tras cada liquidación el contrato "vuelve a cero".
* **Margen inicial (MI)**: garantía depositada al abrir la posición; no es resultado.
  Se devuelve al cerrar (salvo que se use para cubrir pérdidas). Los montos de MI y de
  mantención los fija la cámara: aquí son parámetros obligatorios, nunca supuestos.
* **Llamado de margen**: si el saldo de la cuenta cae bajo el margen de mantención, se
  exige reponerlo hasta el margen inicial (convención usual de bolsa; parámetro).

Resultado acumulado = Σ MV (antes de intereses). El saldo de la cuenta incluye además los
depósitos de garantía y, si se entrega una tasa, los intereses diarios sobre el saldo
(ACT/360 simple por día; convención de ejemplo, parámetro).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .._validacion import validar_fecha, validar_finito, validar_positivo
from ..errores import ErrorConvencion
from ..instrumentos.base import Posicion


@dataclass(frozen=True)
class DiaLiquidacion:
    fecha: date
    precio_liquidacion: float
    variacion_precio: float
    margen_variacion: float      # resultado realizado del día (signo de la posición)
    resultado_acumulado: float   # Σ margen de variación hasta el día
    intereses: float             # intereses del saldo (0 si no se entrega tasa)
    llamado_margen: float        # depósito exigido ese día para volver al margen inicial
    saldo_cuenta: float          # saldo de la cuenta de margen al cierre del día


def liquidar(
    precios: Sequence[tuple[date, float]],
    precio_entrada: float,
    contratos: float,
    multiplicador: float,
    posicion: Posicion,
    *,
    margen_inicial: float | None = None,
    margen_mantencion: float | None = None,
    tasa_saldo_act360: float | None = None,
) -> list[DiaLiquidacion]:
    """Liquida día a día una posición abierta a ``precio_entrada`` con los precios de liquidación dados."""
    p_prev = validar_finito("precio_entrada", precio_entrada)
    n = validar_positivo("contratos", contratos)
    m = validar_positivo("multiplicador", multiplicador)
    if (margen_inicial is None) != (margen_mantencion is None):
        raise ErrorConvencion("margen inicial y de mantención van juntos (ambos o ninguno)")
    if margen_inicial is not None:
        mi, mm = validar_positivo("margen_inicial", margen_inicial), validar_positivo("margen_mantencion", margen_mantencion)
        if mm > mi:
            raise ErrorConvencion("el margen de mantención no puede superar al inicial")
        saldo = mi * n
    else:
        mi = mm = None
        saldo = 0.0
    fechas = [validar_fecha("fecha", f) for f, _ in precios]
    if any(b <= a for a, b in zip(fechas, fechas[1:])):
        raise ErrorConvencion("las fechas de liquidación deben ser estrictamente crecientes")
    salida, acumulado, f_prev = [], 0.0, None
    for f, p in precios:
        p = validar_finito("precio de liquidación", p)
        intereses = 0.0
        if tasa_saldo_act360 is not None and f_prev is not None:
            intereses = saldo * validar_finito("tasa", tasa_saldo_act360) * (f - f_prev).days / 360.0
        mv = posicion.signo * n * m * (p - p_prev)
        acumulado += mv
        saldo += intereses + mv
        llamado = 0.0
        if mi is not None and saldo < mm * n:
            llamado = mi * n - saldo
            saldo += llamado
        salida.append(DiaLiquidacion(f, p, p - p_prev, mv, acumulado, intereses, llamado, saldo))
        p_prev, f_prev = p, f
    return salida


def capitalizar(flujos: Sequence[tuple[date, float]], fecha_final: date, tasa_continua_act365: float) -> float:
    """Valor en ``fecha_final`` de flujos reinvertidos a una tasa continua constante (ACT/365F)."""
    r = validar_finito("tasa", tasa_continua_act365)
    return math.fsum(c * math.exp(r * (fecha_final - f).days / 365.0) for f, c in flujos)
