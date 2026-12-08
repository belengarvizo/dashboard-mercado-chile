"""FRI 2.0: sistema visual compartido («Institutional Fintech»): cifras con micrográficos, secciones editoriales, gráficos con
degradados hacia el blanco, halo en el último dato, ventanas flotantes translúcidas, cursores y navegador temporal; tablas
editoriales con micrográficos; treemaps, contornos, superficies, distribuciones con zona de riesgo y paneles coordinados.

Todo con Plotly y la paleta aprobada (sin dependencias nuevas). Los efectos nunca cambian los datos: escalas, unidades, fechas
y fuentes se muestran tal cual; sin animaciones permanentes (solo una transición breve al actualizar)."""
from __future__ import annotations
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from fri2 import datos
from fri2.estilos import BLACK, COLORES_SERIES, G100, G200, G300, G400, G500, O100, O200, O300, O400, ORANGE, SANS, SERIF, TEXTO_3, WHITE

NARANJA_RGB = "253,81,8"
ESCALA_SECUENCIAL = [[0, O100], [0.35, O200], [0.6, O300], [0.8, O400], [1, ORANGE]]
ESCALA_DIVERGENTE = [[0, G500], [0.25, G300], [0.5, WHITE], [0.75, O300], [1, ORANGE]]   # negativo gris · cero blanco · positivo naranja
_GRAFICOS = [0]


def reiniciar() -> None:
    """Al comenzar cada ejecución: numera los gráficos para darles una clave estable y única."""
    _GRAFICOS[0] = 0


def _clave() -> str:
    _GRAFICOS[0] += 1
    return f"fri2_grafico_{_GRAFICOS[0]}"


def n(x, dec: int = 2, signo: bool = False) -> str:
    """Formato del proyecto (formato_numerico.cifra): formato chileno, coma decimal y punto de miles; un cero no lleva signo."""
    if x is None or (isinstance(x, float) and x != x):
        return "—"
    from formato_numerico import cifra
    return cifra(float(x), dec, signo)


def desde(s: pd.Series, fecha) -> pd.Series:
    """Tramo desde una fecha; una serie vacía queda vacía (sin comparar índices que no son fechas)."""
    if s is None or s.empty:
        return pd.Series(dtype=float)
    s = s.set_axis(pd.to_datetime(s.index))
    return s[s.index >= pd.Timestamp(fecha)]


