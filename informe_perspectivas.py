"""FRI — Informe de Perspectivas Macrofinancieras (publicación semanal, en español).

PARA QUÉ. Sustituye como publicación habitual a la minuta de riesgo, el informe semanal y el informe de renta fija: integra
Internacional, Nacional, Banca y Derivados en una narrativa con mecanismos de transmisión, evidencia y perspectivas. Referencia
de profundidad analítica: el IPoM del BCCh (no su diseño, extensión ni datos). Los generadores anteriores siguen existiendo.

REUTILIZA (sin motores nuevos)
    minuta_riesgo (lecturas con corte y bloques de internacional, nacional, mercado, crédito/liquidez/solvencia, regulación,
    derivados con el Pricing Engine y escenarios) · expectativas (EEE/EOF) · referencias_institucionales (IPoM, Cochilco) ·
    el Daily Brief de la semana (noticias ya validadas) · informe_base (identidad editorial de la Fase H).

REDACCIÓN. `redactor(prompt) -> texto` es la llamada semanal a Gemini (scripts/generar_perspectivas.py); aquí no hay red.
    El modelo recibe un EXPEDIENTE numerado (E1, E2, …) y devuelve párrafos con tesis, texto, naturaleza y evidencias citadas.
    `validar` descarta todo párrafo con cifras que no estén en el expediente o con evidencias inexistentes. Sin redactor (o si
    falla), el informe sale con la evidencia de cada capítulo y la advertencia «sin redacción analítica»: nunca se inventa texto.
NATURALEZA de cada afirmación: Observado · Cálculo FRI · Interpretación · Expectativa de mercado · Proyección externa ·
    Escenario hipotético. No hay pronósticos ni probabilidades propios de FRI; las correlaciones no se presentan como causas.
ESTADO. Toda edición nace como BORRADOR; se aprueba con revisión manual (archivo local, como la minuta)."""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Image, KeepTogether, Paragraph, Table

import expectativas as ex
import informe_base as ib
import minuta_riesgo as mr
import referencias_institucionales as ri
from daily_brief import cifras

TITULO = "Perspectivas Macrofinancieras"
GENERADOR = "informe_perspectivas 1.1"
TESIS = ParagraphStyle("tesis", parent=ib.ESTILOS["texto"], fontName=ib.SERIF_BOLD, fontSize=11.2, leading=14, alignment=0, spaceBefore=6, spaceAfter=3)
CUERPO = ParagraphStyle("cuerpo_fpm", parent=ib.ESTILOS["texto"], fontSize=9.3, leading=13.4, alignment=0, spaceAfter=5)
DERECHOS = "© 2026 Belén Muñoz Garvizo. Todos los derechos reservados."
NATURALEZAS = ("Observado", "Cálculo FRI", "Interpretación", "Expectativa de mercado", "Proyección externa", "Escenario hipotético")
CAPITULOS = (("resumen", "1. Resumen ejecutivo"), ("internacional", "2. Escenario internacional"), ("nacional", "3. Escenario nacional"),
             ("banca", "4. Sistema bancario"), ("derivados", "5. Mercado de derivados"),
             ("perspectivas", "6. Perspectivas y balance de riesgos"))

PROMPT = """Eres economista jefe de FRI (Financial Research Intelligence) y redactas el borrador del «Informe de Perspectivas
Macrofinancieras» semanal, en español de Chile. Toma como referencia de CALIDAD el Informe de Política Monetaria del Banco
Central de Chile: párrafos que abren con una oración-tesis que resume la idea y luego la explican; conexión entre variables;
mecanismos de transmisión (tasas externas → tipo de cambio → inflación → TPM → curvas y crédito → valorización y coberturas de
derivados); orientación hacia adelante con escenarios alternativos. No copies su texto ni su extensión.

EXPEDIENTE de la edición (corte {corte}). Cada línea tiene un identificador, su naturaleza, su fuente y su fecha. Es la ÚNICA
información que puedes usar:
{expediente}

Responde SOLO un objeto JSON:
{{"capitulos": {{"resumen": [P, ...], "internacional": [P, ...], "nacional": [P, ...], "banca": [P, ...], "derivados": [P, ...],
  "perspectivas": [P, ...]}},
  "recuadro": null o {{"titulo": "...", "parrafos": [P, ...]}}}}
donde cada P es {{"tesis": "<una oración>", "texto": "<2–3 oraciones, una sola idea>", "naturaleza": [<de: {naturalezas}>],
  "evidencia": ["E3", "E17", ...]}}

Reglas obligatorias:
- Cada capítulo explica qué ocurrió, por qué pudo ocurrir, qué evidencia respalda la interpretación, qué implica y qué podría
  suceder hacia adelante. Prioriza relaciones entre áreas; no comentes indicadores aislados ni repitas tablas.
- Usa SOLO cifras del expediente, escritas igual (coma decimal). Cita en «evidencia» las líneas que respaldan cada párrafo.
- Distingue en «naturaleza» y en el texto: dato observado, cálculo de FRI, interpretación, expectativa de mercado (encuestas
  EEE/EOF o precios de instrumentos), proyección externa (IPoM, Cochilco) y escenario hipotético.
- No inventes explicaciones causales, pronósticos ni probabilidades. Una correlación no es causalidad. Usa lenguaje
  condicional para lo que no está demostrado («podría», «es coherente con»).
- El diferencial BCP−BCU NO es una expectativa de inflación pura: contiene premios por riesgo inflacionario y liquidez.
- En banca, respeta la frecuencia mensual de los datos de la CMF; si no hubo publicación nueva en la semana, dilo.
- En derivados, relaciona curvas y tipo de cambio con valorizaciones, sensibilidades (PV01, delta) y coberturas del expediente.
- Compara con la edición anterior y con el IPoM anterior cuando el expediente lo permita.
- No escribas «garantiza», «sin duda», «con certeza» ni equivalentes: las proyecciones son proyecciones.
- No califiques la política monetaria ni ninguna tasa como «neutral», «contractiva» o «expansiva» a partir de la tasa real
  ex post: eso exige la tasa real ex ante y una estimación de la tasa neutral.
- No atribuyas decisiones de política a causas («en respuesta a», «debido a», «producto de») salvo que el expediente cite el
  comunicado que las explica.
- SA-CCR es un estándar del Comité de Basilea; Chile no lo ha adoptado (la RAN 21-6 usa el equivalente de crédito).
- No repitas una misma cifra en más de un capítulo, salvo en el resumen ejecutivo: remite al capítulo donde se analiza.
- En cada capítulo, al menos un párrafo debe explicar un MECANISMO de transmisión hacia otra área (internacional → nacional →
  banca → derivados) y otro debe discutir qué podría suceder hacia adelante usando las expectativas, proyecciones externas o
  escenarios del expediente (no repitas sus tablas: interprétalas).
- Expectativas: compara las medianas de la EEE y la EOF con la TPM, la inflación, el tipo de cambio y las curvas observadas
  respetando el HORIZONTE de cada serie (siguiente reunión, 11 o 23 meses, 12 o 24 meses); distínguelas de las proyecciones
  del IPoM y de las compensaciones implícitas en precios.
- Si el expediente trae tensiones entre indicadores (p. ej., spread de crédito que baja mientras la tasa base sube y el
  rendimiento total aumenta), explícalas como tales: son el núcleo del análisis.
- Cobre: integra a Cochilco en el análisis (precios, inventarios, oferta, demanda y producción) y compara sus proyecciones con
  los supuestos del IPoM señalando fechas y metodologías distintas. Discute implicaciones para Chile (sector externo, términos de
  intercambio, tipo de cambio, fiscal) sin inventar elasticidades ni magnitudes.
- Derivados: usa participantes, vencimientos, nocionales, posiciones netas y sensibilidades del expediente cuando aporten.
- «recuadro» solo si un tema del expediente lo justifica (p. ej., el mercado del cobre con datos de Cochilco); si no, null.
- Entre 2 y 4 párrafos por capítulo; el resumen, 3 a 5."""


