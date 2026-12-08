"""CAPM en dólares para las acciones del Dow Jones (H3-B2).

MODELO PRINCIPAL (aprobado)
    Ke_USD = DGS10 + β × ERP_madura
    DGS10      = Treasury Constant Maturity a 10 años del H.15 (último dato en la base), SIN restar spread soberano.
    ERP_madura = 4,20 % (Damodaran, julio 2026, la misma versión que el CAPM chileno: capm_chile.DAMODARAN).
    β          = MCO de excesos de retorno SEMANALES de 2 años de la acción sobre SPY, ambos en USD.

ALTERNATIVA DOCUMENTADA (no se usa)
    Ke_alt = (DGS10 − spread soberano de EE. UU.) + β × ERP_EE.UU., con spread 0,2186 % (Aa1) y ERP_EE.UU. 4,42 %
    (misma versión de Damodaran: la prima de EE. UU. se calcula sobre la tasa del Tesoro ajustada por ese spread).
    Diferencia Ke_alt − Ke = β × (4,42 − 4,20) − 0,2186 = β × 0,22 − 0,2186: casi cero con β = 1, menor Ke con β < 1 y
    mayor con β > 1. Ambas combinaciones son internamente coherentes; no se mezclan.

MERCADO: SPY (ETF del S&P 500, NYSE Arca) como proxy EXPLÍCITO del mercado estadounidense, en vez del ^DJI (30 acciones
    ponderadas por precio, índice de precios sin dividendos y que incluye a la propia acción). Precios ajustados de
    Yahoo Finance para SPY y las acciones (mismo tratamiento a ambos lados; no es un índice de retorno total verificado).

TASA LIBRE HISTÓRICA POR INTERVALO (excesos de retorno)
    EFFR (Fed de Nueva York, vía FRED «DFF»): cada valor corresponde a las operaciones liquidadas ese día (fecha de
    observación) y se publica cerca de las 9:00 a.m. ET del día hábil siguiente (fecha de publicación). El exceso es
    EX POST: se capitaliza la EFFR REALIZADA de cada día corrido del intervalo, Π(1 + r_d/360) − 1, usando para fines
    de semana y feriados la última tasa observada (la de un préstamo a un día que cubre esos días). Eso se conoce solo
    después de terminado el intervalo: no es la tasa que una estrategia habría conocido al inicio. Se descarta un
    intervalo si un día queda a más de 5 días de la última observación.
    SUPUESTO EXPLÍCITO: base ACT/360. La página de metodología de la Fed de Nueva York no la indica para la EFFR; su
    documentación de ACT/360 y capitalización en días hábiles corresponde a los promedios e índice SOFR, que sirven
    como referencia de la convención monetaria de EE. UU., no como prueba de una metodología oficial para la EFFR.
    CALENDARIO DEL DEVENGO: las fechas de observación de la propia EFFR (días hábiles de la Fed de Nueva York). Un
    feriado de la Fed en que la NYSE abre (p. ej., 11 de noviembre) devenga la tasa del día hábil anterior de la Fed.

REGLAS COMUNES CON EL CAPM CHILENO (capm_chile.py): precios congelados fuera y empates con volumen dentro, sin rellenar;
    intervalos semanales consecutivos; mínimo 52 semanas; EE convencionales de MCO (no robustos) e IC 95 % con t de
    Student; β MCO y β Blume por separado; alfa de Jensen = intercepto anualizado × 52 (simple); Treynor con los mismos
    intervalos y solo si β > 0 y su IC 95 % excluye el cero. Las betas negativas NO se eliminan: se muestran.
"""
from __future__ import annotations
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import numpy as np
import pandas as pd

import capm_chile as base

NOMBRE_DGS10 = "Bono del Tesoro de EEUU a 10 años (Treasury Constant Maturity, H.15)"
NOMBRE_EFFR = "Tasa de política monetaria de EEUU (Effective Federal Funds Rate)"
TICKER_MERCADO = "SPY"

ERP_MADURA = base.DAMODARAN.erp_madura                 # 4,20 (misma versión que Chile)
ERP_EEUU_ALTERNATIVA = 4.42                              # «Enter the current risk premium for the US = 0.0442»
SPREAD_EEUU_ALTERNATIVA = 0.2186353678194708             # Aa1, «Updated Default Spread (6/30/26)» = 21,86 pb
DIAS_MAX_SIN_EFFR = 5
BASE_DIAS_EFFR = 360                                      # supuesto no verificado (ver docstring)