# ---------------------------------------------------------------------------
# Micrográficos (SVG en línea, sin JavaScript)
# ---------------------------------------------------------------------------
def micro(s: pd.Series | None, ancho: int = 132, alto: int = 34, puntos: int = 60) -> str:
    if s is None or len(s) < 3:
        return ""
    v = np.asarray(s.dropna().to_numpy(dtype=float)[-puntos:])
    if len(v) < 3 or not np.isfinite(v).all():
        return ""
    lo, hi = float(v.min()), float(v.max())
    rango = (hi - lo) or 1.0
    xs = np.linspace(1, ancho - 5, len(v))
    ys = alto - 3 - (v - lo) / rango * (alto - 8)
    linea = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    gid = f"m{abs(hash((len(v), round(lo, 6), round(hi, 6), round(float(v[-1]), 6)))) % 10**8}"
    return (f'<svg class="fri2-micro" width="{ancho}" height="{alto}" viewBox="0 0 {ancho} {alto}" aria-hidden="true">'
            f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{ORANGE}" stop-opacity=".22"/>'
            f'<stop offset="1" stop-color="{ORANGE}" stop-opacity="0"/></linearGradient>'
            f'<linearGradient id="{gid}l" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{ancho}" y2="0"><stop offset="0" stop-color="{O300}"/><stop offset="1" stop-color="{ORANGE}"/></linearGradient></defs>'
            f'<polygon points="{xs[0]:.1f},{alto} {linea} {xs[-1]:.1f},{alto}" fill="url(#{gid})"/>'
            f'<polyline points="{linea}" fill="none" stroke="url(#{gid}l)" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<line x1="0" y1="{alto - 0.5}" x2="{ancho}" y2="{alto - 0.5}" stroke="{G200}" stroke-width="1"/>'
            f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="5" fill="{ORANGE}" fill-opacity=".18"/><circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="2.4" fill="{ORANGE}"/></svg>')


# ---------------------------------------------------------------------------
# Cifras, secciones y textos
# ---------------------------------------------------------------------------
def variacion(d: float | None, dec: int, unidad: str, plazo: str) -> str:
    """Variación con flecha vertical negra (↑ aumento, ↓ disminución, — sin cambios) y la cifra CON signo, como en la
    referencia aprobada («↑ +0,2 pp», «↓ -0,3 pp», «— 0,00 pp»). Sin color: un aumento no es una mejora por sí mismo."""
    if d is None:
        return ""
    from formato_numerico import direccion
    f = direccion(d, dec)
    rotulo = {"↑": "aumento", "↓": "disminución", "—": "sin cambios"}[f]
    return f'<span class="flecha" aria-label="{rotulo}">{f}</span> {n(d, dec, True)} {unidad} en {plazo}'


def cifra(rotulo: str, valor: str, unidad: str = "", var: str = "", negativa: bool = False, meta: str = "", na: bool = False, serie=None,
          referencia: str = "") -> str:
    """Tarjeta de cifra («Institutional Fintech»): rótulo, cifra grande con degradado, variación con flecha, micrográfico y
    pie (fecha del dato y, si se da, el valor de referencia). El «%» va pegado y del mismo tamaño que la cifra; las demás
    unidades, pequeñas. `negativa` se conserva por compatibilidad y no colorea (el rojo es solo de ilustraciones)."""
    pegada = unidad.strip() == "%" and not na
    unidad_html = "" if pegada or not unidad else f"<small>{html.escape(unidad)}</small>"
    # Pie como en la referencia: «Hace 12 meses ······ 8,3%» sobre una línea fina; la fecha del dato, aparte y pequeña.
    if referencia and ": " in referencia:
        izq, der = referencia.split(": ", 1)
        pie = f'<div class="pie"><span>{html.escape(izq)}</span><span>{html.escape(der)}</span></div>'
    else:
        pie = ""
    larga = " larga" if len(f"{valor}{'%' if pegada else ''}") > 7 else ""      # cifras largas (UF, IMACEC base…) un poco menores
    return (f'<div class="fri2-cifra{" na" if na else ""}{larga}"><div class="rotulo">{html.escape(rotulo)}</div>'
            f'<div class="valor"><span class="num">{valor}{"%" if pegada else ""}</span>{unidad_html}</div>'
            f'<div class="var">{var}</div>{micro(serie, ancho=240, alto=46)}<div class="meta">{html.escape(meta)}</div>{pie}</div>')


def cifra_serie(rotulo: str, s: pd.Series, unidad: str = "%", dec: int = 2, dias_var: int = 365, var_unidad: str = "pp",
                mensual: bool = False, nota: str = "") -> str:
    if s is None or s.empty:
        return cifra(rotulo, "No disponible", na=True, meta=nota or "sin datos en la base")
    s = s.set_axis(pd.to_datetime(s.index))
    d = datos.diferencia(s, dias_var)
    fecha = s.index[-1].strftime("%m-%Y" if mensual else "%d-%m-%Y")
    plazo = '12 meses' if dias_var >= 360 else f'{dias_var} días'
    var = variacion(d, dec, var_unidad, plazo)
    tramo = s[s.index >= s.index[-1] - pd.DateOffset(years=2)]
    # Pie: el valor de hace 12 meses (o del plazo) es el mismo que usa la variación (último − diferencia); solo si la
    # variación está en la unidad de la serie (pp sobre %, o la misma unidad), para no mezclar % con niveles.
    misma = (var_unidad == "pp" and unidad.strip() in ("%", "pp")) or var_unidad.strip() == unidad.strip()
    referencia = f"Hace {plazo}: {n(float(s.iloc[-1]) - d, dec)}{'%' if unidad.strip() == '%' else (' ' + unidad.strip() if unidad.strip() else '')}"         if (d is not None and misma) else ""
    return cifra(rotulo, n(s.iloc[-1], dec), unidad, var, negativa=bool(d is not None and d < 0),
                 meta=f"Dato de {fecha}" + (f" · {nota}" if nota else ""), serie=tramo, referencia=referencia)


def cifras(tarjetas: list[str]) -> None:
    st.markdown(f'<div class="fri2-cifras">{"".join(tarjetas)}</div>', unsafe_allow_html=True)


def seccion(titulo: str, nota: str = "") -> None:
    st.markdown(f'<div class="fri2-seccion"><div class="t">{html.escape(titulo)}</div><span>{html.escape(nota)}</span></div>', unsafe_allow_html=True)


def texto(contenido_html: str) -> None:
    st.markdown(f'<div class="fri2-texto">{contenido_html}</div>', unsafe_allow_html=True)


def nota(t: str) -> None:
    st.markdown(f'<div class="fri2-nota">{t}</div>', unsafe_allow_html=True)


def limite(t: str) -> None:
    st.markdown(f'<div class="fri2-limite">{t}</div>', unsafe_allow_html=True)


def enlaces(lista: list[tuple[str, str]]) -> None:
    st.markdown('<div class="fri2-enlaces">' + "".join(f'<a href="{u}" target="_blank" rel="noopener">{html.escape(t)}</a>' for t, u in lista)
                + "</div>", unsafe_allow_html=True)


def etiqueta(tipo: str) -> str:
    return {"obs": '<span class="fri2-etiqueta obs">Observado</span>', "sup": '<span class="fri2-etiqueta sup">Supuesto</span>',
            "teo": '<span class="fri2-etiqueta teo">Valorización teórica</span>', "noc": '<span class="fri2-etiqueta sup">Monto nocional</span>',
            "proxy": '<span class="fri2-etiqueta sup">Proxy</span>', "contr": '<span class="fri2-etiqueta obs">Parámetro contractual</span>'}[tipo]


def ficha(nombre: str, s: pd.Series, **kw) -> None:
    f = datos.ficha(nombre, s, **kw)
    st.markdown(f'<div class="fri2-ficha"><b>Fuente:</b> {html.escape(f["fuente"])} · <b>Código:</b> {html.escape(str(f["codigo"]))} · '
                f'<b>Unidad:</b> {html.escape(f["unidad"])} · <b>Frecuencia:</b> {html.escape(f["frecuencia"])} · <b>Última observación:</b> {f["observacion"]} · '
                f'<b>Disponibilidad:</b> {html.escape(f["disponibilidad"])} · <b>Metodología:</b> {html.escape(f["metodologia"])} · '
                f'<b>Uso:</b> {html.escape(f["condiciones"])} · <b>Costo:</b> {f["costo"]}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Lienzo común de los gráficos
# ---------------------------------------------------------------------------
def _lienzo(fig: go.Figure, alto: int, leyenda: bool, hover: str = "x unified") -> go.Figure:
    fig.update_layout(height=alto, margin=dict(l=6, r=10, t=36 if leyenda else 14, b=6), showlegend=leyenda, hovermode=hover,
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=1, xanchor="right", font=dict(size=12, color=BLACK), bgcolor="rgba(0,0,0,0)"),
                      font=dict(family=SANS, color=BLACK, size=12.5), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      hoverlabel=dict(bgcolor="rgba(255,255,255,0.90)", bordercolor=G200, font=dict(family=SANS, color=BLACK, size=18),
                                      grouptitlefont=dict(family=SANS, color=TEXTO_3, size=11)),
                      transition=dict(duration=260, easing="cubic-in-out"))
    fig.update_xaxes(showgrid=False, linecolor=G300, ticks="outside", tickcolor=G300, ticklen=4, tickfont=dict(color=TEXTO_3),
                     showspikes=True, spikemode="across", spikesnap="cursor", spikethickness=1, spikecolor=G400, spikedash="dot")
    fig.update_yaxes(gridcolor=G100, gridwidth=1, zeroline=False, tickfont=dict(color=TEXTO_3), showline=False)
    return fig


def _mostrar(fig: go.Figure) -> None:
    st.plotly_chart(fig, use_container_width=True, key=_clave(),
                    config={"displayModeBar": "hover", "displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d"],
                            "toImageButtonOptions": {"format": "png", "scale": 2}})


