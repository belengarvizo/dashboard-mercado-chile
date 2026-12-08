"""Investigación: Investigador (biblioteca, conexiones y metodología), Regulación financiera e Investigaciones guardadas.

SIN CHAT. La prioridad es la evidencia: navegar conceptos, abrir páginas literales y ver de dónde sale cada afirmación. No se llama a
ningún modelo ni servicio externo, y ningún documento sale de este servicio.

DOS BLOQUES QUE NO SE MEZCLAN: «Normativa y fuentes oficiales» y «Cómo lo calcula FRI» (metodología interna, que no es evidencia regulatoria).

PERSISTENCIA. FRI no tiene usuarios ni una tabla para investigaciones, y el sitio es público: guardar en el servidor expondría notas
personales. Por eso un expediente se guarda como archivo en el equipo de la usuaria y se vuelve a abrir desde ahí, con sus versiones."""
from __future__ import annotations

import html
import json
from datetime import datetime

import pandas as pd
import streamlit as st

import reloj
from fri import componentes as c
from fri import conocimiento as k
from fri import grafo, motor
from fri import panoramas as p
from fri.estilos import T

OFICIALES = ["normativa_oficial", "guia_oficial_extranjera", "normativa_extranjera"]
FUENTES = {
    "Normativa chilena (CMF)": ({"normativa_oficial"}, "Escribe en español."),
    "Guías de EE. UU.": ({"guia_oficial_extranjera"}, "Estos documentos están en inglés: escribe los términos en inglés (por ejemplo, «currency swap pricing»)."),
    "Implementación de EE. UU. de un estándar de Basilea (SA-CCR)": ({"normativa_extranjera"}, "En inglés. Esta implementación no rige en Chile."),
    "Todas las fuentes oficiales": (set(OFICIALES), "Mezcla español e inglés: los textos de la CMF suelen ocupar los primeros lugares."),
}
VERSION_EXPEDIENTE = 1
MAX_EXPEDIENTE = 2_000_000          # bytes


def mostrar(pestana: str, cargadores: dict) -> None:
    {"Investigador": investigador, "Regulación financiera": regulacion, "Investigaciones guardadas": guardadas}[pestana](cargadores)


def _biblioteca_lista() -> bool:
    ok, motivo = k.disponible()
    if not ok:
        st.info(f"**La biblioteca documental no está disponible:** {motivo}. Los conceptos y las conexiones de FRI funcionan igual; sus citas se podrán abrir "
                "cuando el paquete esté instalado. Publicar los documentos requiere la autorización de la propietaria.")
    return ok


def _etiqueta(texto: str, color: str) -> str:
    return f'<span class="estado" style="color:{color};border:1px solid {color}">{html.escape(texto.upper())}</span>'


def _color(clase: str) -> str:
    return {"normativa_oficial": T["positivo"], "documentacion_interna_fri": T["azul_dato"]}.get(clase, T["dorado"])


# ---------------------------------------------------------------------------
# Investigador
# ---------------------------------------------------------------------------
def _sin_red() -> bool:
    """FRI 2.0 (FRI_INTERFAZ=fri2) no muestra el mapa de conexiones: la red sigue funcionando por dentro (enlaces, fuentes y temas relacionados)."""
    import os
    return os.environ.get("FRI_INTERFAZ", "").strip().lower() == "fri2"


def investigador(cargadores: dict) -> None:
    macro = cargadores["macro"]()
    lista = _biblioteca_lista()
    primero = "Conceptos y definiciones" if _sin_red() else "Conceptos y conexiones"
    modo = st.segmented_control("Qué quieres hacer", [primero, "Buscar en la biblioteca", "Documentos", "Metodología del motor"],
                                default=primero, key="inv_modo") or primero
    modo = "Conceptos y conexiones" if modo == "Conceptos y definiciones" else modo
    ver = st.toggle("Mostrar el panel de fuentes", value=True, key="inv_panel")
    izq, der = st.columns([7, 3], gap="medium") if ver else (st.container(), None)
    with izq:
        citas = {"Conceptos y conexiones": lambda: _conceptos(macro), "Buscar en la biblioteca": lambda: _buscar() if lista else [],
                 "Documentos": lambda: _documentos() if lista else [], "Metodología del motor": lambda: _metodologia_motor() if lista else []}[modo]()
    if der is not None:
        with der:
            _panel_fuentes(citas, lista)


