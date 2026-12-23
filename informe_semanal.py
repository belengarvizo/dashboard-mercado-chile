"""Informe semanal de mercados de FRI (domingos): 3–4 páginas, fondo blanco, texto negro y acentos rojos.

REUTILIZA LO EXISTENTE (no es un sistema nuevo)
    - informe_base: armado del PDF, gráficos, formato de números y pie de página (los mismos del informe de renta fija).
    - Las mismas series de la base y los mismos cálculos de las pantallas: fri/macro.py (cambio en 12 meses, TPM real ex post,
      variación mensual), fri/riesgo.py (retornos semanales con fechas comunes), renta_fija (curvas) y fx_carry.diferencial_vigente.
    - agenda_semanal: la agenda de la semana siguiente. fri/grafo.py: los mecanismos de transmisión y la regulación pertinente.
    - El Financial Pricing Engine: el forward USD/CLP de la semana con datos reales (rotulados SUPUESTO donde corresponde).
    - Las ediciones del Brief Premercado de la semana (brief_diario), citadas como lo que son: textos de IA sin verificar.
QUÉ NO HACE
    No pronostica ni recomienda. No llama a modelos de IA ni envía documentos afuera. Usa solo datos con fecha hasta el corte.
    Lo que la base no tiene se declara.
ARCHIVO
    Una edición publicada no se reescribe: informes/semanal/indice.json guarda su SHA-256 (ver archivo_semanal.py)."""
from __future__ import annotations
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, Spacer, Table, TableStyle

import agenda_semanal as ag
import fx_carry
import informe_base as ib
import renta_fija as rf
import renta_fija_ui as rfui
from catalogo_fx import NOMBRE_COBRE, NOMBRE_TASA_CHILE, NOMBRE_TASA_EEUU, NOMBRE_TIPO_DE_CAMBIO_OBSERVADO

# Fase H: identidad común (informe_base). «ROJO» conserva el nombre por compatibilidad y es el acento naranja: el rojo se
# reserva a ilustraciones y no marca variaciones.
NEGRO, ROJO, GRIS, REGLA = ib.NEGRO, ib.NARANJA, ib.MUTED, ib.G200
_C = {n: colors.HexColor(v) for n, v in (("negro", NEGRO), ("rojo", ROJO), ("gris", GRIS), ("regla", REGLA))}
E = {
    "titulo": ParagraphStyle("st", fontName=ib.SERIF, fontSize=23, leading=27, textColor=_C["negro"]),
    "sub": ParagraphStyle("ss", fontName="Times-Italic", fontSize=11.5, leading=14, textColor=_C["gris"]),
    "fecha": ParagraphStyle("sf", fontName="Helvetica", fontSize=8.3, leading=11, textColor=_C["gris"]),
    "seccion": ParagraphStyle("se", fontName=ib.SERIF, fontSize=14, leading=17, textColor=_C["negro"], spaceBefore=10, spaceAfter=1),
    "texto": ParagraphStyle("sx", fontName="Helvetica", fontSize=8.6, leading=11.8, textColor=_C["negro"], spaceAfter=4, alignment=4),
    "punto": ParagraphStyle("sp", fontName="Helvetica", fontSize=8.7, leading=12, textColor=_C["negro"], spaceAfter=3, leftIndent=10, alignment=4),
    "nota": ParagraphStyle("sn", fontName="Helvetica-Oblique", fontSize=7.1, leading=9.2, textColor=_C["gris"], spaceAfter=5),
    "celda": ParagraphStyle("sc", fontName="Helvetica", fontSize=7.6, leading=9.6, textColor=_C["negro"]),
    "cab": ParagraphStyle("sh", fontName="Helvetica-Bold", fontSize=7.6, leading=9.6, textColor=_C["negro"]),
    "caja_t": ParagraphStyle("sk", fontName="Helvetica-Bold", fontSize=8.3, leading=10.5, textColor=_C["negro"], spaceAfter=2),
    "caja": ParagraphStyle("sj", fontName="Helvetica", fontSize=8, leading=10.6, textColor=_C["negro"], alignment=4),
}
META = 3.0
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
INDICES = [("^GSPC", "S&P 500"), ("ECH", "ETF MSCI Chile (ECH, USD; no es el IPSA)"), ("EEM", "Emergentes (EEM)"), ("TLT", "Bonos del Tesoro largos (TLT)"),
           ("HG=F", "Cobre COMEX (futuro continuo)"), ("^VIX", "VIX")]


