"""Interfaz FRI sobre el dashboard existente (etapas F0 y F1).

EL INTERRUPTOR
    FRI_INTERFAZ (variable de entorno). Por defecto «clasica»: el dashboard se ve y funciona exactamente como antes.
    Con FRI_INTERFAZ=fri se usa esta interfaz; en ese modo, ?ui=clasica en la URL permite volver a la clásica (y ?ui=fri
    regresar). Con «clasica» configurado, ?ui=fri NO activa FRI: producción no cambia hasta que se decida.
    La interfaz FRI requiere el tema oscuro de Streamlit (STREAMLIT_THEME_BASE=dark, por ejemplo).

CÓMO REUTILIZA LOS MOTORES
    navegar() dibuja el menú lateral, la barra superior, la cabecera y las pestañas, y devuelve el NOMBRE de la sección
    clásica que corresponde (p. ej. «Renta Fija»). app/dashboard.py usa ese nombre como su `_seccion` de siempre, así
    que ejecuta el mismo bloque de código, con las mismas funciones y consultas. Esta interfaz no calcula nada ni
    duplica motores. Si la pestaña elegida no tiene todavía una sección existente, devuelve None y muestra qué falta.

DATOS
    Esta interfaz no contiene datos. Solo rotula la base local sintética cuando el lanzador de desarrollo
    (app/fri_local.py) define FRI_DATOS_LOCALES_SINTETICOS=1."""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import reloj  # H3-D2: reloj centralizado (America/Santiago)

from fri import componentes as c
from fri.estilos import CSS, T

SANTIAGO = ZoneInfo("America/Santiago")
MODOS = ("clasica", "fri")

# (clave, nombre en el menú, icono)
SECCIONES_FRI = [
    ("inicio", "Inicio", "inicio"), ("macro", "Macroeconomía", "macro"), ("mercados", "Mercados", "mercados"),
    ("riesgo", "Riesgo y derivados", "riesgo"), ("investigacion", "Investigación", "investigacion"), ("informes", "Informes", "informes"),
]
ENCABEZADOS = {
    "macro": ("Macroeconomía", "Panorama económico de Chile y su entorno relevante", "macro"),
    "mercados": ("Mercados", "Evolución de los principales mercados financieros y condiciones de inversión.", "barras"),
    "riesgo": ("Riesgo y derivados", "Medición, análisis y gestión de riesgos, diversificación y valorización de derivados.", "riesgo"),
    "investigacion": ("Investigación", "Biblioteca financiera, conexiones de conocimiento y observatorio regulatorio", "investigacion"),
    "informes": ("Informes", "Análisis semanal, perspectivas de mercados y archivo de informes.", "informes"),
    "graficos": ("Explorar gráficos", "Explorador original de series económicas y financieras.", "buscar"),
}
# Página sin entrada en el menú: se abre con el botón «Explorar gráficos» de la barra superior.
SECCION_GRAFICOS = "graficos"
# Pestañas de cada sección (estructura aprobada) -> secciones clásicas que se ejecutan en ellas (None: aún no hay).
PESTANAS: dict[str, list[tuple[str, list[str] | None]]] = {
    "macro": [
        ("Panorama general", ["Indicadores macro"]), ("Actividad", None), ("Inflación", None), ("Mercado laboral", None),
        ("Política monetaria", None), ("Sector externo", None), ("Condiciones financieras", None),
    ],
    "mercados": [
        ("Panorama general", None),
        ("Renta variable", ["Renta Variable y ETFs", "Acciones IPSA", "Atribución IPSA", "Acciones Dow Jones", "Benchmark"]),
        ("Renta fija", ["Renta Fija"]), ("Divisas", ["FX y Carry Trade"]), ("Materias primas", ["Commodities"]),
    ],
    "riesgo": [
        ("Panorama general", None), ("Análisis de riesgo", ["Riesgo"]), ("Correlaciones y diversificación", None), ("Derivados", ["Derivados"]),
    ],
    "investigacion": [("Investigador", None), ("Regulación financiera", None), ("Investigaciones guardadas", None)],
    "informes": [("Informe semanal", None), ("Archivo de informes", None), ("Informes especializados", None)],
}
# Pestañas con panorama propio de FRI (F2): se dibujan con los datos y motores existentes (fri/panoramas.py).
PANORAMAS = {("macro", "Panorama general"): "macro", ("mercados", "Panorama general"): "mercados",
             ("riesgo", "Panorama general"): "riesgo", ("riesgo", "Correlaciones y diversificación"): "correlaciones",
             # Entrega 1: subpestañas de Macroeconomía (fri/macro.py)
             **{("macro", t): "macro_detalle" for t in ("Actividad", "Inflación", "Mercado laboral", "Política monetaria",
                                                        "Sector externo", "Condiciones financieras")},
             # F3: Informes (fri/informes.py)
             # Entrega 2: Investigación (fri/investigacion.py)
             **{("investigacion", t): "investigacion" for t in ("Investigador", "Regulación financiera", "Investigaciones guardadas")},
             ("informes", "Informe semanal"): "informe_semanal", ("informes", "Archivo de informes"): "archivo",
             ("informes", "Informes especializados"): "especializados"}