def _panel_fuentes(citas: list[tuple[str, int]], lista: bool) -> None:
    with st.container(border=True):
        p._titulo_panel("Fuentes", f"{len(citas)}")
        if not citas:
            st.caption("Lo que elijas a la izquierda mostrará aquí sus fuentes, página por página. Si un concepto no tiene cita, su definición es una síntesis de FRI sin documento asociado.")
            return
        if not lista:
            for d, n in citas:
                st.markdown(f"- `{d}`, n.º {n}")
            return
        fichas = {d["id"]: d for d in k.documentos(referencias=True)}
        ocultas = [x for x in citas if x[0] not in fichas]
        if ocultas:
            st.caption(f"{len(ocultas)} {'cita' if len(ocultas) == 1 else 'citas'} a documentos que la propietaria no autorizó mostrar en FRI.")
        for doc, numero in [x for x in citas if x[0] in fichas]:
            f = fichas[doc]
            pag = k.pagina(doc, numero) if f["texto"] else None
            with st.expander(f"{f['titulo'][:60]}… · {f['unidad']} {numero}"):
                st.markdown(_etiqueta(f["etiqueta"], _color(f["clase"])), unsafe_allow_html=True)
                if pag:
                    _literal(pag, 260)
                    _pie(f, pag)
                else:
                    _referencia(f, numero)


def _literal(pag: dict, alto: int = 420) -> None:
    """Texto tal como está en el documento: sin reescribir ni interpretar su formato, salvo la metodología propia (Markdown)."""
    with st.container(border=True, height=alto):
        if pag["markdown"]:
            st.markdown(pag["texto"])
        else:
            st.markdown(f'<div style="white-space:pre-wrap;font-size:13.5px;line-height:1.5">{html.escape(pag["texto"])}</div>', unsafe_allow_html=True)


def _referencia(f: dict, numero: int | None = None) -> None:
    """Documento disponible solo como referencia: ficha bibliográfica y enlace oficial, sin su texto."""
    url = f["url"] or ""
    st.markdown(f"**Solo referencia.** El texto de este documento no se publica en FRI; la cita y sus conexiones se conservan."
                + (f" Léelo en la [fuente oficial]({url})" + (f", {f['unidad']} {numero}." if numero else ".") if url.startswith("https://") else ""))
    st.caption(f"{f['atribucion'] or f['institucion']} · versión: {f['version']} · vigencia declarada: {f['vigencia'] or 'sin dato'}")


def _pie(f: dict, pag: dict) -> None:
    url = f["url"] or ""
    st.caption(f"**Cita:** {pag['cita']}" + (f" · [Fuente original]({url})" if url.startswith("https://") else ""))
    st.caption(f"**Vigencia declarada:** {f['vigencia'] or 'sin dato'}")
    if pag["calidad"] != "ok":
        st.caption(f"Calidad del texto extraído: {pag['calidad']}. Comprueba fórmulas y tablas en el original.")


def _conceptos(macro) -> list[tuple[str, int]]:
    ids = list(grafo.NODOS)
    pedido = str(st.query_params.get("c", ""))
    if "inv_concepto" not in st.session_state:
        st.session_state["inv_concepto"] = pedido if pedido in ids else "inflacion"
    orden = sorted(ids, key=lambda i: (list(grafo.CLASES).index(grafo.NODOS[i].clase), grafo.NODOS[i].nombre))
    elegido = st.selectbox("Concepto", orden, format_func=lambda i: f"{grafo.NODOS[i].nombre} · {grafo.CLASES[grafo.NODOS[i].clase]}", key="inv_concepto")
    nodo = grafo.NODOS[elegido]
    with st.container(border=True):
        p._titulo_panel(nodo.nombre, grafo.CLASES[nodo.clase])
        st.markdown(nodo.definicion)
        dato = grafo.texto_dato(nodo, macro)
        if dato:
            st.markdown(f"**Último dato de FRI:** {dato}" + (f". Serie: «{nodo.serie}»." if not nodo.nombre.startswith("Curva") else f". Referencia: «{nodo.serie}»."))
        if nodo.lugar[0]:
            st.markdown(f"[Ver en FRI](?s={nodo.lugar[0]}&p={nodo.lugar[1]})")
    relaciones = grafo.relaciones_de(elegido)
    if not _sin_red():
        _mapa(nodo, relaciones)
    with (st.expander("Conceptos relacionados", expanded=True) if _sin_red() else st.container()):
        for tipo, rotulo in grafo.TIPOS.items():
            lineas = grafo.lineas(nodo, macro, (tipo,))
            if lineas:
                st.markdown(f"**{rotulo}**\n" + "\n".join(x.rsplit(" _", 1)[0] for x in lineas))
    return list(dict.fromkeys([*nodo.fuentes, *(f for r, _, _ in relaciones for f in r.fuentes)]))