def _navegador(fig: go.Figure, series: list[pd.Series]) -> None:
    """Botones de período y navegador temporal integrados, solo en series largas."""
    largo = max((s.index[-1] - s.index[0]).days for s in series)
    if largo < 500:
        return
    botones = [dict(count=6, label="6M", step="month", stepmode="backward"), dict(count=1, label="1A", step="year", stepmode="backward"),
               dict(count=3, label="3A", step="year", stepmode="backward"), dict(step="all", label="Todo")]
    fig.update_xaxes(rangeselector=dict(buttons=botones, x=0, y=1.02, yanchor="bottom", bgcolor=WHITE, activecolor=O100, bordercolor=G300, borderwidth=1,
                                        font=dict(size=11.5, color=BLACK)),
                     rangeslider=dict(visible=True, thickness=0.06, bgcolor=G100, bordercolor=G200, borderwidth=0))


def _ventana(etq: str, color: str, dec: int, sufijo: str, eje: str = "y") -> str:
    """Ventana flotante (referencia aprobada): rótulo gris pequeño y la cifra grande en el color de su serie."""
    return (f"<span style='font-size:11px;color:{TEXTO_3}'>{html.escape(etq)}</span><br>"
            f"<span style='color:{color}'>%{{{eje}:,.{dec}f}}{sufijo}</span><extra></extra>")