# Rótulos FRI para las secciones clásicas dentro de una pestaña con varias.
ROTULOS = {"Renta Variable y ETFs": "ETF y mercados", "Acciones IPSA": "Acciones IPSA", "Atribución IPSA": "Atribución IPSA",
           "Acciones Dow Jones": "Acciones Dow Jones", "Benchmark": "Comparación internacional"}
# Análisis originales que no son secciones principales de FRI (la especificación los deja fuera del menú) y se abren a
# pedido dentro de la pestaña que les corresponde: (interruptor, sección clásica que ejecuta el dashboard).
ORIGINALES = {
    ("macro", "Actividad"): ("Abrir el modelo de recesión de EE. UU. (análisis original)", "Modelo de Recesión EEUU"),
    ("riesgo", "Correlaciones y diversificación"): ("Abrir el Laboratorio Financiero completo (original): CAPM, alfa de Jensen, "
                                                    "restricciones sectoriales, Nelson-Siegel y exportaciones", "Laboratorio Financiero"),
    ("informes", "Informes especializados"): ("Abrir el Brief Premercado diario (informe automático original, con su PDF)", "Brief Premercado"),
}
# Secciones disponibles SOLO en la interfaz clásica: ninguna.
SOLO_INTERFAZ_CLASICA: tuple[str, ...] = ()
# Qué falta en cada pestaña sin sección existente (se muestra en pantalla; nunca se reemplaza con datos inventados).
PENDIENTES = {
}


# ---------------------------------------------------------------------------
# Interruptor
# ---------------------------------------------------------------------------
def modo_configurado() -> str:
    """El modo de la variable de entorno FRI_INTERFAZ; cualquier valor desconocido es «clasica»."""
    modo = os.environ.get("FRI_INTERFAZ", "clasica").strip().lower()
    return modo if modo in MODOS else "clasica"


def modo_activo(query_params) -> bool:
    """True si esta carga usa la interfaz FRI. Solo es posible con FRI_INTERFAZ=fri; ?ui=clasica vuelve a la clásica."""
    return modo_configurado() == "fri" and str(query_params.get("ui", "fri")).lower() != "clasica"


def secciones_cubiertas() -> set[str]:
    return ({s for pestañas in PESTANAS.values() for _, secciones in pestañas for s in (secciones or [])}
            | {s for _, s in ORIGINALES.values()})


def _slug(nombre: str) -> str:
    """«Correlaciones y diversificación» → «correlaciones»: primera palabra sin tildes, para enlaces ?s=…&p=…"""
    import unicodedata
    return unicodedata.normalize("NFKD", nombre.split()[0].lower()).encode("ascii", "ignore").decode()