def _mapa(nodo: grafo.Nodo, relaciones: list) -> None:
    """Vecinos del concepto. El color y el trazo indican el TIPO de relación; el detalle escrito va debajo."""
    import math

    import plotly.graph_objects as go
    if not relaciones:
        return
    estilo = {"matematica": (T["azul_dato"], "solid"), "contractual": (T["dorado"], "solid"), "regulatoria": (T["positivo"], "solid"),
              "medicion": (T["texto_3"], "dash"), "transmision": (T.get("transmision", T["negativo"]), "dot")}
    fig = p._figura(340)
    vistos = set()
    for i, (r, otro, hacia) in enumerate(relaciones):
        a = 2 * math.pi * i / len(relaciones) + .35
        x, y = math.cos(a) * 1.7, math.sin(a)
        color, trazo = estilo[r.tipo]
        fig.add_scatter(x=[0, x], y=[0, y], mode="lines", line=dict(color=color, width=2, dash=trazo), name=grafo.TIPOS[r.tipo].split(" (")[0],
                        legendgroup=r.tipo, showlegend=r.tipo not in vistos, hoverinfo="skip")
        vistos.add(r.tipo)
        fig.add_scatter(x=[x], y=[y], mode="markers+text", text=[otro.nombre], textposition="top center" if y >= 0 else "bottom center", showlegend=False,
                        marker=dict(size=13, color=color), hovertemplate=html.escape(f"{nodo.nombre if hacia else otro.nombre} → {otro.nombre if hacia else nodo.nombre}: {r.explicacion}") + "<extra></extra>")
    fig.add_scatter(x=[0], y=[0], mode="markers+text", text=[f"<b>{nodo.nombre}</b>"], textposition="top center", marker=dict(size=20, color=T["dorado"]), showlegend=False, hoverinfo="skip")
    fig.update_xaxes(visible=False, range=[-2.6, 2.6])
    fig.update_yaxes(visible=False, range=[-1.45, 1.45])
    fig.update_layout(hovermode="closest", margin=dict(l=6, r=6, t=6, b=6), hoverlabel=dict(align="left"))
    p._mostrar(fig)


def _resultado(r: dict, i: int) -> None:
    d = r["documento"]
    with st.container(border=True):
        st.markdown(_etiqueta(k.ETIQUETAS.get(r["clase_fuente"], r["clase_fuente"]), _color(r["clase_fuente"])) + f" <b>{html.escape(d['titulo'])}</b>, {r['unidad']} {r['pagina']}",
                    unsafe_allow_html=True)
        st.markdown(f'<blockquote style="border-left:3px solid {T["dorado_suave"]};padding-left:12px;color:{T["texto_2"]}">{html.escape(r["fragmento"])}</blockquote>', unsafe_allow_html=True)
        url = r["fuente_original"] or ""
        st.caption(f"**Cita:** {r['cita']}" + (f" · [Fuente original]({url})" if url.startswith("https://") else ""))
        st.caption(f"**Jurisdicción:** {r['jurisdiccion'] or 'sin dato'} · **Versión:** {r['version']} · **Vigencia declarada:** {r['vigencia']}")
        if r["limitaciones"]:
            st.caption("**Limitaciones:** " + "; ".join(r["limitaciones"]) + ".")