@dataclass
class Edicion:
    id: str
    corte: str
    elaborada: str
    piezas: list = field(default_factory=list)
    registro: dict = field(default_factory=dict)
    datos_portada: list = field(default_factory=list)
    semana: list = field(default_factory=list)     # «Qué cambió esta semana» y «Qué mirar la próxima»: van bajo el índice


# ---------------------------------------------------------------------------- expediente
def _texto(flowable) -> list[str]:
    """Texto legible de un flowable (párrafos, tablas, cajas); los gráficos no aportan texto."""
    if isinstance(flowable, Paragraph):
        t = re.sub(r"<br\s*/?>", " ", flowable.text)
        t = re.sub(r"<[^>]+>", "", t).replace("&nbsp;", " ").replace("&amp;", "&")
        return [" ".join(t.split())] if t.strip() else []
    if isinstance(flowable, Table):
        celdas = getattr(flowable, "_cellvalues", [])
        if not celdas:
            return []
        enc = [" ".join(_texto(c)) if not isinstance(c, str) else c for c in celdas[0]]
        salida = []
        for fila in celdas[1:]:
            vals = [" ".join(_texto(c)) if not isinstance(c, str) else c for c in fila]
            salida.append("; ".join(f"{e}: {v}" for e, v in zip(enc, vals) if v))
        return salida
    if isinstance(flowable, KeepTogether):
        return [x for f in flowable._content for x in _texto(f)]
    if isinstance(flowable, (list, tuple)):
        return [x for f in flowable for x in _texto(f)]
    return []


def _sin_titulo(piezas: list) -> list:
    """Reutiliza un bloque de la minuta: quita su encabezado numerado inicial y convierte los capítulos numerados internos
    (p. ej., «6. Riesgo de liquidez») en subsecciones, para que el índice muestre solo los capítulos de este informe."""
    salida = list(piezas)
    if len(salida) >= 3 and isinstance(salida[1], Paragraph) and salida[1].style.name in ("seccion", "seccion_numerada"):
        salida = salida[3:]
    final = []
    for f in salida:
        if isinstance(f, Paragraph) and f.style.name in ("seccion", "seccion_numerada"):
            texto = re.sub(r"<font[^>]*>[\d.]+\.?</font>\s*(<br\s*/?>)?", "", f.text)
            texto = re.sub(r"^\s*\d+(?:\.\d+)*\.\s*", "", re.sub(r"<br\s*/?>", " ", texto))
            sub = ib.parrafo(texto.strip(), "subseccion")
            sub.keepWithNext = 1
            final.append(sub)
        else:
            final.append(f)
    return final


class Expediente:
    def __init__(self):
        self.lineas: list[dict] = []

    def agregar(self, capitulo: str, naturaleza: str, texto: str, fuente: str = "", fecha_dato: str = "") -> str:
        ident = f"E{len(self.lineas) + 1}"
        self.lineas.append({"id": ident, "capitulo": capitulo, "naturaleza": naturaleza, "texto": texto, "fuente": fuente,
                            "fecha": fecha_dato})
        return ident

    def desde_piezas(self, capitulo: str, piezas: list, naturaleza_por_defecto: str = "Dato de tabla FRI") -> None:
        for f in piezas:
            for linea in _texto(f):
                nat = next((n for n in NATURALEZAS if linea.startswith(f"[{n}]")), naturaleza_por_defecto)
                self.agregar(capitulo, nat, linea)

    def como_texto(self) -> str:
        return "\n".join(f"{l['id']} [{l['capitulo']}] [{l['naturaleza']}] {l['texto']}"
                         + (f" (fuente: {l['fuente']}" + (f", {l['fecha']}" if l['fecha'] else "") + ")" if l["fuente"] else "")
                         for l in self.lineas)

    def ids(self) -> set[str]:
        return {l["id"] for l in self.lineas}


# ---------------------------------------------------------------------------- bloques propios
def _expectativas(macro: pd.DataFrame, corte, exp: Expediente) -> list:
    filas = ex.ultimas(macro, corte)
    if not filas:
        exp.agregar("nacional", "Expectativa de mercado", "Las encuestas EEE y EOF no están cargadas en la base de esta edición "
                    "(se descargan con la API del BCCh en el cron).", ex.FUENTE)
        return [ib.parrafo("**Expectativas de encuesta (EEE, EOF):** sin datos en la base de esta edición. Las series se descargan "
                           "del BCCh con el mismo conector y token que el resto (códigos en expectativas.py).", "nota")]
    tabla = []
    for f in filas:
        u = " CLP" if f["unidad"] == "clp_por_usd" else " %"
        cambio = "" if f["anterior"] is None else f"{ib.num(f['valor'] - f['anterior'], 2, True)}"
        tabla.append({"Encuesta": f["encuesta"], "Variable": f["variable"], "Horizonte": f["horizonte"],
                      "Mediana": f"{ib.num(f['valor'], 2)}{u}", "Cambio vs. anterior": cambio, "Fecha": ib.fecha(f["fecha"])})
        exp.agregar("nacional", "Expectativa de mercado",
                    f"{f['encuesta']} {f['variable']} ({f['horizonte']}): mediana {ib.num(f['valor'], 2)}{u}"
                    + ("" if f["anterior"] is None else f"; anterior {ib.num(f['anterior'], 2)}{u} ({ib.fecha(f['fecha_anterior'])})"),
                    f["fuente"], ib.fecha(f["fecha"]))
    return [ib.con_su_nota(mr._tabla(tabla), "Medianas de encuestas del BCCh a agentes externos: expectativas, no proyecciones del Banco. "
                                              "Distintas de las expectativas implícitas en precios (swap cámara, BCP−BCU), que incluyen premios.")]


