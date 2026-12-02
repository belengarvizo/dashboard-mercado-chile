"""Jerarquía de errores de la biblioteca de valorización.

Principio de diseño: ante datos o convenciones inválidas la biblioteca falla de
forma explícita. Nunca devuelve en silencio un valor aproximado o "razonable".
"""


class ErrorValorizacion(Exception):
    """Error base de la biblioteca."""


class ErrorConvencion(ErrorValorizacion):
    """Fechas, convenciones o parámetros contractuales inválidos."""


class ErrorDatosMercado(ErrorValorizacion):
    """Datos de mercado ausentes, inconsistentes o fuera de dominio."""


class ErrorExtrapolacion(ErrorDatosMercado):
    """Se pidió un punto de curva fuera de su rango sin autorizar extrapolación."""


class ErrorFijacionFaltante(ErrorDatosMercado):
    """Falta una fijación histórica (tasa o índice ya publicado).

    Nunca se reemplaza por una tasa proyectada desde la curva: una fijación
    pasada es un hecho, no una expectativa.
    """