def _buscar() -> list[tuple[str, int]]:
    a, b = st.columns([3, 2])
    pregunta = a.text_input("Términos de búsqueda", key="inv_pregunta", placeholder="p. ej., equivalente de crédito de derivados", max_chars=300).strip()
    fuente = b.selectbox("Fuentes oficiales donde buscar", list(FUENTES), key="inv_fuente")
    clases, consejo = FUENTES[fuente]
    b.caption(consejo)
    st.caption("Búsqueda por palabras (FTS5), no por significado. **Desempeño medido:** en la evaluación independiente la página correcta estuvo entre las cinco primeras en menos "
               "de la mitad de las preguntas, y este paquete (1.2) no fue evaluado. Son páginas que **podrían** ser pertinentes, no respuestas.")
    if not pregunta:
        st.info("Escribe términos concretos. Para una calculadora, la vía segura es «Metodología del motor»: no depende del buscador.")
        return []
    citas: list[tuple[str, int]] = []
    for titulo, cl in (("Normativa y fuentes oficiales", clases), ("Cómo lo calcula FRI", {"documentacion_interna_fri"})):
        p._titulo_panel(titulo, "Páginas que podrían ser pertinentes")
        r = k.biblioteca().recuperar(pregunta, k=5 if titulo.startswith("Norm") else 3, clases=cl)
        cob = r["cobertura"]
        faltan = [x for x in cob["limitaciones"] if x.startswith("Términos")]
        if not r["resultados"] or cob["suficiencia_lexica_no_calibrada"] == "baja" or faltan:
            st.warning("La biblioteca podría no cubrir esta pregunta." + (f" {faltan[0]}." if faltan else "") + " Esta señal no está calibrada: avisa, no decide.")
        for i, x in enumerate(r["resultados"]):
            _resultado(x, i)
            citas.append((x["documento"]["id"], x["pagina"]))
        if r["evidencia_complementaria"]:
            with st.expander(f"Evidencia complementaria ({len(r['evidencia_complementaria'])})"):
                for x in r["evidencia_complementaria"]:
                    st.markdown(f"**{x['motivo'].capitalize()}:** {x['cita']}")
    return citas


def _documentos() -> list[tuple[str, int]]:
    docs = k.documentos(referencias=True)
    tipos = {"Todas": None, **{d["etiqueta"]: d["clase"] for d in docs}}
    clase = st.selectbox("Tipo de fuente", list(tipos), key="inv_tipo")
    visibles = [d for d in docs if tipos[clase] in (None, d["clase"])]
    d = {x["id"]: x for x in visibles}[st.selectbox("Documento", [x["id"] for x in visibles], key=f"inv_doc_{clase}",
                                                    format_func=lambda i: next(x["titulo"] + ("" if x["texto"] else " (solo referencia)") for x in visibles if x["id"] == i))]
    st.markdown(_etiqueta(d["etiqueta"], _color(d["clase"])), unsafe_allow_html=True)
    st.caption(f"{d['institucion'] or d['atribucion']} · {d['jurisdiccion'] or ''} · idioma {d['idioma']} · versión: {d['version']}")
    usos = [n for n in grafo.NODOS.values() if any(f[0] == d["id"] for f in n.fuentes)]
    if not d["texto"]:
        _referencia(d)
        if usos:
            st.markdown("**Conceptos que citan este documento:** " + " · ".join(f"[{n.nombre}]({grafo.enlace(n)})" for n in usos))
        return []
    indice = k.indice_de(d["id"])
    elegida = st.selectbox(f"{d['unidad'].capitalize()}", [n for n, _ in indice], format_func=lambda n: f"{n} · {dict(indice)[n]}", key=f"inv_pag_{d['id']}")
    pag = k.pagina(d["id"], elegida)
    _literal(pag, 560)
    _pie(d, pag)
    if usos:
        st.markdown("**Conceptos que citan este documento:** " + " · ".join(f"[{n.nombre}]({grafo.enlace(n)})" for n in usos))
    return [(d["id"], elegida)]


def _metodologia_motor() -> list[tuple[str, int]]:
    nombres = {i: motor.api.explicar(i) for i in motor.INSTRUMENTOS_PUBLICADOS}
    ins = st.selectbox("Instrumento del Financial Pricing Engine", list(nombres), format_func=lambda i: f"{i.replace('_', ' ')} · {nombres[i]['familia']}", key="inv_instr")
    e = nombres[ins]
    st.markdown(f"**Modelo.** {e['modelo']}")
    st.markdown("**Campos del contrato:** " + "; ".join(f"{a} ({b})" for a, b in e["campos"].items()))
    st.markdown("**Limitaciones declaradas por el motor**\n" + "\n".join(f"- {x}" for x in e["limitaciones"]))
    docs = [d for d in k.biblioteca().metodologia(ins) if d["motor"].get("estado") != "EXPERIMENTAL"]
    secciones = [(d["documento"], s["seccion"], f"{d['titulo'].split('. ')[-1][:60]} · {s['titulo'][:80]}") for d in docs for s in d["secciones"]]
    i = st.selectbox("Sección", range(len(secciones)), format_func=lambda j: secciones[j][2], key=f"inv_sec_{ins}")
    pag = k.pagina(*secciones[i][:2])
    _literal(pag, 480)
    st.caption(f"{pag['cita']}. {k.ETIQUETAS['documentacion_interna_fri']}.")
    distintas = {d["motor"]["version"] for d in docs} - {e["version_motor"]["version"]}
    if distintas:
        st.warning(f"La documentación describe el motor {', '.join(distintas)} y el instalado es {e['version_motor']['version']}.")
    nodo = grafo.nodo_del_instrumento(ins)
    if nodo:
        st.markdown(f"**Conexiones de [{nodo.nombre}]({grafo.enlace(nodo)})**\n" + "\n".join(grafo.lineas(nodo)))
    return [secciones[i][:2]]