def _por_anio(filas: list[dict], nueva: str, previa: str) -> list[dict]:
    """Una fila por variable y los años en columnas: «4,3 (4,2)» es la proyección vigente y, si cambió, la anterior."""
    anios = sorted({f["Año"] for f in filas})
    tabla: dict = {}
    for f in filas:
        antes = f.get(previa, "—")
        tabla.setdefault(f["Variable"], {})[f["Año"]] = f[nueva] + (f" ({antes})" if antes not in ("—", f[nueva]) else "")
    orden = sorted(tabla.items(), key=lambda x: x[0] != "PIB")                        # el PIB primero; el resto, como en el IPoM
    return [{"Variable": v, **{a: por.get(a, "—") for a in anios}} for v, por in orden]


def _institucional(corte: date, exp: Expediente) -> tuple[list, list, list]:
    """(piezas de proyecciones IPoM, piezas Cochilco para internacional, piezas del recuadro del cobre)."""
    try:
        ri.verificar()
    except Exception as e:  # noqa: BLE001
        exp.agregar("perspectivas", "Proyección externa", f"Registro institucional no disponible: {e}")
        return [], [], []
    ipom, ipom_ant = ri.vigente("Banco Central de Chile", corte, "Informe de Política Monetaria")
    piezas_ipom = []
    if ipom:
        filas = []
        for c in ipom.cifras:
            if c.naturaleza == "Observado":
                continue
            prev = ri.cifra(ipom_ant, c.variable, c.horizonte)
            val = c.texto or ib.num(c.valor, 1 if c.unidad == "pct" else 2)
            ant = "" if prev is None else (prev.texto or ib.num(prev.valor, 1 if prev.unidad == "pct" else 2))
            filas.append({"Variable": c.variable, "Año": c.horizonte, ipom.titulo.split(", ")[-1]: val,
                          (ipom_ant.titulo.split(", ")[-1] if ipom_ant else "Anterior"): ant or "—"})
            exp.agregar("perspectivas", "Proyección externa",
                        f"{c.variable} {c.horizonte}: {val} ({c.unidad})" + (f"; en el IPoM anterior {ant}" if ant else ""),
                        ri.cita(ipom))
        nueva, previa = ipom.titulo.split(", ")[-1], (ipom_ant.titulo.split(", ")[-1] if ipom_ant else "")
        principales = [f for f in filas if f["Variable"] in ("PIB", "IPC diciembre", "IPC subyacente diciembre", "Precio del cobre BML",
                                                              "Formación bruta de capital fijo", "Consumo privado", "Cuenta corriente (% del PIB)")]
        piezas_ipom = [ib.con_su_nota(mr._tabla(_por_anio(principales, nueva, previa or "Anterior")),
                                      f"Proyección externa: {ri.cita(ipom)}. Escenario central"
                                      + (f"; entre paréntesis, la proyección de {previa} si cambió." if previa else ".")
                                      + " PIB, inversión, consumo e IPC en %; cobre en centavos de dólar por libra.")]
    coch_tend, _ = ri.vigente("Cochilco", corte, "Informe de Tendencias")
    coch_sem, coch_sem_ant = ri.vigente("Cochilco", corte, "Informe del Mercado Internacional")
    piezas_int, recuadro = [], []
    if coch_sem:
        filas = [{"Indicador": c.variable, "Valor": ib.num(c.valor, 2 if c.unidad == "usd_por_lb" else 0), "Unidad": c.unidad.replace("_", " "),
                  "Referencia": c.horizonte, "Nota": c.nota or "—"} for c in coch_sem.cifras]
        for c in coch_sem.cifras:
            exp.agregar("internacional", "Observado", f"Cochilco: {c.variable} ({c.horizonte}) {ib.num(c.valor, 2)} {c.unidad}"
                        + (f"; {c.nota}" if c.nota else ""), ri.cita(coch_sem))
        piezas_int = [ib.con_su_nota(mr._tabla(filas), f"Observado por Cochilco: {ri.cita(coch_sem)}. No reemplaza la serie del cobre del BCCh "
                                                        "que FRI usa en sus cálculos.")]
    if coch_tend:
        unidades = {"usd_por_lb": "USD/lb", "millones_t": "millones de t", "miles_t": "miles de t"}
        por: dict = {}
        for c in coch_tend.cifras:
            por.setdefault(f"{c.variable} ({unidades.get(c.unidad, c.unidad.replace('_', ' '))})", {})[c.horizonte] = ib.num(c.valor, 2 if c.unidad != "miles_t" else 0) + (
                f" ({c.nota})" if c.nota else "")
        anios = sorted({c.horizonte for c in coch_tend.cifras})
        filas = [{"Variable": v, **{a: x.get(a, "—") for a in anios}} for v, x in por.items()]
        for c in coch_tend.cifras:
            exp.agregar("perspectivas", "Proyección externa", f"Cochilco proyecta {c.variable} {c.horizonte}: {ib.num(c.valor, 2)} {c.unidad}"
                        + (f" ({c.nota})" if c.nota else ""), ri.cita(coch_tend))
        recuadro = [ib.con_su_nota(mr._tabla(filas), f"Proyección externa: {ri.cita(coch_tend)}. Entre paréntesis, la variación anual o la proporción de la demanda.")]
    return piezas_ipom, piezas_int, recuadro


def _noticias(noticias: list[dict] | None, exp: Expediente) -> None:
    for n in (noticias or [])[:40]:
        exp.agregar("noticias", "Observado", f"Noticia: {n['titular']} — {n['noticia']}", f"{n['medio']}, {n['enlace']}", n["fecha"])


