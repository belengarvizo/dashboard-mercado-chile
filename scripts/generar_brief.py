"""
Genera el resumen diario del Brief Premercado (secciones "Global Overview",
"Financial Highlights", "Political & Geopolitical Events" — con Chile y
Global como subgrupos separados — y "Possible Effects for Chile", en inglés
— es la única pestaña del dashboard que queda en ese idioma) usando Gemini,
a partir de los titulares recientes y los indicadores de mercado del día.
Se corre una vez al día como parte del cron job de Railway — el dashboard
nunca llama a Gemini directamente, solo lee el resultado ya guardado en la
tabla brief_diario.

Requiere la variable de entorno:
  GEMINI_API_KEY -> API key de Google AI Studio para Gemini
"""

import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import pandas as pd
from google import genai
from models import get_session, get_engine, Noticia, BriefDiario, ErrorActualizacion
from market_data import calcular_resumen_mercado, calcular_atribucion_ipsa, VENTANA_ATRIBUCION_IPSA
from retry_utils import ESPERAS_REINTENTO_SEGUNDOS
from scripts.actualizar_noticias import (CATEGORIA_FUENTE, FUENTES_RSS, FUENTES_RSS_AMPLIADAS, FUENTES_SOLO_TITULAR,
                                        HORAS_VENTANA_INSTITUCIONAL)
import daily_brief as db

MODELO_GEMINI = "gemini-3.6-flash"
# Si el modelo principal devuelve 503 "high demand" y agota sus reintentos,
# se prueba una vez con cada uno de estos antes de darse por vencido: la
# demanda de Gemini varía por modelo de un momento a otro (verificado en vivo
# el 2026-09-23: con gemini-3.6-flash y gemini-3.1-flash-lite caídos por alta
# demanda, gemini-3.5-flash sí respondió), y usan la misma API key / tier
# gratis -- sin costo adicional. gemini-2.5-flash NO es una opción: la API
# devuelve 404 "no longer available to new users" para esta key.
MODELOS_GEMINI_FALLBACK = ["gemini-3.5-flash", "gemini-3.1-flash-lite"]

# Un 429 de Gemini son DOS cosas muy distintas, y confundirlas costaba la
# traducción bilingüe varios días al mes (verificado en errores_actualizacion:
# "brief_traduccion / cuota / 429" el 2026-09-29, 09-30 y 10-01, con
# contenido_bilingue vacío en los dos primeros):
#
#   a) el límite POR MINUTO del plan gratuito ("limit: 5" peticiones). El paso
#      del brief hace 2 llamadas (brief + traducción) y cada reintento suma
#      otra, así que se cruza con facilidad. La respuesta trae "Please retry
#      in 40.4s": se despeja sola en menos de un minuto.
#   b) la cuota diaria agotada, que NO se despeja hoy y donde reintentar solo
#      quema tiempo del cron.
#
# La señal que las distingue es justamente esa espera sugerida. Antes el
# código clasificaba las dos como "cuota" y se rendía de inmediato, así que
# tiraba a la basura un brief que habría salido esperando 40 segundos.
PATRON_ESPERA_SUGERIDA = re.compile(r"retry\s+in\s+([0-9]+(?:\.[0-9]+)?)\s*s", re.IGNORECASE)
# Las comillas se aceptan simples o dobles: el SDK a veces imprime el detalle
# como repr de dict de Python ('retryDelay': '30s') y a veces como JSON crudo
# ("retryDelay": "30s").
PATRON_RETRY_DELAY = re.compile(
    r"['\"]?retryDelay['\"]?\s*[:=]\s*['\"]?([0-9]+(?:\.[0-9]+)?)s", re.IGNORECASE
)
# Tope por espera. El paso "brief" tiene un watchdog de pared en
# actualizar_todo.py (LIMITE_SEGUNDOS_POR_FUENTE), así que esperar lo que pida
# la API no puede ser ilimitado: si pide más que esto, se trata como cuota
# agotada y se deja para mañana.
TOPE_ESPERA_SUGERIDA_SEGUNDOS = 75
# Cuántas veces se honra la espera sugerida con un mismo modelo. Dos alcanza
# para el límite por minuto, que se renueva cada 60s.
MAX_ESPERAS_POR_LIMITE_DE_TASA = 2
# Techo DURO al tiempo total dormido en una llamada, sumando todos los modelos.
# Sin esto el peor caso (3 modelos x 2 esperas x 75s) se iría a ~450s y se
# comería el watchdog de pared del paso "brief" en actualizar_todo.py, que es
# justamente la protección contra que el cron se cuelgue. Con el techo, el
# peor caso por llamada queda en 150s de espera; el paso hace 2 llamadas
# (brief + traducción), así que el peor caso del paso es ~300s de espera más
# el trabajo real -- por eso el watchdog de "brief" se subió a 10 minutos.
PRESUPUESTO_TOTAL_ESPERAS_SEGUNDOS = 150