# ---------------------------------------------------------------------------
# Observatorio regulatorio
# ---------------------------------------------------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def _circulares(doc_id: str) -> list[dict]:
    return k.circulares_por_hoja(doc_id)


# Lectura de cada norma (hecha sobre el texto del paquete): disposición pertinente, alcance, por qué importa y conceptos que conecta.
NORMAS = {
    grafo.CMF_MERC: {"disposicion": "Numerales 3.1 (tasas), 3.2 (monedas), 3.3 (materias primas), 3.4 (acciones) y 3.5 (opciones)", "alcance": "Bancos en Chile; instrumentos del libro de negociación (moneda: todo el balance)",
                     "importa": "Convierte las sensibilidades de una mesa en capital: los derivados entran por su posición neta y las opciones, por delta, gamma y vega.",
                     "conceptos": ["ran-21-7", "riesgo-tasa", "riesgo-cambiario", "gamma", "vega"], "fuentes": ((grafo.CMF_MERC, 1), (grafo.CMF_MERC, 3), (grafo.CMF_MERC, 10))},
    grafo.CMF_CRED: {"disposicion": "Numeral 2.3 (equivalente de crédito) y numeral 5 (compensación y garantías)", "alcance": "Bancos en Chile",
                     "importa": "Un derivado consume capital por riesgo de contraparte aunque hoy valga cero: se suma un monto según nocional, tipo y plazo. Los convenios de compensación pueden reducirlo.",
                     "conceptos": ["ran-21-6", "riesgo-contraparte", "irs", "swap-uf", "ccs", "forward-fx"], "fuentes": ((grafo.CMF_CRED, 2), (grafo.CMF_CRED, 3), (grafo.CMF_CRED, 21))},
    grafo.CMF_PAT: {"disposicion": "Títulos I y II: ajustes y componentes del patrimonio efectivo", "alcance": "Bancos en Chile", "importa": "Define el capital con que se cubren los activos ponderados por riesgo.",
                    "conceptos": ["ran-21-1"], "fuentes": ((grafo.CMF_PAT, 1),)},
    grafo.CMF_OPE: {"disposicion": "Numerales 1 y 2: método estandarizado e indicador de negocio", "alcance": "Bancos en Chile", "importa": "El riesgo operacional también consume capital y no admite metodologías internas.",
                    "conceptos": ["ran-21-8"], "fuentes": ((grafo.CMF_OPE, 1),)},
    grafo.CMF_CONT: {"disposicion": "Capítulo A-2: reajustabilidad y derivados incorporados; opción NIIF 9 o NIC 39 en coberturas", "alcance": "Bancos en Chile",
                     "importa": "Conecta la valorización con los estados financieros. Remite a las NIIF, cuyo texto la biblioteca no contiene.", "conceptos": ["cnc", "uf"], "fuentes": ((grafo.CMF_CONT, 6), (grafo.CMF_CONT, 11))},
    grafo.FED_MOD: {"disposicion": "Validación y seguimiento de modelos (sección V)", "alcance": "Organizaciones bancarias supervisadas en EE. UU.; guía, no norma", "importa": "Referencia para documentar límites y validar un motor de valorización.",
                    "conceptos": ["sr-26-2", "riesgo-modelo", "black-scholes"], "fuentes": ((grafo.FED_MOD, 1), (grafo.FED_MOD, 9)), "cambio": "Emitida el 17-04-2026: reemplaza a las cartas SR 11-7 (2011) y SR 21-8."},
    grafo.SACCR: {"disposicion": "Costo de reposición y exposición futura potencial", "alcance": "Bancos supervisados en EE. UU.", "importa": "Sirve para comparar métodos. No equivale al RAN 21-6 ni se aplica en Chile.",
                  "conceptos": ["sa-ccr", "ran-21-6"], "fuentes": ((grafo.SACCR, 14), (grafo.SACCR, 24)), "cambio": "Regla final de 2020; la corrección es un documento aparte."},
    "us-fr-sa-ccr-correccion-2020": {"disposicion": "Correcciones a la regla final", "alcance": "Bancos supervisados en EE. UU.", "importa": "Debe leerse junto con la regla final.", "conceptos": ["sa-ccr"],
                                     "fuentes": (("us-fr-sa-ccr-correccion-2020", 1),), "cambio": "Corrige la regla final; efectiva desde el 17-09-2020."},
    grafo.FED_OBJ: {"disposicion": "Objetivos de máximo empleo y estabilidad de precios", "alcance": "Política monetaria de EE. UU.; no es una norma", "importa": "Explica cómo la Fed interpreta su mandato, que influye en las tasas del Tesoro.",
                    "conceptos": ["fed-funds"], "fuentes": ((grafo.FED_OBJ, 1),), "cambio": "Última revisión publicada el 22-08-2025; reafirmada con vigencia desde el 27-01-2026."},
    grafo.FED_MAN: {"disposicion": "Secciones 4315 (FRA), 4320 (futuros), 4325 (swaps), 4330 (opciones) y 4335 (swaps de monedas)", "alcance": "Manual de examinadores de EE. UU.; histórico",
                    "importa": "Buena descripción de instrumentos y usos. NO acredita convenciones vigentes.", "conceptos": ["fra", "irs", "ccs", "opcion", "futuro"], "fuentes": ((grafo.FED_MAN, 587), (grafo.FED_MAN, 598)),
                    "cambio": "Documento histórico: 1998, con última actualización declarada en julio de 2011."},
}
BRECHAS = [
    ("NIIF 9, 13 y 7", "Sin texto en la biblioteca (derechos reservados): FRI no puede afirmar un tratamiento contable."),
    ("Definiciones ISDA", "Requieren licencia: no están."),
    ("Reglas oficiales de ICP, ICP Real y TAB (CBF)", "No incorporadas. La metodología de FRI explica su método, no la regla del administrador."),
    ("Compensación central (ComDer; BCCh, Cap. III.D.2)", "No incorporada. El RAN 21-6 solo trata su efecto en el equivalente de crédito."),
    ("RAN 21-1 y 21-6", "La ficha de la biblioteca registra una consulta pública de agosto de 2026 que propone modificarlos. No se comprobó si ya hay norma definitiva."),
    ("RAN 21-10", "La ficha de la biblioteca indica que rige desde el 01-01-2028. Su texto no está en este paquete."),
]