def pestana_inicial(seccion: str, pedida: str) -> str:
    """La pestaña que pide el enlace (?p=…), o la primera. Un valor desconocido no hace nada."""
    nombres = [n for n, _ in PESTANAS[seccion]]
    return next((n for n in nombres if _slug(n) == pedida), nombres[0])


# ---------------------------------------------------------------------------
# Piezas comunes
# ---------------------------------------------------------------------------
def _fecha_larga(d) -> str:
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    return f"{dias[d.weekday()].capitalize()}, {d.day} de {meses[d.month - 1]} de {d.year}"


def proxima_publicacion(ahora: datetime) -> datetime:
    """El próximo domingo a las 10:00 de Santiago (si hoy es domingo antes de las 10:00, hoy)."""
    objetivo = ahora.replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=(6 - ahora.weekday()) % 7)
    return objetivo if objetivo > ahora else objetivo + timedelta(days=7)


# Móvil (< 768 px): los enlaces del menú recargan la página (?s=…) y Streamlit recuerda en el navegador que el menú
# quedó abierto, así que reaparecía tapando la sección elegida. Al cargar cada página, si el menú aparece abierto en
# una pantalla angosta, se cierra una vez con el propio botón de Streamlit. Texto fijo (sin datos del usuario); en
# escritorio no hace nada. Se ejecuta una sola vez por carga de página.
MENU_MOVIL_JS = """<script>
(function () {
  if (window.__friMenuMovil || window.innerWidth >= 768) return;
  window.__friMenuMovil = true;
  var intentos = 0, t = setInterval(function () {
    if (document.querySelector('[data-testid="stExpandSidebarButton"]')) { clearInterval(t); return; }
    var cerrar = document.querySelector('[data-testid="stSidebarCollapseButton"] button')
              || document.querySelector('[data-testid="stSidebarCollapseButton"]');
    if (cerrar) { cerrar.click(); clearInterval(t); return; }
    if (++intentos > 50) clearInterval(t);
  }, 100);
})();
</script>"""


def _menu(seccion: str, autora: str = "") -> None:
    enlaces = "".join(
        f'<a href="?s={clave}" target="_self" class="{"activo" if clave == seccion else ""}">'
        f'{c.icono(ic, 21, T["dorado"] if clave == seccion else T["texto_2"])}<span>{nombre}</span></a>'
        for clave, nombre, ic in SECCIONES_FRI
    )
    st.sidebar.markdown(
        f"""<div class="fri-marca"><div class="logo">{c.logo_barras(30)}FRI</div>
        <div class="nombre">Financial Research<br>Intelligence</div><div class="filete"></div>
        <div class="lema">Análisis económico<br>y financiero</div></div>
        <nav class="fri-nav">{enlaces}</nav>
        <div class="fri-enlace-clasica"><a href="?ui=clasica" target="_self">Interfaz clásica →</a></div>
        <div class="fri-pie-menu">FRI{f"<small>Creado por {autora}</small>" if autora else ""}</div>""",
        unsafe_allow_html=True,
    )


def _barra_superior() -> None:
    """La misma barra en todas las secciones interiores. Sin campana (FRI no tendrá alertas intradía); los controles
    que todavía no funcionan se ven inactivos."""
    st.markdown(
        f"""<div class="fri-barra"><div class="titulo">{c.logo_barras(24)}Financial Research Intelligence<span class="sep"></span>
        <span class="sub">Investigación económica y financiera de Chile y el mundo</span></div>
        <div class="acciones"><a class="fri-control" href="?s={SECCION_GRAFICOS}" target="_self">{c.icono('buscar', 17, T['dorado'])}Explorar gráficos</a></div></div>""",
        unsafe_allow_html=True,
    )