HORAS_VENTANA_TITULARES = 48
# Cupo por FUENTE, no un corte único por fecha sobre todas juntas: con un
# solo corte global, una fuente de mucho volumen (ej. Emol vía Google
# Noticias, ~100 titulares en 48h) desplaza por completo a una de menor
# volumen (ej. Yahoo Finance, ~20) — se verificó en la práctica que esto
# dejaba a Yahoo en cero titulares dentro del prompt real. Con un cupo
# parejo por fuente, cada una llega con al menos algo (o con menos si ese
# día no tiene tanto contenido — no se rellena con más de otra fuente para
# no forzar contenido menos relevante solo por completar un número fijo).
# Cuál de esos titulares termina realmente usado en cada sección del
# resumen lo decide Gemini al redactar según relevancia, no este corte.
TITULARES_POR_FUENTE = 15

PROMPT_TEMPLATE = """You are a financial analyst preparing a morning brief for \
investors in Chile, before the Santiago Stock Exchange opens.

International market indicators (latest available session):
{indicadores}

Recent headlines from Chilean and international financial press (titles may be \
in Spanish — read them in Spanish, but write your summary in English):
{titulares}

Write a summary in English, in Markdown format, with exactly these four sections \
(use these exact titles, as level-2 headings):

## Global Overview
3 to 5 bullet points synthesizing the day's most relevant macro themes (equity \
indices, rates, commodities, growth outlook) based on the indicators and headlines \
above. Use measured, non-sensationalist language.

## Financial Highlights
3 to 5 bullet points on notable COMPANY- and STOCK-specific financial news from \
the headlines above — earnings, M&A, guidance changes, dividends, major individual \
stock moves and why. This is distinct from Global Overview: skip broad macro \
themes here and focus on specific companies/tickers. If the headlines don't have \
enough genuinely notable company-level news, it's fine to include fewer than 3 \
points, or note briefly that there wasn't much company-specific news today —  \
never pad this section with macro content or invented details just to fill it.

## Political & Geopolitical Events
Two separate sub-lists (use these as level-3 headings inside this section):

### Chile
1 to 3 bullet points on Chilean political/policy developments from the headlines \
above (government, congress, regulation, elections) — economic policy only, not \
market data (that belongs in the other sections).

### Global
1 to 3 bullet points on international geopolitical developments from the \
headlines above (conflicts, trade tensions, diplomatic disputes, elections \
abroad) that are relevant to markets.

Keep the two sub-lists clearly separate — don't mix Chilean and international \
items together. If either sub-list has no genuinely relevant headlines that day, \
say so briefly instead of inventing or padding.

## Possible Effects for Chile
How the themes above (from any of the previous sections) could connect to \
copper, the exchange rate (USD/CLP), or the local market (IPSA). Always use \
cautious language ("could", "it's possible that", "eventually") — never \
categorical causal claims or guarantees about future price movements."""

# Prompt de la traducción bilingüe + glosario dinámico para el PDF (paso NO
# crítico, ver generar_traduccion_y_glosario). Toma el brief en inglés YA
# generado y devuelve el mismo Markdown con la traducción al español pegada
# en la misma línea tras el token <<<ES>>>, más una sección "## Glossary" al
# final con solo los términos técnicos que aparecieron ese día.
PROMPT_TRADUCCION_TEMPLATE = """You are turning a finished English financial brief \
into a bilingual English-Spanish document, in the exact style of a Bloomberg \
class study guide.

Here is today's brief (Markdown):

---
{contenido}
---

Produce a NEW Markdown document following these rules EXACTLY:

1. Keep the SAME structure and the SAME Markdown markers as the original: `## ` \
for sections, `### ` for subsections, `- ` for bullets, blank lines between \
blocks. Keep the sections in the same order. Do NOT add, remove, merge, split \
or reorder any bullet or paragraph — one English item maps to exactly one \
output line.

2. For every heading, bullet and paragraph, keep the original English text and \
append its Spanish translation ON THE SAME LINE, separated by the literal token \
`<<<ES>>>` (three '<', the letters ES, three '>'). Examples:
`## Global Overview <<<ES>>> Panorama Global`
`- The IMF projects Chile's GDP to grow 1.9% in 2026, weighed down by a \
slowdown in mining investment. <<<ES>>> El FMI proyecta que el PIB de Chile \
(Producto Interno Bruto) crecerá 1,9% en 2026, presionado a la baja por una \
desaceleración en la inversión minera (mining investment).`

3. In the Spanish text, keep technical / financial / Bloomberg terms in English \
and put their Spanish rendering in parentheses right after, e.g. "spread \
(diferencial)", "guidance (proyección de resultados)", "earnings (resultados \
corporativos)". Use Chilean Spanish conventions: comma as decimal separator \
(1,9%), and keep tickers, proper nouns and figures unchanged.

4. After translating everything, add ONE final section, exactly:
`## Glossary <<<ES>>> Glosario`
Then one bullet per term, listing ONLY the financial / economic / Bloomberg \
terms that ACTUALLY appear in today's brief above (a dynamic glossary, not a \
fixed list). Each line in this EXACT format — three parts separated by ` — ` \
(space, em dash U+2014, space):
`- **Term (full English form)** — término en español — short definition in \
Spanish, max 20 words.`
Example:
`- **GDP (Gross Domestic Product)** — PIB — Valor total de bienes y servicios \
producidos en un país durante un período.`
Do NOT use Markdown table syntax (no `|`). Typically 5 to 15 terms.

Output ONLY the Markdown document, nothing before or after it."""


