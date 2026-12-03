"""Financial Pricing Engine (FRI): motor de valorización de derivados, versión 1.1.

Capas (cada una depende solo de las anteriores):
  fechas → tasas → curvas → mercado → instrumentos → riesgo

Biblioteca determinista: solo librería estándar de Python, sin reloj del sistema,
sin red y sin aleatoriedad.
"""

__version__ = "1.1.0"
