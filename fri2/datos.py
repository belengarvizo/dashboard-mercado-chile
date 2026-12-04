"""FRI 2.0: acceso a las series y su ficha de calidad (fuente, código, unidad, frecuencia, fechas, condiciones, costo).

Las series vienen de las mismas tablas y cargadores del dashboard (series_macro). Desde la Fase C:
    - la lectura y las transformaciones están en `lecturas.py` (lugar único; estas funciones solo delegan);
    - la ficha se arma desde el catálogo central (`catalogo_series.py`) y sus condiciones de uso desde la auditoría de
      licencias C3 (antes eran textos fijos que exageraban los permisos de FRED y del SIID).
No se escribe a mano lo que el código ya sabe; lo que no se sabe se dice («no informado»)."""
from __future__ import annotations

import pandas as pd

import lecturas


def serie(macro: pd.DataFrame | None, nombre: str) -> pd.Series:
    return lecturas.serie(macro, nombre)


def anual(s: pd.Series, periodos: int = 12) -> pd.Series:
    """Variación % contra el mismo período del año anterior, por fecha (no por posición): sin rellenar huecos."""
    return lecturas.variacion_anual(s, periodos)


def diferencia(s: pd.Series, dias: int) -> float | None:
    return lecturas.diferencia(s, dias)


def ficha(nombre: str, s: pd.Series, *, unidad: str = "", metodologia: str = "", fuente: str = "", codigo: str = "") -> dict:
    """Ficha de calidad de una serie. Lo que no se sabe se dice («no informado»), no se inventa."""
    import catalogo_series as cs
    f = cs.por_nombre(nombre)
    if f is None and nombre.startswith("CMF ·"):
        f = next((x for x in cs.catalogo() if x.id.startswith("CMF.") and nombre.startswith(x.nombre.split(" · <")[0])), None)
    if f is not None:
        clase, condiciones = cs.CONDICIONES.get(f.licencia, ("C", "condiciones no registradas"))
        fuente_txt = f"{f.propietario} · {f.proveedor}"
        condiciones = f"Clase {clase} (auditoría de licencias): {condiciones}"
    else:
        fuente_txt, condiciones = "no informada", "ver la fuente"
    return {"fuente": fuente or fuente_txt,
            "codigo": codigo or (f.codigo_externo if f is not None and "*" not in f.id else (f.id if f is not None else "no informado")),
            "unidad": unidad or "ver la fuente", "frecuencia": f.frecuencia if f is not None else "no informada",
            "observacion": s.index[-1].strftime("%d-%m-%Y") if len(s) else "sin datos",
            "disponibilidad": "en la base de FRI desde la última actualización (la fuente publica con rezago)",
            "metodologia": metodologia or "la de la fuente original", "condiciones": condiciones, "costo": "sin costo"}