def grafico(series: list[tuple[str, pd.Series]], sufijo: str = "", alto: int = 300, dec: int = 2, referencias: list[tuple[float, str]] = (),
            escalon: bool = False, barras: bool = False, navegador: bool = True) -> None:
    series = [(e, s.set_axis(pd.to_datetime(s.index)).dropna()) for e, s in series if s is not None and not s.empty]
    series = [(e, s) for e, s in series if not s.empty]
    if not series:
        st.caption("Sin datos para graficar.")
        return
    fig = go.Figure()
    if barras:
        for i, (etq, s) in enumerate(series):
            color = COLORES_SERIES[i % len(COLORES_SERIES)]
            fig.add_bar(x=s.index, y=s.values, name=etq, marker=dict(color=color, line=dict(width=0), cornerradius=3),
                        hovertemplate=_ventana(etq, color, dec, sufijo))
        fig.update_layout(bargap=0.35)
    else:
        lo = min(float(s.min()) for _, s in series)
        hi = max(float(s.max()) for _, s in series)
        base = lo - (hi - lo or abs(lo) or 1) * 0.06
        for i, (etq, s) in enumerate(series):
            color = COLORES_SERIES[i % len(COLORES_SERIES)]
            forma = "hv" if escalon else "spline" if len(s) < 40 else "linear"
            if i == 0:   # degradado del naranja hacia el blanco bajo la serie principal
                fig.add_scatter(x=s.index, y=np.full(len(s), base), mode="lines", line=dict(width=0), hoverinfo="skip", showlegend=False)
                fig.add_scatter(x=s.index, y=s.values, name=etq, mode="lines", fill="tonexty",
                                fillgradient=dict(type="vertical", colorscale=[[0, f"rgba({NARANJA_RGB},0)"], [1, f"rgba({NARANJA_RGB},0.16)"]]),
                                line=dict(color=color, width=3, shape=forma), hovertemplate=_ventana(etq, color, dec, sufijo))
            else:
                fig.add_scatter(x=s.index, y=s.values, name=etq, mode="lines", line=dict(color=color, width=2, shape=forma),
                                hovertemplate=_ventana(etq, color, dec, sufijo))
            # halo y etiqueta dinámica en el último dato
            fig.add_scatter(x=[s.index[-1]], y=[s.iloc[-1]], mode="markers", hoverinfo="skip", showlegend=False,
                            marker=dict(size=18, color=f"rgba({NARANJA_RGB},0.14)" if i == 0 else "rgba(0,0,0,0.07)"))
            fig.add_scatter(x=[s.index[-1]], y=[s.iloc[-1]], mode="markers+text", hoverinfo="skip", showlegend=False, text=[f"{n(s.iloc[-1], dec)}{sufijo}"],
                            textposition="middle right", textfont=dict(size=11.5, color=color if i == 0 else BLACK),
                            marker=dict(size=7, color=color, line=dict(color=WHITE, width=1.5)))
        fig.update_yaxes(range=[base, hi + (hi - lo or abs(hi) or 1) * 0.08])
        if navegador:
            _navegador(fig, [s for _, s in series])
    for valor, etq in referencias:
        fig.add_hline(y=valor, line=dict(color=G400, dash="dot", width=1), annotation_text=etq, annotation_font=dict(size=11, color=TEXTO_3),
                      annotation_position="top left")
    fig.update_yaxes(ticksuffix=sufijo)
    fig.update_xaxes(tickformat="%m-%Y", hoverformat="%d-%m-%Y")
    _mostrar(_lienzo(fig, alto + (40 if navegador and not barras and len(series) and (series[0][1].index[-1] - series[0][1].index[0]).days >= 500 else 0),
                     len(series) > 1))


