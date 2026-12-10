"""FRI 2.0: estilo común de las tablas de instrumentos (acciones, ETF, renta fija, materias primas, divisas, indicadores).

Solo presentación: recibe las mismas cifras, formatos y tooltips que tabla_tooltips.tabla_con_tooltips y las dibuja con la
identidad aprobada: grupos de columnas con título naranjo, cifras en negro alineadas a la derecha (las variaciones no se
colorean), líneas finas grises, separación entre grupos y una barra de dirección junto al retorno principal (naranjo si sube,
gris si baja). Las filas atrasadas quedan en gris, como antes. estilos.aplicar() conecta este dibujo con tabla_tooltips.
"""
from __future__ import annotations

import html

import pandas as pd

from formato_numerico import a_chileno
from fri2.estilos import BLACK, G100, G200, G400, G500, ORANGE, SANS, TEXTO_2, TEXTO_3, WHITE

# Grupo de cada encabezado (los cortos que ya usan las secciones). Lo que no está aquí va sin grupo.
GRUPO_POR_COLUMNA = {
    **{c: "Rentabilidad" for c in ("1D %", "1W %", "1M %", "YTD %", "1A %", "Retorno/año %", "Peor mes %", "Meses gan. %")},
    **{c: "Riesgo" for c in ("Vol. %", "Caída máx. %", "Beta", "Correl.", "Correl. CLP", "Rango 1A %", "Sensib. emp.", "R²")},
    **{c: "Desempeño" for c in ("Sharpe", "vs S&P (pp)", "Carry/Vol")},
    **{c: "Tasas" for c in ("Tasa local", "Difer. (pp)")},
    **{c: "Retorno 1 año" for c in ("Spot 1A %", "Carry 1A %", "Total 1A %")},
}
# Columna que lleva la barra de dirección (la primera que exista).
COLUMNAS_CON_BARRA = ("YTD %", "Total 1A %", "Retorno/año %")

CSS = f"""
<style>
.fri2-tb {{ width:100%; border-collapse:collapse; font-family:{SANS}; font-size:14px; color:{BLACK};
  font-variant-numeric: tabular-nums; border:1px solid {G200} !important; }}
.fri2-tb th, .fri2-tb td {{ padding:7px 12px !important; white-space:nowrap; text-align:right;
  border-top:none !important; border-left:none !important; border-right:none !important; background:transparent; }}
.fri2-tb thead th {{ border-bottom:none !important; }}
.fri2-tb th.fri2-tb-izq, .fri2-tb td.fri2-tb-izq {{ text-align:left; }}
.fri2-tb thead tr.fri2-tb-grupos th {{ color:{ORANGE}; font-size:12px; font-weight:600; letter-spacing:.06em;
  text-transform:uppercase; text-align:center; padding:12px 12px 6px !important; }}
.fri2-tb thead tr.fri2-tb-grupos th span {{ display:block; border-bottom:1px solid {ORANGE}; padding-bottom:6px; }}
.fri2-tb thead tr.fri2-tb-cols th {{ font-weight:600; border-bottom:1px solid {BLACK} !important; padding-top:6px; }}
.fri2-tb tbody td {{ border-bottom:1px solid {G200} !important; }}
.fri2-tb tbody tr:hover td {{ background:{G100}; }}
.fri2-tb td.fri2-tb-ticker {{ font-weight:600; }}
.fri2-tb .fri2-tb-sep {{ border-left:1px solid {G200} !important; }}
.fri2-tb tr.fri2-tb-atrasada td {{ color:{TEXTO_3}; }}
.fri2-tb-pista {{ display:inline-block; width:56px; height:6px; background:{G100}; margin-left:10px; vertical-align:middle;
  border-radius:3px; overflow:hidden; text-align:left; }}
.fri2-tb-pista span {{ display:block; height:100%; border-radius:3px; }}
.fri2-tb-punto {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:8px; vertical-align:middle; }}
.fri2-tb-al_dia {{ background:{ORANGE}; }}
.fri2-tb-rezago {{ background:{G500}; }}
.fri2-tb-atrasado {{ background:transparent; border:1.5px solid {G500}; width:7px; height:7px; }}
.fri2-tb-desplazable {{ overflow-y: auto; border: 1px solid {G200}; }}
.fri2-tb-desplazable .fri2-tb {{ border: none !important; }}
.fri2-tb-desplazable thead th {{ position: sticky; top: 0; background: {WHITE} !important; z-index: 1; }}
.fri2-tb-pie {{ display:flex; flex-wrap:wrap; gap:8px 28px; align-items:center; font-family:{SANS}; font-size:13px;
  color:{TEXTO_2}; margin:12px 2px 4px; }}
.fri2-tb-pie .fri2-tb-conteo {{ margin-left:auto; color:{BLACK}; }}
</style>
"""


