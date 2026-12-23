"""FRI 2.0: navegación (FRI_INTERFAZ=fri2). FRI 1.0 (FRI_INTERFAZ=fri) y la clásica quedan intactas.

Cinco secciones (Síntesis, Internacional, Nacional, Banca, Derivados) y dos accesos transversales: Conocimiento (Knowledge
Brain, Observatorio regulatorio, expedientes y explorador de datos) e Informes. Cada pestaña dibuja contenido propio de 2.0,
reutiliza una pantalla de 1.0 o devuelve el nombre de una sección clásica del dashboard, que se ejecuta como siempre.
Los enlaces de 1.0 hacia Investigación (?s=investigacion&p=…&c=…) siguen funcionando: Conocimiento usa la misma clave."""
from __future__ import annotations

import html
from typing import Callable

import streamlit as st

from fri2 import componentes as c
from fri2 import estilos

SECCIONES = [("sintesis", "Síntesis"), ("internacional", "Internacional"), ("nacional", "Nacional"), ("banca", "Banca"), ("derivados", "Derivados")]
TRANSVERSALES = [("investigacion", "Investigación"), ("informes", "Informes")]
CABECERAS = {
    "sintesis": ("Síntesis", "Síntesis económica y financiera", "Chile y el mundo en cifras, con su lectura: política monetaria, inflación, actividad, banca y derivados."),
    "internacional": ("Internacional", "Economía y mercados internacionales", "Estados Unidos, zona euro, China, Japón y el panorama global, con las series oficiales de FRED."),
    "nacional": ("Nacional", "Economía y mercados de Chile", "Actividad, inflación, empleo, política monetaria, sector externo, tasas, mercados y estabilidad financiera."),
    "banca": ("Banca", "Sistema bancario chileno", "Balance, resultados, rentabilidad, crédito, liquidez, solvencia y riesgos, por banco y del sistema, con la estadística oficial de la CMF."),
    "derivados": ("Derivados", "Mercado chileno de derivados", "Tamaño y composición del mercado (SIID-TR del Banco Central) y valorización con el Financial Pricing Engine de FRI."),
    "investigacion": ("Investigación", "Investigación financiera", "Conceptos, metodologías, biblioteca documental, Observatorio regulatorio, investigaciones guardadas, expedientes técnicos y explorador de datos."),
    "informes": ("Informes", "Informes y publicaciones", "FRI Daily Brief y el Informe de Perspectivas Macrofinancieras, con el archivo histórico y los informes a pedido."),
}
CLAVES = {k for k, _ in SECCIONES + TRANSVERSALES}


def modo_activo() -> bool:
    import os
    return os.environ.get("FRI_INTERFAZ", "").strip().lower() == "fri2"


def _barra(activa: str, actualizacion: str) -> None:
    nav = "".join(f'<a class="{"activo" if k == activa else ""}" href="?s={k}" target="_self">{t}</a>' for k, t in SECCIONES)
    util = "".join(f'<a class="{"activo" if k == activa else ""}" href="?s={k}" target="_self">{t}</a>' for k, t in TRANSVERSALES)
    st.markdown(f'<div class="fri2-barra"><a class="fri2-marca" href="?s=sintesis" target="_self"><span class="cuadro"></span><span class="sigla">FRI</span>'
                f'<span class="nombre">Financial Research Intelligence</span></a><nav class="fri2-nav">{nav}</nav><div class="fri2-util">{util}</div></div>'
                f'<div class="fri2-meta"><span>{html.escape(actualizacion)}</span><span>Investigación económica y financiera de Chile y el mundo</span></div>',
                unsafe_allow_html=True)


def _cabecera(seccion: str, autora: str) -> None:
    ruta, titulo, bajada = CABECERAS[seccion]
    firma = f'<div class="firma">Creado por {html.escape(autora)}</div>' if autora and seccion == "sintesis" else ""
    st.markdown(f'<div class="fri2-cabecera">{estilos.GEOMETRIA}<div class="ruta">{ruta}</div><h1>{titulo}</h1>'
                f'<div class="bajada">{bajada}</div>{firma}</div>', unsafe_allow_html=True)


def _actualizacion(cargar) -> str:
    try:
        meta = cargar()
        nombres = {"bcch": "BCCh y FRED", "yfinance": "Yahoo Finance", "noticias": "noticias"}
        return "Datos: " + " · ".join(f"{nombres.get(f['fuente'], f['fuente'])} {f['ultima_actualizacion']:%d-%m-%Y %H:%M}" for _, f in meta.iterrows())
    except Exception:  # noqa: BLE001
        return "Datos: sin información de actualización"


# ---------------------------------------------------------------------------
# Acciones de pestaña: cada una dibuja y, si corresponde, devuelve una sección clásica.
# ---------------------------------------------------------------------------
def apartados(opciones: dict[str, Callable], clave: str) -> Callable:
    """Selector de apartados dentro de una pestaña, con clave estable (cada herramienta queda con una ruta verificable)."""
    def accion(cargadores):
        nombres = list(opciones)
        elegido = st.segmented_control("Apartado", nombres, default=nombres[0], key=clave, label_visibility="collapsed") or nombres[0]
        return opciones[elegido](cargadores)
    accion.opciones, accion.clave = opciones, clave
    return accion