def paneles(series: list[tuple[str, pd.Series, str]], alto_panel: int = 150, anios: int = 6) -> None:
    """Paneles de series temporales coordinados: un eje de tiempo compartido y un cursor común."""
    from plotly.subplots import make_subplots
    series = [(e, desde(s, pd.Timestamp.today() - pd.DateOffset(years=anios)), u) for e, s, u in series]
    series = [(e, s, u) for e, s, u in series if len(s)]
    if not series:
        st.caption("Sin datos para graficar.")
        return
    fig = make_subplots(rows=len(series), cols=1, shared_xaxes=True, vertical_spacing=0.05, subplot_titles=[f"{e} ({u})" for e, _, u in series])
    for i, (e, s, u) in enumerate(series, start=1):
        fig.add_scatter(x=s.index, y=s.values, name=e, mode="lines", line=dict(color=ORANGE if i == 1 else BLACK if i == 2 else G500, width=1.9),
                        fill="tozeroy" if s.min() >= 0 and i == 1 else None, fillcolor=f"rgba({NARANJA_RGB},0.06)",
                        hovertemplate=f"%{{y:,.2f}} {u}<extra>{html.escape(e)}</extra>", row=i, col=1)
    for a in fig.layout.annotations:
        a.update(font=dict(family=SERIF, size=14, color=BLACK), x=0, xanchor="left")
    _lienzo(fig, alto_panel * len(series) + 40, False)
    fig.update_xaxes(tickformat="%m-%Y")
    _mostrar(fig)


def treemap(etiquetas: list[str], valores: list[float], unidad: str, titulo_raiz: str = "Total", dec: int = 1, alto: int = 360) -> None:
    """Composición de un total (sin negativos: un treemap no representa posiciones netas)."""
    pares = [(e, float(v)) for e, v in zip(etiquetas, valores) if v is not None and v == v and v > 0]
    if not pares:
        st.caption("Sin datos para la composición.")
        return
    total = sum(v for _, v in pares)
    fig = go.Figure(go.Treemap(labels=[titulo_raiz] + [e for e, _ in pares], parents=[""] + [titulo_raiz] * len(pares), values=[total] + [v for _, v in pares],
                               branchvalues="total", marker=dict(colors=[0] + [v for _, v in pares], colorscale=ESCALA_SECUENCIAL, line=dict(color=WHITE, width=2),
                                                                 pad=dict(t=22, l=3, r=3, b=3)),
                               texttemplate="<b>%{label}</b><br>%{value:,." + str(dec) + "f} " + unidad + "<br>%{percentRoot:.1%}",
                               hovertemplate="%{label}<br>%{value:,." + str(dec) + "f} " + unidad + "<br>%{percentRoot:.1%} del total<extra></extra>",
                               textfont=dict(family=SANS, color=BLACK, size=13), root=dict(color=WHITE), tiling=dict(pad=2)))
    fig.update_layout(height=alto, margin=dict(l=0, r=0, t=4, b=0), paper_bgcolor="rgba(0,0,0,0)",
                      hoverlabel=dict(bgcolor="rgba(255,255,255,0.88)", bordercolor=G200, font=dict(family=SANS, color=BLACK)))
    _mostrar(fig)


