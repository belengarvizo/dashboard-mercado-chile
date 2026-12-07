"""Lecturas financieras comunes de FRI (Fase C6). Sin Streamlit, sin red, sin base: recibe los datos ya cargados.

POR QUÉ. Síntesis, las secciones de FRI 2.0 y los informes leían las mismas series con funciones casi iguales y calculaban
algunas transformaciones por su cuenta. Este módulo es el lugar único para:
    - leer una serie de series_macro hasta una FECHA DE CORTE (reproducible para informes históricos);
    - transformaciones comunes (variación anual, diferencia en n días);
    - lecturas con identidad: valor + unidad + fecha de observación + corte + fuente + metodología + estado + advertencias.

LO QUE NO HACE
    - No centraliza cálculos con significados distintos. El último dólar observado (`ultima`) y el dólar usado para
      valorizar un contrato en una fecha (motor de valorización) son lecturas distintas y conservan su fecha y contexto.
    - No cambia metodologías. Las dos tasas reales ex post conservan el método vigente de cada una, rotulado, aunque
      difieran entre sí (ver METODOLOGIAS y docs/FRI/FRI2_FASE_C6_LECTURAS.md).
    - No rellena: sin datos, el valor es None y el estado «no disponible». Nunca cero.

DEPENDENCIAS (sin ciclos): lecturas → catalogo_series, frescura, fri.macro (importación diferida, solo para reutilizar
tpm_real_ex_post sin copiarla). Ningún módulo de datos ni motor importa lecturas."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

METODOLOGIAS = {
    "variacion_anual": "Variación % contra el mismo período del año anterior, emparejado por fecha; si las fechas no calzan "
                       "(fin de mes), por posición (12 meses o 4 trimestres). Sin rellenar huecos.",
    "diferencia": "Último valor menos el último valor disponible n días antes (en las unidades de la serie: pp si es una tasa).",
    "real_ex_post_chile": "PROMEDIO mensual de la TPM menos la inflación anual (IPC, variación 12 meses) del mismo mes, en pp. "
                          "Convención homogénea con EE. UU. vigente desde 2026-12-07 (decisión de la propietaria); no es la tasa "
                          "neutral ni la real ex ante.",
    "real_ex_post_chile_cierre_mes": "TPM vigente al CIERRE de cada mes menos la inflación anual de ese mes, en pp "
                                     "(fri.macro.tpm_real_ex_post). Método anterior; lo siguen usando FRI 1.0 y el informe semanal.",
    "real_ex_post_eeuu": "PROMEDIO mensual de la tasa efectiva de fondos federales menos la variación anual del IPC (CPIAUCSL) "
                         "del mismo mes, en pp.",
    "vigentes_al_corte": "Valor vigente de cada tasa en una MISMA fecha de corte: la más reciente en que todas tienen dato "
                         "(o la indicada). Para comparar la coyuntura sin mezclar fechas.",
    "ultima": "Último dato observado en o antes del corte; su estado de actualización se evalúa contra el corte (frescura.py).",
}


@dataclass(frozen=True)
class Lectura:
    id: str
    valor: float | None
    unidad: str
    fecha_observacion: date | None
    fecha_corte: date | None
    fuente: str
    metodologia: str
    estado: str
    advertencias: tuple = ()
    dependencias: tuple = field(default_factory=tuple)

    @property
    def disponible(self) -> bool:
        return self.valor is not None


# --- Lectura de series --------------------------------------------------------------------------------------------------
def serie(macro: pd.DataFrame | None, nombre: str, corte=None) -> pd.Series:
    """Serie numérica por nombre, sin fechas repetidas (queda la última carga), ordenada y sin NaN; hasta `corte` si se da.
    Equivale a fri2.datos.serie (sin corte) y a informe_semanal.serie (con corte): ver pruebas de equivalencia."""
    if macro is None or macro.empty:
        return pd.Series(dtype=float)
    f = macro[macro["nombre"] == nombre]
    s = pd.Series(pd.to_numeric(f["valor"], errors="coerce").to_numpy(dtype=float), index=pd.to_datetime(f["fecha"]))
    s = s[~s.index.duplicated(keep="last")].sort_index().dropna()
    return s if corte is None else s[s.index <= pd.Timestamp(corte)]


# --- Transformaciones comunes -------------------------------------------------------------------------------------------
def variacion_anual(s: pd.Series, periodos: int = 12) -> pd.Series:
    """Variación % contra el mismo período del año anterior, por fecha (no por posición): sin rellenar huecos."""
    if s.empty:
        return s
    previo = s.copy()
    previo.index = previo.index + pd.DateOffset(years=1)
    previo = previo[~previo.index.duplicated(keep="last")]
    comun = s.index.intersection(previo.index)
    if len(comun) < max(3, len(s) // 4):        # fechas que no calzan (p. ej. fin de mes): por posición mensual/trimestral
        return (s / s.shift(periodos) - 1).dropna() * 100
    return (s.loc[comun] / previo.loc[comun] - 1) * 100


def diferencia(s: pd.Series, dias: int) -> float | None:
    if len(s) < 2:
        return None
    previo = s[s.index <= s.index[-1] - pd.Timedelta(days=dias)]
    return None if previo.empty else float(s.iloc[-1] - previo.iloc[-1])


# --- Tasas reales ex post (dos métodos vigentes, rotulados) -------------------------------------------------------------
def _promedio_mensual(s: pd.Series) -> pd.Series:
    m = s.resample("MS").mean()
    return m.dropna()


def real_ex_post_chile(tpm: pd.Series, ipc12: pd.Series, metodo: str = "promedio_mensual") -> pd.Series:
    """Tasa real ex post de Chile (pp). `metodo`: "promedio_mensual" (convención homogénea vigente) o "cierre_mes" (anterior)."""
    if tpm.empty or ipc12.empty:
        return pd.Series(dtype=float)
    if metodo == "cierre_mes":
        from fri.macro import tpm_real_ex_post        # se reutiliza, no se copia
        r = tpm_real_ex_post(tpm, ipc12)
        return r.set_axis(pd.to_datetime(r.index)) if len(r) else r
    if metodo != "promedio_mensual":
        raise ValueError(f"método no reconocido: {metodo}")
    infl = ipc12.copy()
    infl.index = pd.to_datetime(infl.index).to_period("M").to_timestamp()
    return (_promedio_mensual(tpm).reindex(infl.index) - infl).dropna()


def real_ex_post_eeuu(fed: pd.Series, cpi_indice: pd.Series) -> pd.Series:
    infl = variacion_anual(cpi_indice)
    if infl.empty or fed.empty:
        return pd.Series(dtype=float)
    return (_promedio_mensual(fed).reindex(infl.index) - infl).dropna()


def vigentes_al_corte(macro: pd.DataFrame | None, nombres: dict[str, str], corte=None) -> tuple[date | None, dict[str, "Lectura"]]:
    """(corte común, {clave: Lectura}). Sin `corte`, usa la fecha más reciente en que TODAS las series tienen dato; si alguna
    serie no tiene datos, el corte es None y su lectura queda «no disponible» (no se rellena)."""
    ultimas = {k: serie(macro, n, corte) for k, n in nombres.items()}
    if any(s.empty for s in ultimas.values()):
        comun = None
    else:
        comun = min(s.index[-1] for s in ultimas.values()).date()
    return comun, {k: ultima(macro, n, comun if comun else corte) for k, n in nombres.items()}


# --- Lectura con identidad ----------------------------------------------------------------------------------------------
def ultima(macro: pd.DataFrame | None, nombre: str, corte=None, *, transformacion: str = "", periodos: int = 12) -> Lectura:
    """Último dato de una serie (o de su variación anual si transformacion="variacion_anual") con su identidad completa.
    La unidad y la fuente salen del catálogo central; el estado, de frescura.py evaluado contra el corte."""
    import catalogo_series as cs
    ficha = cs.por_nombre(nombre)
    s = serie(macro, nombre, corte)
    base = s
    advertencias = []
    if transformacion == "variacion_anual":
        s = variacion_anual(s, periodos)
        unidad = "pct"
    elif transformacion:
        raise ValueError(f"transformación no reconocida: {transformacion}")
    else:
        unidad = ficha.unidad if ficha else "no registrado"
    if ficha is None:
        advertencias.append("serie fuera del catálogo central: unidad, fuente y licencia no registradas")
    corte_d = pd.Timestamp(corte).date() if corte is not None else None
    if ficha is not None:
        estado = cs.estado(ficha, base, referencia=corte_d).estado
    else:
        estado = "no disponible" if base.empty else "cobertura desconocida"
    if ficha is not None and ficha.licencia in ("fred_moodys", "yahoo", "bcch_siid"):
        advertencias.append(f"licencia «{ficha.licencia}»: publicación sujeta a la matriz C3")
    return Lectura(
        id=(ficha.id if ficha else nombre) + (f"|{transformacion}" if transformacion else ""),
        valor=float(s.iloc[-1]) if len(s) else None, unidad=unidad,
        fecha_observacion=s.index[-1].date() if len(s) else None, fecha_corte=corte_d,
        fuente=(f"{ficha.propietario} vía {ficha.proveedor}" if ficha else "no registrada"),
        metodologia=METODOLOGIAS["variacion_anual"] if transformacion else METODOLOGIAS["ultima"],
        estado=estado, advertencias=tuple(advertencias), dependencias=(ficha.id if ficha else nombre,))
