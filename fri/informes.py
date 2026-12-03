"""Sección Informes de FRI (etapa F3).

Qué hay y qué no:
    - Informe semanal (dominical, 3–4 páginas): NO está implementado. La pantalla muestra su estado real (sin ediciones,
      publicación deshabilitada) y la próxima fecha prevista. No hay tarea programada ni generación con IA.
    - Archivo de informes: las ediciones del Brief Premercado que el sistema automático original ya guarda en la base
      (tabla brief_diario, una por fecha), solo para leer y descargar. Aún no hay ediciones semanales.
    - Informes especializados: el PDF de renta fija EXISTENTE (informe_renta_fija.generar), con el mismo botón que en
      Mercados → Renta fija (renta_fija_ui._descarga_del_informe). Se rotula como especializado: no es el dominical.
    - El Brief Premercado diario (original) se abre desde «Informes especializados»; no se presenta como informe dominical.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import reloj  # H3-D2: reloj centralizado (America/Santiago)

from fri import componentes as c
from fri.estilos import T

SANTIAGO = ZoneInfo("America/Santiago")
ESTADO_INFORME_SEMANAL = "Sin ediciones publicadas"  # estado real: el generador y el archivo existen; no hay tarea programada
PUBLICACION_HABILITADA = False                        # cualquier publicación queda deshabilitada hasta que exista el motor


def _titulo(texto: str, nota: str = "") -> None:
    st.markdown(f'<div class="fri-panel-titulo"><div class="t">{texto}</div><span>{nota}</span></div>', unsafe_allow_html=True)


PROGRAMACION = ("La publicación automática está preparada pero apagada: la tarea programada del servidor publica los domingos a las 10:00 de Santiago "
                "solo cuando la propietaria lo active.")


def _descarga(e, clave: str) -> None:
    import archivo_semanal
    try:
        datos = archivo_semanal.leer(e)
    except Exception as x:  # noqa: BLE001  huella distinta o base no disponible: no se entrega el PDF
        st.caption(f"No se puede descargar esta edición: {x}")
        return
    st.download_button("Descargar PDF", datos, e.archivo, "application/pdf", key=clave, type="primary")


def informe_semanal(fecha_larga, proxima_publicacion) -> None:
    import archivo_semanal
    prox = proxima_publicacion(reloj.ahora_santiago())
    integras = [e for e, ok in archivo_semanal.ediciones() if ok]
    if integras:
        e = integras[0]
        izq, der = st.columns([1.6, 1], gap="medium")
        with izq, st.container(border=True):
            _titulo(e.titulo, f"Semana del {pd.Timestamp(e.lunes):%d-%m} al {pd.Timestamp(e.domingo):%d-%m-%Y}")
            if e.prueba:
                st.markdown('<span class="estado estado-pendiente">EDICIÓN DE PRUEBA · NO PUBLICADA</span>', unsafe_allow_html=True)
            st.markdown("\n".join(f"- {x}" for x in e.resumen))
            st.caption(f"Datos hasta el {pd.Timestamp(e.corte):%d-%m-%Y} · {e.paginas} páginas · huella SHA-256 {e.sha256[:12]}…")
            _descarga(e, "inf_ultima")
        with der, st.container(border=True):
            _titulo("Próxima edición", "Domingos 10:00 (Santiago)")
            st.markdown(f'<p style="font-family:Georgia,serif;font-size:22px;color:{T["texto"]};margin:6px 0">{fecha_larga(prox)} · 10:00</p>', unsafe_allow_html=True)
            st.caption(PROGRAMACION)
        return
    izq, der = st.columns([1.6, 1], gap="medium")
    with izq, st.container(border=True):
        _titulo("Informe semanal de mercados", "Domingos 10:00 (Santiago)")
        st.markdown(
            f'<p style="color:{T["texto_2"]};font-size:15px">Estado: <b style="color:{T["texto"]}">{ESTADO_INFORME_SEMANAL}</b>. '
            f'Todavía no hay ediciones publicadas. El generador del informe dominical (3–4 páginas, blanco, negro y acentos rojos) y su '
            f'archivo inalterable existen; la publicación automática no está programada. No se muestran informes de prueba ni textos ficticios. El informe automático original (Brief Premercado) está en «Informes especializados» y sus ediciones guardadas en «Archivo de informes».</p>'
            f'<span class="boton-inactivo" title="Deshabilitado: sin ediciones">Leer informe (PDF)</span> '
            f'<span class="boton-inactivo" title="Deshabilitado: sin ediciones" style="margin-left:8px">Descargar PDF</span>',
            unsafe_allow_html=True)
    with der, st.container(border=True):
        _titulo("Próxima edición", "Sin programar")
        st.markdown(f'<p style="font-family:Georgia,serif;font-size:24px;color:{T["texto"]};margin:6px 0">{fecha_larga(prox)} · 10:00</p>'
                    f'<p style="color:{T["texto_2"]};font-size:14.5px">Es la fecha que corresponde por calendario (domingo 10:00 de '
                    f'Santiago), <b>no una publicación programada</b>: la tarea programada del servidor no ejecuta el generador hasta que la propietaria lo '
                    f'autorice. Una edición semanal; sin informes diarios, alertas intradía ni correos.</p>', unsafe_allow_html=True)


def _briefs(cargadores: dict | None) -> None:
    """Histórico del Brief Premercado: solo lectura de lo que el sistema original ya guardó; nada se genera ni se corrige aquí."""
    with st.container(border=True):
        _titulo("Brief Premercado: ediciones anteriores", "Informe automático original · en inglés")
        import politica_fuentes as pf   # M-Y1: el Brief puede citar cifras de Yahoo; misma regla que su sección original
        if not pf.seccion_disponible("Brief Premercado"):
            st.markdown(pf.html_no_disponible("Las ediciones guardadas pueden citar precios de Yahoo Finance."), unsafe_allow_html=True)
            return
        cargar = (cargadores or {}).get("briefs")
        if cargar is None:
            st.caption("No disponible: sin acceso a los datos del dashboard.")
            return
        try:
            df = cargar()
        except Exception as e:  # noqa: BLE001
            st.warning(f"No se pudo leer el histórico de informes: {e}")
            return
        if df.empty:
            st.caption("La base no tiene ediciones guardadas.")
            return
        df = df.assign(fecha=pd.to_datetime(df["fecha"])).sort_values("fecha", ascending=False).set_index("fecha")
        st.caption(f"{len(df)} ediciones guardadas, del {df.index.min():%d-%m-%Y} al {df.index.max():%d-%m-%Y}. Son textos generados por IA en su fecha, "
                   "sin revisión posterior: sirven como registro, no como análisis vigente.")
        fecha = st.selectbox("Edición", list(df.index), format_func=lambda f: f"{f:%d-%m-%Y}", key="fri_archivo_brief")
        texto = str(df.loc[fecha, "contenido"])
        st.download_button("Descargar esta edición (.txt)", texto.encode("utf-8"), f"brief_premercado_{fecha:%Y-%m-%d}.txt", "text/plain")
        with st.expander("Leer la edición", expanded=True):
            st.markdown(texto.replace("$", "\\$"))
            st.caption(f"Generado el {pd.Timestamp(df.loc[fecha, 'generado_en']):%d-%m-%Y %H:%M}.")


def _semanales() -> None:
    import archivo_semanal
    lista = archivo_semanal.ediciones()
    with st.container(border=True):
        _titulo("Informe semanal: ediciones", "Archivo inalterable")
        if not lista:
            st.markdown(c.tabla(["Informe", "Tipo", "Fecha de publicación", "Tamaño"], [["Sin ediciones publicadas", "—", "—", "—"]]),
                        unsafe_allow_html=True)
            motivo = archivo_semanal.estado()
            if motivo:
                st.caption(f"Estado del archivo: {motivo}.")
        st.markdown('<div class="fri-nota">Cada edición guarda su huella SHA-256 y no se sobrescribe: las correcciones van en una versión nueva. '
                    'No se muestran ediciones ficticias.</div>', unsafe_allow_html=True)
        if not lista:
            return
        st.caption(f"{len(lista)} {'edición' if len(lista) == 1 else 'ediciones'} en el archivo.")
        rotulo = {e.id: f"Semana del {pd.Timestamp(e.lunes):%d-%m} al {pd.Timestamp(e.domingo):%d-%m-%Y} · versión {e.version}"
                           f"{' · edición de prueba' if e.prueba else ''} · {e.paginas} páginas" for e, _ in lista}
        elegida = st.selectbox("Edición", list(rotulo), format_func=rotulo.get, key="fri_archivo_semanal")
        e, ok = next(x for x in lista if x[0].id == elegida)
        if ok:
            _descarga(e, "inf_archivo")
            st.caption(f"Publicada el {pd.Timestamp(e.publicado_en):%d-%m-%Y %H:%M} UTC · datos hasta el {pd.Timestamp(e.corte):%d-%m-%Y} · SHA-256 {e.sha256}")
        else:
            st.caption("El archivo no coincide con su huella: no se muestra.")


def archivo(cargadores: dict | None = None) -> None:
    _semanales()
    _briefs(cargadores)


def especializados(cargadores: dict | None) -> None:
    import renta_fija_ui as rfui
    from constants import TICKERS_RENTA_FIJA
    with st.container(border=True):
        _titulo("Informe especializado de renta fija (PDF)", "Especializado · no es el informe semanal")
        st.markdown('<span class="estado estado-existente">INFORME ESPECIALIZADO EXISTENTE · SE ARMA A PEDIDO</span>', unsafe_allow_html=True)
        st.markdown(f'<p style="color:{T["texto_2"]};font-size:14.5px">Es el mismo informe de Mercados → Renta fija: '
                    f'<b>no es el informe dominical</b> de FRI. Explica qué pasó con los bonos del Tesoro y el crédito en el período y '
                    f'qué parte es compatible con la sensibilidad a tasas.</p>', unsafe_allow_html=True)
        if not cargadores:
            st.markdown(f'<p style="color:{T["texto_3"]}">No disponible: sin acceso a los datos del dashboard.</p>', unsafe_allow_html=True)
            return
        try:
            macro = cargadores["macro"]()
            precios = cargadores["precios"](tickers=tuple(TICKERS_RENTA_FIJA) + ("^GSPC",))
        except Exception as e:  # noqa: BLE001  se dice qué falló; no se arma un informe con datos incompletos
            st.warning(f"No se pudieron cargar los datos del informe: {e}")
            return
        import politica_fuentes as pf   # M-Y1: los precios de los ETF de bonos vienen de Yahoo Finance
        if not pf.yahoo_autorizado():
            st.markdown(pf.html_no_disponible("El informe de renta fija usa precios de ETF de bonos de Yahoo Finance."),
                        unsafe_allow_html=True)
            return
        ancho = rfui._precios_en_columnas(precios)
        if ancho.empty:
            st.markdown(f'<p style="color:{T["texto_3"]}">No disponible: la base no tiene precios de los ETF de bonos.</p>', unsafe_allow_html=True)
            return
        rfui._descarga_del_informe(rfui._recortar(macro), ancho)
    with st.container(border=True):
        _titulo("Brief Premercado (diario)", "Informe automático original")
        st.markdown(f'<p style="color:{T["texto_2"]};font-size:14.5px">Se genera con la automatización original. Ábrelo aquí abajo, con sus '
                    f'indicadores, noticias y PDF; las ediciones anteriores están en «Archivo de informes». No es el informe semanal.</p>',
                    unsafe_allow_html=True)