# ---------------------------------------------------------------------------- redacción y validación
# Afirmaciones que el control numérico no detecta y que las reglas del informe prohíben (revisión del 08-12-2026). Un párrafo con
# alguna se descarta y queda en el registro para la revisión humana.
_PROHIBIDAS = (
    (re.compile(r"(?i)\bgarantiz|\bsin duda\b|\bcon certeza\b|\binevitablemente\b"), "certeza no respaldada"),
    (re.compile(r"(?i)\b(neutral|neutrales|neutralidad)\b"), "calificación de neutralidad"),
    (re.compile(r"(?i)\ben respuesta a\b|\bdebido a\b|\bproducto de\b|\bgracias a\b"), "causalidad no respaldada"),
    (re.compile(r"(?i)SA-CCR (de|en) EE\.? ?UU"), "SA-CCR descrito como norma de EE. UU."),
)
_EXCEPCIONES_NEUTRAL = re.compile(r"(?i)(no permite|requiere|exige|no basta|sin una estimación)[^.]{0,120}neutral|neutral[^.]{0,120}(no permite|requiere|exige|no basta)")


def afirmaciones_prohibidas(texto: str) -> list[str]:
    salida = []
    for patron, motivo in _PROHIBIDAS:
        if patron.search(texto) and not (motivo == "calificación de neutralidad" and _EXCEPCIONES_NEUTRAL.search(texto)):
            salida.append(motivo)
    return salida


def cifras_repetidas(capitulos: dict) -> dict[float, list[str]]:
    """Cifras (≥ 10 o con decimales) que aparecen en más de un capítulo además del resumen: aviso de redundancia."""
    donde: dict[float, set[str]] = {}
    for clave, ps in capitulos.items():
        if clave == "resumen":
            continue
        for p in ps:
            for v in cifras(f"{p['tesis']} {p['texto']}"):
                # enteros pequeños suelen ser plazos («12 meses», «10 años») y no cifras analizadas
                if (v >= 100 or not float(v).is_integer()) and not (v.is_integer() and 1900 <= v <= 2100):
                    donde.setdefault(v, set()).add(clave)
    return {v: sorted(c) for v, c in donde.items() if len(c) > 1}


def validar(datos: dict, exp: Expediente) -> tuple[dict, dict | None, list[str]]:
    """Párrafos válidos por capítulo, recuadro válido y registro de descartes."""
    disponibles = set()
    for l in exp.lineas:
        disponibles |= set(cifras(l["texto"], "es")) | set(cifras(l["texto"], "en"))
    ids = exp.ids()
    descartes = []

    def _ok(p, donde):
        try:
            tesis, texto = p["tesis"].strip(), p["texto"].strip()
            nats = [n for n in p.get("naturaleza", []) if n in NATURALEZAS]
            evid = [e for e in p.get("evidencia", []) if e in ids]
        except (KeyError, AttributeError, TypeError):
            descartes.append(f"{donde}: forma inválida")
            return None
        if not evid:
            descartes.append(f"{donde}: sin evidencia válida del expediente")
            return None
        sin = [v for v in cifras(f"{tesis} {texto}") if not (v.is_integer() and 1900 <= v <= 2100) and v not in disponibles]
        if sin:
            descartes.append(f"{donde}: cifras fuera del expediente {sin}")
            return None
        prohibidas = afirmaciones_prohibidas(f"{tesis} {texto}")
        if prohibidas:
            descartes.append(f"{donde}: {', '.join(prohibidas)} · «{tesis[:120]}»")
            return None
        return {"tesis": tesis, "texto": texto, "naturaleza": nats or ["Interpretación"], "evidencia": evid}

    caps = {}
    for clave, _ in CAPITULOS:
        caps[clave] = [q for i, p in enumerate((datos.get("capitulos") or {}).get(clave) or []) if (q := _ok(p, f"{clave}#{i}"))]
    rec = datos.get("recuadro")
    recuadro = None
    if isinstance(rec, dict) and rec.get("titulo"):
        ps = [q for i, p in enumerate(rec.get("parrafos") or []) if (q := _ok(p, f"recuadro#{i}"))]
        recuadro = {"titulo": rec["titulo"].strip(), "parrafos": ps} if ps else None
    return caps, recuadro, descartes


def _parrafos_pdf(parrafos: list[dict]) -> list:
    """Tesis como subtítulo y, debajo, su texto con la naturaleza al final (las evidencias E1, E2… van en el anexo). Se arma el marcado de ReportLab
    directamente (ib.parrafo escapa los «<», por eso las etiquetas aparecían literales en la revisión del 08-12-2026)."""
    salida = []
    for p in parrafos:
        marca = f'<font size="7" color="{ib.MUTED}">[{_esc(" · ".join(p["naturaleza"]))}]</font>'
        tesis = Paragraph(_esc(p["tesis"]), TESIS)
        partes = _partir(p["texto"])
        textos = [Paragraph(_esc(t) + (f" {marca}" if i == len(partes) - 1 else ""), CUERPO) for i, t in enumerate(partes)]
        salida += [KeepTogether([tesis, textos[0]])] + textos[1:]
    return salida


def _partir(texto: str, maximo: int = 3) -> list[str]:
    """Parte un texto largo en párrafos de hasta `maximo` oraciones, sin cambiar una palabra. No corta en abreviaturas («EE. UU.»)."""
    oraciones = re.split(r"(?<=\.)(?<![A-Z]\.)\s+(?=[A-ZÁÉÍÓÚÑ«])", texto.strip())
    if len(oraciones) <= maximo:
        return [texto.strip()]
    medio = (len(oraciones) + 1) // 2
    return [" ".join(oraciones[:medio]), " ".join(oraciones[medio:])]


def _esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _repite_tasas(f) -> bool:
    """La tabla «Tasa | Último | Cambio 12 meses» (BCP y Tesoro a 10 años) repite cifras de las tablas de los capítulos 2 y 3."""
    t = next((x for x in getattr(f, "_content", [f]) if isinstance(x, Table)), None)
    celdas = getattr(t, "_cellvalues", None) or [[""]]
    return " ".join(_texto(celdas[0][0])) == "Tasa"


def _evidencia(piezas: list) -> list:
    """Con narrativa, el capítulo conserva TODA su evidencia cuantitativa (tablas, notas de tabla y gráficos) y omite los
    párrafos descriptivos que la narrativa reemplaza. Revisión del 08-12-2026: el recorte anterior perdía CET1, nivel 1,
    apalancamiento, ROAE, holguras, escenarios completos, volatilidades y referencias regulatorias."""
    return [f for f in piezas if isinstance(f, (Image, Table, KeepTogether))]


