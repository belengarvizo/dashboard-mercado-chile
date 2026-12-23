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
    c.seccion("Key Indicators", "Último dato de cada serie, con su fecha · BCCh, INE, FRED y, si está autorizado, Yahoo Finance")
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
    # 10-12-2026: sin Publicaciones ni Financial Knowledge Brain (siguen en Informes e Investigación). Al final, la agenda
    # económica y después los titulares (enlaces a las fuentes).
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
    import daily_brief as db
    if db.es_documento(bilingue):        # formato nuevo (daily_brief.MARCA): solo español en FRI desde el 23-12-2026
        texto = db.a_markdown(db.cargar(bilingue), ingles=False)
        c.nota(f"Edición del {ultima['fecha']:%d-%m-%Y}. Generada por IA en su fecha; sin revisión posterior.")
    elif isinstance(bilingue, str) and "<<<" in bilingue:
        texto = resumen_en_espanol(bilingue)
        c.nota(f"Edición del {ultima['fecha']:%d-%m-%Y}. Generada por IA en su fecha y traducida al español al generarse; sin revisión posterior.")
    else:
        texto = str(ultima["contenido"])
        c.nota(f"Edición del {ultima['fecha']:%d-%m-%Y}, solo en inglés: esta edición no tiene su traducción al español guardada. "
               "Generada por IA en su fecha y sin revisión posterior.")
    st.markdown(brief_html(texto), unsafe_allow_html=True)   # sin enlaces a Informes al pie (10-12-2026)
    pdf = cargadores.get("pdf_brief")
    if pdf is not None:     # el PDF del Daily Brief se descarga aquí (23-12-2026); se genera recién al hacer clic
        st.download_button("Descargar el Daily Brief en PDF", data=pdf, file_name=f"FRI_Daily_Brief_{ultima['fecha']:%Y-%m-%d}.pdf",
                           mime="application/pdf", key="fri2_sintesis_brief_pdf")


def _en_linea(texto: str) -> str:
    """Markdown de una línea del Brief a HTML seguro: **negrita**, *cursiva* y [enlace](url); «$» como entidad (sin LaTeX)."""
    import html
    import re
    t = html.escape(texto.strip(), quote=False)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", lambda m: f'<a href="{m.group(2)}" target="_blank" rel="noopener">{m.group(1)}</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<i>\1</i>", t)
    return t.replace("$", "&#36;")


def brief_html(texto: str) -> str:
    """El resumen del Brief en tarjetas: una por sección (##), con sus subtítulos (###) y viñetas; el texto suelto antes de
    la primera sección va como entradilla. Solo presentación: el contenido es el de la edición guardada, completo."""
    import re
    secciones, entrada = [], []
    for linea in texto.splitlines():
        if not linea.strip():
            continue
        if (m := re.match(r"\s*##\s+(.*)", linea)) and not re.match(r"\s*###", linea):
            secciones.append({"titulo": m.group(1), "partes": []})
            continue
        destino = secciones[-1]["partes"] if secciones else entrada
        if m := re.match(r"\s*###\s+(.*)", linea):
            destino.append(("sub", m.group(1)))
        elif m := re.match(r"\s*(?:[-*]|\d+\.)\s+(.*)", linea):
            destino.append(("item", m.group(1)))
        else:
            destino.append(("parrafo", linea))

    def cuerpo(partes) -> str:
        salida, lista = [], []
        for tipo, contenido in partes + [("fin", "")]:
            if tipo == "item":
                lista.append(contenido)
                continue
            if lista:
                salida.append("<ul>" + "".join(f"<li>{_en_linea(x)}</li>" for x in lista) + "</ul>")
                lista = []
            if tipo == "sub":
                salida.append(f'<div class="sub">{_en_linea(contenido)}</div>')
            elif tipo == "parrafo":
                salida.append(f"<p>{_en_linea(contenido)}</p>")
        return "".join(salida)

    tarjetas = "".join(f'<div class="fri2-brief-tarjeta"><div class="titulo">{_en_linea(s["titulo"])}</div>{cuerpo(s["partes"])}</div>'
                       for s in secciones)
    inicio = f'<div class="fri2-brief-entrada">{cuerpo(entrada)}</div>' if entrada else ""
    return f'{inicio}<div class="fri2-brief">{tarjetas}</div>'