# ---------------------------------------------------------------------------
# Datos hasta el corte
# ---------------------------------------------------------------------------
def serie(macro: pd.DataFrame, nombre: str, corte: pd.Timestamp) -> pd.Series:
    f = macro[macro["nombre"] == nombre]
    s = pd.Series(pd.to_numeric(f["valor"], errors="coerce").to_numpy(dtype=float), index=pd.to_datetime(f["fecha"]))
    s = s[~s.index.duplicated(keep="last")].sort_index().dropna()
    return s[s.index <= corte]


def precio(precios: pd.DataFrame, ticker: str, corte: pd.Timestamp) -> pd.Series:
    if precios is None or precios.empty:
        return pd.Series(dtype=float)
    f = precios[precios["ticker"] == ticker]
    s = pd.Series(f["precio_cierre"].to_numpy(dtype=float), index=pd.to_datetime(f["fecha"])).sort_index()
    return s[~s.index.duplicated(keep="last")][lambda x: x.index <= corte].dropna()


def en_o_antes(s: pd.Series, fecha) -> tuple[float, pd.Timestamp] | None:
    p = s[s.index <= pd.Timestamp(fecha)]
    return (float(p.iloc[-1]), p.index[-1]) if len(p) else None


def fecha_larga(d) -> str:
    d = pd.Timestamp(d)
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def n(x, dec=2, signo=False) -> str:
    return ib.num(x, dec, signo)


@dataclass
class Fila:
    nombre: str
    s: pd.Series
    unidad: str
    fuente: str
    tasa: bool = False
    mensual: bool = False


def cambio(f: Fila, desde) -> str:
    """Cambio desde el último dato en o antes de `desde` (pp en tasas, % en niveles)."""
    a, b = en_o_antes(f.s, desde), (float(f.s.iloc[-1]), f.s.index[-1]) if len(f.s) else None
    if a is None or b is None or a[1] == b[1]:
        return "—"
    return f"{n(b[0] - a[0], 2, True)} pp" if f.tasa else f"{n((b[0] / a[0] - 1) * 100, 1, True)} %"


@dataclass
class Edicion:
    corte: pd.Timestamp
    lunes: date
    domingo: date
    prueba: bool
    resumen: list[str] = field(default_factory=list)
    secciones: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Piezas del PDF
# ---------------------------------------------------------------------------
def p(texto: str, estilo: str = "texto") -> Paragraph:
    return Paragraph(ib.md(texto), E[estilo])


def punto(texto: str) -> Paragraph:
    return Paragraph(ib.md(texto), E["punto"], bulletText="•")


def seccion(texto: str) -> list:
    t = Paragraph(ib.md(texto), E["seccion"])
    regla = HRFlowable(width="100%", thickness=0.6, color=colors.HexColor(ib.G300), spaceBefore=1, spaceAfter=5)
    t.keepWithNext = regla.keepWithNext = 1
    return [t, regla]


def caja(titulo: str, texto: str) -> KeepTogether:
    t = Table([[[Paragraph(ib.md(titulo), E["caja_t"]), Paragraph(ib.md(texto), E["caja"])]]], colWidths=[ib.ANCHO_UTIL])
    t.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, -1), 2.2, _C["rojo"]), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 4),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return KeepTogether([Spacer(1, 2), t, Spacer(1, 5)])