def barra(valor, maximo: float) -> str:
    if valor is None or pd.isna(valor) or maximo <= 0:
        return '<span class="fri2-tb-pista"></span>'
    ancho = max(4.0, min(100.0, abs(float(valor)) / maximo * 100))
    color = ORANGE if valor > 0 else G400
    return f'<span class="fri2-tb-pista"><span style="width:{ancho:.0f}%;background:{color}"></span></span>'


def encabezados(columnas: list[tuple[str, str]], primera: str, final: str | None = None, izquierda=()) -> str:
    """columnas = [(grupo, título)]. Fila de grupos solo si alguna columna tiene grupo; separa cada cambio de grupo."""
    fila_cols = [f'<th class="fri2-tb-izq">{html.escape(primera)}</th>']
    anterior = None
    for grupo, titulo in columnas:
        clase = ("fri2-tb-sep " if grupo and grupo != anterior else "") + ("fri2-tb-izq" if titulo in izquierda else "")
        fila_cols.append(f'<th class="{clase}">{html.escape(titulo)}</th>')
        anterior = grupo
    if final:
        fila_cols.append(f'<th class="fri2-tb-sep">{html.escape(final)}</th>')
    grupos_html = ""
    if any(g for g, _ in columnas):
        fila_grupos, i = ["<th></th>"], 0
        while i < len(columnas):
            g = columnas[i][0]
            n = 1
            while i + n < len(columnas) and columnas[i + n][0] == g:
                n += 1
            contenido = f"<span>{html.escape(g)}</span>" if g else ""
            fila_grupos.append(f'<th colspan="{n}" class="{"fri2-tb-sep" if g else ""}">{contenido}</th>')
            i += n
        if final:
            fila_grupos.append('<th class="fri2-tb-sep"></th>')
        grupos_html = f'<tr class="fri2-tb-grupos">{"".join(fila_grupos)}</tr>'
    return f'<thead>{grupos_html}<tr class="fri2-tb-cols">{"".join(fila_cols)}</tr></thead>'


def _texto(valor, formato) -> str:
    from tabla_tooltips import sin_signo_en_cero
    if formato is not None and pd.notna(valor):
        return formato(valor) if callable(formato) else sin_signo_en_cero(a_chileno(formato.format(valor)))
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return "—"
    return html.escape(str(valor))


def tabla_generica(datos: pd.DataFrame, _divergentes, _secuenciales, formatos: dict, construir_tooltip,
                   titulo_primera_columna: str = "Ticker", relleno_horizontal: int = 7) -> str:
    """Misma firma y mismas cifras que tabla_tooltips.tabla_con_tooltips; sin colores de fondo (las listas de colores se
    reciben y se ignoran a propósito)."""
    from glosario import TOOLTIP_CSS, tooltip_html
    from tabla_tooltips import COLUMNA_ATRASADO

    atrasado = datos[COLUMNA_ATRASADO] if COLUMNA_ATRASADO in datos else pd.Series(False, index=datos.index)
    mostradas = [c for c in datos.columns if c != COLUMNA_ATRASADO]
    numericas = {c for c in mostradas if pd.api.types.is_numeric_dtype(datos[c])}
    columnas = [(GRUPO_POR_COLUMNA.get(c, ""), c) for c in mostradas]
    con_barra = next((c for c in COLUMNAS_CON_BARRA if c in numericas), None)
    maximo = float(datos[con_barra].abs().max()) if con_barra and datos[con_barra].notna().any() else 0.0

    filas = []
    for nombre, fila in datos.iterrows():
        gris = bool(atrasado[nombre])
        contenido = construir_tooltip(nombre, fila)
        etiqueta = html.escape(str(nombre))
        celdas = [f'<td class="fri2-tb-izq fri2-tb-ticker">{tooltip_html(etiqueta, contenido) if contenido else etiqueta}</td>']
        anterior = None
        for grupo, col in columnas:
            clases = []
            if grupo and grupo != anterior:
                clases.append("fri2-tb-sep")
            if col not in numericas:
                clases.append("fri2-tb-izq")
            texto = _texto(fila[col], formatos.get(col))
            if col == con_barra:
                texto += barra(fila[col], maximo)
            celdas.append(f'<td class="{" ".join(clases)}">{texto}</td>')
            anterior = grupo
        filas.append(('<tr class="fri2-tb-atrasada">' if gris else "<tr>") + "".join(celdas) + "</tr>")

    return (TOOLTIP_CSS + CSS + '<table class="fri2-tb">' + encabezados(columnas, titulo_primera_columna, izquierda=[c for c in mostradas if c not in numericas])
            + "<tbody>" + "".join(filas) + "</tbody></table>")


