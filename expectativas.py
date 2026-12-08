"""Expectativas de mercado del Banco Central de Chile: Encuesta de Expectativas Económicas (EEE) y Encuesta de Operadores
Financieros (EOF).

FUENTE. Base de Datos Estadísticos del BCCh (familia F089). Los códigos se tomaron del buscador público de la BDE
(https://si3.bcentral.cl/siete/, búsqueda «expectativas», leída el 08-12-2026; última observación publicada: EEE 01-11-2026,
EOF 11-11-2026). En producción se descargan con la MISMA API y el MISMO token que las demás series del BCCh
(scripts/actualizar_bcch.py): no hay conector nuevo.

QUÉ SON. Medianas de encuestas, no proyecciones del BCCh ni precios de mercado:
    - EEE: mensual, a académicos, consultores y ejecutivos de instituciones financieras. Horizontes móviles («dentro de 11
      meses») o fijos («diciembre 2027»).
    - EOF: quincenal (la BDE la guarda como diaria, con valor solo en la fecha de cada encuesta), a operadores de mesas de
      dinero. Horizontes en reuniones de política monetaria o meses.
FRI las rotula como «expectativa de encuesta», distinta de la «expectativa implícita en instrumentos financieros» (swap
cámara, diferencial BCP−BCU, que además contiene premios por riesgo y liquidez) y de la «proyección institucional» (IPoM,
Cochilco: ver referencias_institucionales.py).

PENDIENTE. Los códigos de la EEE para el PIB de 2026 y 2027 (horizonte por año calendario) no aparecieron en la búsqueda
pública; se ubican con la función SearchSeries de la API (requiere token). Mientras tanto se usan el PIB del trimestre de la
encuesta y el de largo plazo."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

FUENTE = "Banco Central de Chile, Base de Datos Estadísticos (encuestas EEE y EOF)"
URL = "https://si3.bcentral.cl/siete/"
LEIDO_EL = "2026-12-08"


@dataclass(frozen=True)
class Expectativa:
    codigo: str
    nombre: str          # nombre con que se guarda en series_macro
    encuesta: str        # EEE | EOF
    variable: str        # TPM | IPC | IPC_SV | TC | PIB | BTP10 | BTU10
    horizonte: str
    unidad: str          # pct | clp_por_usd
    frecuencia: str      # mensual | diaria (EOF: valor solo en fechas de encuesta)


def _e(codigo, variable, horizonte, unidad="pct", encuesta="EEE", frecuencia="mensual"):
    nombre_var = {"TPM": "TPM", "IPC": "inflación IPC (var. 12 meses)", "IPC_MES": "inflación IPC del mes (var. mensual)",
                  "IPC_SV": "inflación IPC sin volátiles (var. 12 meses)", "TC": "tipo de cambio (CLP por USD)",
                  "PIB": "PIB (var. anual)", "BTP10": "tasa BTP 10 años", "BTU10": "tasa BTU 10 años"}[variable]
    return Expectativa(codigo, f"Expectativa {encuesta}: {nombre_var}, {horizonte} (mediana)", encuesta, variable, horizonte,
                       unidad, frecuencia)


SERIES: tuple[Expectativa, ...] = (
    # --- EEE (mensual) ---
    _e("F089.TPM.TAS.11.M", "TPM", "siguiente reunión"),
    _e("F089.TPM.TAS.31.M", "TPM", "subsiguiente reunión"),
    _e("F089.TPM.TAS.14.M", "TPM", "dentro de 11 meses"),
    _e("F089.TPM.TAS.15.M", "TPM", "dentro de 23 meses"),
    _e("F089.TPM.TAS.LP.M", "TPM", "largo plazo"),
    _e("F089.IPC.VAR.11.M", "IPC_MES", "mes de la encuesta"),
    _e("F089.IPC.V12.14.M", "IPC", "en 11 meses"),
    _e("F089.IPC.V12.15.M", "IPC", "en 23 meses"),
    _e("F089.IPCSV.V12.14.M", "IPC_SV", "en 11 meses"),
    _e("F089.TCN.PRE.14.M", "TC", "dentro de 11 meses", "clp_por_usd"),
    _e("F089.TCN.PRE.15.M", "TC", "dentro de 23 meses", "clp_por_usd"),
    _e("F089.PIB.V12.33.M", "PIB", "trimestre de la encuesta"),
    _e("F089.PIB.V12.LP.M", "PIB", "largo plazo"),
    # --- EOF (quincenal; la BDE la publica como diaria) ---
    _e("F089.EOF.TPM.MA.D", "TPM", "próxima reunión", encuesta="EOF", frecuencia="diaria"),
    _e("F089.EOF.TPM.3MS.D", "TPM", "2 reuniones adelante (3 meses)", encuesta="EOF", frecuencia="diaria"),
    _e("F089.EOF.TPM.12MS.D", "TPM", "12 meses", encuesta="EOF", frecuencia="diaria"),
    _e("F089.EOF.TPM.24MS.D", "TPM", "24 meses", encuesta="EOF", frecuencia="diaria"),
    _e("F089.EOF.TC.28DA.D", "TC", "28 días", "clp_por_usd", encuesta="EOF", frecuencia="diaria"),
    _e("F089.EOF.RF_BTP_10Y.14D.D", "BTP10", "14 días", encuesta="EOF", frecuencia="diaria"),
    _e("F089.EOF.RF_BTU_10Y.14D.D", "BTU10", "14 días", encuesta="EOF", frecuencia="diaria"),
)

POR_CODIGO = {s.codigo: s for s in SERIES}


def para_cron() -> dict[str, dict]:
    """Mismo formato que SERIES_A_DESCARGAR de scripts/actualizar_bcch.py."""
    return {s.codigo: {"nombre": s.nombre, "frecuencia": s.frecuencia} for s in SERIES}


def para_catalogo() -> dict[str, tuple]:
    """Filas para catalogo_series._M: (propietario, categoria, geografia, unidad_original, unidad, moneda, ajuste, convencion,
    licencia, notas)."""
    filas = {}
    for s in SERIES:
        u0 = "pesos por dólar" if s.unidad == "clp_por_usd" else "porcentaje"
        filas[s.codigo] = ("Banco Central de Chile (encuesta a agentes externos)", "expectativas", "Chile", u0, s.unidad,
                           "CLP", "no aplica", f"mediana de la {s.encuesta}, horizonte: {s.horizonte}", "bcch",
                           "Expectativa de encuesta: no es una proyección del BCCh ni un precio de mercado."
                           + (" La BDE la guarda como diaria con valor solo en la fecha de la encuesta." if s.encuesta == "EOF" else ""))
    return filas


def ultimas(macro: pd.DataFrame | None, corte=None) -> list[dict]:
    """Última mediana publicada de cada expectativa hasta el corte, con la anterior para comparar. Sin datos: lista vacía.
    `macro` es la tabla series_macro (columnas codigo_serie, fecha, valor) o equivalente con `nombre`."""
    if macro is None or macro.empty:
        return []
    col = "codigo_serie" if "codigo_serie" in macro.columns else None
    salida = []
    for s in SERIES:
        if col:
            d = macro[macro[col] == s.codigo]
        elif "nombre" in macro.columns:
            d = macro[macro["nombre"] == s.nombre]
        else:
            d = macro.iloc[0:0]
        if d.empty:
            continue
        d = d.assign(fecha=pd.to_datetime(d["fecha"])).dropna(subset=["valor"]).sort_values("fecha")
        if corte is not None:
            d = d[d["fecha"] <= pd.Timestamp(corte)]
        if d.empty:
            continue
        ult = d.iloc[-1]
        ant = d.iloc[-2] if len(d) > 1 else None
        salida.append({"codigo": s.codigo, "encuesta": s.encuesta, "variable": s.variable, "horizonte": s.horizonte,
                       "unidad": s.unidad, "valor": float(ult["valor"]), "fecha": ult["fecha"].date(),
                       "anterior": None if ant is None else float(ant["valor"]),
                       "fecha_anterior": None if ant is None else ant["fecha"].date(),
                       "naturaleza": "Expectativa de encuesta", "fuente": f"{FUENTE} ({s.codigo})"})
    return salida