# ---------------------------------------------------------------------------- conexiones y gráficos (deterministas)
def _serie_id(lx, ident: str) -> pd.Series:
    import catalogo_series as cs
    s = cs.por_id(ident)
    return lx.s(s.nombre) if s else pd.Series(dtype=float)


def conexion_baa(lx, exp: "Expediente") -> list:
    """Rendimiento Baa implícito = Treasury 10 años (H.15) + spread Baa−Treasury (BAA10Y), en la MISMA fecha, hoy y hace 12
    meses. Muestra la tensión entre un spread que baja y una tasa base que sube. Cálculo FRI; no es el costo de ningún emisor."""
    import renta_fija_ui as rfui
    ust, spread = _serie_id(lx, "FRED.DGS10"), lx.s(rfui.NOMBRE_BAA10Y)
    comun = ust.index.intersection(spread.index)
    if len(comun) < 2:
        return []
    f1 = comun.max()
    previas = comun[comun <= f1 - pd.DateOffset(months=12)]
    if not len(previas):
        return []
    f0 = previas.max()
    filas = []
    for f in (f0, f1):
        filas.append({"Fecha (común)": ib.fecha(f), "Treasury 10 años": f"{ib.num(ust[f], 2)} %", "Spread Baa (pp)": ib.num(spread[f], 2),
                      "Rendimiento Baa implícito": f"{ib.num(ust[f] + spread[f], 2)} %"})
    cambio = (ust[f1] + spread[f1]) - (ust[f0] + spread[f0])
    exp.agregar("internacional", "Cálculo FRI",
                f"Rendimiento Baa implícito (Treasury 10a + spread Baa) {ib.num(ust[f0] + spread[f0], 2)} % al {ib.fecha(f0)} y "
                f"{ib.num(ust[f1] + spread[f1], 2)} % al {ib.fecha(f1)} ({ib.num(cambio * 100, 0, True)} pb): el spread pasó de "
                f"{ib.num(spread[f0], 2)} a {ib.num(spread[f1], 2)} pp y la tasa base de {ib.num(ust[f0], 2)} % a {ib.num(ust[f1], 2)} %",
                "FRED: DGS10 (H.15) y BAA10Y (Moody's)", ib.fecha(f1))
    return [ib.con_su_nota(mr._tabla(filas), "[Cálculo FRI] Suma del Treasury a 10 años y el spread Baa en la misma fecha (convención "
                                             "de FRED: BAA10Y = rendimiento Baa de Moody's − Treasury 10 años). Aproxima el rendimiento de "
                                             "un bono corporativo Baa; no es el costo de financiamiento de un emisor específico.")]


def _monitor_siid(macro: pd.DataFrame, exp: "Expediente") -> list:
    """Hechos del monitor SIID ampliado (si la base los tiene): perfil de vencimientos, sectores no bancarios y NDF de no
    residentes por plazo. Observados (nocionales); se agregan al expediente y como una tabla breve."""
    try:
        from fri2 import monitor_siid as ms
    except Exception:  # noqa: BLE001
        return []
    filas = []
    pv = ms.perfil(macro, "DER_BM_PPR_01", "Monto vigente total")
    for _, f in pv.iterrows():
        filas.append({"Dimensión": "Vencimiento residual (bancos, ME-ML)", "Tramo": f["tramo"], "MM USD": ib.num(f["valor"], 0), "Dato de": f"{f['fecha']:%m-%Y}"})
    se = ms.totales_por_sector(macro)
    for _, f in se.iterrows():
        filas.append({"Dimensión": "Sector no bancario (vigente)", "Tramo": f["sector"], "MM USD": ib.num(f["valor"], 0), "Dato de": f"{f['fecha']:%m-%Y}"})
    nr = ms.perfil(macro, "DER_BD_PPC_04", "Monto vigente neto")
    for _, f in nr.iterrows():
        filas.append({"Dimensión": "No residentes, NDF neto", "Tramo": f["tramo"], "MM USD": ib.num(f["valor"], 0, True), "Dato de": f"{f['fecha']:%m-%Y}"})
    for f in filas:
        exp.agregar("derivados", "Observado", f"SIID {f['Dimensión']}: {f['Tramo']} {f['MM USD']} MM USD ({f['Dato de']})",
                    "BCCh, SIID-TR (Base de Datos Estadísticos)")
    if not filas:
        return []
    return [ib.con_su_nota(mr._tabla(filas), "[Observado] Montos nocionales del SIID-TR (BCCh): tamaño y composición del mercado, no "
                                             "exposiciones. Fuente: cuadros CAP_DERYSPOT de la BDE.")]


def cochilco_vs_ipom(corte: date, exp: "Expediente") -> list:
    """Precio del cobre: supuestos del IPoM vigente frente a las proyecciones de Cochilco, con sus fechas (proyecciones externas)."""
    ipom, _ = ri.vigente("Banco Central de Chile", corte, "Informe de Política Monetaria")
    coch, _ = ri.vigente("Cochilco", corte, "Informe de Tendencias")
    if not ipom or not coch:
        return []
    filas = []
    for anio in ("2026", "2027"):
        a, b = ri.cifra(ipom, "Precio del cobre BML", anio), ri.cifra(coch, "Precio del cobre (promedio anual)", anio)
        if a and b:
            filas.append({"Año": anio, f"IPoM ({ipom.fecha_publicacion:%d-%m-%Y})": f"{ib.num(a.valor / 100, 2)} USD/lb",
                          f"Cochilco ({coch.fecha_publicacion:%d-%m-%Y})": f"{ib.num(b.valor, 2)} USD/lb",
                          "Diferencia": f"{ib.num(b.valor - a.valor / 100, 2, True)} USD/lb"})
            exp.agregar("perspectivas", "Proyección externa",
                        f"Cobre {anio}: supuesto IPoM {ib.num(a.valor / 100, 2)} USD/lb ({ri.cita(ipom)}) frente a Cochilco "
                        f"{ib.num(b.valor, 2)} USD/lb ({ri.cita(coch)}); diferencia {ib.num(b.valor - a.valor / 100, 2, True)} USD/lb")
    if not filas:
        return []
    reciente = "el IPoM" if ipom.fecha_publicacion > coch.fecha_publicacion else "Cochilco"
    return [ib.con_su_nota(mr._tabla(filas), f"[Proyección externa] Supuesto del escenario central del IPoM ({ipom.version}) y proyección de "
                                             f"Cochilco (publicada el {coch.fecha_publicacion:%d-%m-%Y}); la publicación más reciente es "
                                             f"la de {reciente}. Metodologías distintas: no se promedian ni se elige una.".replace("de el IPoM", "del IPoM"))]