# ---- Tablas simples de FRI 1.0 (st.dataframe) con el mismo estilo ----
MAX_FILAS_COMO_HTML = 200
PARAMETROS_COMPATIBLES = {"use_container_width", "width", "height", "hide_index"}


def _texto_plano(valor) -> str:
    from formato_numerico import cifra
    if valor is None or (not isinstance(valor, str) and pd.api.types.is_scalar(valor) and pd.isna(valor)):
        return "—"
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, (int,)) or (hasattr(valor, "dtype") and pd.api.types.is_integer_dtype(getattr(valor, "dtype", None))):
        return cifra(float(valor), 0)
    if isinstance(valor, float) or pd.api.types.is_float(valor):
        return cifra(float(valor), 2)
    if isinstance(valor, pd.Timestamp):
        return valor.strftime("%d-%m-%Y")
    return html.escape(str(valor))


FILAS_SIN_DESPLAZAMIENTO = 12   # más filas: alto máximo con desplazamiento interno y encabezado fijo (como st.dataframe)


def con_desplazamiento(contenido: str, filas: int, alto=None) -> str:
    if isinstance(alto, (int, float)) and alto > 0:
        maximo = int(alto)
    elif filas > FILAS_SIN_DESPLAZAMIENTO:
        maximo = 38 * FILAS_SIN_DESPLAZAMIENTO + 50
    else:
        return contenido
    return f'<div class="fri2-tb-desplazable" style="max-height:{maximo}px">{contenido}</div>'


def tabla_desde_dataframe(data, hide_index=None, derecha=()) -> str | None:
    """HTML con el estilo de FRI 2.0 para un DataFrame o un Styler de pandas, o None si conviene dejar st.dataframe
    (tabla larga, columnas de varios niveles, u otro tipo de datos). Con un Styler se usan sus textos ya formateados."""
    from pandas.io.formats.style import Styler
    estilo = data if isinstance(data, Styler) else None
    df = estilo.data if estilo is not None else data
    if not isinstance(df, pd.DataFrame) or df.empty or len(df) > MAX_FILAS_COMO_HTML:
        return None
    if isinstance(df.columns, pd.MultiIndex) or isinstance(df.index, pd.MultiIndex):
        return None
    ocultas = set(getattr(estilo, "hidden_columns", []) or []) if estilo is not None else set()
    posiciones = [j for j in range(df.shape[1]) if j not in ocultas]
    if hide_index is None:
        hide_index = isinstance(df.index, pd.RangeIndex) or bool(estilo is not None and getattr(estilo, "hide_index_", [False])[0])
    numericas = {j for j in posiciones if pd.api.types.is_numeric_dtype(df.dtypes.iloc[j]) and not pd.api.types.is_bool_dtype(df.dtypes.iloc[j])}
    numericas |= {j for j in posiciones if df.columns[j] in set(derecha)}   # cifras ya formateadas como texto

    def texto(i, j):
        valor = df.iat[i, j]
        if estilo is not None:
            try:
                return str(estilo._display_funcs[(i, j)](valor))
            except Exception:   # noqa: BLE001
                pass
        return _texto_plano(valor)

    filas = []
    for i in range(len(df)):
        celdas = [] if hide_index else [f'<td class="fri2-tb-izq fri2-tb-ticker">{html.escape(str(df.index[i]))}</td>']
        for j in posiciones:
            clase = "" if j in numericas else "fri2-tb-izq"
            celdas.append(f'<td class="{clase}">{texto(i, j)}</td>')
        filas.append("<tr>" + "".join(celdas) + "</tr>")
    titulos = [str(df.columns[j]) for j in posiciones]
    izquierda = [str(df.columns[j]) for j in posiciones if j not in numericas]
    if hide_index:   # sin columna de índice: el primer encabezado es el de la primera columna
        cab = encabezados([("", t) for t in titulos[1:]], titulos[0], izquierda=izquierda) if titulos else ""
    else:
        cab = encabezados([("", t) for t in titulos], str(df.index.name or ""), izquierda=izquierda)
    return CSS + '<table class="fri2-tb">' + cab + "<tbody>" + "".join(filas) + "</tbody></table>"