# Se agrega al prompt SOLO cuando el residual de la atribución multi-factor
# de hoy (ver market_data.calcular_atribucion_ipsa) tiene |z| > 2 — un
# movimiento del IPSA que copper/S&P 500/USDCLP no explican, y que podría
# tener una causa local específica visible en los titulares del día.
INSTRUCCION_RESIDUAL_INUSUAL = """

IMPORTANT — unusual unexplained local move detected: today's IPSA (ECH) return \
has a residual not explained by copper, the S&P 500, or the USD/CLP exchange \
rate — the three global factors that normally drive most of its daily movement \
— with a z-score of {z:+.2f} against the last {ventana} trading days of \
residuals (|z| > 2 is considered unusual). In the "Possible Effects for Chile" \
section, actively look through the headlines above for a Chile-specific news \
item (company-level news, local political event, regulatory decision, etc.) \
that could plausibly explain this unusual local move, and mention it if you \
find a plausible candidate. If nothing in the headlines explains it, say \
explicitly that the cause is unclear from the available headlines — don't \
speculate or invent a cause."""


def construir_prompt(titulares: list[dict], indicadores: list[dict], instruccion_extra: str = "") -> str:
    lineas_indicadores = []
    for ind in indicadores:
        if ind["resultado"] is None:
            continue
        valor, cambio_pct, _fecha, cambio_absoluto = ind["resultado"]
        unidad = f" {ind['unidad']}" if ind["unidad"] else ""
        # Si el indicador ya es una tasa/porcentaje, el cambio se reporta en
        # puntos porcentuales (ver market_data.calcular_cambio_reciente) para
        # que Gemini no reciba, ej., "-18,8%" cuando en realidad la tasa bajó
        # 0,82 puntos porcentuales.
        if ind["unidad"] == "%":
            texto_cambio = f"{cambio_absoluto:+.2f} pp vs. sesión anterior"
        else:
            texto_cambio = f"{cambio_pct:+.2f}% vs. sesión anterior"
        lineas_indicadores.append(f"- {ind['etiqueta']}: {valor:,.2f}{unidad} ({texto_cambio})")

    lineas_titulares = [f"- [{t['fuente']}] {t['titulo']}" for t in titulares]

    prompt = PROMPT_TEMPLATE.format(
        indicadores="\n".join(lineas_indicadores) if lineas_indicadores else "(sin datos disponibles)",
        titulares="\n".join(lineas_titulares) if lineas_titulares else "(sin titulares disponibles)",
    )
    return prompt + instruccion_extra


def obtener_titulares_recientes(session) -> list[dict]:
    """Trae los titulares recientes para el prompt, con un cupo parejo por
    fuente (TITULARES_POR_FUENTE) en vez de un solo corte por fecha sobre
    todas juntas — así ninguna fuente de bajo volumen (ej. Yahoo Finance)
    queda invisible para Gemini solo porque otra tiene mucho más volumen
    ese día. Qué titulares terminan efectivamente reflejados en cada
    sección del resumen lo decide Gemini por relevancia al redactar, no
    esta selección — si una fuente no trae nada útil ese día, el prompt
    simplemente le deja usar otra en su lugar."""
    limite = datetime.now() - timedelta(hours=HORAS_VENTANA_TITULARES)

    noticias = []
    for fuente in FUENTES_RSS:
        noticias.extend(
            session.query(Noticia)
            .filter(Noticia.fecha_publicacion >= limite, Noticia.fuente == fuente)
            .order_by(Noticia.fecha_publicacion.desc())
            .limit(TITULARES_POR_FUENTE)
            .all()
        )

    noticias.sort(key=lambda n: n.fecha_publicacion, reverse=True)
    return [{"fuente": n.fuente, "titulo": n.titulo} for n in noticias]


