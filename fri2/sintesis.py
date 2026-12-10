"""FRI 2.0 · Síntesis: la página principal. Todas las cifras salen de la base de FRI con su fecha. Orden (pedido 10-12-2026):
cifras de Chile y el mundo en un solo bloque (con los indicadores clave del Brief), resumen completo del Brief en español,
publicaciones, agenda económica y, al final, los titulares de noticias."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from fri2 import componentes as c
from fri2 import datos as d

UST10 = "Bono del Tesoro de EEUU a 10 años (Treasury Constant Maturity, H.15)"
SOFR = "Tasa SOFR de EEUU (Secured Overnight Financing Rate)"
DOLAR_GLOBAL = "Índice amplio del dólar de EEUU (DTWEXBGS, nominal, ene-2006=100)"


def _nombres():
    from catalogo_fx import NOMBRE_COBRE, NOMBRE_TASA_CHILE, NOMBRE_TASA_EEUU, NOMBRE_TIPO_DE_CAMBIO_OBSERVADO
    from fri.macro import UF
    from fri.panoramas import NOMBRE_DESEMPLEO, NOMBRE_IMACEC, NOMBRE_IPC
    return dict(tpm=NOMBRE_TASA_CHILE, fed=NOMBRE_TASA_EEUU, usd=NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, cobre=NOMBRE_COBRE, uf=UF,
                ipc=NOMBRE_IPC, imacec=NOMBRE_IMACEC, des=NOMBRE_DESEMPLEO)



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
    ust10, sofr, dolar = (d.serie(macro, x) for x in (UST10, SOFR, DOLAR_GLOBAL))
    precios = _precios(cargadores)

    # Un solo bloque de cifras: Chile, entorno internacional y los indicadores clave del Brief Premercado que no estaban
    # (Dow Jones, Nasdaq, VIX, petróleo WTI). El «IPSA (proxy ECH)» del Brief no se agrega: ECH no se presenta como IPSA.
    c.seccion("Chile y el mundo en cifras", "Último dato de cada serie, con su fecha · BCCh, INE, FRED y, si está autorizado, Yahoo Finance")
    c.cifras([
        c.cifra_serie("Tasa de política monetaria", s["tpm"], "%", 2, var_unidad="pp"),
        c.cifra_serie("IPC, variación anual", s["ipc"], "%", 1, mensual=True, var_unidad="pp"),
        c.cifra_serie("Imacec, variación anual", s["imacec"], "%", 1, mensual=True, var_unidad="pp"),
        _usd(s["usd"]),
        c.cifra_serie("Unidad de fomento", s["uf"], "CLP", 2, var_unidad="CLP"),
        c.cifra_serie("Desocupación", s["des"], "%", 1, mensual=True, var_unidad="pp"),
        c.cifra_serie("Tasa efectiva de fondos federales", s["fed"], "%", 2),
        c.cifra_serie("Treasury a 10 años", ust10, "%", 2),
        c.cifra_serie("SOFR", sofr, "%", 2),
        c.cifra_serie("Dólar global (índice amplio)", dolar, "", 1, var_unidad="pts"),
        c.cifra_serie("Cobre", s["cobre"], "USD/lb", 2, var_unidad="USD"),
        *[_precio(rotulo, precios.get(ticker, pd.Series(dtype=float)), unidad, dec) for rotulo, ticker, unidad, dec in PRECIOS_CLAVE],
    ])

    c.seccion("Brief Premercado", "Resumen de noticias de la última edición guardada · generado por IA en su fecha (no se genera al abrir esta página)")
    _brief(cargadores)
    c.seccion("Publicaciones", "Informe semanal, Brief Premercado y archivo")
    _publicaciones()
    c.seccion("Financial Knowledge Brain", "Conceptos, biblioteca, Observatorio regulatorio y expedientes")
    c.texto('<a href="?s=investigacion&p=investigador" target="_self">Explorar conceptos y conexiones</a> · '
            '<a href="?s=investigacion&p=regulacion" target="_self">Observatorio regulatorio</a> · '
            '<a href="?s=investigacion&p=investigaciones" target="_self">Expedientes técnicos</a> · '
            '<a href="?s=investigacion&p=explorador" target="_self">Explorador de datos</a>')

    # Al final: la agenda económica y, después, los titulares (enlaces a las fuentes).
    try:
        from fri.panoramas import agenda_semanal
        agenda_semanal(macro)
    except Exception as e:  # noqa: BLE001
        st.caption(f"Agenda no disponible: {e}")
    c.seccion("Noticias", "Titulares recientes de las fuentes que ya descarga FRI")
    _noticias(cargadores)


# Indicadores clave del Brief Premercado que se suman a las cifras (rótulo, ticker, unidad, decimales). Cifras de Yahoo Finance:
# solo con la fuente autorizada, igual que el S&P 500.
PRECIOS_CLAVE = [("S&P 500", "^GSPC", "", 0), ("Dow Jones", "^DJI", "", 0), ("Nasdaq Composite", "^IXIC", "", 0),
                 ("VIX (volatilidad implícita del S&P 500)", "^VIX", "", 1), ("Petróleo WTI", "CL=F", "USD/barril", 2)]


def _precios(cargadores) -> dict[str, pd.Series]:
    import politica_fuentes as pf
    if not pf.yahoo_autorizado() or "precios" not in cargadores:
        return {}
    try:
        from fri.panoramas import serie_precio
        tickers = tuple(t for _r, t, _u, _d in PRECIOS_CLAVE)
        df = cargadores["precios"](tickers=tickers)
        return {t: serie_precio(df, t) for t in tickers}
    except Exception:  # noqa: BLE001
        return {}


def _precio(rotulo: str, s: pd.Series, unidad: str, dec: int) -> str:
    if s is None or s.empty:
        return c.cifra(rotulo, "No disponible", na=True, meta="Requiere precios autorizados de Yahoo Finance")
    s = s.set_axis(pd.to_datetime(s.index))
    tramo = s[s.index >= s.index[-1] - pd.DateOffset(years=2)]
    return c.cifra(rotulo, c.n(s.iloc[-1], dec), unidad, c.variacion(_pct(s, 365), 1, "%", "12 meses"),
                   meta=f"Dato de {s.index[-1]:%d-%m-%Y} · Yahoo Finance", serie=tramo)


def _usd(s: pd.Series) -> str:
    if s.empty:
        return c.cifra("Dólar observado", "No disponible", na=True)
    v = _pct(s, 365)
    return c.cifra("Dólar observado", c.n(s.iloc[-1], 2), "CLP", c.variacion(v, 1, "%", "12 meses"), negativa=False,
                   meta=f"Dato de {s.index[-1]:%d-%m-%Y} · publicado por el BCCh (operaciones del día hábil anterior)")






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


def resumen_en_espanol(bilingue: str) -> str:
    """El resumen de noticias del Brief en español, completo: de cada línea «inglés <<<ES>>> español» queda el español, con
    el mismo marcador Markdown (##, ###, -). Se omite el glosario final (no es parte del resumen)."""
    import re
    salida = []
    for linea in bilingue.splitlines():
        if re.match(r"\s*##\s+(Glossary|Glosario)\b", linea):
            break
        partes = re.split(r"<<<\s*ES\s*>>>", linea, maxsplit=1)
        if len(partes) == 2:
            marcador = re.match(r"\s*(#{1,6}\s+|[-*]\s+|\d+\.\s+)?", partes[0]).group(1) or ""
            salida.append(marcador + partes[1].strip())
        else:
            salida.append(linea)
    return "\n".join(salida).strip()


def _brief(cargadores) -> None:
    """Resumen de noticias completo de la última edición del Brief Premercado ya guardada (brief_diario), en español cuando la
    edición tiene su versión bilingüe. No llama a Gemini: solo lee la publicación."""
    import re
    import politica_fuentes as pf   # misma regla que la sección original: el Brief puede citar precios de Yahoo
    if not pf.seccion_disponible("Brief Premercado"):
        st.markdown(pf.html_no_disponible("El Brief Premercado puede citar precios de Yahoo Finance."), unsafe_allow_html=True)
        return
    cargar = cargadores.get("brief") or cargadores.get("briefs")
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
    bilingue = ultima.get("contenido_bilingue")
    if isinstance(bilingue, str) and "<<<" in bilingue:
        texto = resumen_en_espanol(bilingue)
        c.nota(f"Edición del {ultima['fecha']:%d-%m-%Y}. Generada por IA en su fecha y traducida al español al generarse; sin revisión posterior.")
    else:
        texto = str(ultima["contenido"])
        c.nota(f"Edición del {ultima['fecha']:%d-%m-%Y}, solo en inglés: esta edición no tiene su traducción al español guardada. "
               "Generada por IA en su fecha y sin revisión posterior.")
    # Títulos del Brief un nivel más chicos que los de la página (## → ####, ### → #####); «$» escapado para Markdown.
    texto = re.sub(r"(?m)^(#{2,3})\s", lambda m: "#" * (len(m.group(1)) + 2) + " ", texto)
    st.markdown(texto.replace("$", "\\$"))
    c.texto('<a href="?s=informes&p=especializados" target="_self">Brief con indicadores y PDF</a> · '
            '<a href="?s=informes&p=archivo" target="_self">Ediciones anteriores</a>')


def _publicaciones() -> None:
    import archivo_semanal
    integras = [e for e, ok in archivo_semanal.ediciones() if ok]
    if integras:
        e = integras[0]
        c.texto(f"<b>Informe semanal:</b> semana del {pd.Timestamp(e.lunes):%d-%m} al {pd.Timestamp(e.domingo):%d-%m-%Y}"
                f"{' (edición de prueba)' if e.prueba else ''}. {e.resumen[0].replace('**', '') if e.resumen else ''} "
                '<a href="?s=informes&p=informe" target="_self">Leer el informe</a>')
    else:
        c.texto("<b>Informe semanal:</b> aún no hay ediciones publicadas.")
    c.texto('<a href="?s=informes&p=especializados" target="_self">Brief Premercado e informes especializados</a> · '
            '<a href="?s=informes&p=archivo" target="_self">Archivo histórico de publicaciones</a>')