def contorno(x, y, z, titulo_x: str, titulo_y: str, unidad: str, alto: int = 380, marca: tuple | None = None) -> None:
    """Mapa de contorno (p. ej. sensibilidad a dos factores) con escala divergente: gris negativo, blanco cero, naranja positivo."""
    z = np.asarray(z, dtype=float)
    m = float(np.nanmax(np.abs(z))) or 1.0
    fig = go.Figure(go.Contour(x=x, y=y, z=z, colorscale=ESCALA_DIVERGENTE, zmin=-m, zmax=m, contours=dict(showlabels=True, labelfont=dict(size=11, color=BLACK)),
                               line=dict(width=0.6, color=G400), colorbar=dict(title=dict(text=unidad, side="right"), thickness=10, outlinewidth=0),
                               hovertemplate=f"{titulo_x}: %{{x}}<br>{titulo_y}: %{{y}}<br>%{{z:,.2f}} {unidad}<extra></extra>"))
    if marca:
        fig.add_scatter(x=[marca[0]], y=[marca[1]], mode="markers", marker=dict(size=16, color=f"rgba({NARANJA_RGB},0.18)"), hoverinfo="skip", showlegend=False)
        fig.add_scatter(x=[marca[0]], y=[marca[1]], mode="markers", marker=dict(size=7, color=ORANGE, line=dict(color=WHITE, width=1.5)), hoverinfo="skip", showlegend=False)
    _lienzo(fig, alto, False, hover="closest")
    fig.update_xaxes(title=titulo_x, showspikes=False)
    fig.update_yaxes(title=titulo_y)
    _mostrar(fig)


def superficie(x, y, z, titulo_x: str, titulo_y: str, titulo_z: str, alto: int = 460) -> None:
    # Referencia aprobada: malla naranja translúcida (líneas en x e y), sin proyecciones; los datos y ejes no cambian.
    fig = go.Figure(go.Surface(x=x, y=y, z=z, colorscale=[[0, O100], [0.5, O200], [1, O300]], showscale=False, opacity=0.55,
                               contours=dict(x=dict(show=True, color=O400, width=1), y=dict(show=True, color=ORANGE, width=1),
                                             z=dict(show=False)),
                               lighting=dict(ambient=0.85, diffuse=0.35, specular=0.05, roughness=0.9),
                               hovertemplate=f"{titulo_x}: %{{x}}<br>{titulo_y}: %{{y}}<br>{titulo_z}: %{{z:.2f}}<extra></extra>"))
    eje = dict(backgroundcolor=WHITE, gridcolor=G200, zerolinecolor=G300, showbackground=True, tickfont=dict(color=TEXTO_3, size=10.5))
    fig.update_layout(height=alto, margin=dict(l=0, r=0, t=0, b=0), paper_bgcolor="rgba(0,0,0,0)",
                      scene=dict(xaxis=dict(title=titulo_x, **eje), yaxis=dict(title=titulo_y, **eje), zaxis=dict(title=titulo_z, **eje),
                                 camera=dict(eye=dict(x=1.35, y=-1.3, z=0.62)), aspectmode="manual", aspectratio=dict(x=1.25, y=1.25, z=0.7)),
                      hoverlabel=dict(bgcolor="rgba(255,255,255,0.88)", bordercolor=G200, font=dict(family=SANS, color=BLACK)))
    _mostrar(fig)


