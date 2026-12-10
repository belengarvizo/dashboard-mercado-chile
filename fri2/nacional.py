"""FRI 2.0 · Nacional. Fuente principal: Banco Central de Chile (BDE), complementada con INE y las fuentes existentes.

Reutiliza las vistas macroeconómicas de FRI 1.0 (fri/macro.py) y las secciones originales de renta fija, renta variable,
divisas, carry trade, materias primas y riesgo, sin reescribirlas."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from fri2 import componentes as c
from fri2 import datos as d

TABS = ["Panorama", "Actividad", "Inflación", "Empleo", "Política monetaria", "Sector externo", "Tasas y curvas", "Mercados", "Estabilidad financiera"]
INSTITUCIONALES = [("Informe de Política Monetaria (IPoM)", "https://www.bcentral.cl/web/banco-central/areas/politica-monetaria/informe-de-politica-monetaria"),
                   ("Informe de Estabilidad Financiera (IEF)", "https://www.bcentral.cl/web/banco-central/areas/estabilidad-financiera/informe-de-estabilidad-financiera"),
                   ("Reuniones de Política Monetaria (RPM)", "https://www.bcentral.cl/web/banco-central/areas/politica-monetaria/reuniones-de-politica-monetaria"),
                   ("Base de Datos Estadísticos (BDE)", "https://si3.bcentral.cl/siete"),
                   ("Estadísticas del INE", "https://www.ine.gob.cl/estadisticas")]
V1 = {"Actividad": "Actividad", "Inflación": "Inflación", "Empleo": "Mercado laboral", "Política monetaria": "Política monetaria",
      "Sector externo": "Sector externo"}


def pestanas(clasica, v1, original, varias, rotulos, apartados):
    from fri2.interfaz import LABORATORIO_VISIBLE

    def panorama(cargadores):
        c.enlaces(INSTITUCIONALES)
        return v1("macro", "Panorama general")(cargadores)

    acciones = {"Panorama": panorama}
    for t, t1 in V1.items():
        acciones[t] = v1("macro_detalle", t1)
    acciones["Tasas y curvas"] = varias(_curvas_chile, clasica("Renta Fija"))
    # Mercados chilenos y sus riesgos: las mismas funciones de FRI 1.0, sin duplicar cálculos. Correlaciones y carteras conservan
    # su universo completo (activos nacionales e internacionales) y el Laboratorio Financiero sigue a pedido.
    acciones["Mercados"] = apartados({
        "Panorama de mercados": v1("mercados", "Panorama general"),
        "Acciones IPSA": clasica("Acciones IPSA"), "Atribución IPSA": clasica("Atribución IPSA"),
        "ETF y renta variable": clasica("Renta Variable y ETFs"), "Divisas y carry trade": clasica("FX y Carry Trade"),
        "Materias primas": varias(_produccion_cobre, clasica("Commodities")),
        "Panorama de riesgo del IPSA": v1("riesgo", "Panorama general"),
        "VaR, volatilidad y stress test": clasica("Riesgo"),
        "Correlaciones y carteras": (original("Abrir el Laboratorio Financiero completo (original): CAPM, alfa de Jensen, restricciones sectoriales, "
                                              "Nelson-Siegel y exportaciones", "Laboratorio Financiero", antes=v1("correlaciones", "Correlaciones y diversificación"))
                                     if LABORATORIO_VISIBLE else v1("correlaciones", "Correlaciones y diversificación")),
    }, "fri2_nac_mercados")
    acciones["Estabilidad financiera"] = apartados({
        "Indicadores de estabilidad": varias(_estabilidad, v1("macro_detalle", "Condiciones financieras")),
        "Stress testing y peor escenario (IPSA)": varias(_aviso_stress, clasica("Riesgo")),
    }, "fri2_nac_estabilidad")
    return [(t, acciones[t]) for t in TABS]


def _curvas_chile(cargadores) -> None:
    import renta_fija_ui as rfui
    macro = cargadores["macro"]()
    c.seccion("Curvas de bonos del Banco Central", "BCP en pesos y BCU en UF (tasa real), mercado secundario")
    a, b = st.columns(2, gap="large")
    for col, (curva, plazos) in zip((a, b), rfui.CURVA_CHILE.items()):
        with col:
            series = [(f"{p} años", d.serie(macro, nombre)[lambda x: x.index >= pd.Timestamp.today() - pd.DateOffset(years=5)]) for p, nombre in plazos.items()]
            c.grafico(series, " %", 280)
            c.nota(f"{curva}. Fuente: BCCh. Solo fechas con dato; sin rellenar.")
    bcp10, bcu10 = d.serie(macro, rfui.CURVA_CHILE["BCP (pesos)"][10]), d.serie(macro, rfui.CURVA_CHILE["BCU (UF, tasa real)"][10])
    dif = (bcp10 - bcu10).dropna()
    c.bloque("", dif, "Diferencial BCP − BCU a 10 años", unidad="pp", sufijo=" pp",
             comentario="Compensación inflacionaria aproximada (incluye primas de riesgo y liquidez); no es una expectativa pura.",
             meta={"fuente": "Cálculo FRI con series del BCCh", "codigo": "BCP10 − BCU10", "unidad": "puntos porcentuales"})
    from fri import grafo
    grafo.bloque(["curva-soberana", "curva-derivados", "tasa-real"])
    st.divider()


def _produccion_cobre(cargadores) -> None:
    """Producción chilena de cobre de mina (Cochilco, mensual desde 2014), antes de las materias primas de siempre (10-12-2026)."""
    import fuente_cochilco as fc
    s = d.serie(cargadores["macro"](), fc.NOMBRE_PRODUCCION)
    c.seccion("Producción chilena de cobre", "Cochilco · mensual, miles de toneladas de cobre fino")
    if s.empty:
        c.limite("Aún no hay datos de producción de Cochilco en la base: el cron los carga los lunes (paso no crítico).")
        return
    a, b = st.columns([1, 2.4], gap="large")
    with a:
        c.cifras([c.cifra_serie("Producción de cobre de mina", s, "mil t", 1, mensual=True, var_unidad="mil t")])
    with b:
        c.grafico([("Producción mensual", s)], " mil t", 300, 1, barras=True)
    c.nota(f"Fuente: {fc.FUENTE}, «Producción de Cobre Mina por Empresa Mensual» (total Chile, cobre fino comerciable). "
           "La variación compara con el mismo mes del año anterior, porque la producción tiene estacionalidad.")


def _aviso_stress(_cargadores) -> None:
    c.nota("El stress test (escenarios beta × shock) y el peor escenario histórico están dentro del análisis de riesgo de mercado: "
           "son ejercicios educativos sobre precios, no pruebas de tensión regulatorias.")


def _estabilidad(cargadores) -> None:
    import fuente_cmf as cmf
    macro = cargadores["macro"]()
    v = {k: d.serie(macro, cmf.nombre(k, cmf.SISTEMA)) for k in ("solvencia", "cet1", "mora90", "deteriorada", "roae", "provisiones")}
    c.seccion("Sistema bancario", "CMF, último mes publicado")
    c.cifras([c.cifra_serie("Patrimonio efectivo / APR", v["solvencia"], mensual=True), c.cifra_serie("Capital básico / APR", v["cet1"], mensual=True),
              c.cifra_serie("Morosidad 90 días o más", v["mora90"], mensual=True), c.cifra_serie("Cartera deteriorada", v["deteriorada"], mensual=True),
              c.cifra_serie("Provisiones / colocaciones", v["provisiones"], mensual=True), c.cifra_serie("ROAE", v["roae"], dec=1, mensual=True)])
    c.texto('Detalle por banco en <a href="?s=banca" target="_self">Banca</a>. Evaluación oficial de riesgos: '
            '<a href="https://www.bcentral.cl/web/banco-central/areas/estabilidad-financiera/informe-de-estabilidad-financiera" target="_blank">Informe de Estabilidad Financiera del BCCh</a>.')
    st.divider()