def tabla(df: pd.DataFrame, anchos: list[float]) -> Table:
    t = Table([[Paragraph(ib.md(str(c)), E["cab"]) for c in df.columns]] + [[Paragraph(ib.md(str(v)), E["celda"]) for v in r] for r in df.itertuples(index=False)],
              colWidths=[a * ib.ANCHO_UTIL for a in anchos], repeatRows=1)
    t.setStyle(TableStyle([("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(ib.O100)), ("LINEBELOW", (0, 0), (-1, 0), 0.9, _C["rojo"]), ("LINEBELOW", (0, 1), (-1, -2), 0.25, _C["regla"]),
                           ("LINEBELOW", (0, -1), (-1, -1), 0.8, _C["negro"]), ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
                           ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    return t


def nota(texto: str) -> Paragraph:
    return p(texto, "nota")


def _estilo_ejes(ax):
    ax.tick_params(labelsize=6.5)
    ax.legend(fontsize=6.5, frameon=False, loc="best")


def grafico_lineas(series: list[tuple[str, pd.Series, str, str]], alto=4.6, ancho=None, referencia: tuple[float, str] | None = None, sufijo=""):
    def dibujar(ax):
        for nombre, s, color, estilo in series:
            if len(s):
                ax.plot(s.index, s.values, color=color, lw=1.4, ls=estilo, label=nombre)
        if referencia:
            ax.axhline(referencia[0], color=ib.G500, lw=.8, ls=":", label=referencia[1])
        if sufijo:
            ax.yaxis.set_major_formatter(lambda v, _: f"{fmt_cl(v, ',.1f')}{sufijo}")
        _estilo_ejes(ax)
    return ib.grafico(dibujar, alto, ancho)


# ---------------------------------------------------------------------------
# Contenido
# ---------------------------------------------------------------------------
def construir(macro: pd.DataFrame, precios: pd.DataFrame | None, briefs: pd.DataFrame | None, corte, prueba: bool = True, motor_api=None) -> Edicion:
    from fri import grafo
    from fri.macro import IMACEC_NIVEL, IPC_INDICE, NFCI, UF, hace_un_anio, percentil, tpm_real_ex_post, variacion_mensual  # noqa: F401
    from fri.panoramas import NOMBRE_DESEMPLEO, NOMBRE_IMACEC, NOMBRE_IPC, NOMBRE_TREASURY_10
    corte = pd.Timestamp(corte).normalize()
    lunes = ag.lunes_de(corte.date())
    ed = Edicion(corte, lunes, lunes + timedelta(days=6), prueba)
    hace7, s = corte - pd.Timedelta(days=7), lambda nombre: serie(macro, nombre, corte)

    ipc, imacec, des, uf = s(NOMBRE_IPC), s(NOMBRE_IMACEC), s(NOMBRE_DESEMPLEO), s(UF)
    tpm, fed, spc, pdbc = s(NOMBRE_TASA_CHILE), s(NOMBRE_TASA_EEUU), s(rfui.NOMBRE_SWAP90), s(rfui.NOMBRE_PDBC14)
    usd, cobre, ust10, baa, nfci = s(NOMBRE_TIPO_DE_CAMBIO_OBSERVADO), s(NOMBRE_COBRE), s(NOMBRE_TREASURY_10), s(rfui.NOMBRE_BAA10Y), s(NFCI)
    bcp = {k: s(v) for k, v in rfui.CURVA_CHILE["BCP (pesos)"].items()}
    bcu = {k: s(v) for k, v in rfui.CURVA_CHILE["BCU (UF, tasa real)"].items()}
    dif5, dif10 = (bcp[5] - bcu[5]).dropna(), (bcp[10] - bcu[10]).dropna()
    real = tpm_real_ex_post(tpm, ipc)
    mensual = variacion_mensual(s(IPC_INDICE))
    us2s10s = rfui.pendiente_2s10s(macro[pd.to_datetime(macro["fecha"]) <= corte])

    # ---- Resumen ejecutivo (solo hechos de la semana o del último dato)
    r = ed.resumen
    if len(usd) and en_o_antes(usd, hace7):
        a = en_o_antes(usd, hace7)[0]
        ch = (usd.iloc[-1] / a - 1) * 100
        r.append(f"**El dólar observado {'subió' if ch > 0 else 'bajó'} {n(abs(ch), 1)} %** en la semana, a {n(usd.iloc[-1])} pesos ({ib.fecha(usd.index[-1])}).")
    if len(ipc):
        r.append(f"**La inflación anual está en {n(ipc.iloc[-1])} %** ({MESES[ipc.index[-1].month - 1]} {ipc.index[-1].year}), {n(abs(ipc.iloc[-1] - META))} pp "
                 f"{'sobre' if ipc.iloc[-1] > META else 'bajo'} la meta de 3 %.")
    if len(tpm):
        r.append(f"**La TPM está en {n(tpm.iloc[-1])} %**; descontada la inflación ya observada, la tasa real ex post es {n(real.iloc[-1]) if len(real) else '—'} %.")
    if len(imacec):
        r.append(f"**El Imacec {'cayó' if imacec.iloc[-1] < 0 else 'creció'} {n(abs(imacec.iloc[-1]))} %** anual en {MESES[imacec.index[-1].month - 1]}"
                 + (f"; la desocupación es {n(des.iloc[-1])} %." if len(des) else "."))
    if len(bcp[10]) and en_o_antes(bcp[10], hace7):
        d = bcp[10].iloc[-1] - en_o_antes(bcp[10], hace7)[0]
        r.append(f"**La tasa del BCP a 10 años {'subió' if d > 0 else 'bajó' if d < 0 else 'no cambió'}"
                 + (f" {n(abs(d) * 100, 0)} pb**" if d else "**") + f" en la semana, a {n(bcp[10].iloc[-1])} %; el Treasury a 10 años está en {n(ust10.iloc[-1]) if len(ust10) else '—'} %.")

    # ---- 1. Indicadores clave
    filas = [Fila("Imacec, variación anual", imacec, "%", "BCCh", True, True), Fila("IPC, variación anual", ipc, "%", "INE/BCCh", True, True),
             Fila("Desocupación (desestac.)", des, "%", "INE", True, True), Fila("TPM", tpm, "%", "BCCh", True), Fila("Swap Promedio Cámara 90 días", spc, "%", "BCCh", True),
             Fila("BCP 10 años", bcp[10], "%", "BCCh", True), Fila("BCU 10 años", bcu[10], "%", "BCCh", True), Fila("Dólar observado", usd, "CLP", "BCCh"),
             Fila("UF", uf, "CLP", "BCCh"), Fila("Cobre", cobre, "USD/lb", "BCCh"), Fila("Fondos federales (efectiva)", fed, "%", "FRED", True),
             Fila("Treasury 10 años", ust10, "%", "FRED (H.15)", True), Fila("Spread Baa", baa, "pp", "FRED", True)]
    tabla_ind = pd.DataFrame([{"Indicador": f.nombre, "Último": f"{n(f.s.iloc[-1])} {f.unidad}", "Dato de": (f"{MESES[f.s.index[-1].month - 1][:3]} {f.s.index[-1].year}" if f.mensual else ib.fecha(f.s.index[-1])),
                               "Semana": "—" if f.mensual else cambio(f, hace7), "12 meses": cambio(f, f.s.index[-1] - pd.DateOffset(years=1)), "Fuente": f.fuente}
                              for f in filas if len(f.s)])
    ed.secciones.append(("Indicadores clave", [tabla(tabla_ind, [.31, .15, .13, .12, .13, .16]) if len(tabla_ind) else p("Indicadores no disponibles: la base consultada no tiene series para esta fecha."),
                                                nota("Semana: contra el último dato en o antes de siete días antes del corte. Las series mensuales no cambian en una semana. Fuentes oficiales; fechas del dato, no de la carga.")]))

    # ---- 2. Economía chilena
    t = []
    if len(imacec) > 3:
        prom = imacec.rolling(3).mean().dropna()
        t.append(f"**Actividad.** El Imacec {'cayó' if imacec.iloc[-1] < 0 else 'creció'} {n(abs(imacec.iloc[-1]))} % frente al mismo mes del año anterior; el promedio de tres meses "
                 f"es {n(prom.iloc[-1])} % ({n(prom.iloc[-1] - prom.iloc[-4], 2, True)} pp frente a tres meses antes). Una contracción interanual no basta para hablar de recesión.")
    if len(ipc):
        t.append(f"**Inflación.** {n(ipc.iloc[-1])} % anual" + (f" y {n(mensual.iloc[-1], 2, True)} % en el mes" if len(mensual) else "")
                 + f". La UF acumula {n((uf.iloc[-1] / hace_un_anio(uf) - 1) * 100) if hace_un_anio(uf) else '—'} % en 12 meses. "
                 f"Los bonos a 5 años incorporan un diferencial nominal–real de {n(dif5.iloc[-1]) if len(dif5) else '—'} pp: compensación por inflación con primas, no la inflación esperada.")
    if len(des):
        t.append(f"**Empleo.** La desocupación desestacionalizada es {n(des.iloc[-1])} %, {n(des.iloc[-1] - (hace_un_anio(des) or des.iloc[-1]), 2, True)} pp frente a un año antes.")
    ed.secciones.append(("Economía chilena", [p(x) for x in t] + [grafico_lineas([("IPC anual", ipc[ipc.index >= corte - pd.DateOffset(years=4)], ib.NARANJA, "-")], 4.2, referencia=(META, "Meta 3 %"), sufijo=" %"),
                                                                   nota("Inflación anual (IPC, INE vía BCCh) y meta del Banco Central (3 % a dos años).")]))

    # ---- 3. Política monetaria, tasas y curvas
    t = []
    dif = fx_carry.diferencial_vigente(tpm, fed) if len(tpm) and len(fed) else None
    if dif and dif["vigente"]:
        t.append(f"**TPM y Fed.** TPM {n(dif['tasa_a'])} % y tasa efectiva de fondos federales {n(dif['tasa_b'])} %: diferencial de {n(dif['diferencial'], 2, True)} pp al {ib.fecha(dif['fecha_referencia'])}.")
    sd = fx_carry.diferencial_vigente(spc, tpm) if len(spc) and len(tpm) else None
    if sd and sd["vigente"]:
        t.append(f"**Expectativas cortas.** El Swap Promedio Cámara a 90 días está {n(sd['diferencial'] * 100, 0, True)} pb respecto de la TPM: es lo que el mercado de swaps paga por la tasa a un día de los "
                 "próximos tres meses, con sus primas. No es una proyección oficial.")
    if len(bcp[10]) and len(bcp[2]):
        pend = (bcp[10] - bcp[2]).dropna()
        t.append(f"**Curva chilena.** Pendiente 10 − 2 años de {n(pend.iloc[-1], 2, True)} pp: los plazos largos {'rinden más, lo habitual' if pend.iloc[-1] > 0 else 'rinden menos: curva invertida'}.")
    pivote = pd.concat(bcp, axis=1)
    curvas = []
    for etiqueta, desde, color, estilo in (("Hoy", corte, ib.NARANJA, "-"), ("Hace un mes", corte - pd.DateOffset(months=1), ib.G500, "-"), ("Hace un año", corte - pd.DateOffset(years=1), ib.O300, "-")):
        try:
            f, c = rf.curva_en_fecha(pivote[pivote.index <= desde], desde)
            curvas.append((f"{etiqueta} ({ib.fecha(f)})", c, color, estilo))
        except (ValueError, KeyError):
            pass

    def dibujar_curva(ax):
        for nombre, c, color, estilo in curvas:
            ax.plot(list(c.index), list(c.values), color=color, ls=estilo, marker="o", ms=3, lw=1.3, label=nombre)
        ax.set_xticks([2, 5, 10], ["2 años", "5 años", "10 años"])
        ax.yaxis.set_major_formatter(lambda v, _: f"{fmt_cl(v, '.2f')} %")
        _estilo_ejes(ax)
    ed.secciones.append(("Política monetaria, tasas y curvas", [p(x) for x in t] + ([ib.grafico(dibujar_curva, 4.4), nota("Curva de bonos del Banco Central en pesos (BCP): solo fechas con los tres plazos.")] if curvas else [])))

    # ---- Entorno internacional
    t = []
    if len(fed):
        t.append(f"**Reserva Federal.** La tasa efectiva de fondos federales está en {n(fed.iloc[-1])} % ({ib.fecha(fed.index[-1])}).")
    if len(ust10) and en_o_antes(ust10, hace7):
        t.append(f"**Tesoro de EE. UU.** El rendimiento a 10 años está en {n(ust10.iloc[-1])} % ({n((ust10.iloc[-1] - en_o_antes(ust10, hace7)[0]) * 100, 0, True)} pb en la semana)"
                 + (f"; la pendiente 2s10s es {n(us2s10s['spread'], 2, True)} pp, {'invertida' if us2s10s['invertida'] else 'positiva'}." if us2s10s else "."))
    unrate = s("Tasa de desempleo de EEUU (UNRATE)")
    if len(unrate):
        t.append(f"**Empleo en EE. UU.** Desempleo de {n(unrate.iloc[-1])} % ({MESES[unrate.index[-1].month - 1]}).")
    t.append("**China.** FRI no tiene un indicador de actividad china con fuente verificada; el cobre es el canal que se sigue, no un sustituto de ese indicador.")
    ed.secciones.append(("Entorno internacional", [p(x) for x in t]))

    # ---- 4. Divisas y materias primas
    t = []
    a = en_o_antes(usd, corte - pd.DateOffset(years=1)) if len(usd) else None
    if a:
        ch = (usd.iloc[-1] / a[0] - 1) * 100
        t.append(f"**Peso chileno.** En 12 meses el dólar observado {'subió' if ch > 0 else 'bajó'} {n(abs(ch), 1)} %: el peso se {'depreció' if ch > 0 else 'apreció'} "
                 f"(ventana del {ib.fecha(a[1])} al {ib.fecha(usd.index[-1])}).")
    b = en_o_antes(cobre, corte - pd.DateOffset(years=1)) if len(cobre) else None
    if b:
        t.append(f"**Cobre.** {n(cobre.iloc[-1])} USD/lb ({n((cobre.iloc[-1] / b[0] - 1) * 100, 1, True)} % en 12 meses, "
                 f"del {ib.fecha(b[1])} al {ib.fecha(cobre.index[-1])}).")
    base = corte - pd.DateOffset(years=1)
    indexadas = [(nombre, (x / x[x.index >= base].iloc[0] * 100)[lambda z: z.index >= base], color, estilo)
                 for nombre, x, color, estilo in (("Dólar observado", usd, ib.NARANJA, "-"), ("Cobre", cobre, ib.G500, "-")) if len(x[x.index >= base])]
    ed.secciones.append(("Divisas y materias primas", [p(x) for x in t] + ([grafico_lineas(indexadas, 4.0), nota("Base 100 hace un año. Fuente: BCCh.")] if indexadas else [])))

    # ---- 5. Mercados financieros y riesgos
    filas_m = []
    for ticker, nombre in INDICES:
        x = precio(precios, ticker, corte)
        if len(x) > 5 and en_o_antes(x, hace7):
            filas_m.append({"Instrumento": nombre, "Último": n(x.iloc[-1]), "Semana": f"{n((x.iloc[-1] / en_o_antes(x, hace7)[0] - 1) * 100, 1, True)} %",
                            "Año": f"{n((x.iloc[-1] / x[x.index >= pd.Timestamp(corte.year, 1, 1)].iloc[0] - 1) * 100, 1, True)} %" if len(x[x.index >= pd.Timestamp(corte.year, 1, 1)]) else "—",
                            "Dato de": ib.fecha(x.index[-1])})
    m = [tabla(pd.DataFrame(filas_m), [.4, .15, .15, .15, .15]), nota("COTIZACIONES OBSERVADAS: precios de cierre de Yahoo Finance guardados en la base de FRI (sujetos a sus términos de uso), en la fecha indicada.")] if filas_m else \
        [p("Precios de mercado no disponibles para esta edición: la base consultada no tiene precios de acciones, ETF ni índices.")]
    riesgo = []
    if len(nfci):
        riesgo.append(f"El índice de condiciones financieras de Chicago (NFCI) está en {n(nfci.iloc[-1], 2, True)}: condiciones {'más restrictivas' if nfci.iloc[-1] > 0 else 'más holgadas'} que su promedio histórico.")
    if len(baa) and percentil(baa) is not None:
        riesgo.append(f"El spread corporativo Baa ({n(baa.iloc[-1])} pp) está en el percentil {fmt_cl(percentil(baa), '.0f')} de sus últimos 5 años.")
    ed.secciones.append(("Mercados financieros y riesgos", m + [p("**Riesgos.** " + " ".join(riesgo))] if riesgo else m))

    # ---- 6. Implicancias para derivados (con el motor)
    t = []
    forward = forward_usdclp(macro, corte, motor_api)
    if forward:
        t.append(f"**Forward USD/CLP a 3 meses: VALORIZACIÓN TEÓRICA, no una cotización.** El motor da {n(forward['forward'])} "
                 f"({n(forward['puntos'], 2, True)} pesos de puntos forward) con estos insumos: dólar observado {n(forward['spot'])} (OBSERVADO, BCCh); "
                 "Swap Cámara a 90 días como tasa en pesos y Treasury a 3 meses como tasa en dólares (SUPUESTOS: no son las curvas de un forward). "
                 "Es paridad cubierta: refleja el diferencial de tasas, no un pronóstico del dólar ni el precio de mercado.")
    if len(spc) and en_o_antes(spc, hace7):
        d = (spc.iloc[-1] - en_o_antes(spc, hace7)[0]) * 100
        t.append(f"**Swaps en pesos.** La tasa swap a 90 días se movió {n(d, 0, True)} pb en la semana: un swap pagador de tasa fija gana valor si las tasas suben (PV01 positivo).")
    if len(dif5):
        t.append(f"**Swaps en UF.** La UF futura implícita crece al ritmo de la diferencia entre la curva nominal y la real. Con bonos del Banco Central, a 5 años esa diferencia es "
                 f"{n(dif5.iloc[-1])} pp: una aproximación, porque las curvas de swaps no son las soberanas.")
    ed.secciones.append(("Implicancias para derivados", [p(x) for x in t] + [caja("Error común", "Leer los puntos forward como el dólar «esperado». Por paridad cubierta, el forward sale del spot y de las tasas "
                                                                                     "de ambas monedas: si las tasas en pesos superan a las en dólares, el forward queda sobre el spot aunque nadie espere una depreciación.")]))

    # ---- 7. Regulación pertinente
    nodos = grafo.NODOS
    ed.secciones.append(("Regulación pertinente", [punto(f"**{nodos[i].nombre}.** {nodos[i].definicion}") for i in ("ran-21-7", "ran-21-6")]
                         + [nota("Resumen de FRI sobre normas de la CMF incluidas en su biblioteca. Antes de aplicarlas, verificar la versión vigente en cmfchile.cl.")]))

    # ---- 8. Perspectivas y agenda
    sig = lunes + timedelta(days=7)
    agenda = [(dia, f) for dia, filas_dia in ag.filas_de_semana(sig, datetime.combine(corte.date(), datetime.min.time())).items() for f in filas_dia]
    semana = ag.texto_semana(sig)
    piezas = [p(f"**Agenda de la semana del {semana[0].lower() + semana[1:]}** (hora de Chile; fuentes oficiales):")]
    piezas += [punto(f"{ag.texto_dia(dia).capitalize()}" + (" (hora no publicada)" if f.hora == "Hora no publicada" else f", {f.hora}") + f": {f.titulo} ({f.institucion}).")
               for dia, f in agenda[:9]] or [p("Sin eventos cargados para esa semana; eso no prueba que no haya publicaciones.")]
    vigilar = [f"**{nodos[r_.origen].nombre} → {nodos[r_.destino].nombre}.** {r_.explicacion}" for r_ in grafo.RELACIONES if r_.tipo == "transmision"
               and r_.origen in ("inflacion", "tpm", "tipo-cambio", "cobre")][:4]
    piezas += [p("**Qué vigilar** (mecanismos posibles, no pronósticos):")] + [punto(v) for v in vigilar]
    ed.secciones.append(("Perspectivas y agenda", piezas))

    # ---- 9. El Brief diario de la semana
    if briefs is not None and not briefs.empty:
        b = briefs.assign(fecha=pd.to_datetime(briefs["fecha"]))
        b = b[(b["fecha"] >= pd.Timestamp(lunes)) & (b["fecha"] <= corte)].sort_values("fecha")
        if len(b):
            ed.secciones.append(("El Brief Premercado de la semana", [p(f"Ediciones del {', '.join(x.strftime('%d-%m') for x in b['fecha'])}: textos generados por IA en su fecha, sin revisión posterior. "
                                                                         "Se leen en FRI → Informes → Archivo.")]))
    return ed


def forward_usdclp(macro: pd.DataFrame, corte: pd.Timestamp, motor_api=None) -> dict | None:
    """Forward a 3 meses con el Financial Pricing Engine: spot observado del BCCh, SPC 90 días y Treasury 3 meses como SUPUESTOS."""
    import pricing_formularios as pf
    import pricing_ui as pu
    hasta = macro[pd.to_datetime(macro["fecha"]) <= corte]
    obs, clp = pf.dato_bcch(hasta, pf.NOMBRE_DOLAR_OBSERVADO, corte.date()), pf.supuesto_clp(hasta, corte.date())
    usd = serie(macro, rfui.nombre_treasury("3 meses"), corte)
    if not obs or not clp or usd.empty:
        return None
    rusd = math.log(1 + usd.iloc[-1] / 100)
    vence = (corte + pd.DateOffset(months=3)).date()
    sol = pu.solicitud("forward_divisa", corte.date(), {"par": "USD/CLP", "curva_base": "USD", "curva_cotizada": "CLP", "fecha_vencimiento": vence.isoformat(),
                                                         "tipo_cambio_pactado": obs[0], "nocional_base": 1.0, "posicion": "LARGA"},
                       [pu.insumo("spot", "USD/CLP", "OBSERVADO", "BCCh, dólar observado", obs[1], valor=obs[0]),
                        pu.insumo("curva_plana", "USD", "SUPUESTO", "Treasury 3 meses (H.15), anual a continua", usd.index[-1].date().isoformat(), tasa_continua=rusd),
                        pu.insumo("curva_plana", "CLP", "SUPUESTO", clp[2], clp[1], tasa_continua=clp[0])])
    if motor_api is None:
        from fri import motor
        motor_api = motor.api
    r = motor_api.valorizar(sol)
    if not r["ok"]:
        return None
    return {"spot": obs[0], "forward": r["resultado"]["precio_contratacion"], "puntos": r["resultado"]["componentes"]["puntos_forward"], "solicitud": sol}


def paginas(datos: bytes) -> int:
    """Número de páginas del PDF (cuenta los objetos de página; sin dependencias nuevas)."""
    import re
    return len(re.findall(rb"/Type\s*/Page[^s]", datos))


def pdf(ed: Edicion) -> bytes:
    marca = " · EDICIÓN DE PRUEBA, NO PUBLICADA" if ed.prueba else ""
    piezas = [ib.Logo(18), Spacer(1, 8),
              Paragraph("Informe semanal de mercados", E["titulo"]),
              Paragraph(ib.md(f"Semana del {fecha_larga(ed.lunes)} al {fecha_larga(ed.domingo)}{marca}"), E["sub"]),
              Paragraph(ib.md(f"Datos hasta el {fecha_larga(ed.corte)} · FRI, Financial Research Intelligence · Creado por Belén Muñoz Garvizo"), E["fecha"]),
              HRFlowable(width="100%", thickness=0.6, color=colors.HexColor(ib.G300), spaceBefore=6, spaceAfter=4)]
    piezas += seccion("Resumen") + [punto(x) for x in ed.resumen]
    for titulo, contenido in ed.secciones:
        piezas += seccion(titulo) + contenido
    piezas += seccion("Fuentes y método") + [nota(
        "Banco Central de Chile (dólar observado, UF, TPM, Swap Promedio Cámara, BCP, BCU, cobre, Imacec, IPC), INE (empleo), Reserva Federal vía FRED (fondos federales, Treasury H.15, "
        "spread Baa, NFCI) y Yahoo Finance (precios de mercado, cuando están). Cálculos con las mismas funciones que las pantallas de FRI y el Financial Pricing Engine 1.1. "
        "El informe no pronostica ni recomienda. Una edición publicada no se modifica: las correcciones van en una versión nueva."),
        nota("**Fechas.** Cada cifra lleva la fecha que le asigna su fuente: la de observación (en el dólar observado, la de publicación del BCCh, "
             "que resume las operaciones del día hábil anterior). La edición usa solo lo disponible en la base al generarla, hasta la fecha de corte; "
             "las series mensuales muestran su mes y la TPM es la vigente, aunque su último cambio sea antiguo."),
        nota("**Cómo leer las cifras.** OBSERVADO: dato publicado por la fuente, con su fecha (series del BCCh, INE y FRED; cierres de mercado). "
             "SUPUESTO: insumo que FRI elige cuando falta el dato exacto, y que se nombra (p. ej., una tasa soberana en lugar de una curva de swaps). "
             "TEÓRICO: resultado de un modelo con esos insumos (Financial Pricing Engine); no es una cotización ni un precio negociable.")]
    return ib.construir_pdf(piezas, "Informe semanal de mercados", f"Informe semanal {ed.lunes.isoformat()}")