def distribucion(valores: pd.Series, unidad: str, cola: float = 0.05, alto: int = 300) -> float | None:
    """Histograma con la zona de riesgo (la cola izquierda) destacada; devuelve el cuantil de la cola."""
    v = pd.Series(valores).dropna()
    if len(v) < 30:
        st.caption("Muy pocas observaciones para una distribución.")
        return None
    q = float(v.quantile(cola))
    bordes = np.histogram_bin_edges(v, bins=50)
    centros = (bordes[:-1] + bordes[1:]) / 2
    conteo, _ = np.histogram(v, bins=bordes)
    # Referencia aprobada: cuerpo difuminado, cola de riesgo más intensa, línea punteada y punto con halo en el cuantil,
    # y una ventana translúcida con la cifra grande. El histograma (empírico) no se reemplaza por una curva estimada.
    colores = [O400 if cx <= q else f"rgba({NARANJA_RGB},0.22)" for cx in centros]
    fig = go.Figure(go.Bar(x=centros, y=conteo, marker=dict(color=colores, line=dict(width=0), cornerradius=2), width=(bordes[1] - bordes[0]) * 0.92,
                           hovertemplate=f"<span style='font-size:11px;color:{TEXTO_3}'>%{{y}} observaciones</span><br>"
                                         f"<span style='font-size:17px;color:{ORANGE}'>%{{x:,.2f}} {unidad}</span><extra></extra>"))
    fig.add_vrect(x0=float(v.min()), x1=q, fillcolor=f"rgba({NARANJA_RGB},0.07)", line_width=0)
    fig.add_vline(x=q, line=dict(color=ORANGE, width=1.5, dash="dash"))
    altura = float(conteo[max(0, int(np.searchsorted(centros, q)) - 1)]) if len(conteo) else 0.0
    fig.add_scatter(x=[q], y=[altura], mode="markers", hoverinfo="skip", showlegend=False,
                    marker=dict(size=20, color=f"rgba({NARANJA_RGB},0.16)"))
    fig.add_scatter(x=[q], y=[altura], mode="markers", hoverinfo="skip", showlegend=False,
                    marker=dict(size=9, color=ORANGE, line=dict(color=WHITE, width=2)))
    fig.add_annotation(x=q, y=1, yref="paper", xanchor="left", yanchor="top", xshift=10, showarrow=False, align="left",
                       text=(f"<span style='font-size:11px;color:{TEXTO_3}'>Cuantil {fmt_cl(cola, '.0%')} de la distribución</span><br>"
                             f"<span style='color:{ORANGE}'>{n(q, 2)}{'%' if unidad.strip().startswith('%') else ' ' + html.escape(unidad)}</span>"),
                       font=dict(size=22, family=SANS), bgcolor="rgba(255,255,255,0.92)", bordercolor=G200, borderwidth=1, borderpad=9)
    _lienzo(fig, alto, False, hover="closest")
    fig.update_xaxes(showspikes=False, title=unidad)
    fig.update_yaxes(title="Observaciones")
    _mostrar(fig)
    return q


# ---------------------------------------------------------------------------
# Tablas editoriales (informe anual)
# ---------------------------------------------------------------------------
def _vacio(v) -> bool:
    return v is None or (isinstance(v, float) and v != v)


def tabla(df: pd.DataFrame, formatos: dict | None = None, destacar: str | None = None, total: str | None = None) -> None:
    """Encabezado con línea negra, filas finas, cifras tabulares a la derecha; una columna puede traer un micrográfico (Series)."""
    formatos = formatos or {}
    cab = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    filas = []
    for _, r in df.iterrows():
        celdas = []
        for c in df.columns:
            v = r[c]
            if isinstance(v, pd.Series):
                t = micro(v, 96, 26)
            elif _vacio(v):
                t = "—"
            else:
                t = formatos[c](v) if c in formatos else html.escape(str(v))
            celdas.append(f'<td class="{"destacado" if c == destacar else ""}">{t}</td>')
        clase = ' class="total"' if total is not None and str(r[df.columns[0]]) == total else ""
        filas.append(f"<tr{clase}>{''.join(celdas)}</tr>")
    st.markdown(f'<table class="fri2-tabla"><thead><tr>{cab}</tr></thead><tbody>{"".join(filas)}</tbody></table>', unsafe_allow_html=True)


def bloque(nombre: str, s: pd.Series, rotulo: str, *, unidad: str = "%", sufijo: str = " %", dec: int = 2, transformar=None,
           comentario: str = "", alto: int = 260, anios: int = 6, meta: dict | None = None, mensual: bool = False, referencias=()) -> None:
    """Serie editorial: cifra grande con micrográfico, gráfico con navegador, comentario y ficha de calidad."""
    x = transformar(s) if transformar else s
    x = desde(x, x.index[-1] - pd.DateOffset(years=anios)) if len(x) else x
    a, b = st.columns([1, 2.7], gap="large")
    with a:
        cifras([cifra_serie(rotulo, x, unidad=unidad, dec=dec, mensual=mensual)])
        if comentario:
            nota(comentario)
    with b:
        grafico([(rotulo, x)], sufijo=sufijo, alto=alto, dec=dec, referencias=referencias)
    ficha(nombre, s, **(meta or {}))