ROTULO_PROXY = ("β, Ke y α se miden contra SPY (ETF del S&P 500), un proxy explícito del mercado estadounidense, en "
                "dólares. Son estimaciones del modelo, no valores definitivos.")


def tasa_effr_por_intervalo(intervalos: pd.DataFrame, effr: pd.Series) -> pd.Series:
    """Rf ex post de cada intervalo (proporción): Π_{d ∈ [inicio, fin)} (1 + r_d/100/360) − 1, con r_d la última EFFR
    observada hasta el día d (como máximo 5 días antes). NaN si falta."""
    if intervalos.empty:
        return pd.Series(dtype=float)
    serie = effr.dropna().sort_index()
    if serie.empty:
        return pd.Series(np.nan, index=intervalos.index)
    dias = pd.date_range(intervalos["inicio"].min(), intervalos["fin"].max() - pd.Timedelta(days=1), freq="D")
    pos = serie.index.searchsorted(dias, side="right") - 1
    ok = pos >= 0
    fechas_obs = serie.index[np.clip(pos, 0, None)]
    ok &= (dias - fechas_obs).days <= DIAS_MAX_SIN_EFFR
    log_factor = np.where(ok, np.log1p(np.where(ok, serie.values[np.clip(pos, 0, None)], 0.0) / 100 / BASE_DIAS_EFFR), 0.0)
    # Sumas acumuladas (con un 0 inicial) del log del factor diario y de los días sin tasa: cada intervalo [inicio, fin)
    # es una resta de dos posiciones, sin recorrer día por día.
    acum = np.concatenate([[0.0], np.cumsum(log_factor)])
    faltas = np.concatenate([[0], np.cumsum(~ok)])
    i0 = dias.searchsorted(intervalos["inicio"].values)
    i1 = dias.searchsorted(intervalos["fin"].values)
    suma, sin_tasa = acum[i1] - acum[i0], faltas[i1] - faltas[i0]
    resultado = np.where((i1 > i0) & (sin_tasa == 0), np.expm1(suma), np.nan)
    return pd.Series(resultado, index=intervalos.index)


def mercado_usd(precio_spy: pd.Series, volumen_spy: pd.Series | None) -> pd.Series:
    """SPY con los precios congelados fuera (no se rellena)."""
    return base.precios_validos(precio_spy, volumen_spy).rename("SPY")


def estimar(precio_accion: pd.Series, volumen_accion: pd.Series | None, mercado: pd.Series, effr: pd.Series,
            esp: base.Especificacion = base.PRINCIPAL, corte=None) -> base.Regresion | None:
    """Misma regresión que el CAPM chileno (capm_chile.estimar), en USD contra SPY y con la EFFR ex post."""
    return base.estimar(precio_accion, volumen_accion, mercado, effr, esp, corte, tasa_por_intervalo=tasa_effr_por_intervalo)


def tasa_libre_usd(dgs10: pd.Series) -> dict | None:
    s = dgs10.dropna().sort_index()
    if s.empty:
        return None
    return {"dgs10": float(s.iloc[-1]), "fecha": s.index[-1]}


def ke(dgs10: float | None, beta: float | None) -> float | None:
    """Ke_USD = DGS10 + β × 4,20 (en %)."""
    return base.ke(dgs10, beta, _PRIMA_MADURA)


def ke_alternativa(dgs10: float | None, beta: float | None) -> float | None:
    """SOLO PARA DOCUMENTAR: (DGS10 − 0,2186) + β × 4,42."""
    if dgs10 is None or beta is None or not np.isfinite(beta):
        return None
    return dgs10 - SPREAD_EEUU_ALTERNATIVA + beta * ERP_EEUU_ALTERNATIVA


class _Prima:
    """Adaptador mínimo para reutilizar capm_chile.ke con la prima madura (sin CRP)."""
    erp_chile = ERP_MADURA


_PRIMA_MADURA = _Prima()