def _encabezado(seccion: str, actualizacion: str = "") -> None:
    titulo, bajada, ic = ENCABEZADOS[seccion]
    meta = f'<div class="meta">{c.icono("calendario", 20)}<div>{actualizacion}</div></div>' if actualizacion else ""
    st.markdown(f'<div class="fri-encabezado"><div class="texto">{c.icono(ic, 42, grosor=1.4)}<div><div class="h1">{titulo}</div>'
                f'<p>{bajada}</p></div></div>{meta}</div>', unsafe_allow_html=True)


def _aviso_base_local() -> None:
    if os.environ.get("FRI_DATOS_LOCALES_SINTETICOS") == "1":
        st.markdown(c.aviso_sintetico("Base local con cifras inventadas (FRI-local/crear_base_sintetica.py). "
                                      "Ninguna cifra de esta sesión es real."), unsafe_allow_html=True)


def _pendiente(texto: str, nota_clasica: str = "") -> None:
    st.markdown(f'<div class="fri-pendiente" style="grid-template-columns:1fr"><div class="caja"><p>{texto}</p>'
                f'<span class="estado estado-pendiente">PENDIENTE DE IMPLEMENTACIÓN</span>{nota_clasica}</div></div>', unsafe_allow_html=True)


def _texto_actualizacion(cargar_ultima_actualizacion) -> str:
    try:
        meta = cargar_ultima_actualizacion()
        nombres = {"bcch": "BCCh", "yfinance": "Yahoo Finance"}
        import politica_fuentes as pf   # M-Y1: la fecha de Yahoo no se presenta como una actualización vigente
        partes = [f"{nombres.get(f['fuente'], f['fuente'])}: "
                  + ("pendiente de autorización" if f["fuente"] == "yfinance" and not pf.yahoo_autorizado()
                     else f["ultima_actualizacion"].strftime("%d-%m-%Y %H:%M")) for _, f in meta.iterrows()]
        return "Última actualización<br>" + "<br>".join(partes) if partes else ""
    except Exception:
        return "Sin información de actualización"