class BriefBloqueadoError(RuntimeError):
    """Gemini devolvió una respuesta sin texto utilizable (safety filter,
    recitation, etc.). Reintentar el mismo prompt no sirve."""


# FRI no usa herramientas ni llamadas a funciones: la llamada automática (AFC) del SDK se desactiva explícitamente (evita el
# aviso «Direct use of automatic function calling…» y cualquier invocación implícita). El modelo y los demás parámetros no cambian.
try:
    from google.genai import types as _tipos_genai
    _CONFIG_GENERACION = _tipos_genai.GenerateContentConfig(
        automatic_function_calling=_tipos_genai.AutomaticFunctionCallingConfig(disable=True))
    # Para respuestas que FRI lee como JSON (informe semanal): el modelo queda obligado a devolver JSON válido. Incidente del
    # 23-12-2026: la redacción semanal llegó y no se pudo leer (JSONDecodeError).
    _CONFIG_JSON = _tipos_genai.GenerateContentConfig(
        automatic_function_calling=_tipos_genai.AutomaticFunctionCallingConfig(disable=True),
        response_mime_type="application/json")
except Exception:  # noqa: BLE001 -- SDK sin esa opción: se llama como antes
    _CONFIG_GENERACION = _CONFIG_JSON = None

_CAUSA_HTTP = {
    400: "solicitud rechazada (400): si la respuesta es una página HTML de Google, la solicitud HTTP llegó mal formada; la causa más "
         "común es la clave con espacios, saltos de línea o comillas",
    401: "credencial no válida (401)", 403: "credencial sin permiso para este modelo o proyecto (403)",
    404: "modelo no encontrado para esta clave (404)", 429: "límite de solicitudes o cuota (429)",
}


def diagnostico_error_gemini(exc: Exception) -> str:
    """Texto de diagnóstico SIN datos sensibles: tipo, código HTTP, estado y causa probable. Nunca incluye la clave ni la URL, y
    no copia cuerpos HTML."""
    codigo = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    estado = getattr(exc, "status", None)
    mensaje = str(getattr(exc, "message", None) or exc or "")
    if "<html" in mensaje.lower():
        titulo = re.search(r"<title>(.*?)</title>", mensaje, re.I | re.S)
        mensaje = f"página HTML «{titulo.group(1).strip() if titulo else 'sin título'}»"
    mensaje = re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[OCULTO]", mensaje)
    mensaje = re.sub(r"(?i)((?:key|token|api_key|apikey)=)[^&\s'\"]+", r"\1[OCULTO]", mensaje)[:200]
    causa = _CAUSA_HTTP.get(codigo, "")
    return f"{type(exc).__name__}" + (f" HTTP {codigo}" if codigo else "") + (f" {estado}" if estado else "") +         (f" · {mensaje}" if mensaje else "") + (f" · causa probable: {causa}" if causa else "")


def _clasificar_error_gemini(exc: Exception) -> str:
    """Clasifica un fallo de la llamada a Gemini en una categoría accionable:
    "cuota" | "transitorio" | "bloqueo" | "otro". Ver ErrorActualizacion."""
    if isinstance(exc, BriefBloqueadoError):
        return "bloqueo"

    codigo = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    texto = str(exc).lower()

    if codigo == 429 or any(k in texto for k in ("resource_exhausted", "quota", "rate limit", "too many requests")):
        return "cuota"
    if type(exc).__name__ in ("ReadError", "ConnectError", "RemoteProtocolError", "ReadTimeout", "ConnectTimeout", "WriteError"):
        return "transitorio"            # cortes de red de httpx: se reintentan como los 5xx
    if codigo in (400, 401, 403, 404):
        return {400: "solicitud_invalida", 401: "credencial", 403: "credencial", 404: "modelo"}[codigo]
    if codigo in (500, 502, 503, 504) or any(
        k in texto for k in ("timeout", "timed out", "deadline", "unavailable", "503", "502", "504", "internal error")
    ):
        return "transitorio"
    if any(k in texto for k in ("safety", "blocked", "block_reason", "recitation", "prohibited")):
        return "bloqueo"
    return "otro"


def _espera_sugerida_por_gemini(exc: Exception) -> float | None:
    """Segundos que la propia API pide esperar antes de reintentar, o None.

    Es lo que separa el límite por minuto (recuperable esperando un poco) de
    la cuota diaria agotada (no se despeja hoy): solo el primero viene con una
    espera sugerida. Se busca tanto en el texto ("Please retry in 40.4s") como
    en el RetryInfo estructurado ("retryDelay: '40s'"), porque el formato
    depende de la versión del SDK.

    Devuelve None si no hay espera sugerida o si supera
    TOPE_ESPERA_SUGERIDA_SEGUNDOS — en ambos casos conviene rendirse y dejarlo
    para mañana en vez de comerse el watchdog del paso.
    """
    texto = str(exc)
    detalles = getattr(exc, "details", None)
    if detalles is not None:
        texto = f"{texto} {detalles}"

    for patron in (PATRON_RETRY_DELAY, PATRON_ESPERA_SUGERIDA):
        encontrado = patron.search(texto)
        if not encontrado:
            continue
        try:
            segundos = float(encontrado.group(1))
        except (TypeError, ValueError):
            continue
        if 0 < segundos <= TOPE_ESPERA_SUGERIDA_SEGUNDOS:
            return segundos
        return None
    return None


