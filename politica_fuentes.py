"""Política de fuentes de datos: mitigación de la dependencia de Yahoo Finance (M-Y1).

POR QUÉ. Los Términos de Yahoo (para Chile, Yahoo International LLC, ley de Nueva York) prohíben obtener datos «using any
automated means… without our express, prior permission» (§2(d)(9)) y reproducir, distribuir o crear obras derivadas
(§2(h)); yfinance advierte que la API «is intended for personal use only». FRI es público y su cron descarga datos de
Yahoo de forma automatizada, así que ese uso no queda cubierto. No se asume que el carácter educativo, no comercial,
la atribución o la transformación de los datos lo autoricen.

QUÉ HACE. Un único interruptor, FRI_YAHOO_AUTORIZADO. Mientras no valga «si», en TODAS las capas:
    - Cron: no se descargan precios de Yahoo (acciones, ETF, índices, divisas, commodities) ni las series de tasas que
      venían de Yahoo (^TNX, 2YY=F); el resumen diario (IA) no usa datos de Yahoo.
    - Aplicación web: no se leen de la base los precios de Yahoo ni esas series, no se consulta Yahoo en vivo (opciones,
      precios puntuales) y las secciones que dependen de esos datos muestran «Fuente no disponible · información
      pendiente de autorización» en vez de cálculos, gráficos o exportaciones.
    - Cachés: al leer vacío en origen, nada de Yahoo entra a las cachés de Streamlit; un redespliegue reinicia el proceso
      y vacía las cachés anteriores.
    - Históricos: NO se borran ni se modifica el esquema; quedan en la base, sin leerse ni mostrarse.
Revertir: definir FRI_YAHOO_AUTORIZADO=si en el servicio web y en el cron (solo si existe una autorización suficiente).
"""
from __future__ import annotations

import os

VARIABLE = "FRI_YAHOO_AUTORIZADO"

# Series de series_macro que venían de Yahoo (scripts/actualizar_bcch.py, kind «yf»).
SERIES_MACRO_DE_YAHOO = (
    "Bono del Tesoro de EEUU a 10 años (UST10Y)",
    "Bono del Tesoro de EEUU a 2 años (UST2Y, proxy 2YY=F)",
)

# Secciones de la interfaz clásica (y las pestañas de FRI que las reutilizan) cuyo contenido depende de precios de
# Yahoo. Las que no dependen (Indicadores macro, Renta Fija, Modelo de Recesión, calendario) siguen disponibles, con
# las series de Yahoo excluidas.
SECCIONES_DE_YAHOO = frozenset({
    "Brief Premercado", "Acciones IPSA", "Atribución IPSA", "Acciones Dow Jones", "Riesgo", "Divisas", "Benchmark",
    "Laboratorio Financiero", "Renta Variable y ETFs", "FX y Carry Trade", "Commodities",
    "Simulación Mesa de Dinero", "Defensa Top-Down",
})
# Derivados NO está en la lista desde I-2: «Valorización» y «Sensibilidades y escenarios» funcionan con el Financial
# Pricing Engine y parámetros manuales. Solo «Mercado y volatilidad» (cadena de opciones de Yahoo en vivo) se bloquea,
# en derivados_ui.render_derivados.

TITULO = "Fuente no disponible · información pendiente de autorización"
MENSAJE = ("Los datos de esta sección provienen de Yahoo Finance. Sus términos no autorizan la obtención automatizada ni "
           "la publicación que FRI necesita, así que FRI dejó de obtenerlos y de mostrarlos mientras no exista una "
           "autorización suficiente o una fuente alternativa autorizada. No se usan datos sintéticos en su lugar. Los "
           "históricos se conservan sin mostrarse.")


def yahoo_autorizado() -> bool:
    """True solo si la variable vale explícitamente «si» (o «sí», «true», «1»). Sin variable: NO autorizado."""
    return os.environ.get(VARIABLE, "").strip().lower() in ("si", "sí", "true", "1")


def seccion_disponible(seccion: str | None) -> bool:
    return seccion is None or seccion not in SECCIONES_DE_YAHOO or yahoo_autorizado()


def filtrar_series_macro(df):
    """Quita de series_macro las series que venían de Yahoo, si no está autorizado."""
    if yahoo_autorizado() or df is None or df.empty or "nombre" not in df.columns:
        return df
    return df[~df["nombre"].isin(SERIES_MACRO_DE_YAHOO)]


def html_no_disponible(detalle: str = "", parametros_manuales: str = "") -> str:
    """Bloque HTML estándar (sin estilos externos) para una sección o un panel sin fuente autorizada."""
    import html
    extra = f"<p style='margin:6px 0 0 0'>{html.escape(detalle)}</p>" if detalle else ""
    manual = (f"<p style='margin:6px 0 0 0'><b>Parámetros manuales:</b> {html.escape(parametros_manuales)}</p>"
              if parametros_manuales else "")
    return ("<div style='border:1px solid #5a4a2a;background:#2a2517;color:#E8D9B5;border-radius:8px;padding:12px 16px;"
            f"margin:8px 0'><b style='color:#C9AB74'>{TITULO}</b><p style='margin:6px 0 0 0'>{html.escape(MENSAJE)}</p>"
            f"{extra}{manual}</div>")
