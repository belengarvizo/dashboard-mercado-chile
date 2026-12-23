"""FRI 2.0 · Síntesis: la página principal. Todas las cifras salen de la base de FRI con su fecha; los textos de coyuntura se
arman con reglas fijas sobre esas cifras (sin modelos de lenguaje ni pronósticos)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from fri2 import componentes as c
from fri2 import datos as d

UST10 = "Bono del Tesoro de EEUU a 10 años (Treasury Constant Maturity, H.15)"
SOFR = "Tasa SOFR de EEUU (Secured Overnight Financing Rate)"
DOLAR_GLOBAL = "Índice amplio del dólar de EEUU (DTWEXBGS, nominal, ene-2006=100)"
CPI_EEUU = "IPC de EEUU (CPIAUCSL, índice 1982-84=100, desestacionalizado)"


def _nombres():
    from catalogo_fx import NOMBRE_COBRE, NOMBRE_TASA_CHILE, NOMBRE_TASA_EEUU, NOMBRE_TIPO_DE_CAMBIO_OBSERVADO
    from fri.macro import UF
    from fri.panoramas import NOMBRE_DESEMPLEO, NOMBRE_IMACEC, NOMBRE_IPC
    return dict(tpm=NOMBRE_TASA_CHILE, fed=NOMBRE_TASA_EEUU, usd=NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, cobre=NOMBRE_COBRE, uf=UF,
                ipc=NOMBRE_IPC, imacec=NOMBRE_IMACEC, des=NOMBRE_DESEMPLEO)


def _sp500(cargadores) -> pd.Series:
    import politica_fuentes as pf
    if not pf.yahoo_autorizado() or "precios" not in cargadores:
        return pd.Series(dtype=float)
    try:
        from fri.panoramas import serie_precio
        return serie_precio(cargadores["precios"](tickers=("^GSPC",)), "^GSPC")
    except Exception:  # noqa: BLE001
        return pd.Series(dtype=float)


def _pct(s: pd.Series, dias: int) -> float | None:
    if len(s) < 2:
        return None
    p = s[s.index <= s.index[-1] - pd.Timedelta(days=dias)]
    return None if p.empty else float(s.iloc[-1] / p.iloc[-1] - 1) * 100


def mostrar(cargadores: dict) -> None:
    try:
        macro = cargadores["macro"]()
    except Exception as e:  # noqa: BLE001
        st.warning(f"No se pudieron cargar las series: {e}")
        macro = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    N = _nombres()
    s = {k: d.serie(macro, v) for k, v in N.items()}
    ust10, sofr, dolar, cpi_us = (d.serie(macro, x) for x in (UST10, SOFR, DOLAR_GLOBAL, CPI_EEUU))
    sp = _sp500(cargadores)

    c.seccion("Chile en cifras", "Último dato de cada serie, con su fecha")
    c.cifras([
        c.cifra_serie("Tasa de política monetaria", s["tpm"], "%", 2, var_unidad="pp"),
        c.cifra_serie("IPC, variación anual", s["ipc"], "%", 1, mensual=True, var_unidad="pp"),
        c.cifra_serie("Imacec, variación anual", s["imacec"], "%", 1, mensual=True, var_unidad="pp"),
        _usd(s["usd"]),
        c.cifra_serie("Unidad de fomento", s["uf"], "$", 2, var_unidad="$"),
        c.cifra_serie("Desocupación", s["des"], "%", 1, mensual=True, var_unidad="pp"),
    ])
    c.seccion("Entorno internacional", "Fuentes: Reserva Federal (FRED), BCCh y, si está autorizado, Yahoo Finance")
    c.cifras([
        c.cifra_serie("Tasa efectiva de fondos federales", s["fed"], "%", 2),
        c.cifra_serie("Treasury a 10 años", ust10, "%", 2),
        c.cifra_serie("SOFR", sofr, "%", 2),
        (c.cifra("S&P 500", c.n(sp.iloc[-1], 0), "", c.variacion(_pct(sp, 365), 1, "%", "12 meses"),
                 meta=f"Dato de {sp.index[-1]:%d-%m-%Y} · Yahoo Finance") if len(sp) else
         c.cifra("S&P 500", "No disponible", na=True, meta="Requiere precios autorizados; FRED exige permiso para reproducirlo")),
        c.cifra_serie("Dólar global (índice amplio)", dolar, "", 1, var_unidad="pts"),
        c.cifra_serie("Cobre", s["cobre"], "USD/lb", 2, var_unidad="USD"),
    ])

    c.seccion("Condiciones monetarias: Chile y Estados Unidos", "Tasas de política y tasas reales ex post")
    import lecturas   # lecturas comunes (C6): mismos métodos vigentes, en un solo lugar y rotulados
    real_cl = lecturas.real_ex_post_chile(s["tpm"], s["ipc"])
    infl_us = d.anual(cpi_us)
    real_us = lecturas.real_ex_post_eeuu(s["fed"], cpi_us)
    desde = pd.Timestamp.today() - pd.DateOffset(years=6)
    a, b = st.columns(2, gap="large")
    with a:
        c.grafico([("TPM Chile", c.desde(s["tpm"], desde)), ("Fondos federales EE. UU.", c.desde(s["fed"], desde))], " %", 280, escalon=True)
        c.nota("Tasas nominales de política. Fuente: BCCh y Reserva Federal (FRED, DFF).")
    with b:
        c.grafico([("Real ex post Chile", c.desde(real_cl, desde)), ("Real ex post EE. UU.", c.desde(real_us, desde))], " %", 280,
                  referencias=[(0, "")])
        c.nota("Promedio mensual de la tasa de política menos la inflación anual ya observada del mismo mes, igual en ambos países "
               "(convención homogénea desde el 07-12-2026; FRI 1.0 y el informe semanal mantienen la TPM al cierre de mes). "
               "No es la tasa neutral ni la real ex ante.")
    corte, vig = lecturas.vigentes_al_corte(macro, {"tpm": N["tpm"], "fed": N["fed"]})
    if corte and vig["tpm"].disponible and vig["fed"].disponible:
        c.nota(f"Coyuntura a una fecha de corte común ({corte:%d-%m-%Y}): TPM {c.n(vig['tpm'].valor)} % y tasa efectiva de fondos "
               f"federales {c.n(vig['fed'].valor)} %; diferencia {c.n(vig['tpm'].valor - vig['fed'].valor, 2, True)} pp.")

    c.seccion("Coyuntura", "Lectura automática sobre los últimos datos; mecanismos posibles, no pronósticos")
    i, j = st.columns(2, gap="large")
    with i:
        c.texto("<b>Internacional.</b> " + _internacional(s["fed"], ust10, dolar, infl_us))
        c.texto("<b>Nacional.</b> " + _nacional(s, real_cl))
    with j:
        c.texto("<b>Banca.</b> " + _banca(macro))
        c.texto("<b>Derivados.</b> " + _derivados(macro))

    c.seccion("Noticias", "Titulares recientes de las fuentes que ya descarga FRI")
    _noticias(cargadores)
    try:
        from fri.panoramas import agenda_semanal
        agenda_semanal(macro)
    except Exception as e:  # noqa: BLE001
        st.caption(f"Agenda no disponible: {e}")

    c.seccion("Brief Premercado", "Última edición guardada · generada por IA en su fecha (no se genera al abrir esta página)")
    _brief(cargadores)
    c.seccion("Publicaciones", "FRI Daily Brief, Perspectivas Macrofinancieras y archivo")
    _publicaciones()
    c.seccion("Financial Knowledge Brain", "Conceptos, biblioteca, Observatorio regulatorio y expedientes")
    c.texto('<a href="?s=investigacion&p=investigador" target="_self">Explorar conceptos y conexiones</a> · '
            '<a href="?s=investigacion&p=regulacion" target="_self">Observatorio regulatorio</a> · '
            '<a href="?s=investigacion&p=investigaciones" target="_self">Expedientes técnicos</a> · '
            '<a href="?s=investigacion&p=explorador" target="_self">Explorador de datos</a>')


def _usd(s: pd.Series) -> str:
    if s.empty:
        return c.cifra("Dólar observado", "No disponible", na=True)
    v = _pct(s, 365)
    return c.cifra("Dólar observado", c.n(s.iloc[-1], 2), "$", c.variacion(v, 1, "%", "12 meses"), negativa=False,
                   meta=f"Dato de {s.index[-1]:%d-%m-%Y} · publicado por el BCCh (operaciones del día hábil anterior)")


def _internacional(fed, ust10, dolar, infl_us) -> str:
    partes = []
    if len(fed):
        cambio = d.diferencia(fed, 365)
        partes.append(f"La tasa efectiva de fondos federales está en {c.n(fed.iloc[-1])} %" + (f" ({c.n(cambio, 2, True)} pp en 12 meses)" if cambio is not None else "") + ".")
    if len(infl_us):
        partes.append(f"La inflación anual de EE. UU. (IPC) fue {c.n(infl_us.iloc[-1], 1)} % en {infl_us.index[-1]:%m-%Y}.")
    if len(ust10):
        partes.append(f"El Treasury a 10 años rinde {c.n(ust10.iloc[-1])} %.")
    if len(dolar):
        v = _pct(dolar, 365)
        if v is not None:
            partes.append(f"El dólar global {'se fortaleció' if v > 0 else 'se debilitó'} {c.n(abs(v), 1)} % en 12 meses: "
                          "un dólar más fuerte suele acompañar presiones al alza sobre el USD/CLP.")
    return " ".join(partes) or "Sin datos internacionales en la base."


def _nacional(s, real_cl) -> str:
    partes = []
    if len(s["ipc"]):
        brecha = s["ipc"].iloc[-1] - 3
        partes.append(f"La inflación anual es {c.n(s['ipc'].iloc[-1], 1)} % ({s['ipc'].index[-1]:%m-%Y}), {c.n(abs(brecha), 1)} pp "
                      f"{'sobre' if brecha > 0 else 'bajo'} la meta de 3 %.")
    if len(s["tpm"]):
        partes.append(f"La TPM está en {c.n(s['tpm'].iloc[-1])} %" + (f" y la tasa real ex post en {c.n(real_cl.iloc[-1], 1, True)} %" if len(real_cl) else "") + ".")
    if len(s["imacec"]):
        partes.append(f"El Imacec varió {c.n(s['imacec'].iloc[-1], 1, True)} % anual en {s['imacec'].index[-1]:%m-%Y}.")
    return " ".join(partes) or "Sin datos nacionales en la base."


def _banca(macro) -> str:
    import fuente_cmf as cmf
    v = {k: d.serie(macro, cmf.nombre(k, cmf.SISTEMA)) for k in ("roae", "eficiencia", "mora90", "solvencia", "colocaciones")}
    if v["roae"].empty:
        return "Sin estadísticas bancarias de la CMF en la base."
    partes = [f"A {v['roae'].index[-1]:%m-%Y}, el sistema bancario muestra un ROAE de {c.n(v['roae'].iloc[-1], 1)} % y una eficiencia "
              f"(gastos sobre ingresos operacionales) de {c.n(v['eficiencia'].iloc[-1], 1)} %."]
    if len(v["mora90"]):
        partes.append(f"La morosidad de 90 días o más alcanza {c.n(v['mora90'].iloc[-1], 2)} % de las colocaciones.")
    if len(v["solvencia"]):
        partes.append(f"El patrimonio efectivo equivale a {c.n(v['solvencia'].iloc[-1], 1)} % de los activos ponderados por riesgo ({v['solvencia'].index[-1]:%m-%Y}).")
    return " ".join(partes) + " Fuente: CMF."


def _derivados(macro) -> str:
    import fuente_bde as b
    tot = d.serie(macro, b.nombre(b.POR_CODIGO["F099.DER.STO.Z.40.Z.Z.TOT.Z.MMUSD.MLME.Z.Z.0.M"]))
    neto = d.serie(macro, b.nombre(b.POR_CODIGO["F029.FWD.STO.Z.D"]))
    if tot.empty:
        return "Sin estadísticas de derivados en la base."
    v = _pct(tot, 365)
    txt = (f"Los bancos mantienen derivados de moneda extranjera contra pesos por USD {c.n(tot.iloc[-1] / 1000, 1)} mil millones de nocional vigente "
           f"({tot.index[-1]:%m-%Y}" + (f"; {c.n(v, 1, True)} % en 12 meses" if v is not None else "") + ").")
    if len(neto):
        txt += f" La posición neta en derivados del mercado cambiario formal es USD {c.n(neto.iloc[-1], 0)} millones ({neto.index[-1]:%d-%m-%Y})."
    return txt + " Son montos nocionales, no precios. Fuente: BCCh, SIID-TR."


def _noticias(cargadores) -> None:
    cargar = cargadores.get("noticias")
    if cargar is None:
        st.caption("No disponible: sin acceso a las noticias.")
        return
    try:
        df = cargar().head(8)
    except Exception as e:  # noqa: BLE001
        st.caption(f"No se pudieron leer las noticias: {e}")
        return
    if df.empty:
        st.caption("La base no tiene titulares.")
        return
    import html
    st.markdown("".join(f'<div class="fri2-texto" style="padding:7px 0;border-bottom:1px solid #DFE3E6"><a href="{html.escape(str(r.link))}" target="_blank" rel="noopener">'
                        f'{html.escape(str(r.titulo))}</a> <span class="fri2-nota">· {html.escape(str(r.fuente))} · {pd.Timestamp(r.fecha_publicacion):%d-%m %H:%M}</span></div>'
                        for r in df.itertuples()), unsafe_allow_html=True)


EXTRACTO_BRIEF = 1400   # caracteres del extracto en Síntesis; el texto completo está en Informes


def _brief(cargadores) -> None:
    """Extracto de la última edición del Brief Premercado ya guardada (brief_diario). No llama a Gemini: solo lee la publicación."""
    import politica_fuentes as pf   # misma regla que la sección original: el Brief puede citar precios de Yahoo
    if not pf.seccion_disponible("Brief Premercado"):
        st.markdown(pf.html_no_disponible("El Brief Premercado puede citar precios de Yahoo Finance."), unsafe_allow_html=True)
        return
    cargar = cargadores.get("briefs")
    if cargar is None:
        st.caption("No disponible: sin acceso a las ediciones guardadas.")
        return
    try:
        df = cargar()
    except Exception as e:  # noqa: BLE001
        st.caption(f"No se pudieron leer las ediciones del Brief: {e}")
        return
    if df.empty:
        st.caption("La base no tiene ediciones del Brief.")
        return
    ultima = df.assign(fecha=pd.to_datetime(df["fecha"])).sort_values("fecha").iloc[-1]
    import daily_brief as db
    nueva = db.es_documento(ultima.get("contenido_bilingue"))
    texto = db.a_markdown(db.cargar(ultima["contenido_bilingue"]), ingles=False) if nueva else str(ultima["contenido"])   # solo español
    corte = texto[:EXTRACTO_BRIEF].rsplit("\n", 1)[0] if len(texto) > EXTRACTO_BRIEF else texto
    c.nota(f"Edición del {ultima['fecha']:%d-%m-%Y}, generada con IA en su fecha y sin revisión posterior "
           "(las ediciones anteriores al 08-12-2026 están en inglés).")
    with st.expander("Leer el extracto", expanded=False):
        st.markdown(corte.replace("$", "\\$") + ("\n\n…" if len(texto) > len(corte) else ""))
    pdf = cargadores.get("pdf_brief")
    if pdf is not None:     # el PDF del Daily Brief se descarga aquí (23-12-2026); se genera recién al hacer clic
        st.download_button("Descargar el Daily Brief en PDF", data=pdf, file_name=f"FRI_Daily_Brief_{ultima['fecha']:%Y-%m-%d}.pdf",
                           mime="application/pdf", key="fri2_sintesis_brief_pdf")
    c.texto('<a href="?s=informes&p=daily" target="_self">Historial del Daily Brief</a>')


def _publicaciones() -> None:
    import archivo_semanal
    integras = [e for e, ok in archivo_semanal.ediciones() if ok]
    if integras:
        e = integras[0]
        c.texto(f"<b>Informe semanal (formato anterior):</b> semana del {pd.Timestamp(e.lunes):%d-%m} al {pd.Timestamp(e.domingo):%d-%m-%Y}"
                f"{' (edición de prueba)' if e.prueba else ''}. {e.resumen[0].replace('**', '') if e.resumen else ''} "
                '<a href="?s=informes&p=archivo" target="_self">Leer el informe</a>')
    else:
        c.texto("<b>Informe semanal (formato anterior):</b> aún no hay ediciones publicadas.")
    c.texto('<a href="?s=informes&p=perspectivas" target="_self">Perspectivas Macrofinancieras</a> · '
            '<a href="?s=informes&p=daily" target="_self">FRI Daily Brief</a> · '
            '<a href="?s=informes&p=archivo" target="_self">Archivo histórico de publicaciones</a>')