def _registrar_error_actualizacion(fuente: str, categoria: str, tipo: str, mensaje: str) -> None:
    """Best-effort: deja el detalle del error en la tabla errores_actualizacion
    para poder diagnosticar sin el log de Railway. Usa su propia sesión (la
    del paso puede estar en rollback) y NUNCA propaga: si esto falla, no debe
    tapar el error real."""
    try:
        s = get_session()
        try:
            s.add(ErrorActualizacion(
                fuente=fuente,
                ocurrido_en=datetime.now(),
                categoria=categoria,
                tipo_excepcion=tipo,
                mensaje=(mensaje or "")[:4000],
            ))
            s.commit()
        finally:
            s.close()
        print(f"  [errores_actualizacion] {fuente}: {categoria} / {tipo}")
    except Exception as e:
        print(f"  (no se pudo registrar el error en errores_actualizacion: {e})")


def _texto_de_respuesta_gemini(respuesta) -> str:
    """Extrae el texto de la respuesta de Gemini; si viene vacía o bloqueada,
    lanza BriefBloqueadoError con el motivo (no se reintenta el mismo prompt)."""
    texto = getattr(respuesta, "text", None)
    if texto and texto.strip():
        return texto

    motivo = "respuesta sin texto"
    try:
        candidatos = getattr(respuesta, "candidates", None) or []
        if candidatos:
            fr = getattr(candidatos[0], "finish_reason", None)
            motivo = f"finish_reason={getattr(fr, 'name', fr)}"
        feedback = getattr(respuesta, "prompt_feedback", None)
        if feedback is not None and getattr(feedback, "block_reason", None):
            motivo = f"block_reason={getattr(feedback.block_reason, 'name', feedback.block_reason)}"
    except Exception:
        pass
    raise BriefBloqueadoError(f"Gemini no devolvió texto ({motivo})")