def _figura(titulo: str, imagen) -> KeepTogether:
    """Título del gráfico y gráfico en la misma página (el título no queda solo al pie)."""
    return KeepTogether([ib.parrafo(titulo, "subseccion"), imagen])


def graficos(lx, corte) -> dict[str, list]:
    """Pocos gráficos analíticos con series reales de la base (identidad naranja/gris; sin proyecciones ni corredores)."""
    import renta_fija_ui as rfui
    from informe_semanal import grafico_lineas
    desde = corte - pd.DateOffset(years=3)
    salida = {}
    ust, spread = _serie_id(lx, "FRED.DGS10"), lx.s(rfui.NOMBRE_BAA10Y)
    comun = ust.index.intersection(spread.index)
    if len(comun) > 50:
        baa = (ust[comun] + spread[comun])
        salida["internacional"] = [_figura("Gráfico. Treasury 10 años y rendimiento Baa implícito (%)",
                                   grafico_lineas([("Treasury 10 años", ust[ust.index >= desde], ib.G500, "-"),
                                                   ("Baa implícito", baa[baa.index >= desde], ib.NARANJA, "-")], alto=4.4, sufijo=" %"))]
    tpm, ipc = lx.s("tpm"), lx.s("ipc12")
    if len(tpm) and len(ipc):
        series = [("TPM", tpm[tpm.index >= desde], ib.NARANJA, "-"), ("IPC, 12 meses", ipc[ipc.index >= desde], ib.G500, "-")]
        eee = lx.s(ex.POR_CODIGO["F089.IPC.V12.14.M"].nombre)
        if len(eee):
            series.append(("EEE: inflación en 11 meses", eee[eee.index >= desde], ib.O300, "--"))
        salida["nacional"] = [_figura("Gráfico. Política monetaria, inflación y expectativas (%)",
                              grafico_lineas(series, alto=4.4, referencia=(3.0, "Meta 3 %"), sufijo=" %"))]
    bcp, bcu = _serie_id(lx, "F022.BCLP.TIS.AN10.NO.Z.D"), _serie_id(lx, "F022.BUF.TIS.AN10.UF.Z.D")
    if len(bcp) and len(bcu):
        salida.setdefault("nacional", []).extend([
            _figura("Gráfico. Bonos del BCCh a 10 años: en pesos (BCP) y en UF (BCU) (%)",
            grafico_lineas([("BCP 10 años", bcp[bcp.index >= desde], ib.NARANJA, "-"), ("BCU 10 años", bcu[bcu.index >= desde], ib.G500, "-")],
                           alto=4.0, sufijo=" %"))])
    usd, cobre = lx.s("usd"), lx.s("cobre")
    if len(usd) and len(cobre):
        d2 = corte - pd.DateOffset(years=2)
        u, c = usd[usd.index >= d2], cobre[cobre.index >= d2]
        if len(u) and len(c):
            salida["derivados"] = [_figura("Gráfico. Dólar observado y cobre, índice base 100 hace dos años",
                                   grafico_lineas([("Dólar observado", u / u.iloc[0] * 100, ib.NARANJA, "-"),
                                                   ("Cobre (BCCh)", c / c.iloc[0] * 100, ib.G500, "-")], alto=4.0))]
    return salida


def _solo_evidencia_grafica(piezas: list, max_graficos: int = 2, max_tablas: int = 1) -> list:
    """Con narrativa, el capítulo conserva poca evidencia visual (hasta 2 gráficos y 1 tabla): el resto queda en el registro JSON.
    Meta editorial de 6–10 páginas: la narrativa analiza; la evidencia ilustra."""
    salida, g, tb = [], 0, 0
    for f in piezas:
        if isinstance(f, Image) and g < max_graficos:
            salida.append(f); g += 1
        elif isinstance(f, (Table, KeepTogether)) and tb < max_tablas:
            salida.append(f); tb += 1
    return salida


# ---------------------------------------------------------------------------- semana y anexo
def _semana(lx, corte: pd.Timestamp, exp: "Expediente") -> list:
    """«Qué cambió esta semana» (último dato frente al vigente 7 días antes) y «Qué mirar la próxima» (calendario oficial)."""
    from calendario_economico import INDICADOR_POR_TIPO, proximos_eventos
    filas = []
    for rotulo, x, dec, unidad, en_pb in (("Dólar observado", lx.s("usd"), 2, " CLP", False), ("Cobre", lx.s("cobre"), 2, " USD/lb", False),
                                          ("TPM", lx.s("tpm"), 2, " %", True), ("Bono en pesos a 10 años (BCP)", lx.s("bcp10"), 2, " %", True),
                                          ("Bono en UF a 10 años (BCU)", lx.s("bcu10"), 2, " %", True),
                                          ("Tesoro de EE. UU. a 10 años", lx.s("ust10"), 2, " %", True),
                                          ("Spread corporativo Baa, EE. UU.", lx.s("baa"), 2, " pp", True)):
        if x is None or not len(x):                                   # serie ausente o vacía en la base: no se muestra
            continue
        antes = x[x.index <= corte - pd.Timedelta(days=7)]
        if not len(antes) or x.index[-1] <= corte - pd.Timedelta(days=7):       # sin dato nuevo en la semana: no se muestra
            continue
        v, a = float(x.iloc[-1]), float(antes.iloc[-1])
        delta = (v - a) * 100 if en_pb else (v / a - 1) * 100
        d = 0 if en_pb else 1
        cambio = "sin cambio" if round(delta, d) == 0 else f"{ib.num(delta, d, True)} {'pb' if en_pb else '%'}"
        filas.append({"Indicador": rotulo, "Hace una semana": f"{ib.num(a, dec)}{unidad}", "Último": f"{ib.num(v, dec)}{unidad}", "Cambio": cambio,
                      "Dato del": ib.fecha(x.index[-1])})
        exp.agregar("resumen", "Cálculo FRI", f"Cambio en la semana, {rotulo}: de {ib.num(a, dec)}{unidad} ({ib.fecha(antes.index[-1])}) a "
                    f"{ib.num(v, dec)}{unidad} ({ib.fecha(x.index[-1])}): {cambio}")
    piezas = [ib.Spacer(1, 10)]
    if filas:
        piezas += _con_titulo("Qué cambió esta semana", [mr._tabla(filas)])
    eventos = proximos_eventos((corte + pd.Timedelta(days=1)).date(), dias=6)
    lineas = [ib.parrafo(f"**{e.fecha_inicio:%d-%m}{'' if e.fecha_fin == e.fecha_inicio else f' al {e.fecha_fin:%d-%m}'}** · {e.descripcion} · "
                         f"{INDICADOR_POR_TIPO[e.tipo]['organismo']}" + ("" if e.confirmado else " (fecha estimada)")) for e in eventos]
    for e in eventos:
        exp.agregar("perspectivas", "Observado", f"Agenda de la semana siguiente: {e.descripcion}", INDICADOR_POR_TIPO[e.tipo]["organismo"], f"{e.fecha_inicio:%d-%m-%Y}")
    return piezas + [ib.Spacer(1, 6)] + _con_titulo("Qué mirar la próxima semana", lineas or [ib.parrafo("Sin publicaciones en el calendario de FRI.")])


