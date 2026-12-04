"""Controles de calidad, consistencia y disponibilidad de datos (FRI 2.0, Fase C7). Solo lectura: informan, no corrigen.

Cada control devuelve hallazgos (`Hallazgo`) con severidad: «error» (dato inválido: no debe usarse), «advertencia» (posible
problema que requiere revisión) o «informativo». Nada se rellena, se recorta ni se reemplaza: corregir es una decisión
documentada fuera de este módulo.

CONTROLES
    faltantes            períodos esperados sin observación (según la frecuencia del catálogo; no aplica a series diarias
                         de mercado, cuyos feriados dependen del calendario de cada fuente)
    duplicados           fechas repetidas en la misma serie (la lectura se queda con la última carga; aquí se informan)
    fechas               fechas futuras respecto del corte; mensuales no fechadas al inicio o al fin de mes
    desactualizada       estado de frescura.py distinto de «vigente» (último dato ≠ dato vigente en el período esperado)
    unidades             porcentajes guardados como decimales (todo |x| < 1 en una serie «pct» de nivel conocido),
                         puntos porcentuales con valores de puntos básicos (|x| > 50 en «pp»), valores fuera de rango
    compatibles          antes de operar dos series: misma unidad, moneda y frecuencia (si no, explica por qué no)
    rupturas             saltos atípicos (posible cambio metodológico o de base): se marcan, no se afirman
    anticipacion         una serie usada con corte no puede contener observaciones posteriores al corte
    revisiones           compara dos cargas de la misma serie: qué valores históricos cambiaron (preliminar → revisado)
    sinteticos           marca de datos de prueba: nunca deben llegar a una base de la interfaz"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

ERROR, ADVERTENCIA, INFORMATIVO = "error", "advertencia", "informativo"
# Rango plausible por unidad (fuera de él: error de unidad o de dato). Amplio a propósito: no reemplaza el juicio.
RANGOS = {"pct": (-100.0, 1000.0), "pp": (-50.0, 50.0), "clp_por_usd": (100.0, 5000.0), "clp_por_uf": (5000.0, 200000.0),
          "usd_por_lb": (0.1, 50.0)}
# Series «pct» cuyo nivel típico está claramente sobre 1 %: si todos sus valores son < 1, probablemente vienen en decimal.
NIVEL_SOBRE_UNO = ("F022.TPM.TIN.D001.NO.Z.D", "F049.DES.TAS.INE.10.M", "F049.DES.TAS.INE9.10.M", "FRED.UNRATE")
MARCA_SINTETICA = "SINTETICO"      # prefijo que las bases y fixtures de prueba usan en sus códigos (ver pruebas)


@dataclass(frozen=True)
class Hallazgo:
    control: str
    serie: str
    severidad: str
    detalle: str


def _periodos_esperados(s: pd.Series, frecuencia: str) -> pd.DatetimeIndex | None:
    if s.empty or frecuencia not in ("mensual", "trimestral"):
        return None
    paso = "MS" if frecuencia == "mensual" else "QS"
    inicio = s.index.min().to_period("M" if frecuencia == "mensual" else "Q").to_timestamp()
    fin = s.index.max().to_period("M" if frecuencia == "mensual" else "Q").to_timestamp()
    return pd.date_range(inicio, fin, freq=paso)


def faltantes(s: pd.Series, frecuencia: str, serie: str = "") -> list[Hallazgo]:
    esperados = _periodos_esperados(s, frecuencia)
    if esperados is None:
        return []
    per = "M" if frecuencia == "mensual" else "Q"
    presentes = set(s.index.to_period(per))
    faltan = [p for p in esperados.to_period(per) if p not in presentes]
    return [Hallazgo("faltantes", serie, ADVERTENCIA, f"sin observación en {', '.join(str(p) for p in faltan[:12])}"
                     + (f" y {len(faltan) - 12} más" if len(faltan) > 12 else ""))] if faltan else []


def duplicados(fechas: pd.Series, serie: str = "") -> list[Hallazgo]:
    d = pd.to_datetime(fechas)
    rep = d[d.duplicated(keep=False)]
    return [Hallazgo("duplicados", serie, ADVERTENCIA, f"{rep.nunique()} fechas repetidas (p. ej. {rep.min().date()})")] if len(rep) else []


def fechas(s: pd.Series, frecuencia: str, corte=None, serie: str = "") -> list[Hallazgo]:
    h = []
    if corte is not None and len(s) and s.index.max() > pd.Timestamp(corte):
        h.append(Hallazgo("fechas", serie, ERROR, f"{int((s.index > pd.Timestamp(corte)).sum())} observaciones posteriores al corte {corte}"))
    if frecuencia == "mensual" and len(s):
        raros = s.index[~(s.index.is_month_start | s.index.is_month_end)]
        if len(raros):
            h.append(Hallazgo("fechas", serie, ADVERTENCIA, f"{len(raros)} fechas mensuales que no son inicio ni fin de mes (p. ej. {raros[0].date()})"))
    return h


def unidades(s: pd.Series, unidad: str, serie_id: str = "") -> list[Hallazgo]:
    h = []
    if s.empty:
        return h
    lo, hi = RANGOS.get(unidad, (-np.inf, np.inf))
    fuera = s[(s < lo) | (s > hi)]
    if len(fuera):
        h.append(Hallazgo("unidades", serie_id, ERROR, f"{len(fuera)} valores fuera del rango plausible de «{unidad}» [{lo}, {hi}] (p. ej. {fuera.iloc[0]:g})"))
    if unidad == "pct" and serie_id in NIVEL_SOBRE_UNO and s.abs().max() < 1:
        h.append(Hallazgo("unidades", serie_id, ERROR, "todos los valores < 1: probablemente un porcentaje guardado como decimal"))
    if unidad == "pp" and s.abs().max() > 50:
        h.append(Hallazgo("unidades", serie_id, ERROR, "valores sobre 50: probablemente puntos básicos y no puntos porcentuales"))
    return h


def compatibles(a, b) -> tuple[bool, str]:
    """¿Se pueden restar o comparar directamente dos series del catálogo? (a, b: catalogo_series.Serie)."""
    if a.unidad != b.unidad:
        return False, f"unidades distintas: {a.unidad} y {b.unidad}"
    if a.moneda != b.moneda and "no aplica" not in (a.moneda, b.moneda) and a.unidad != "pct":
        return False, f"monedas distintas: {a.moneda} y {b.moneda}"
    if a.frecuencia != b.frecuencia:
        return False, f"frecuencias distintas: {a.frecuencia} y {b.frecuencia} (agregar explícitamente antes de operar)"
    return True, ""


def rupturas(s: pd.Series, serie: str = "", umbral: float = 8.0) -> list[Hallazgo]:
    """Saltos muy atípicos en la primera diferencia (desviaciones robustas). Solo una alerta para revisar la metodología."""
    if len(s) < 24:
        return []
    d = s.diff().dropna()
    mad = (d - d.median()).abs().median()
    if mad == 0:
        return []
    z = (d - d.median()).abs() / (1.4826 * mad)
    saltos = z[z > umbral]
    return [Hallazgo("rupturas", serie, INFORMATIVO, f"{len(saltos)} saltos atípicos (mayor el {saltos.idxmax().date()}): "
                     "revisar si hay cambio de base, metodología o un evento real")] if len(saltos) else []


def anticipacion(s: pd.Series, corte, serie: str = "") -> list[Hallazgo]:
    if len(s) and s.index.max() > pd.Timestamp(corte):
        return [Hallazgo("anticipacion", serie, ERROR, f"usa datos posteriores al corte {corte} (último {s.index.max().date()})")]
    return []


def revisiones(antes: pd.Series, despues: pd.Series, serie: str = "", tolerancia: float = 1e-9) -> list[Hallazgo]:
    """Valores históricos que cambiaron entre dos cargas (la base sobrescribe: sin esto, la revisión no deja rastro)."""
    comun = antes.index.intersection(despues.index)
    cambio = (antes.loc[comun] - despues.loc[comun]).abs()
    cambiados = cambio[cambio > tolerancia]
    desaparecidos = antes.index.difference(despues.index)
    h = []
    if len(cambiados):
        h.append(Hallazgo("revisiones", serie, INFORMATIVO, f"{len(cambiados)} valores revisados (desde {cambiados.index.min().date()})"))
    if len(desaparecidos):
        h.append(Hallazgo("revisiones", serie, ADVERTENCIA, f"{len(desaparecidos)} observaciones que ya no vienen en la carga nueva"))
    return h


def sinteticos(codigos) -> list[Hallazgo]:
    marcados = [c for c in codigos if str(c).upper().startswith(MARCA_SINTETICA)]
    return [Hallazgo("sinteticos", c, ERROR, "dato marcado como sintético en una base de la interfaz") for c in marcados]


def auditar(macro: pd.DataFrame, corte=None) -> list[Hallazgo]:
    """Todos los controles sobre una tabla series_macro (columnas codigo_serie, nombre, fecha, valor) contra el catálogo."""
    import catalogo_series as cs
    import lecturas
    ref = pd.Timestamp(corte).date() if corte is not None else date.today()
    h = sinteticos(macro["codigo_serie"].unique()) if "codigo_serie" in macro else []
    for s_cat in cs.catalogo():
        if s_cat.tabla != "series_macro" or "*" in s_cat.id:
            continue
        f = macro[(macro.get("codigo_serie", macro["nombre"]) == s_cat.id) | (macro["nombre"] == s_cat.nombre)]
        if f.empty:
            h.append(Hallazgo("desactualizada", s_cat.id, ADVERTENCIA, "sin datos en esta base"))
            continue
        h += duplicados(f["fecha"], s_cat.id)
        s = lecturas.serie(f.assign(nombre=s_cat.nombre), s_cat.nombre)
        h += faltantes(s, s_cat.frecuencia, s_cat.id) + fechas(s, s_cat.frecuencia, corte, s_cat.id)
        h += unidades(s, s_cat.unidad, s_cat.id) + rupturas(s, s_cat.id)
        e = cs.estado(s_cat, s[s.index <= pd.Timestamp(ref)], referencia=ref)
        if e.estado != "vigente":
            h.append(Hallazgo("desactualizada", s_cat.id, INFORMATIVO if e.estado == "cobertura desconocida" else ADVERTENCIA,
                              f"{e.estado} (último {e.ultima})"))
    return h