# ---------------------------------------------------------------------------
# Inicio
# ---------------------------------------------------------------------------
def _inicio(actualizacion: str = "", autora: str = "") -> None:
    ahora = reloj.ahora_santiago()
    prox = proxima_publicacion(ahora)
    st.markdown(
        f"""<div class="fri-portada"><div class="fecha">{c.icono('calendario', 20)} {_fecha_larga(ahora)}<span style="color:{T['borde_fuerte']}">|</span>
        {c.icono('lugar', 20)} Santiago de Chile</div>
        <div class="contenido"><div class="ruta">INICIO <span class="linea"></span></div>
        <div class="h1">Financial Research<br>Intelligence</div><div class="subtitulo">Análisis económico y financiero</div>
        <div class="bajada">Investigación, mercados, riesgo y valorización con un enfoque riguroso en la economía chilena y su contexto global.</div>
        {f'<div class="firma">Creado por {autora}</div>' if autora else ""}
        </div></div>""",
        unsafe_allow_html=True,
    )
    tarjetas = [
        ("macro", "macro", "Macroeconomía", "Actividad, inflación, mercado laboral, política monetaria y sector externo."),
        ("mercados", "mercados", "Mercados", "Renta variable, renta fija, divisas y materias primas, con foco en el IPSA y el cobre."),
        ("riesgo", "riesgo", "Riesgo y derivados", "Medición y análisis de riesgos, correlaciones, diversificación y valorización de derivados."),
        ("investigacion", "investigacion", "Investigación", "Análisis asistido por IA, observatorio regulatorio y biblioteca personal."),
        ("informes", "informes", "Informes", "Informe semanal de mercados, con análisis de coyuntura, riesgos y perspectivas."),
    ]
    st.markdown('<div class="fri-tarjetas">' + "".join(
        f'<div class="fri-tarjeta-nav">{c.decoracion(s)}{c.icono(ic, 38, grosor=1.3)}<div class="h3">{t}</div><p>{d}</p>'
        f'<a href="?s={s}" target="_self">Ir a {t} {c.icono("flecha", 18)}</a></div>' for s, ic, t, d in tarjetas) + "</div>",
        unsafe_allow_html=True)
    import html as _html

    import archivo_semanal
    integras = [e for e, ok in archivo_semanal.ediciones() if ok]
    if integras:
        e = integras[0]
        marca = ' <span class="estado estado-pendiente" style="margin-left:6px">PRUEBA</span>' if e.prueba else ""
        foco = (f'<div class="etiqueta">EN FOCO · INFORME SEMANAL</div><div class="h3">Semana del {pd.Timestamp(e.lunes):%d-%m} al {pd.Timestamp(e.domingo):%d-%m-%Y}{marca}</div>'
                f'<p>{_html.escape(e.resumen[0].replace("**", "")) if e.resumen else ""}</p>'
                f'<a class="fri-control" style="display:inline-flex" href="?s=informes&p=informe" target="_self">Leer el informe {c.icono("flecha", 16, T["dorado"])}</a>')
        estado = f"Última edición: {pd.Timestamp(e.corte):%d-%m-%Y}{' (de prueba)' if e.prueba else ''} · {len(integras)} en el archivo."
    else:
        foco = ('<div class="etiqueta">EN FOCO</div><div class="h3">Sin análisis publicado</div><p>Este espacio muestra la última edición del informe semanal, '
                'con sus fuentes y fechas. Todavía no hay ediciones publicadas; no se muestra texto de ejemplo.</p>')
        estado = "Sin ediciones publicadas."
    st.markdown(
        f"""<div class="fri-foco"><div class="imagen"></div>
        <div>{foco}</div>
        <div class="proximo"><div class="etiqueta">{c.icono('calendario', 20)} INFORME SEMANAL</div>
        <b>Informe semanal de mercados</b><span>Próxima edición: {_fecha_larga(prox)} · 10:00 (Santiago)</span><br>
        <span style="font-size:13px;color:{T['texto_3']}">{estado} Publicación automática: pendiente de autorización.</span>
        {f'<br><span style="font-size:13px;color:{T["texto_3"]}">Datos del dashboard: {actualizacion.replace("<br>", " · ").replace("Última actualización · ", "")}</span>' if actualizacion else ""}
        </div></div>""",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Navegación
# ---------------------------------------------------------------------------
def navegar(cargar_ultima_actualizacion, autora: str = "", cargadores: dict | None = None) -> str | None:
    """Dibuja la interfaz FRI y devuelve la sección clásica que el dashboard debe ejecutar (o None).

    `cargadores`: {"macro": cargar_series_macro, "precios": cargar_precios_acciones} del dashboard, para los panoramas
    (F2). Son las mismas funciones cacheadas que usa el resto del dashboard: en producción leen la base real."""
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="fri_menu_movil_js"):   # oculto (estilos.py): no ocupa espacio ni cambia la composición
        st.html(MENU_MOVIL_JS, unsafe_allow_javascript=True)
    seccion = str(st.query_params.get("s", "inicio"))
    if seccion not in {s for s, _, _ in SECCIONES_FRI} | {SECCION_GRAFICOS}:
        seccion = "inicio"
    _menu(seccion, autora)
    if seccion == "inicio":   # la portada no lleva barra superior (diseño aprobado)
        _aviso_base_local()
        _inicio(_texto_actualizacion(cargar_ultima_actualizacion), autora)
        return None
    _barra_superior()
    _encabezado(seccion, _texto_actualizacion(cargar_ultima_actualizacion))
    if seccion == SECCION_GRAFICOS:
        _aviso_base_local()
        return "Indicadores macro"       # el explorador original de series, con sus datos y su gráfico
    pestañas = PESTANAS[seccion]
    nombres = [n for n, _ in pestañas]
    inicial = pestana_inicial(seccion, str(st.query_params.get("p", "")))
    elegida = st.segmented_control("Pestaña", nombres, default=inicial, key=f"fri_pestana_{seccion}",
                                   label_visibility="collapsed") or inicial
    _aviso_base_local()
    if (seccion, elegida) in PANORAMAS:
        _panorama(PANORAMAS[(seccion, elegida)], cargadores, elegida)
    secciones = dict(pestañas)[elegida]
    if seccion == "macro" and elegida == "Panorama general" and secciones:
        st.markdown('<div class="fri-panel-titulo" style="margin-top:18px"><div class="t">Todas las series macroeconómicas</div>'
                    '<span>Explorador existente («Indicadores macro»)</span></div>', unsafe_allow_html=True)
    if not secciones:
        if (seccion, elegida) in ORIGINALES:
            rotulo, original = ORIGINALES[(seccion, elegida)]
            st.divider()
            return original if st.toggle(rotulo, key=f"fri_original_{seccion}") else None
        if (seccion, elegida) not in PANORAMAS:
            _pendiente(PENDIENTES.get((seccion, elegida), "Pendiente de implementación."))
        return None
    if len(secciones) == 1:
        return secciones[0]
    rotulos = [ROTULOS.get(s, s) for s in secciones]
    sub = st.segmented_control("Apartado", rotulos, default=rotulos[0], key=f"fri_apartado_{seccion}_{elegida}",
                               label_visibility="collapsed") or rotulos[0]
    return secciones[rotulos.index(sub)]