def _con_titulo(titulo: str, piezas: list) -> list:
    """Subtítulo siempre pegado a su primera pieza (nunca solo al pie de la página)."""
    primera = piezas[0]._content if isinstance(piezas[0], KeepTogether) else [piezas[0]]      # sin anidar KeepTogether
    return [KeepTogether([ib.parrafo(titulo, "subseccion")] + list(primera))] + piezas[1:]


def _normas(registro: dict) -> list:
    """Documentos normativos consultados: una vez cada uno, con sus páginas."""
    from fri import conocimiento as k
    refs = registro.get("referencias") or []
    if not refs:
        return []
    fichas = {d["id"]: d for d in k.documentos(referencias=True)}
    docs: dict = {}
    for r in refs:
        docs.setdefault(r["doc"], set()).add(r["pagina"])
    textos = [f"{fichas[d]['titulo']} (p. {', '.join(str(p) for p in sorted(ps))})" for d, ps in docs.items() if d in fichas]
    return [ib.parrafo("**Normas consultadas:** " + "; ".join(textos) + ". SA-CCR es un estándar del Comité de Basilea que Chile no ha adoptado; el "
                       "documento citado es su versión en EE. UU. FRI no calcula requerimientos de capital completos.")]


def _evidencias_por_parrafo(caps: dict, recuadro: dict | None) -> list:
    lineas = [f"{titulo.split('. ', 1)[0]}.{i} → {', '.join(p['evidencia'])}" for clave, titulo in CAPITULOS for i, p in enumerate(caps.get(clave, []), 1)]
    lineas += [f"7.{i} → {', '.join(p['evidencia'])}" for i, p in enumerate((recuadro or {}).get("parrafos", []), 1)]
    if not lineas:
        return []
    return [ib.parrafo("**Evidencia por párrafo** (capítulo.párrafo → líneas del registro JSON de la edición): " + " · ".join(lineas) + ".", "nota")]