def clasica(*nombres: str, rotulos: dict | None = None) -> Callable:
    def accion(_cargadores):
        if len(nombres) == 1:
            return nombres[0]
        r = [(rotulos or {}).get(x, x) for x in nombres]
        clave = "fri2_ap_" + "_".join(x[:6] for x in nombres)
        elegido = st.segmented_control("Apartado", r, default=r[0], key=clave, label_visibility="collapsed") or r[0]
        return nombres[r.index(elegido)]
    accion.clasicas = nombres
    return accion


def v1(cual: str, pestana: str = "") -> Callable:
    def accion(cargadores):
        from fri.interfaz import _panorama
        _panorama(cual, cargadores, pestana)
    return accion


# 10-12-2026: el Laboratorio Financiero no se muestra en FRI 2.0 (pedido de la autora); su código sigue intacto. Para volver a
# ofrecerlo en Internacional → Riesgo y en Nacional → Mercados → Correlaciones y carteras, basta con poner True.
LABORATORIO_VISIBLE = False


def original(rotulo: str, seccion: str, antes: Callable | None = None) -> Callable:
    def accion(cargadores):
        if antes:
            r = antes(cargadores)
            if r:
                return r
        st.divider()
        return seccion if st.toggle(rotulo, key=f"fri2_orig_{seccion}") else None
    accion.original = seccion
    return accion


def varias(*acciones: Callable) -> Callable:
    def accion(cargadores):
        salida = None
        for a in acciones:
            r = a(cargadores)
            salida = salida or r
        return salida
    return accion


def _pestanas() -> dict[str, list[tuple[str, Callable]]]:
    from fri2 import banca, derivados, historial_brief, internacional, nacional, publicaciones, sintesis
    rotulos = {"Renta Variable y ETFs": "ETF y renta variable", "Acciones Dow Jones": "Acciones Dow Jones", "Benchmark": "Comparación internacional",
               "Acciones IPSA": "Acciones IPSA", "Atribución IPSA": "Atribución IPSA", "FX y Carry Trade": "Divisas y carry trade", "Commodities": "Materias primas"}
    return {
        "sintesis": [("Síntesis", sintesis.mostrar)],
        "internacional": internacional.pestanas(clasica, v1, original, varias, rotulos),
        "nacional": nacional.pestanas(clasica, v1, original, varias, rotulos, apartados),
        "banca": banca.pestanas(),
        "derivados": derivados.pestanas(clasica),
        "investigacion": [("Investigador", v1("investigacion", "Investigador")), ("Observatorio regulatorio", v1("investigacion", "Regulación financiera")),
                          ("Investigaciones y expedientes", v1("investigacion", "Investigaciones guardadas")), ("Explorador de datos", clasica("Indicadores macro"))],
        # Dos publicaciones periódicas visibles (08-12-2026). Los generadores anteriores (informe semanal, minuta, renta fija)
        # siguen disponibles: sus ediciones históricas y los informes a pedido están en «Archivo».
        # Daily Brief: historial de ediciones (23-12-2026); el PDF del día se descarga en Síntesis.
        "informes": [("Daily Brief", varias(historial_brief.mostrar, original("Abrir el Brief del día con indicadores en vivo", "Brief Premercado"))),
                     ("Perspectivas Macrofinancieras", publicaciones.mostrar),
                     ("Archivo", varias(v1("archivo"), v1("especializados")))],
    }


SLUGS_V1 = {"investigador": "Investigador", "regulacion": "Observatorio regulatorio", "investigaciones": "Investigaciones y expedientes",
            "expedientes": "Investigaciones y expedientes",
            "daily": "Daily Brief", "brief": "Daily Brief", "perspectivas": "Perspectivas Macrofinancieras",
            # enlaces anteriores: siguen funcionando
            "informe": "Perspectivas Macrofinancieras", "archivo": "Archivo", "informes": "Archivo", "especializados": "Daily Brief"}


def _slug(t: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", t.split()[0].lower()).encode("ascii", "ignore").decode()


def navegar(cargar_ultima_actualizacion, autora: str = "", cargadores: dict | None = None) -> str | None:
    estilos.aplicar()
    estilos.reiniciar_notas()
    c.reiniciar()
    st.markdown(estilos.css(), unsafe_allow_html=True)
    seccion = str(st.query_params.get("s", "sintesis"))
    seccion = {"inicio": "sintesis", "macro": "nacional", "mercados": "nacional", "riesgo": "derivados"}.get(seccion, seccion)
    if seccion not in CLAVES:
        seccion = "sintesis"
    _barra(seccion, _actualizacion(cargar_ultima_actualizacion))
    # 10-12-2026: sin cabecera grande (título, bajada y firma): el menú de arriba ya dice en qué sección se está.
    from fri.interfaz import _aviso_base_local
    _aviso_base_local()
    pestanas = _pestanas()[seccion]
    nombres = [t for t, _ in pestanas]
    pedida = str(st.query_params.get("p", ""))
    inicial = next((t for t in nombres if _slug(t) == pedida or SLUGS_V1.get(pedida) == t), nombres[0])
    if len(nombres) > 1:
        elegida = st.segmented_control("Pestaña", nombres, default=inicial, key=f"fri2_pestana_{seccion}", label_visibility="collapsed") or inicial
    else:
        elegida = nombres[0]
    accion = dict(pestanas)[elegida]
    try:
        return accion(cargadores or {})
    except Exception as e:  # noqa: BLE001  una pestaña con error no tumba FRI: dice qué falló
        st.error(f"No se pudo completar esta pantalla: {type(e).__name__}: {e}")
        return None
