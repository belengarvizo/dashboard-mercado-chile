"""Índice Cámara Promedio (ICP): cálculo diario y redondeo (V-2).

Fuente verificada (ver docs/FUENTES_SPC.md): Chilean Benchmark Facility (CBF),
"Reglamento Índice de Cámara Promedio e Índice de Cámara Promedio Real",
noviembre 2019, §5.1, y "Metodologías de Cálculo TAB Nominal, TAB UF, TADO, ICP e
ICP (Real)", diciembre 2021, §5.1 y nota 15. Se cita; no se reproduce su texto.

Fórmula (aritmética del índice, en Decimal para ser exacta y determinista):

    ICP_i = redondear_2( ICP_{i−1} · (1 + TIB_{i−1} · N / 36 000) )

* TIB_{i−1}: tasa interbancaria promedio (en %, anual simple base 360) del día
  hábil bancario anterior a i, publicada por el Banco Central de Chile.
* N: días corridos desde el día hábil bancario anterior hasta i (1 en general;
  3 tras un fin de semana, etc.).
* redondear_2: dos decimales, "mitad hacia cero" (*round half towards zero*), que
  para valores positivos coincide con ``decimal.ROUND_HALF_DOWN``. No es el
  redondeo de ``round()`` de Python (mitad al par) ni "mitad hacia arriba".
* Valor inicial: 10 000,00 el 2-sep-2002.

Lo que este módulo NO hace: si falta la TIB de un día, no la inventa ni la
reemplaza por la TPM (esa sustitución es una decisión del administrador del
índice, CBF, y queda reflejada en el ICP publicado). Lanza ErrorFijacionFaltante.
Para valorizar contratos reales debe usarse el ICP publicado; esta función sirve
para auditar la aritmética y para escenarios hipotéticos.

Aplicabilidad temporal (protección)
-----------------------------------
Tres fechas distintas, cada una con su respaldo:
* **Inicio de la administración por CBF: 18-nov-2019.** Reglamento ICP de CBF (nov-2019),
  §6 "Norma Transitoria" y nota 2: transición desde la Asociación de Bancos; deja sin efecto
  el reglamento que regía desde el 16-jun-2017. Dice que el ICP "se aproximará al segundo
  decimal", sin regla de desempate.
* **Vigencia de la metodología documentada: 1-jul-2021.** "Metodologías de Cálculo" de CBF
  (documento fechado en dic-2021), §8 "Efectos": "Los procedimientos detallados en este
  documento entrarán en vigencia el 1 de julio de 2021".
* **Vigencia de la regla concreta de redondeo ("Round half towards zero", nota 15, también
  para el ICP Real): la misma, 1-jul-2021,** porque está en ese documento. No se leyó una
  versión anterior: la regla pudo existir antes, pero no está documentada aquí.

No se afirma ningún cambio metodológico histórico distinto de lo documentado (EEE N° 56 del
BCCh describe una fórmula anterior con tasa mensual redondeada). Por eso ``serie_icp``, que
RECONSTRUYE el índice, rechaza series que empiecen antes de ``FECHA_APLICABILIDAD_VERIFICADA``
(límite conservador). Esto no bloquea contratos antiguos: se valorizan con el ICP PUBLICADO
como fijación (``Mercado.fijaciones``), sin reconstruirlo. ``siguiente_icp`` no recibe fechas:
quien lo use para fechas anteriores asume la responsabilidad de que la fórmula aplique.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_DOWN, Decimal, localcontext
from typing import Mapping

from .._validacion import validar_fecha
from ..errores import ErrorConvencion, ErrorFijacionFaltante
from ..fechas.calendario import Calendario

_CENTESIMO = Decimal("0.01")

#: Factor inicial del ICP Real (CBF, Metodologías dic-2021 §5.2; Reglamento nov-2019 §5.2:
#: FI = ICP(02/09/2002) / UF(02/09/2002) / 10 000).
FACTOR_INICIAL_ICP_REAL = Decimal("0.000060996698")

#: Desde esta fecha está verificada la metodología completa de CBF (fórmula y redondeo
#: "mitad hacia cero"): Metodologías de Cálculo, dic-2021, §8 "Efectos".
FECHA_APLICABILIDAD_VERIFICADA = date(2021, 7, 1)

#: Inicio de la administración del ICP por CBF (Reglamento ICP, §6). Solo documental: no
#: habilita la reconstrucción, porque la regla de desempate no está documentada para esa fecha.
FECHA_INICIO_ADMINISTRACION_CBF = date(2019, 11, 18)


def _a_decimal(nombre: str, x: object) -> Decimal:
    if isinstance(x, bool) or not isinstance(x, (int, float, str, Decimal)):
        raise ErrorConvencion(f"{nombre} debe ser numérico; se recibió {x!r}")
    d = Decimal(str(x)) if not isinstance(x, Decimal) else x
    if not d.is_finite():
        raise ErrorConvencion(f"{nombre} no finito")
    return d


def siguiente_icp(icp_anterior: object, tib_porcentaje: object, n_dias: int) -> Decimal:
    """ICP del día i a partir del ICP y la TIB (en %) del día hábil anterior."""
    if not isinstance(n_dias, int) or isinstance(n_dias, bool) or n_dias < 1:
        raise ErrorConvencion("n_dias debe ser entero ≥ 1")
    icp = _a_decimal("icp_anterior", icp_anterior)
    tib = _a_decimal("tib_porcentaje", tib_porcentaje)
    if icp <= 0:
        raise ErrorConvencion("el ICP debe ser positivo")
    with localcontext() as ctx:
        ctx.prec = 60
        bruto = icp * (Decimal(1) + tib * n_dias / Decimal(36000))
        return bruto.quantize(_CENTESIMO, rounding=ROUND_HALF_DOWN)


def icp_real_desde_numerador(numerador: object, uf_dia: object, fi: Decimal = FACTOR_INICIAL_ICP_REAL) -> Decimal:
    """ICP Real del día i (CBF §5.2): redondear_2( redondear_2(numerador) / UF_i / FI ).

    numerador = ICP_{i−1}·(1 + TIB·N/36 000), que CBF redondea a 2 decimales antes de
    aplicar UF y FI (nota 17); el resultado también se redondea a 2 decimales con
    "mitad hacia cero" (nota 15). Sirve para AUDITAR el ICP Real publicado; los
    contratos deben valorizarse con la serie ICP Real publicada.
    """
    num = _a_decimal("numerador", numerador).quantize(_CENTESIMO, rounding=ROUND_HALF_DOWN)
    uf = _a_decimal("uf_dia", uf_dia)
    if uf <= 0 or num <= 0:
        raise ErrorConvencion("numerador y UF deben ser positivos")
    with localcontext() as ctx:
        ctx.prec = 60
        return (num / uf / fi).quantize(_CENTESIMO, rounding=ROUND_HALF_DOWN)


def siguiente_icp_real(icp_anterior: object, tib_porcentaje: object, n_dias: int, uf_dia: object) -> Decimal:
    """ICP Real del día i desde el ICP NOMINAL del día hábil anterior, la TIB y la UF del día i."""
    if not isinstance(n_dias, int) or isinstance(n_dias, bool) or n_dias < 1:
        raise ErrorConvencion("n_dias debe ser entero ≥ 1")
    icp = _a_decimal("icp_anterior", icp_anterior)
    tib = _a_decimal("tib_porcentaje", tib_porcentaje)
    with localcontext() as ctx:
        ctx.prec = 60
        numerador = icp * (Decimal(1) + tib * n_dias / Decimal(36000))
    return icp_real_desde_numerador(numerador, uf_dia)


def serie_icp(
    icp_inicial: object,
    fecha_inicial: date,
    fecha_final: date,
    tib_porcentaje: Mapping[date, object],
    calendario: Calendario,
) -> dict[date, Decimal]:
    """ICP de cada día hábil bancario entre fecha_inicial y fecha_final (ambas incluidas)."""
    validar_fecha("fecha_inicial", fecha_inicial)
    validar_fecha("fecha_final", fecha_final)
    if fecha_inicial < FECHA_APLICABILIDAD_VERIFICADA:
        raise ErrorConvencion(
            f"serie_icp aplica la metodología CBF verificada desde {FECHA_APLICABILIDAD_VERIFICADA} "
            f"(Metodologías dic-2021, §8); {fecha_inicial} es anterior y su aplicabilidad no está verificada. "
            "Para contratos históricos use el ICP publicado como fijación, sin reconstruirlo")
    if not calendario.es_habil(fecha_inicial):
        raise ErrorConvencion("la fecha inicial del ICP debe ser día hábil bancario")
    serie = {fecha_inicial: _a_decimal("icp_inicial", icp_inicial).quantize(_CENTESIMO, rounding=ROUND_HALF_DOWN)}
    d = fecha_inicial
    while True:
        sig = calendario.sumar_dias_habiles(d, 1)
        if sig > fecha_final:
            break
        if d not in tib_porcentaje:
            raise ErrorFijacionFaltante(f"falta la TIB del {d}; no se sustituye")
        serie[sig] = siguiente_icp(serie[d], tib_porcentaje[d], (sig - d).days)
        d = sig
    return serie
