"""Entrega 3 de FRI: informe semanal de mercados, su archivo inalterable y su conexión con Inicio e Informes (offline).

QUÉ SE PRUEBA
    - La edición se arma solo con datos hasta la fecha de corte, en el orden de secciones acordado, y el PDF tiene 3 o 4 páginas.
    - Sin datos, la edición lo dice y no inventa cifras.
    - El archivo nunca reemplaza una edición y no muestra un PDF que no coincide con su huella.
    - Inicio e Informes muestran la última edición del archivo; sin ediciones, lo dicen.
    - El generador no está en el cron ni llama a modelos externos."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import archivo_semanal as arch  # noqa: E402
import informe_semanal as isem  # noqa: E402

CORTE = "2026-11-20"
SECCIONES = ["Indicadores clave", "Economía chilena", "Política monetaria, tasas y curvas", "Entorno internacional", "Divisas y materias primas",
             "Mercados financieros y riesgos", "Implicancias para derivados", "Regulación pertinente", "Perspectivas y agenda"]


def _macro(con_futuro=False) -> pd.DataFrame:
    """Series inventadas para probar la edición; con_futuro agrega un valor imposible (777777) después del corte."""
    import catalogo_fx as cfx
    import fri.macro as fm
    import fri.panoramas as fp
    import renta_fija_ui as rfui
    nombres = sorted(fm.SERIES_USADAS | rfui.NOMBRES_USADOS | {cfx.NOMBRE_COBRE, cfx.NOMBRE_TASA_CHILE, cfx.NOMBRE_TASA_EEUU,
                                                               cfx.NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, fp.NOMBRE_TREASURY_10, fp.NOMBRE_IPC})
    rng, partes = np.random.default_rng(3), []
    for n in nombres:
        mensual = any(x in n for x in ("IMACEC", "IPC", "desocupación", "UNRATE", "OCDE"))
        f = pd.date_range("2020-01-01", "2026-10-01", freq="MS") if mensual else pd.bdate_range("2020-01-01", CORTE)
        partes.append(pd.DataFrame({"nombre": n, "fecha": f.date, "valor": 5 + np.cumsum(rng.normal(0, .02, len(f)))}))
        if con_futuro:
            partes.append(pd.DataFrame({"nombre": [n], "fecha": [pd.Timestamp("2026-11-27").date()], "valor": [777777.0]}))
    return pd.concat(partes)


def _textos(ed) -> str:
    partes = list(ed.resumen)
    for _, piezas in ed.secciones:
        for x in piezas:
            partes.append(getattr(x, "text", "") or "")
    return " ".join(partes)


# ---------------------------------------------------------------------------
# La edición
# ---------------------------------------------------------------------------
def test_la_edicion_tiene_las_secciones_en_orden_y_un_pdf_de_3_a_4_paginas():
    ed = isem.construir(_macro(), None, None, CORTE, prueba=True)
    titulos = [t for t, _ in ed.secciones]
    assert [t for t in titulos if t in SECCIONES] == SECCIONES, titulos
    assert ed.resumen and ed.lunes.isoformat() == "2026-11-16" and ed.domingo.isoformat() == "2026-11-22"
    assert 3 <= isem.paginas(isem.pdf(ed)) <= 4


def test_no_usa_datos_posteriores_al_corte():
    texto = _textos(isem.construir(_macro(con_futuro=True), None, None, CORTE, prueba=True))
    assert "777" not in texto.replace(",", "")


def test_sin_datos_lo_dice_y_no_inventa_cifras():
    ed = isem.construir(pd.DataFrame(columns=["nombre", "fecha", "valor"]), None, None, CORTE, prueba=True)
    texto = _textos(ed)
    assert "no disponibles" in texto.lower()
    assert 1 <= isem.paginas(isem.pdf(ed)) <= 4


def test_el_brief_de_la_semana_solo_cita_ediciones_de_esa_semana():
    briefs = pd.DataFrame({"fecha": ["2026-11-13", "2026-11-17", "2026-11-19", "2026-11-23"], "contenido": ["a", "b", "c", "d"],
                           "generado_en": pd.Timestamp("2026-11-20")})
    texto = _textos(isem.construir(_macro(), None, briefs, CORTE, prueba=True))
    assert "17-11, 19-11" in texto and "13-11" not in texto and "23-11" not in texto


# ---------------------------------------------------------------------------
# El archivo
# ---------------------------------------------------------------------------
@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    monkeypatch.setenv("FRI_ARCHIVO_SEMANAL", str(tmp_path))
    return tmp_path


def _publicar(lunes="2026-11-16", prueba=True, datos=b"%PDF-1.4 prueba"):
    return arch.publicar(datos, lunes, "2026-11-22", "2026-11-20", "Informe semanal de mercados", ["**Uno.** dos"], 3, prueba)


def test_el_archivo_guarda_la_huella_y_no_reemplaza(carpeta):
    e = _publicar()
    assert arch.leer(e) == b"%PDF-1.4 prueba" and arch.ediciones() == [(e, True)]
    with pytest.raises(FileExistsError):
        _publicar(datos=b"otra")
    assert arch.leer(e) == b"%PDF-1.4 prueba"


def test_un_pdf_alterado_no_se_entrega(carpeta):
    e = _publicar()
    (carpeta / e.archivo).write_bytes(b"alterado")
    assert arch.ediciones() == [(e, False)]
    with pytest.raises(ValueError):
        arch.leer(e)


def test_las_ediciones_van_de_la_mas_reciente_a_la_mas_antigua(carpeta):
    _publicar("2026-11-09")
    _publicar("2026-11-16")
    assert [e.lunes for e, _ in arch.ediciones()] == ["2026-11-16", "2026-11-09"]


def test_el_repositorio_no_trae_ediciones_de_prueba():
    import json
    indice = arch.REPO / "informes" / "semanal" / "indice.json"
    assert not indice.exists() or not any(d["prueba"] for d in json.loads(indice.read_text(encoding="utf-8")))


# ---------------------------------------------------------------------------
# Inicio e Informes
# ---------------------------------------------------------------------------
def _app(seccion, pestaña, carpeta):
    import os
    import pandas as pd
    import streamlit as st
    import fri.interfaz as fri
    os.environ["FRI_INTERFAZ"] = "fri"
    os.environ["FRI_ARCHIVO_SEMANAL"] = carpeta
    st.query_params["s"] = seccion
    st.session_state.setdefault(f"fri_pestana_{seccion}", pestaña)
    vacio = {"macro": lambda: pd.DataFrame(columns=["nombre", "fecha", "valor"]),
             "precios": lambda *a, **k: pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"]),
             "briefs": lambda: pd.DataFrame(columns=["fecha", "contenido", "generado_en"])}
    meta = pd.DataFrame({"fuente": ["bcch"], "ultima_actualizacion": [pd.Timestamp("2026-11-24 21:00")]})
    fri.navegar(lambda: meta, "Autora", cargadores=vacio)


def _correr(seccion, pestaña, carpeta) -> AppTest:
    at = AppTest.from_function(_app, args=(seccion, pestaña, str(carpeta)), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def _texto(at) -> str:
    return " ".join(x.value for tipo in (at.markdown, at.caption, at.info, at.warning) for x in tipo)


def test_inicio_muestra_la_ultima_edicion(carpeta):
    _publicar()
    texto = _texto(_correr("inicio", "", carpeta))
    assert "Semana del 16-11 al 22-11-2026" in texto and "Uno. dos" in texto and "PRUEBA" in texto
    assert "?s=informes&amp;p=informe" in texto or "?s=informes&p=informe" in texto


def test_inicio_sin_ediciones_lo_dice(carpeta):
    texto = _texto(_correr("inicio", "", carpeta))
    assert "Sin análisis publicado" in texto and "Sin ediciones publicadas" in texto


def test_informe_semanal_ofrece_la_descarga(carpeta):
    _publicar()
    at = _correr("informes", "Informe semanal", carpeta)
    assert "EDICIÓN DE PRUEBA" in _texto(at)
    assert any(getattr(x, "label", "") == "Descargar PDF" for x in at.get("download_button"))


def test_el_archivo_no_ofrece_un_pdf_alterado(carpeta):
    e = _publicar()
    (carpeta / e.archivo).write_bytes(b"alterado")
    at = _correr("informes", "Archivo de informes", carpeta)
    assert "no coincide con su huella" in _texto(at)
    assert not list(at.get("download_button"))


# ---------------------------------------------------------------------------
# Automatización
# ---------------------------------------------------------------------------
def test_el_generador_no_esta_en_el_cron_ni_llama_a_modelos_externos():
    todo = open(os.path.join(RAIZ, "scripts", "actualizar_todo.py"), encoding="utf-8").read()
    assert "informe_semanal" not in todo
    for f in ("informe_semanal.py", "archivo_semanal.py", os.path.join("scripts", "generar_informe_semanal.py")):
        codigo = open(os.path.join(RAIZ, f), encoding="utf-8").read().lower()
        assert "genai" not in codigo and "gemini" not in codigo and "anthropic" not in codigo, f