def _generar_contenido_brief(cliente, prompt: str, config=None, info: dict | None = None, con_respaldo: bool = True,
                             esperas: tuple | None = None) -> str:
    """Llama a Gemini, con tres tratamientos distintos según el tipo de fallo:

    - TRANSITORIO (timeout / 5xx): reintenta con backoff, solo contra el
      modelo principal. Si los agota, pasa al próximo modelo.
    - LÍMITE POR MINUTO (429 CON espera sugerida): duerme exactamente lo que
      pide la API y reintenta con el MISMO modelo, sin gastar un reintento
      transitorio. Hasta MAX_ESPERAS_POR_LIMITE_DE_TASA veces por modelo y
      dentro de PRESUPUESTO_TOTAL_ESPERAS_SEGUNDOS en total. Si el modelo
      sigue limitado, pasa al próximo: el cupo es por modelo, lo dice el
      propio error ("limit: 5, model: gemini-3.6-flash").
    - CUOTA DIARIA (429 SIN espera sugerida) y respuesta BLOQUEADA: se
      relanzan de inmediato. No se despejan hoy ni cambiando de modelo, y
      reintentar solo quema tiempo del watchdog del cron.

    La distinción entre los dos tipos de 429 es la que faltaba: antes los dos
    caían en "cuota" y se abandonaba al instante, así que se perdía la
    traducción bilingüe los días en que el paso cruzaba el límite por minuto.
    `config`: configuración de la llamada (por defecto _CONFIG_GENERACION). `info`: si se entrega, recibe el modelo que respondió
    y su finish_reason (p. ej., MAX_TOKENS indica una respuesta cortada). `con_respaldo=False`: solo el modelo principal (el
    informe semanal prefiere fallar y reintentarse más tarde antes que recibir un texto de un modelo más liviano; 23-12-2026).
    `esperas`: segundos entre reintentos transitorios del modelo principal (por defecto ESPERAS_REINTENTO_SEGUNDOS).
    """
    ultimo_error = None
    segundos_dormidos = 0.0  # presupuesto compartido por todos los modelos
    for i, modelo in enumerate([MODELO_GEMINI] + (MODELOS_GEMINI_FALLBACK if con_respaldo else [])):
        es_principal = i == 0
        reintentos = (ESPERAS_REINTENTO_SEGUNDOS if esperas is None else esperas) if es_principal else ()
        if not es_principal:
            print(f"  Probando con el modelo de respaldo '{modelo}'...")
        intento = 0
        esperas_por_tasa = 0
        while True:
            try:
                respuesta = cliente.models.generate_content(model=modelo, contents=prompt, config=config or _CONFIG_GENERACION)
                if info is not None:
                    candidatos = getattr(respuesta, "candidates", None) or []
                    fr = getattr(candidatos[0], "finish_reason", None) if candidatos else None
                    info.update(modelo=modelo, finish_reason=str(getattr(fr, "name", fr)))
                if not es_principal:
                    print(f"  Gemini respondió con el modelo de respaldo '{modelo}'.")
                return _texto_de_respuesta_gemini(respuesta)
            except BriefBloqueadoError:
                raise  # el prompt no va a pasar por reintentar, con ningún modelo
            except Exception as e:
                ultimo_error = e
                categoria = _clasificar_error_gemini(e)

                if categoria == "cuota":
                    espera_sugerida = _espera_sugerida_por_gemini(e)
                    if espera_sugerida is None:
                        # Sin espera sugerida: es la cuota diaria, no el límite
                        # por minuto. No se despeja hoy ni cambiando de modelo.
                        raise
                    hay_presupuesto = (
                        segundos_dormidos + espera_sugerida <= PRESUPUESTO_TOTAL_ESPERAS_SEGUNDOS
                    )
                    if esperas_por_tasa < MAX_ESPERAS_POR_LIMITE_DE_TASA and hay_presupuesto:
                        esperas_por_tasa += 1
                        segundos_dormidos += espera_sugerida
                        print(f"  Gemini ({modelo}) pegó contra el límite por minuto; la API pide "
                              f"{espera_sugerida:.0f}s — esperando "
                              f"({esperas_por_tasa}/{MAX_ESPERAS_POR_LIMITE_DE_TASA}, "
                              f"{segundos_dormidos:.0f}s de {PRESUPUESTO_TOTAL_ESPERAS_SEGUNDOS}s "
                              f"del presupuesto)...")
                        time.sleep(espera_sugerida + 1)  # +1s de margen sobre lo pedido
                        continue  # mismo modelo, sin gastar un reintento transitorio
                    if not hay_presupuesto:
                        print(f"  Gemini ({modelo}) limitado por tasa, pero ya se agotó el "
                              f"presupuesto de espera ({PRESUPUESTO_TOTAL_ESPERAS_SEGUNDOS}s); "
                              f"no se espera más para no comerse el watchdog del paso.")
                        raise
                    # Agotadas las esperas de este modelo. El límite por minuto
                    # es POR MODELO (el propio error lo dice: "limit: 5,
                    # model: gemini-3.6-flash"), así que el siguiente arranca
                    # con su propio cupo en vez de darnos por vencidos.
                    print(f"  Gemini ({modelo}) sigue limitado por tasa tras "
                          f"{esperas_por_tasa} esperas; paso al próximo modelo.")
                    break

                if categoria != "transitorio":
                    raise  # no es demanda/timeout/tasa: otro modelo tampoco lo arregla

                if intento < len(reintentos):
                    espera = reintentos[intento]
                    print(f"  Gemini ({modelo}) falló transitoriamente ({type(e).__name__}: {e}) — "
                          f"reintento {intento + 1}/{len(reintentos)} en {espera}s...")
                    time.sleep(espera)
                    intento += 1
                    continue
                print(f"  Gemini ({modelo}) falló transitoriamente ({type(e).__name__}: {e}).")
                break  # se agotaron los reintentos: pasa al próximo modelo (si queda)
    raise ultimo_error  # se agotaron el modelo principal y todos los de respaldo


def generar_traduccion_y_glosario(cliente, contenido_en: str) -> str:
    """Devuelve el brief en inglés YA generado, con la traducción al español
    intercalada línea por línea (token <<<ES>>>) y una sección "## Glossary"
    dinámica al final. Reutiliza _generar_contenido_brief (mismo retry y misma
    clasificación de errores que el brief). Paso NO crítico: quien lo llama
    debe atrapar la excepción y seguir -- el PDF sabe caer al inglés solo."""
    prompt = PROMPT_TRADUCCION_TEMPLATE.format(contenido=contenido_en)
    return _generar_contenido_brief(cliente, prompt)



# ============================================================================ FRI Daily Brief (2026-12-08)
# Reemplaza el CONTENIDO del paso «brief» (mismas dos llamadas a Gemini, mismos reintentos y registro de errores). Las
# funciones y prompts anteriores se conservan arriba sin cambios (ediciones antiguas y trazabilidad).
TITULARES_POR_FUENTE_DAILY = 8