def regulacion(_cargadores: dict) -> None:
    p._titulo_panel("Qué cambió y por qué importa", "Seguimiento curado, no automático")
    if not _biblioteca_lista():
        _brechas()
        return
    fichas = {d["id"]: d for d in k.documentos(referencias=True) if d["clase"] != "documentacion_interna_fri"}
    solo_ref = sum(not f["texto"] for f in fichas.values())
    st.caption(f"{len(fichas)} documentos oficiales ({len(fichas) - solo_ref} con su texto en FRI, {solo_ref} solo como referencia), descargados entre el 27-11 y el 03-12-2026. FRI **no** vigila cambios normativos: antes de usar una disposición, comprueba su vigencia en la fuente oficial.")
    jur = st.segmented_control("Jurisdicción", ["Todas", "Chile", "Estados Unidos"], default="Todas", key="reg_jur") or "Todas"
    novedades = []
    for i, f in fichas.items():
        chile = f["clase"] == "normativa_oficial"
        if (jur == "Chile" and not chile) or (jur == "Estados Unidos" and chile):
            continue
        circ = _circulares(i) if chile and f["texto"] else []
        novedades.append((circ[0]["fecha"] if circ else (f["fecha"] or ""), i, f, circ))
    novedades.sort(key=lambda x: x[0], reverse=True)
    for _, i, f, circ in novedades:
        if i in NORMAS:
            _norma(i, f, circ)
    _brechas()


def _texto_cambio(f: dict, n: dict, circ: list[dict]) -> str:
    if n.get("cambio"):
        return n["cambio"]
    if not f["texto"]:
        return "Solo referencia: FRI no publica su texto, así que no identifica las circulares que lo modificaron. Revísalo en la fuente oficial."
    if circ:
        u = circ[0]
        return (f"La Circular N° {u['circular']} ({p._fecha(u['fecha'])}) es la más reciente en el texto: figura en {len(u['hojas'])} de {f['paginas']} hojas ({', '.join(map(str, u['hojas']))}). "
                "La biblioteca no tiene la versión anterior, así que no puede decir qué frase cambió.")
    return "El texto no identifica circulares por hoja; se muestra la versión declarada."


