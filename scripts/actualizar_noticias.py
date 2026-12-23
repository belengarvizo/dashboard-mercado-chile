"""
Descarga titulares recientes (últimas 48 horas) de fuentes de noticias
económicas chilenas vía RSS y los guarda en la base de datos, evitando
duplicados. Alimenta la sección "Titulares relevantes" del Brief
Premercado. Corre junto a los demás scripts de actualización.

Nota sobre las fuentes: Diario Financiero tiene RSS propio. La Tercera
Pulso y Emol Economía NO tienen un feed RSS propio funcionando hoy (se
verificó: La Tercera marca "rss": null en toda su configuración de
sitio, y el sistema legado de Emol en rss.emol.com está caído), así que
para esas dos se usa una búsqueda de Google Noticias filtrada por sitio
como sustituto real y verificado (no es el feed oficial del medio).

Para La Tercera y Emol se hacen DOS búsquedas de Google Noticias: la de
"economía" (ventana 48h) y una segunda de agenda económica del gobierno
(FILTRO_REFORMA_ECONOMICA, ventana 120h) que rescata notas de reforma
previsional/tributaria, Hacienda, presupuesto y mercado de capitales que
no siempre llevan la palabra "economía" en el título. Las búsquedas
amplias de Google Noticias devuelven mezcladas páginas de etiqueta y
avisos clasificados ("MK4 - La Tercera", "Casa en Venta - Emol
Propiedades"): se filtran en _es_titular_no_editorial. Las notas que
aparecen en ambas búsquedas se deduplican por link y por título.

Yahoo Finance sí tiene RSS propio funcionando (requiere un User-Agent de
navegador o Yahoo devuelve "Too Many Requests"); se agrega como fuente
adicional de mercado internacional en inglés — el resumen diario en la
pestaña Brief Premercado la usa para la sección de panorama global, sin
reemplazar a las fuentes chilenas. Se usa el feed de titulares de
mercado atado al S&P 500 (`?s=^GSPC`), no el feed general de noticias
("news/rssindex"): el general mezcla contenido de finanzas personales
(tarjetas de crédito, seguros, tasas de depósito) que no aporta a un
brief de mercado; el de `^GSPC` trae solo movimientos de acciones,
índices y bonos — verificado en vivo antes de elegirlo.

MarketWatch se evaluó como fuente adicional (candidato: feed
"marketpulse") pero se descartó: aunque el RSS parsea sin error, sus
titulares más recientes tienen más de un año de antigüedad (probado en
vivo, igual que "realtimeheadlines") -- MarketWatch aparentemente
descontinuó la actualización en tiempo real de sus feeds públicos, así
que no sirve para un brief que necesita noticias del día.
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import feedparser
import requests
from models import get_session, Noticia, MetadataActualizacion
from retry_utils import con_reintentos, con_reintentos_db

HORAS_VENTANA = 48

# Ventana más larga para la segunda búsqueda de La Tercera y Emol (ver
# FILTRO_REFORMA_ECONOMICA): las notas de agenda legislativa/regulatoria
# económica avanzan más lento que las de mercado, así que 48h se queda corto.
HORAS_VENTANA_REFORMA = 120

# Segunda búsqueda para La Tercera y Emol, además de la de "economía": agenda
# económica del gobierno que a menudo NO lleva la palabra "economía" en el
# título (proyectos de Hacienda, reforma previsional/tributaria, mercado de
# capitales, presupuesto, aranceles, salario mínimo). Se excluyen a propósito
# "reforma" y "Congreso" a secas -- arrastran todo el beat legislativo de
# seguridad, que no aporta a un brief de mercado. "fiscal" también se dejó
# fuera: Google Noticias lo matchea con "Fiscalía" y colaba notas de crimen;
# "gasto público" cubre el mismo terreno sin ese falso positivo (y "Consejo
# Fiscal Autónomo" igual entra por "Hacienda").
FILTRO_REFORMA_ECONOMICA = (
    '(Hacienda OR presupuesto OR "mercado de capitales" OR "proyecto de ley" '
    'OR previsional OR tributaria OR "Banco Central" OR arancel '
    'OR "salario mínimo" OR "gasto público")'
)


def _url_google_reforma(sitio: str) -> str:
    """Arma la URL de Google Noticias para la segunda búsqueda (agenda
    económica del gobierno) sobre un sitio, con ventana de 5 días."""
    consulta = f"site:{sitio} {FILTRO_REFORMA_ECONOMICA} when:5d"
    return (
        "https://news.google.com/rss/search?q="
        + quote(consulta, safe="")
        + "&hl=es-419&gl=CL&ceid=CL:es-419"
    )


# Cada fuente mapea a una lista de (url, horas_ventana). La Tercera y Emol
# tienen dos búsquedas: la de "economía" (48h) y la de agenda económica del
# gobierno (120h). Las notas repetidas entre ambas se deduplican por link y
# por título antes de guardar.
FUENTES_RSS = {
    "Diario Financiero": [
        ("https://www.df.cl/noticias/site/list/port/rss.xml", HORAS_VENTANA),
    ],
    "La Tercera Pulso": [
        ("https://news.google.com/rss/search?q=site:latercera.com+econom%C3%ADa+when:2d&hl=es-419&gl=CL&ceid=CL:es-419", HORAS_VENTANA),
        (_url_google_reforma("latercera.com"), HORAS_VENTANA_REFORMA),
    ],
    "Emol Economía": [
        ("https://news.google.com/rss/search?q=site:emol.com+econom%C3%ADa+when:2d&hl=es-419&gl=CL&ceid=CL:es-419", HORAS_VENTANA),
        (_url_google_reforma("emol.com"), HORAS_VENTANA_REFORMA),
    ],
    "Yahoo Finance": [
        ("https://finance.yahoo.com/rss/2.0/headline?s=%5EGSPC&region=US&lang=en-US", HORAS_VENTANA),
    ],
}


# --- Cobertura ampliada (2026-12-08, Daily Brief) -----------------------------------------------------------------------
# Fuentes NO críticas: si una falla, se registra y el paso sigue (las cuatro de FUENTES_RSS conservan su comportamiento).
# Canal oficial cuando el medio o la institución publica un RSS vigente (probado en vivo el 08-12-2026); si no existe o está
# desactualizado (WSJ: sus feeds públicos no tienen notas de los últimos 7 días; FMI: 403; BIS: feed sin actualizar), búsqueda
# de Google Noticias filtrada por sitio, el mismo mecanismo ya usado para La Tercera y Emol. En ese canal la «descripción» es
# solo el titular: el Brief lo trata como «solo titular» y limita el comentario.
def _gn(consulta: str, idioma: str = "en") -> str:
    if idioma == "en":
        return "https://news.google.com/rss/search?q=" + quote(consulta, safe="") + "&hl=en-US&gl=US&ceid=US:en"
    return "https://news.google.com/rss/search?q=" + quote(consulta, safe="") + "&hl=es-419&gl=CL&ceid=CL:es-419"


HORAS_VENTANA_INSTITUCIONAL = 168  # comunicados oficiales: una semana
_ECO_EN = "(economy OR markets OR business OR inflation OR \"central bank\" OR tariffs OR geopolitics)"

FUENTES_RSS_AMPLIADAS = {
    # internacionales
    "Reuters": ("internacional", [(_gn(f"site:reuters.com {_ECO_EN} when:2d"), HORAS_VENTANA)]),
    "Associated Press": ("internacional", [(_gn(f"site:apnews.com {_ECO_EN} when:2d"), HORAS_VENTANA)]),
    "Bloomberg": ("internacional", [(_gn("site:bloomberg.com (economy OR markets) when:2d"), HORAS_VENTANA)]),
    "Financial Times": ("internacional", [("https://www.ft.com/world?format=rss", HORAS_VENTANA)]),
    "CNBC": ("internacional", [("https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258", HORAS_VENTANA),
                               ("https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114", HORAS_VENTANA)]),
    "BBC": ("internacional", [("https://feeds.bbci.co.uk/news/business/rss.xml", HORAS_VENTANA)]),
    "The Wall Street Journal": ("internacional", [(_gn("site:wsj.com (economy OR markets OR business) when:2d"), HORAS_VENTANA)]),
    # nacionales
    "BioBioChile": ("nacional", [(_gn("site:biobiochile.cl economía when:2d", "es"), HORAS_VENTANA)]),
    "Cooperativa": ("nacional", [(_gn("site:cooperativa.cl economía when:2d", "es"), HORAS_VENTANA)]),
    # institucionales
    "Banco Central de Chile": ("institucional", [(_gn("site:bcentral.cl when:7d", "es"), HORAS_VENTANA_INSTITUCIONAL)]),
    "CMF": ("institucional", [(_gn("site:cmfchile.cl when:7d", "es"), HORAS_VENTANA_INSTITUCIONAL)]),
    "Ministerio de Hacienda": ("institucional", [(_gn("site:hacienda.cl when:7d", "es"), HORAS_VENTANA_INSTITUCIONAL)]),
    "INE": ("institucional", [(_gn("site:ine.gob.cl when:7d", "es"), HORAS_VENTANA_INSTITUCIONAL)]),
    "DIPRES": ("institucional", [(_gn("site:dipres.gob.cl when:7d", "es"), HORAS_VENTANA_INSTITUCIONAL)]),
    "Congreso Nacional": ("institucional", [(_gn("(site:camara.cl OR site:senado.cl) (proyecto OR ley OR Hacienda) when:7d", "es"),
                                             HORAS_VENTANA_INSTITUCIONAL)]),
    "Reserva Federal": ("institucional", [("https://www.federalreserve.gov/feeds/press_all.xml", HORAS_VENTANA_INSTITUCIONAL)]),
    "Banco Central Europeo": ("institucional", [("https://www.ecb.europa.eu/rss/press.html", HORAS_VENTANA_INSTITUCIONAL)]),
    "Banco de Inglaterra": ("institucional", [("https://www.bankofengland.co.uk/rss/news", HORAS_VENTANA_INSTITUCIONAL)]),
    "FMI": ("institucional", [(_gn("site:imf.org when:7d"), HORAS_VENTANA_INSTITUCIONAL)]),
    "BIS": ("institucional", [(_gn("site:bis.org when:7d"), HORAS_VENTANA_INSTITUCIONAL)]),
    "OCDE": ("institucional", [(_gn("site:oecd.org (economic OR outlook OR economy) when:7d"), HORAS_VENTANA_INSTITUCIONAL)]),
    "Banco Mundial": ("institucional", [(_gn("site:worldbank.org when:7d"), HORAS_VENTANA_INSTITUCIONAL)]),
}
CATEGORIA_FUENTE = {"Diario Financiero": "nacional", "La Tercera Pulso": "nacional", "Emol Economía": "nacional",
                    "Yahoo Finance": "internacional", **{f: c for f, (c, _) in FUENTES_RSS_AMPLIADAS.items()}}
# Canales cuya descripción RSS es solo el titular (Google Noticias): el Brief limita el comentario.
FUENTES_SOLO_TITULAR = {f for f, (_, b) in FUENTES_RSS_AMPLIADAS.items() if all("news.google.com" in u for u, _ in b)} | {
    "La Tercera Pulso", "Emol Economía"}

# Sub-marcas no editoriales (avisos clasificados, guías) que Google Noticias
# mezcla con las notas cuando la búsqueda es amplia. Se detectan por el
# dominio real de la fuente (entry.source.href, que sí trae el sitio de
# destino aunque entry.link sea un redirect opaco de Google) y por el sufijo
# del título.
DOMINIOS_NO_EDITORIALES = (
    "emol.com/propiedades",
    "amarillas.com",
    "latercera.com/propiedades",
)
SUFIJOS_NO_EDITORIALES = (
    " - Emol Propiedades",
    " - La Tercera Propiedades",
    " - amarillas.com",
)
SUFIJOS_MEDIO = (" - La Tercera", " - Emol")


def _es_titular_no_editorial(titulo: str, source_href: str) -> bool:
    """True si el "titular" es en realidad una página de etiqueta/tema o un
    aviso clasificado, no una nota. Google Noticias los devuelve mezclados
    cuando la query es amplia (ej. "MK4 - La Tercera", "audio espacial",
    "Casa en Venta en Temuco - Emol Propiedades")."""
    href = (source_href or "").lower()
    if any(dominio in href for dominio in DOMINIOS_NO_EDITORIALES):
        return True

    base = titulo.strip()
    if any(base.endswith(sufijo) for sufijo in SUFIJOS_NO_EDITORIALES):
        return True
    for sufijo in SUFIJOS_MEDIO:
        if base.endswith(sufijo):
            base = base[: -len(sufijo)].strip()
            break
    # Fragmentos de 3 palabras o menos ("MK4", "Recaudación 7%",
    # "Negociaciones parlamentarias") son páginas de etiqueta.
    if len(base.split()) <= 3:
        return True
    # Un titular de verdad arranca con mayúscula (nombre propio o inicio de
    # oración); "audio espacial", "integración ChatGPT en Sonos" no.
    if base[:1].islower():
        return True
    return False


# Yahoo Finance bloquea con "Too Many Requests" sin un User-Agent de
# navegador (las otras fuentes no lo necesitan).
USER_AGENT_NAVEGADOR = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def limpiar_resumen(html: str, titulo: str) -> str | None:
    """Descripción pública del RSS en texto plano (sin HTML ni entidades), o None si no aporta nada más que el titular
    (Google Noticias repite el título y el medio). Se recorta a 600 caracteres: es un resumen, no el artículo."""
    import html as _h
    import re as _re
    texto = _re.sub(r"\s+", " ", _h.unescape(_re.sub(r"<[^>]+>", " ", html or ""))).replace("\xa0", " ").strip()
    base = _re.sub(r"\W+", "", (titulo or "").lower())
    if not texto or _re.sub(r"\W+", "", texto.lower()).startswith(base[: max(20, len(base) - 5)]) and len(texto) < len(titulo) + 60:
        return None
    return texto[:600]


def descargar_titulares(url: str, horas_ventana: int = HORAS_VENTANA) -> list[dict]:
    """Descarga un feed RSS y devuelve los titulares de las últimas
    `horas_ventana` horas, descartando páginas de etiqueta y avisos
    clasificados (ver _es_titular_no_editorial).

    El fetch va por requests (timeout=15) en vez de feedparser.parse(url, ...)
    directo: feedparser no acepta un parámetro de timeout (se confirmó en su
    firma instalada), así que si el servidor acepta la conexión y no manda
    datos, la llamada queda colgada sin límite -- pasó en producción, con el
    cron completo (que corre este paso primero) quedando "Running" varias
    horas. Con requests, un timeout sí lanza una excepción, así que
    con_reintentos (que solo reacciona a excepciones, no a cuelgues) puede
    reintentar de verdad."""
    respuesta = requests.get(url, headers={"User-Agent": USER_AGENT_NAVEGADOR}, timeout=15)
    respuesta.raise_for_status()
    feed = feedparser.parse(respuesta.content)
    limite = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=horas_ventana)

    resultado = []
    for entrada in feed.entries:
        if not entrada.get("published_parsed") or not entrada.get("link") or not entrada.get("title"):
            continue
        source_href = ""
        if entrada.get("source"):
            source_href = entrada.source.get("href", "") or ""
        if _es_titular_no_editorial(entrada.title, source_href):
            continue
        # feedparser normaliza published_parsed a UTC.
        fecha_publicacion = datetime(*entrada.published_parsed[:6])
        if fecha_publicacion < limite:
            continue
        resultado.append({
            "titulo": entrada.title,
            "link": entrada.link,
            "fecha_publicacion": fecha_publicacion,
            "resumen": limpiar_resumen(entrada.get("summary", ""), entrada.title),
        })

    return resultado


def actualizar_todas_las_noticias():
    session = get_session()

    try:
        fallidas = []
        todas = [(f, b, True) for f, b in FUENTES_RSS.items()] + [(f, b, False) for f, (_, b) in FUENTES_RSS_AMPLIADAS.items()]
        for fuente, busquedas, critica in todas:
            print(f"Descargando titulares de {fuente}...")
            # El fetch del feed RSS es propenso a cortes transitorios de red
            # (ej. Google Noticias resetea la conexión de a ratos).
            #
            # Dedup nivel 1 (dentro de la corrida): una fuente puede tener
            # varias búsquedas (economía + agenda económica del gobierno) y la
            # misma nota puede salir en ambas, con link idéntico o con un link
            # distinto pero el mismo título. Se descarta por cualquiera de los
            # dos antes de tocar la BD.
            titulares = []
            vistos_link = set()
            vistos_titulo = set()
            try:
                lotes = [con_reintentos(descargar_titulares, url, horas) for url, horas in busquedas]
            except Exception as e:  # noqa: BLE001
                if critica:
                    raise
                fallidas.append(f"{fuente}: {type(e).__name__}")
                print(f"  -> {fuente} no disponible ({type(e).__name__}); se continúa con las demás fuentes")
                continue
            for lote in lotes:
                for t in lote:
                    titulo_norm = t["titulo"].strip().lower()
                    if t["link"] in vistos_link or titulo_norm in vistos_titulo:
                        continue
                    vistos_link.add(t["link"])
                    vistos_titulo.add(titulo_norm)
                    titulares.append(t)

            def _guardar_titulares(fuente=fuente, titulares=titulares):
                # Dedup nivel 2 (contra lo ya guardado): por link y por título
                # normalizado, para no reinsertar una nota que ya está bajo
                # esta fuente con otro link.
                links_existentes = {
                    link for (link,) in session.query(Noticia.link).filter_by(fuente=fuente)
                }
                titulos_existentes = {
                    titulo.strip().lower()
                    for (titulo,) in session.query(Noticia.titulo).filter_by(fuente=fuente)
                }

                nuevas = [
                    Noticia(
                        fuente=fuente,
                        titulo=t["titulo"],
                        link=t["link"],
                        fecha_publicacion=t["fecha_publicacion"],
                        fecha_descarga=datetime.now(),
                        resumen=t.get("resumen"),
                    )
                    for t in titulares
                    if t["link"] not in links_existentes
                    and t["titulo"].strip().lower() not in titulos_existentes
                ]

                if nuevas:
                    session.bulk_save_objects(nuevas)
                session.commit()
                return len(nuevas)

            # Se reintenta la lectura de lo ya guardado + la escritura como una
            # sola unidad: es idempotente (compara contra lo ya guardado), así
            # que reintentarla completa ante un corte de conexión es seguro.
            n_nuevas = con_reintentos_db(session, _guardar_titulares)
            print(f"  -> {len(titulares)} titulares únicos en ventana, {n_nuevas} nuevos")

        def _guardar_metadata():
            meta = session.query(MetadataActualizacion).filter_by(fuente="noticias").first()
            if meta:
                meta.ultima_actualizacion = datetime.now()
            else:
                session.add(MetadataActualizacion(fuente="noticias", ultima_actualizacion=datetime.now()))
            session.commit()

        con_reintentos_db(session, _guardar_metadata)
        print("Actualización de noticias completada." + (f" Fuentes no disponibles: {'; '.join(fallidas)}" if fallidas else ""))

    except Exception as e:
        session.rollback()
        print(f"Error actualizando noticias: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    actualizar_todas_las_noticias()