def obtener_titulares_daily(session) -> list[dict]:
    """Cupo parejo por fuente sobre TODAS las fuentes (originales y ampliadas), cada una con su ventana; con enlace, fecha y
    descripción. Sin la columna `resumen` (migración pendiente) la consulta falla: ver agregar_columna_resumen_noticias.py."""
    ahora = datetime.now()
    fuentes = [(f, HORAS_VENTANA_TITULARES) for f in FUENTES_RSS] + [
        (f, HORAS_VENTANA_INSTITUCIONAL if cat == "institucional" else HORAS_VENTANA_TITULARES)
        for f, (cat, _) in FUENTES_RSS_AMPLIADAS.items()]
    filas = []
    for fuente, horas in fuentes:
        filas.extend(session.query(Noticia).filter(Noticia.fecha_publicacion >= ahora - timedelta(hours=horas), Noticia.fuente == fuente)
                     .order_by(Noticia.fecha_publicacion.desc()).limit(TITULARES_POR_FUENTE_DAILY).all())
    filas.sort(key=lambda n: n.fecha_publicacion, reverse=True)
    return [{"fuente": n.fuente, "titulo": n.titulo, "link": n.link, "fecha_publicacion": n.fecha_publicacion,
             "resumen": getattr(n, "resumen", None), "solo_titular": n.fuente in FUENTES_SOLO_TITULAR,
             "categoria": CATEGORIA_FUENTE.get(n.fuente, "nacional")} for n in filas]


def texto_indicadores(indicadores: list[dict]) -> str:
    lineas = []
    for ind in indicadores:
        if ind["resultado"] is None:
            continue
        valor, cambio_pct, fecha, cambio_abs = ind["resultado"]
        unidad = f" {ind['unidad']}" if ind["unidad"] else ""
        cambio = f"{cambio_abs:+.2f} pp" if ind["unidad"] == "%" else f"{cambio_pct:+.2f}%"
        lineas.append(f"- {ind['etiqueta']}: {valor:,.2f}{unidad} ({cambio} vs. sesión anterior; dato al {fecha})")
    return "\n".join(lineas)


def texto_institucional() -> str:
    """Publicaciones del registro institucional de los últimos 10 días (p. ej., informe semanal de Cochilco)."""
    try:
        import referencias_institucionales as ri
        recientes = [d for d in ri.documentos() if (date.today() - d.fecha_publicacion).days <= 10]
    except Exception as e:  # noqa: BLE001
        print(f"Registro institucional no disponible ({e}); el Brief sigue sin él.")
        return ""
    lineas = []
    for d in recientes:
        cif = "; ".join(f"{c.variable} {c.horizonte}: {c.valor:g} {c.unidad}" for c in d.cifras[:6])
        lineas.append(f"- {ri.cita(d)}. {cif}")
    return "\n".join(lineas)


def _horas(titulares: list[dict]) -> tuple[str, str | None]:
    """(hora de generación, hora del titular más reciente), en hora de Santiago. Los titulares vienen en UTC (feedparser)."""
    from zoneinfo import ZoneInfo
    stgo = ZoneInfo("America/Santiago")
    ahora = datetime.now(stgo).isoformat(timespec="minutes")
    fechas = [pd.Timestamp(t["fecha_publicacion"]) for t in titulares if t.get("fecha_publicacion") is not None]
    corte = max(fechas).tz_localize("UTC").tz_convert(stgo).isoformat(timespec="minutes") if fechas else None
    return ahora, corte


def generar_daily_brief(cliente, session, indicadores: list[dict]) -> tuple[str, str]:
    """(markdown para la web, documento JSON para el PDF). Llamada 1 crítica; llamada 2 (inglés) no crítica."""
    titulares = db.numerar(obtener_titulares_daily(session))
    ind_txt = texto_indicadores(indicadores)
    try:
        inst = texto_institucional()
        respuesta = _generar_contenido_brief(cliente, db.prompt_es(titulares, ind_txt, inst))
    except Exception as e:  # noqa: BLE001 -- respaldo: titulares reales sin análisis, declarado; el error queda registrado
        categoria = _clasificar_error_gemini(e)
        _registrar_error_actualizacion("brief", categoria, type(e).__name__, diagnostico_error_gemini(e))
        print(f"Gemini no disponible ({categoria}: {diagnostico_error_gemini(e)}); el Daily Brief sale con titulares y descripciones, sin análisis.")
        noticias = db.sin_redaccion(titulares)
        doc = db.documento(noticias, date.today().isoformat(), [], [f"sin redacción con IA ({categoria})"], "sin IA", *_horas(titulares))
        return db.a_markdown(doc), json.dumps(doc, ensure_ascii=False, default=str)
    noticias, descartes = db.validar_es(db.leer_json(respuesta), titulares, ind_txt, inst)
    noticias, descartes_revision = db.revisar(noticias, titulares)       # tema, afirmaciones sensibles y agrupaciones
    descartes += descartes_revision
    if not noticias:
        raise BriefBloqueadoError(f"ninguna noticia superó la validación ({len(descartes)} descartadas)")
    obs = []
    try:
        obs = db.validar_en(db.leer_json(_generar_contenido_brief(cliente, db.prompt_en(noticias))), noticias)
    except Exception as e:  # noqa: BLE001  -- el inglés no es crítico: se declara su ausencia
        categoria = _clasificar_error_gemini(e)
        _registrar_error_actualizacion("brief_traduccion", categoria, type(e).__name__, diagnostico_error_gemini(e))
        for n in noticias:
            n.nota_en = "English version not available today."
        obs = [f"traducción no generada ({categoria})"]
    doc = db.documento(noticias, date.today().isoformat(), descartes, obs, MODELO_GEMINI, *_horas(titulares))
    if descartes:
        print(f"Daily Brief: {len(descartes)} noticias descartadas por validación: {[x['motivo'] for x in descartes[:5]]}")
    return db.a_markdown(doc), json.dumps(doc, ensure_ascii=False, default=str)