def _panorama(cual: str, cargadores: dict | None, pestana: str = "") -> None:
    """Dibuja un panorama con los cargadores del dashboard. Si faltan, lo dice (nunca muestra cifras de relleno)."""
    from fri import panoramas as p
    import politica_fuentes as pf   # M-Y1
    if cual in ("riesgo", "mercados", "correlaciones") and not pf.yahoo_autorizado():
        st.markdown(pf.html_no_disponible("Este panorama se arma con precios de Yahoo Finance (índices, divisas, "
                                          "materias primas y acciones)."), unsafe_allow_html=True)
        return
    if cual in ("riesgo", "correlaciones", "macro_detalle", "investigacion"):
        if not cargadores:
            _pendiente("Sin acceso a los datos del dashboard.")
            return
        try:
            if cual == "macro_detalle":
                from fri import macro
                macro.mostrar(pestana, cargadores)
            elif cual == "investigacion":
                from fri import investigacion
                investigacion.mostrar(pestana, cargadores)
            else:
                from fri import riesgo
                (riesgo.panorama if cual == "riesgo" else riesgo.correlaciones)(cargadores)
        except Exception as e:  # noqa: BLE001  el resto de FRI sigue funcionando y la pantalla dice qué falló
            st.error(f"No se pudo completar esta pantalla: {type(e).__name__}: {e}")
        return
    if cual in ("informe_semanal", "archivo", "especializados"):
        from fri import informes
        if cual == "informe_semanal":
            informes.informe_semanal(_fecha_larga, proxima_publicacion)
        elif cual == "archivo":
            informes.archivo(cargadores)
        else:
            informes.especializados(cargadores)
        return
    if not cargadores:
        _pendiente("Panorama sin acceso a los datos del dashboard.")
        return
    try:
        df_macro = cargadores["macro"]()
    except Exception as e:  # noqa: BLE001  la sección sigue funcionando y dice qué falló
        st.warning(f"No se pudieron cargar las series macroeconómicas: {e}")
        df_macro = None
    try:
        df_precios = cargadores["precios"](tickers=p.tickers_necesarios(cual))
    except Exception as e:  # noqa: BLE001
        st.warning(f"No se pudieron cargar los precios: {e}")
        df_precios = None
    (p.panorama_macro if cual == "macro" else p.panorama_mercados)(df_macro, df_precios)