def _norma(i: str, f: dict, circ: list[dict]) -> None:
    n = NORMAS[i]
    with st.container(border=True):
        st.markdown(_etiqueta(f["etiqueta"], _color(f["clase"])) + (" " + _etiqueta("Histórica", T["negativo"]) if "historica" in (f["vigencia"] or "") else ""), unsafe_allow_html=True)
        st.markdown(f"#### {f['titulo']}")
        a, b = st.columns([1.3, 1], gap="medium")
        a.markdown(f"**Qué cambió.** {_texto_cambio(f, n, circ)}")
        a.markdown(f"**Por qué importa.** {n['importa']}")
        a.markdown("**Instrumentos y conceptos relacionados:** " + " · ".join(f"[{grafo.NODOS[x].nombre}]({grafo.enlace(grafo.NODOS[x])})" for x in n["conceptos"]))
        b.markdown(f"**Institución:** {f['institucion']}  \n**Jurisdicción:** {f['jurisdiccion']}  \n**Fecha del documento:** {f['fecha'] or 'no declarada'}  \n"
                   f"**Versión:** {f['version']}  \n**Disposición pertinente:** {n['disposicion']}  \n**Alcance:** {n['alcance']}")
        st.caption(f"**Vigencia declarada:** {f['vigencia'] if f['vigencia'] != 'no_aplica' else 'no aplica (guía o declaración, no una norma)'}" + (f" · [Fuente oficial]({f['url']})" if (f["url"] or "").startswith("https://") else ""))
        if not f["texto"]:
            _referencia(f, n["fuentes"][0][1] if n["fuentes"] else None)
            return
        with st.expander("Leer la disposición"):
            numero = st.selectbox("Página", [x[1] for x in n["fuentes"]], key=f"reg_pag_{i}")
            pag = k.pagina(i, numero)
            _literal(pag, 360)
            st.caption(pag["cita"])
            if circ:
                st.dataframe(pd.DataFrame([{"Circular": x["circular"], "Fecha": x["fecha"], "Hojas": ", ".join(map(str, x["hojas"]))} for x in circ]), hide_index=True, use_container_width=True)


def _brechas() -> None:
    p._titulo_panel("Lo que la biblioteca no cubre", "Para no confundir ausencia con inexistencia")
    st.markdown("\n".join(f"- **{a}.** {b}" for a, b in BRECHAS))


# ---------------------------------------------------------------------------
# Investigaciones guardadas
# ---------------------------------------------------------------------------
def nuevo_expediente(titulo: str, tipo: str, notas: str, supuestos: str, citas: list[str], sol: dict | None, resultado: dict | None, previo: dict | None, ahora: datetime) -> dict:
    """Expediente serializable. Si continúa uno anterior, la versión previa pasa completa a «historial»: no se sobrescribe."""
    version = (previo or {}).get("version", 0) + 1
    historial = [*(previo or {}).get("historial", []), {x: y for x, y in previo.items() if x != "historial"}] if previo else []
    return {"formato": "fri-expediente", "version_formato": VERSION_EXPEDIENTE, "titulo": titulo, "tipo": tipo, "version": version, "guardado": ahora.isoformat(timespec="minutes"),
            "notas": notas, "supuestos": supuestos, "referencias": citas, "solicitud_motor": sol, "resultado_motor": resultado, "historial": historial}