# ---------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------
def texto_beta(reg: base.Regresion | None) -> str:
    if reg is None:
        return "<b>Beta no disponible</b>: menos de 52 semanas con precio válido de la acción, de SPY y EFFR."
    signo = " Beta negativa: se muestra tal cual (puede ser económicamente válida)." if reg.beta < 0 else ""
    return (f"<b>Beta MCO = {fmt_cl(reg.beta, '.2f')}</b> (EE {fmt_cl(reg.ee_beta, '.2f')}; IC 95 % {fmt_cl(reg.ic_beta[0], '.2f')} a {fmt_cl(reg.ic_beta[1], '.2f')}; "
            f"R² {fmt_cl(reg.r2, '.2f')}; n = {reg.n} semanas). Blume: {fmt_cl(reg.beta_blume, '.2f')}.{signo}")


def texto_ke(ke_pct: float | None, dgs10: float | None, beta: float | None) -> str:
    if ke_pct is None or dgs10 is None or beta is None:
        return "<b>Ke no disponible</b>: falta la beta o el DGS10."
    b = f"({fmt_cl(beta, '.2f')})" if beta < 0 else f"{fmt_cl(beta, '.2f')}"
    return (f"<b>Ke CAPM USD = {fmt_cl(ke_pct, '.2f')}%</b> = {fmt_cl(dgs10, '.2f')}% + {b} × {fmt_cl(ERP_MADURA, '.2f')}% (DGS10 del H.15 + β × prima "
            "madura de Damodaran, julio 2026).")


def texto_treynor(valor: float | None, motivo: str) -> str:
    if valor is None:
        return (f"<b>Treynor no interpretable</b> ({motivo}): con una beta así, dividir el exceso de retorno por la beta "
                "no mide desempeño.")
    return (f"<b>Treynor = {fmt_cl(valor, '+.2f')}%</b><br>Exceso de retorno anual medio (mismas semanas que la beta, en USD, con "
            "la EFFR realizada de cada semana) por unidad de riesgo no diversificable.")


def nota_metodologica(tasa: dict | None, historica: tuple | None) -> str:
    rf = (f"DGS10 (H.15) = **{fmt_cl(tasa['dgs10'], '.2f')}%** al {tasa['fecha']:%d-%m-%Y} (fecha de observación; el H.15 lo publica "
          "el día hábil siguiente)" if tasa else "DGS10 no disponible")
    hist = (f"Rentabilidad histórica realizada de SPY entre el {historica[1]:%d-%m-%Y} y el {historica[2]:%d-%m-%Y}: "
            f"{fmt_cl(historica[0], '.2f')}% anual. Es lo que pasó, no la prima esperada: no entra al Ke." if historica else "")
    return (
        "**Nota metodológica — CAPM en dólares (H3-B2).** **Ke_USD = DGS10 + β × ERP madura.** "
        f"{rf}, sin restar spread soberano. **ERP madura** = {fmt_cl(ERP_MADURA, '.2f')}% ({base.DAMODARAN.version}). "
        "**β**: MCO de excesos de retorno semanales (2 años, mínimo 52 semanas) de la acción sobre **SPY** (proxy "
        "explícito del mercado de EE. UU., no el Dow Jones), ambos en USD; precios congelados excluidos, sin rellenar; "
        "las betas negativas se muestran. **Excesos**: EFFR REALIZADA de cada día corrido del intervalo, capitalizada; "
        "cada día usa la última EFFR observada según el calendario de la propia EFFR (días hábiles de la Fed de Nueva "
        "York, no de la NYSE), así fines de semana y feriados devengan la tasa del día hábil anterior. Base ACT/360: "
        "SUPUESTO explícito; la documentación de la Fed de Nueva York la describe para los promedios e índice SOFR, "
        "no como metodología oficial de capitalización de la EFFR. Es un cálculo ex post, no la tasa que se conocía "
        "al inicio. Errores estándar convencionales de MCO (no robustos). "
        f"**Alternativa documentada, no usada**: (DGS10 − {fmt_cl(SPREAD_EEUU_ALTERNATIVA, '.2f')}) + β × {fmt_cl(ERP_EEUU_ALTERNATIVA, '.2f')}% "
        "(tasa ajustada por el spread de EE. UU. y su prima propia, de la misma versión); difiere en β × 0,22 − 0,22 pp. "
        f"{hist} Sharpe no cambia (EFFR vigente). " + base.atribucion_damodaran()
    )