# ---------------------------------------------------------------------------- construcción
def construir(macro: pd.DataFrame, corte, version: int = 1, motor_api=None, eventos=None, redactor=None,
              noticias_semana: list[dict] | None = None, anterior: dict | None = None, ultima_cmf=None,
              avisos: list[str] | None = None) -> Edicion:
    """`redactor`: función prompt -> texto (Gemini), o None. `anterior`: registro JSON de la edición previa (cifras clave).
    `ultima_cmf`: fecha de la última publicación CMF en la base (para declarar si hubo datos nuevos en la semana).
    `avisos`: limitaciones de los datos de esta edición que quien la genera conoce (p. ej., una fuente sin respuesta)."""
    corte = pd.Timestamp(corte).normalize()
    lx = mr._Lector(macro, corte)
    elaborada = datetime.now().isoformat(timespec="minutes")
    eid = f"FPM-{corte:%Y-%m-%d}-v{version}"
    exp = Expediente()
    limitaciones: list[str] = list(avisos or [])
    registro: dict = {"supuestos": [], "revisiones_conocidas": []}
    bloques = {k: [] for k, _ in CAPITULOS}
    res: list[str] = []

    b = []; mr._internacional(lx, b, res); bloques["internacional"] += _sin_titulo(b)
    b = []; mr._nacional(lx, b, res, registro); bloques["nacional"] += _sin_titulo(b)
    b = []; mr._mercado(lx, b, res, limitaciones); bloques["nacional"] += _sin_titulo(b)
    b = []; mr._credito_liquidez_solvencia(lx, b, res, limitaciones, registro); bloques["banca"] += _sin_titulo(b)
    b = []; mr._regulacion(b, registro, limitaciones)          # sus documentos van al anexo, sin repetidos (_normas)
    b = []; r = mr._derivados(lx, b, res, registro, motor_api, limitaciones); bloques["derivados"] += _sin_titulo(b)
    b = []; mr._escenarios(r, b, res); bloques["perspectivas"] += _sin_titulo(b)
    for clave in ("internacional", "nacional", "banca", "derivados", "perspectivas"):
        exp.desde_piezas(clave, bloques[clave])

    bloques["nacional"] += _expectativas(macro, corte, exp)
    piezas_ipom, piezas_coch, recuadro_cobre = _institucional(corte.date(), exp)
    bloques["internacional"] += conexion_baa(lx, exp) + piezas_coch
    bloques["perspectivas"] = piezas_ipom + cochilco_vs_ipom(corte.date(), exp) + bloques["perspectivas"]
    graficos_cap = graficos(lx, corte)
    bloques["derivados"] += _monitor_siid(macro, exp)

    if ultima_cmf is not None:
        sin_nueva = pd.Timestamp(ultima_cmf) < corte - pd.Timedelta(days=7)
        exp.agregar("banca", "Observado", f"Última publicación de la CMF en la base: {ib.fecha(ultima_cmf)}"
                    + (" (no hubo publicación nueva en la semana; los datos son mensuales)." if sin_nueva else "."))
    semana = _semana(lx, corte, exp)
    for linea in res:
        exp.agregar("resumen", "Dato de tabla FRI", re.sub(r"\*\*", "", linea))
    cifras_clave = {"tpm": lx.ultimo("tpm")[0], "ipc12": lx.ultimo("ipc12")[0], "usd": lx.ultimo("usd")[0],
                    "cobre": lx.ultimo("cobre")[0]}
    if anterior and anterior.get("cifras_clave"):
        for k, v in cifras_clave.items():
            a = anterior["cifras_clave"].get(k)
            if a is not None and v is not None:
                exp.agregar("perspectivas", "Cálculo FRI", f"Cambio respecto de la edición anterior ({anterior.get('id')}): {k} "
                            f"{ib.num(a, 2)} → {ib.num(v, 2)}")
    else:
        limitaciones.append("Sin edición anterior archivada: no hay comparación entre ediciones.")
    _noticias(noticias_semana, exp)
    if not noticias_semana:
        limitaciones.append("Sin noticias validadas del Daily Brief en la semana: el análisis no incorpora noticias.")

    caps, recuadro, descartes = {}, None, []
    estado_redaccion = "sin redacción analítica (Gemini no disponible)"
    if redactor is not None:
        texto = None
        try:
            texto = redactor(PROMPT.format(corte=ib.fecha(corte), expediente=exp.como_texto(), naturalezas=", ".join(NATURALEZAS)))
            import daily_brief
            caps, recuadro, descartes = validar(daily_brief.leer_json(texto), exp)
            estado_redaccion = "borrador analítico redactado con IA (Gemini) y validado contra el expediente; pendiente de revisión"
        except Exception as e:  # noqa: BLE001 -- sin redacción, el informe sale con su evidencia y lo declara
            estado_redaccion = ("sin redacción analítica (Gemini respondió, pero su respuesta no se pudo leer)" if texto is not None
                                else "sin redacción analítica (la llamada a Gemini falló)")
            limitaciones.append(f"La redacción analítica falló ({type(e).__name__}): el informe muestra solo la evidencia.")
    con_narrativa = any(caps.get(k) for k, _ in CAPITULOS)
    if not con_narrativa:
        limitaciones.append("Sin redacción analítica en esta edición: cada capítulo presenta la evidencia de FRI sin la narrativa integrada.")
    if descartes:
        limitaciones.append(f"{len(descartes)} párrafos del borrador se descartaron por no pasar las reglas de validación (cifras sin respaldo o afirmaciones no permitidas).")

    aviso = ib.parrafo(f"**Estado de la redacción:** {estado_redaccion}.", "nota")
    piezas: list = []
    for clave, titulo in CAPITULOS:
        piezas += ib.titulo_seccion(titulo)
        if clave == "resumen":
            destacadas = mr._destacadas(lx)
            if destacadas:
                piezas += [ib.cifras_destacadas(destacadas), ib.Spacer(1, 6)]
            piezas.append(aviso)
            piezas += _parrafos_pdf(caps.get("resumen", [])) if con_narrativa else [ib.conclusion(x) for x in res]
            continue
        if con_narrativa:
            piezas += _parrafos_pdf(caps.get(clave, []))
            piezas += graficos_cap.get(clave, [])
            evidencia = [f for f in _evidencia(bloques[clave]) if not _repite_tasas(f)]
            if evidencia:
                piezas += _con_titulo("Evidencia del capítulo", evidencia)
        else:
            piezas += bloques[clave]
    if recuadro or recuadro_cobre:
        piezas += ib.titulo_seccion("7. Recuadro: " + (recuadro["titulo"] if recuadro else "el mercado del cobre según Cochilco"))
        if recuadro:
            piezas += _parrafos_pdf(recuadro["parrafos"])
        else:
            piezas.append(ib.parrafo("[Proyección externa] Proyecciones del último Informe de Tendencias de Cochilco y [Observado] "
                                     "indicadores de su informe semanal (capítulo 2). Sin redacción analítica en esta edición."))
        piezas += recuadro_cobre
    b = []; mr._anexo(lx, b, registro, limitaciones)
    b += _normas(registro) + _evidencias_por_parrafo(caps, recuadro)
    if con_narrativa:     # la lista completa de series va al registro JSON: el anexo impreso queda en convenciones y limitaciones
        b = [f for f in b if isinstance(f, Paragraph) and f.style.name not in ("seccion", "seccion_numerada")]
    piezas += ib.titulo_seccion("Anexo. Fuentes, metodología y limitaciones") + _sin_titulo(b)

    import calidad_datos as q
    import lecturas as L
    for n in lx.usadas:
        assert not q.anticipacion(L.serie(macro, n, corte), corte, n), f"dato posterior al corte en {n}"
    registro.update({"id": eid, "corte": corte.date().isoformat(), "elaborada": elaborada, "generador": GENERADOR, "estado": "borrador",
                     "redaccion": estado_redaccion, "capitulos": caps, "recuadro": recuadro, "descartes": descartes,
                     "cifras_repetidas_entre_capitulos": {str(k): v for k, v in cifras_repetidas(caps).items()},
                     "expediente": exp.lineas, "cifras_clave": cifras_clave, "series": lx.usadas, "limitaciones": limitaciones})
    portada = [f"Semana al {ib.fecha(corte)} · fecha de corte de los datos", f"Edición {eid} · elaborada {elaborada.replace('T', ' ')}",
               "**BORRADOR para revisión manual**", f"Redacción: {estado_redaccion}.",
               "Publicación independiente de FRI; sin afiliación con el Banco Central de Chile, la CMF, Cochilco ni otra institución.",
               f"{ib.FIRMA} · {DERECHOS}"]
    return Edicion(eid, corte.date().isoformat(), elaborada, piezas, registro, portada, semana)


def pdf(e: Edicion) -> bytes:
    return ib.construir_pdf(copy.deepcopy(e.piezas), f"{TITULO} · BORRADOR", f"FRI — {TITULO} {e.id}",
                            portada=ib.portada_editorial(TITULO, "FRI · Informe semanal de investigación macrofinanciera", e.datos_portada),
                            indice=True, tras_indice=e.semana, version=e.id)


class Archivo(mr.ArchivoMinutas):
    """Mismo archivo inalterable de la minuta (borrador → aprobada, con huella), en su propia carpeta."""

    def __init__(self, ruta: Path | None = None):
        import os
        super().__init__(Path(ruta or os.environ.get("FRI_ARCHIVO_PERSPECTIVAS") or Path.home() / "FRI-local" / "perspectivas"))

    def ultimo_registro(self) -> dict | None:
        eds = [e for e, ok in self.ediciones() if ok]
        if not eds:
            return None
        return json.loads((self.ruta / eds[-1].registro).read_text(encoding="utf-8"))
