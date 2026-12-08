"""
Regla única para escribir una cifra en pantalla, en los tooltips y en los PDF (I-7, H2; formato chileno desde la Fase H).

FORMATO CHILENO (Fase H, diseño definitivo): coma decimal y punto de miles («1.031,93»).
Un valor que, a la precisión mostrada, se lee como cero se escribe sin signo: «0,00», no «-0,00» ni «+0,00». El signo
de algo que se lee como cero no informa nada y sugiere una dirección que la cifra mostrada no tiene.

Solo es presentación: devuelve texto y nunca cambia el valor que se calcula, se compara, se guarda o se exporta (los
registros JSON y las bases conservan el número). No decide qué hacer con un dato faltante (None o NaN): eso lo resuelve
quien llama (informe_base.num escribe «—»). `leer` hace el camino inverso para quien necesite volver al número.
Sin dependencias, para que la puedan usar los glosarios y las pantallas sin cargar nada más.
"""
from __future__ import annotations

import re


def _chileno(texto: str) -> str:
    """«1,031.93» (formato de Python) → «1.031,93». Intercambia los separadores sin tocar los dígitos."""
    return texto.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def a_chileno(texto: str) -> str:
    """Texto ya formateado con el formato de Python («{:,.2f}») → separadores chilenos. Para plantillas de tablas."""
    return _chileno(texto)


def cifra(valor: float, decimales: int = 2, con_signo: bool = False, miles: bool = True) -> str:
    """`valor` con `decimales` decimales y coma decimal; con `con_signo`, los positivos llevan «+»; con `miles`, punto de miles.

    Equivale al formato de Python f"{valor:{'+' if con_signo else ''}{',' if miles else ''}.{decimales}f}" con los
    separadores chilenos, salvo que lo que se lee como cero va sin signo. Un NaN o un infinito se escriben como lo haría
    ese mismo formato («nan», «inf»)."""
    separador = "," if miles else ""
    if float(f"{abs(valor):.{decimales}f}") == 0:
        return _chileno(f"{0.0:{separador}.{decimales}f}")
    return _chileno(f"{valor:{'+' if con_signo else ''}{separador}.{decimales}f}")


def leer(texto: str) -> float:
    """Número de una cifra escrita con `cifra` («1.031,93», «+0,25 pp», «-3,4 %»). Ignora unidades y espacios."""
    m = re.search(r"[+\-−]?\d[\d.]*(?:,\d+)?", str(texto))
    if not m:
        raise ValueError(f"sin cifra en {texto!r}")
    return float(m.group(0).replace("−", "-").replace(".", "").replace(",", "."))


def direccion(valor: float | None, decimales: int = 2) -> str:
    """Flecha vertical de una variación: «↑» aumento, «↓» disminución, «—» sin cambios a la precisión mostrada.
    Solo dirección: no dice si el cambio es bueno o malo (un desempleo que sube no es una mejora)."""
    if valor is None or valor != valor or float(f"{abs(valor):.{decimales}f}") == 0:
        return "—"
    return "↑" if valor > 0 else "↓"


def fmt_cl(valor, spec: str) -> str:
    """`format(valor, spec)` con los separadores chilenos (Fase H): para los textos que ya usaban un formato propio
    (f"{x:+.2f}"). Mismo redondeo, mismo signo y mismo símbolo %; solo cambian la coma decimal y el punto de miles."""
    return _chileno(format(valor, spec))
