"""Curva OIS según la "Interest Rate Curve XML Specification (RFRs)" v1.1 (9-ago-2022) de IHS
Markit, sin cambios metodológicos en la v1.3 (15-jun-2026). Copias locales restringidas.

§3.2.1, columna USD (la usa el usuario para la moneda que corresponda):
* spot = fecha de curva + ``dias_spot`` días hábiles del calendario (USD: 2, con NYM);
* pata fija y flotante ACT/360, frecuencia 1Y; ajuste Modified Following con el calendario;
* vencimiento = spot + plazo, ajustado.
§3.2.2: hasta 1Y inclusive, cupón cero; plazos mayores, cupón anual; bootstrap instrumento por
instrumento; DF log-lineal entre nodos (forward constante). La normalización DF(spot) = 1 de la
especificación no cambia los valores relativos: aquí DF(fecha de curva) = 1, con el mismo forward
entre la fecha de curva y el primer nodo.
Las tasas son DATOS del usuario (no se incorporan).
"""

from __future__ import annotations

from datetime import date
from typing import Sequence

from ..curvas.curva import CurvaInterpolada, Interpolacion
from ..errores import ErrorConvencion
from ..fechas.calendario import AjusteDiaHabil, Calendario, sumar_meses
from ..fechas.conteo_dias import ConteoDias
from ..flujos.cronograma import ReglasCronograma, generar_cronograma
from .curva_ois import CotizacionSwapPar, calibrar_curva_ois


def _meses(plazo: str) -> int:
    p = plazo.strip().upper()
    n = int(p.rstrip("MOY"))
    if p.endswith("Y"):
        return 12 * n
    if p.endswith("M") or p.endswith("MO"):
        return n
    raise ErrorConvencion(f"plazo no reconocido: {plazo!r}")


def curva_ois_isda_rfr(fecha_curva: date, tasas: Sequence[tuple[str, float]], calendario: Calendario, *,
                       dias_spot: int = 2, conteo: ConteoDias = ConteoDias.ACT_360, **metadatos) -> CurvaInterpolada:
    """``tasas``: (plazo, tasa par decimal), p. ej. ("1M", 0.0149), ..., ("30Y", 0.0269)."""
    spot = calendario.sumar_dias_habiles(fecha_curva, dias_spot)
    reglas = ReglasCronograma(12, calendario, AjusteDiaHabil.SIGUIENTE_MODIFICADO)
    cots = [CotizacionSwapPar(generar_cronograma(spot, sumar_meses(spot, _meses(p)), reglas), k, conteo)
            for p, k in tasas]
    return calibrar_curva_ois(fecha_curva, cots, Interpolacion.LOG_LINEAL_DF, **metadatos)