def leer_expediente(datos: bytes) -> dict:
    """Valida un archivo subido. ValueError con un motivo legible si no es un expediente de FRI."""
    if len(datos) > MAX_EXPEDIENTE:
        raise ValueError("el archivo es demasiado grande")
    try:
        e = json.loads(datos.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as x:
        raise ValueError("no es un archivo JSON válido") from x
    if not isinstance(e, dict) or e.get("formato") != "fri-expediente" or e.get("version_formato") != VERSION_EXPEDIENTE:
        raise ValueError("no es un expediente de FRI de esta versión")
    if not isinstance(e.get("version"), int) or not isinstance(e.get("historial"), list) or any(not isinstance(e.get(x), str) for x in ("titulo", "tipo", "notas", "supuestos", "guardado")) \
            or not isinstance(e.get("referencias"), list):
        raise ValueError("al expediente le faltan campos o tienen otro formato")
    return e


def reproducir(e: dict) -> tuple[bool, str] | None:
    """Vuelve a valorizar la solicitud guardada y compara. None si el expediente no trae una valorización."""
    if not e.get("solicitud_motor"):
        return None
    r = motor.api.valorizar(e["solicitud_motor"])
    if not r["ok"]:
        return False, f"El motor rechazó la solicitud: {r['error']['mensaje']}"
    antes, hoy = (e.get("resultado_motor") or {}).get("valor"), r["resultado"]["valor"]
    if not isinstance(antes, (int, float)):
        return False, "El expediente no guarda el valor con que comparar."
    igual = abs(antes - hoy) <= 1e-8 * max(1.0, abs(antes))
    return igual, f"Guardado {c.num(antes, 2)} · recalculado {c.num(hoy, 2)} {r['resultado']['moneda']} (motor {r['version_motor']['version']})."


def guardadas(_cargadores: dict) -> None:
    st.info("Tus expedientes se guardan **en tu equipo**, como archivos. FRI es un sitio público sin usuarios: almacenarlos en el servidor expondría tus notas. Una biblioteca en línea exigiría una tabla nueva "
            "en la base y autenticación, que requieren tu autorización.")
    izq, der = st.columns(2, gap="medium")
    with der, st.container(border=True):
        p._titulo_panel("Abrir un expediente", "Continuar, comprobar o comparar versiones")
        archivo = st.file_uploader("Archivo .json de FRI", type=["json"], key="exp_archivo")
        previo = None
        if archivo is not None:
            try:
                previo = leer_expediente(archivo.getvalue())
            except ValueError as x:
                st.error(f"No se pudo abrir: {x}.")
        if previo:
            st.markdown(f"**{previo['titulo']}** · {previo['tipo']} · versión {previo['version']} · {previo['guardado']}")
            st.text(previo["notas"])
            if previo["supuestos"]:
                st.text("Supuestos: " + previo["supuestos"])
            for x in previo["referencias"]:
                st.text(f"• {x}")
            res = reproducir(previo)
            if res:
                (st.success if res[0] else st.warning)(("El resultado se reproduce. " if res[0] else "El resultado NO coincide o no se pudo reproducir. ") + res[1])
            for v in reversed(previo["historial"]):
                with st.expander(f"Versión {v.get('version')} · {v.get('guardado')}"):
                    st.text(str(v.get("notas", "")))
    with izq, st.container(border=True):
        p._titulo_panel("Guardar" if not previo else f"Guardar la versión {previo['version'] + 1}", "Guardado manual")
        clave = f"{previo['titulo']}_{previo['version']}" if previo else "nuevo"
        titulo = st.text_input("Título", value=previo["titulo"] if previo else "", max_chars=120, key=f"exp_titulo_{clave}")
        tipos = ["Investigación académica", "Expediente técnico"]
        tipo = st.selectbox("Tipo", tipos, index=tipos.index(previo["tipo"]) if previo and previo["tipo"] in tipos else 0, key=f"exp_tipo_{clave}")
        notas = st.text_area("Análisis", value=previo["notas"] if previo else "", height=160, key=f"exp_notas_{clave}")
        supuestos = st.text_area("Supuestos y limitaciones", value=previo["supuestos"] if previo else "", height=80, key=f"exp_sup_{clave}")
        refs = st.text_area("Referencias (una por línea)", value="\n".join(previo["referencias"]) if previo else "", height=80, key=f"exp_refs_{clave}")
        sol = previo.get("solicitud_motor") if previo else None
        resultado = previo.get("resultado_motor") if previo else None
        if not sol:
            st.caption("Para guardar una valorización reproducible, usa «Guardar como expediente» en Derivados → «Comprender esta valorización» y ábrela aquí para agregar tu análisis.")
        if titulo.strip() and notas.strip():
            e = nuevo_expediente(titulo.strip(), tipo, notas, supuestos, [x.strip() for x in refs.splitlines() if x.strip()], sol, resultado, previo, reloj.ahora_santiago())
            st.download_button(f"Guardar versión {e['version']} en mi equipo", json.dumps(e, ensure_ascii=False, indent=1).encode("utf-8"),
                               f"fri_expediente_v{e['version']}.json", "application/json", type="primary")
        else:
            st.caption("Escribe un título y un análisis para poder guardar.")