def generar_brief_diario():
    session = get_session()

    try:
        api_key = os.environ["GEMINI_API_KEY"]

        engine = get_engine()
        # Sin ORDER BY en el SQL: con estas tablas ya grandes (precios_acciones
        # ronda las 200k filas), Postgres derramaba el sort a disco y esto
        # tardaba mas de un minuto (medido en produccion) -- se ordena en
        # pandas despues de traer los datos, ~20x mas rapido. Mismo fix que
        # app/dashboard.py (cargar_precios_acciones/cargar_series_macro).
        import politica_fuentes as pf   # M-Y1: sin autorización, el resumen no usa datos de Yahoo
        df_macro = pf.filtrar_series_macro(
            pd.read_sql("SELECT nombre, fecha, valor FROM series_macro", engine).sort_values("fecha"))
        if pf.yahoo_autorizado():
            df_acciones = pd.read_sql(
                "SELECT ticker, fecha, precio_cierre, volumen FROM precios_acciones", engine
            ).sort_values("fecha")
        else:
            df_acciones = pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])
        indicadores = calcular_resumen_mercado(df_macro, df_acciones)

        # Si el residual de HOY de la atribución multi-factor del IPSA (ver
        # market_data.calcular_atribucion_ipsa) es inusual (|z| > 2), se le
        # pide a Gemini que busque una causa local específica en los
        # titulares — un solo intento con try/except: si la atribución falla
        # por lo que sea (historia insuficiente, etc.), el brief se genera
        # igual sin esa instrucción extra, en vez de no generarse.
        instruccion_extra = ""
        try:
            df_atribucion = calcular_atribucion_ipsa(df_acciones, df_macro)
            if not df_atribucion.empty:
                z_residual_hoy = df_atribucion["z_residual"].iloc[-1]
                if pd.notna(z_residual_hoy) and abs(z_residual_hoy) > 2:
                    instruccion_extra = INSTRUCCION_RESIDUAL_INUSUAL.format(
                        z=z_residual_hoy, ventana=VENTANA_ATRIBUCION_IPSA,
                    )
        except Exception as e:
            print(f"No se pudo calcular la atribución del IPSA para el prompt (se sigue sin ella): {e}")

        # Daily Brief: la atribución del IPSA (instruccion_extra) se conserva como contexto del indicador, no como sección.
        del instruccion_extra
        print(f"Llamando a Gemini ({MODELO_GEMINI}) para el FRI Daily Brief...")
        cliente = genai.Client(api_key=api_key)
        try:
            contenido, documento_json = generar_daily_brief(cliente, session, indicadores)
        except Exception as e:
            print(f"Daily Brief NO generado hoy ({_clasificar_error_gemini(e)}: {type(e).__name__}: {e}).")
            raise

        hoy = date.today()
        existente = session.query(BriefDiario).filter_by(fecha=hoy).first()
        if existente:
            existente.contenido = contenido
            existente.contenido_bilingue = documento_json
            existente.generado_en = datetime.now()
        else:
            session.add(BriefDiario(fecha=hoy, contenido=contenido, contenido_bilingue=documento_json, generado_en=datetime.now()))
        session.commit()
        print("FRI Daily Brief generado y guardado.")

    except Exception as e:
        session.rollback()
        # Deja el detalle en la BD para diagnosticar sin el log de Railway.
        _registrar_error_actualizacion("brief", _clasificar_error_gemini(e), type(e).__name__, diagnostico_error_gemini(e))
        print(f"Error generando el brief diario: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    generar_brief_diario()
