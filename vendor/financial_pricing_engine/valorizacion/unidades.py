"""Unidades usadas en toda la biblioteca.

* Tasas: decimales (0,05 = 5 %). Nunca porcentajes.
* Punto básico: ``PB = 0,0001`` en tasa decimal.
* Tiempos: años (fracción de año según la convención que se indique).
* Montos: unidades de la moneda indicada en cada objeto (sin conversión implícita).
* Precios de tipo de cambio: unidades de moneda cotizada por una unidad de moneda base
  (``USD/CLP = 950`` significa 950 CLP por 1 USD).
"""

PB: float = 1e-4
