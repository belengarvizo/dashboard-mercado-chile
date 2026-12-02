"""Proyección de la Unidad de Fomento (V-3A).

Metodología (explícita)
-----------------------
1. Si la UF de la fecha T ya está publicada (fijación con T ≤ fv, o valor
   anticipado con T > fv, porque la UF se publica hasta el día 9 del mes
   siguiente), se usa ese valor: es un dato oficial, no una proyección.
2. Si no, se usa la UF forward implícita en las curvas (no arbitraje entre un
   flujo en UF y su equivalente en pesos, la misma condición que ComDer, Anexo 3,
   §615, usa para construir la curva UF):

       UF_fwd(T) = UF(fv) · DF_real(T) / DF_nominal(T)

   DF_real descuenta montos en UF; DF_nominal descuenta pesos. Ambas curvas deben
   ser coherentes con el mismo colateral.

Supuestos: tasas deterministas (sin ajuste de convexidad entre inflación y tasas);
sin estacionalidad explícita de la inflación (la que exista debe estar en la curva
real); la UF de fv es obligatoria (no se proyecta la UF de hoy).

Coherencia: si la curva real se construyó con las UF publicadas (ver
``calibracion.curva_real``), la UF implícita en esos nodos coincide con la
publicada y no hay salto en el horizonte de publicación.
"""

from __future__ import annotations

from datetime import date

from ..curvas.curva import CurvaDescuento
from ..mercado import Mercado


def uf_proyectada(
    mercado: Mercado, fecha: date, curva_real: CurvaDescuento, curva_nominal: CurvaDescuento, indice: str = "UF"
) -> tuple[float, str]:
    """(valor, origen) con origen "publicada" o "implícita en curvas"."""
    publicada = mercado.valor_publicado(indice, fecha)
    if publicada is not None:
        return publicada, "publicada"
    uf_hoy = mercado.fijacion(indice, mercado.fecha_valor)
    return uf_hoy * curva_real.df(fecha) / curva_nominal.df(fecha), "implícita en curvas"
