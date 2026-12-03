"""Entrega 3 de FRI: informe semanal de mercados, su archivo inalterable y su conexión con Inicio e Informes (offline).

QUÉ SE PRUEBA
    - La edición se arma solo con datos hasta la fecha de corte, en el orden de secciones acordado, y el PDF tiene 3 o 4 páginas.
    - Sin datos, la edición lo dice y no inventa cifras.
    - El archivo nunca reemplaza una edición y no muestra un PDF que no coincide con su huella.
    - Inicio e Informes muestran la última edición del archivo; sin ediciones, lo dicen.
    - La publicación automática está apagada por defecto, respeta el horario de Chile, no duplica y, si falla, no escribe nada.
    - El generador no llama a modelos externos."""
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
    domingo = (pd.Timestamp(lunes) + pd.Timedelta(days=6)).date().isoformat()
    return arch.publicar(datos, lunes, domingo, "2026-11-20", "Informe semanal de mercados", ["**Uno.** dos"], 3, prueba)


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


def test_el_repositorio_no_guarda_ediciones():
    """Git no es el almacenamiento de las ediciones: ni carpeta de informes ni PDF de ediciones en el repositorio."""
    assert not (arch.Path(isem.__file__).parent / "informes").exists()


def test_una_correccion_es_una_version_nueva_y_la_anterior_queda(carpeta):
    v1 = _publicar(prueba=False)
    v2 = arch.publicar(b"%PDF-1.4 corregida", "2026-11-16", "2026-11-22", "2026-11-20", "Informe semanal de mercados", ["x"], 3, False, correccion=True)
    assert (v1.version, v2.version) == (1, 2) and v1.id == "IS-2026-11-22-v1" and v2.id == "IS-2026-11-22-v2"
    assert arch.leer(v1) == b"%PDF-1.4 prueba" and [e.id for e, _ in arch.ediciones()] == ["IS-2026-11-22-v2", "IS-2026-11-22-v1"]


@pytest.fixture
def base(tmp_path, monkeypatch):
    """La tabla real del modelo en una base SQLite temporal (la protección por disparador es de PostgreSQL y se valida aparte)."""
    from sqlalchemy import create_engine

    from models import InformeSemanal
    engine = create_engine(f"sqlite:///{tmp_path / 'b.sqlite'}")
    monkeypatch.delenv("FRI_ARCHIVO_SEMANAL", raising=False)
    monkeypatch.setattr(arch, "almacen", lambda: arch.Base(engine))
    return engine, InformeSemanal


def test_sin_la_tabla_no_hay_ediciones_y_se_dice_por_que(base):
    assert arch.ediciones() == [] and "falta la migración" in arch.estado()


def test_la_base_guarda_el_pdf_con_su_huella_sin_duplicar(base):
    engine, modelo = base
    modelo.__table__.create(engine)
    e = _publicar(prueba=False)
    assert arch.leer(e) == b"%PDF-1.4 prueba" and arch.existe_semana("2026-11-16")
    with pytest.raises(FileExistsError):
        _publicar(prueba=False)
    with pytest.raises(arch.SinAlmacenamiento, match="prueba"):
        _publicar(prueba=True)
    from sqlalchemy import text
    with engine.begin() as c:      # en SQLite no hay disparador: se simula una alteración para probar la huella
        c.execute(text("UPDATE informes_semanales SET pdf = :p"), {"p": b"alterado"})
    assert arch.ediciones()[0][1] is False
    with pytest.raises(ValueError):
        arch.leer(e)


def test_la_migracion_crea_la_proteccion_contra_reemplazo():
    import crear_tabla_informes_semanales as m
    sql = m.sql_tabla() + " ".join(m.PROTECCION)
    for parte in ("CREATE TABLE IF NOT EXISTS informes_semanales", "UNIQUE (semana_lunes, version)", "BYTEA", "BEFORE UPDATE OR DELETE",
                  "BEFORE TRUNCATE", "RAISE EXCEPTION"):
        assert parte in sql, parte
    assert m.REVERTIR == ["DROP TABLE IF EXISTS informes_semanales", "DROP FUNCTION IF EXISTS informes_semanales_inalterables()"]


def test_la_tabla_no_se_crea_sola_en_el_arranque():
    codigo = open(os.path.join(RAIZ, "app", "dashboard.py"), encoding="utf-8").read()
    assert "create_all" not in codigo and "init_db" not in codigo


# ---------------------------------------------------------------------------
# Publicación automática (apagada por defecto)
# ---------------------------------------------------------------------------
def test_domingo_10_de_santiago_con_cambio_de_horario():
    from datetime import datetime, timezone

    import publicar_informe_semanal as pub
    import reloj
    stgo = lambda y, m, d, h: datetime(y, m, d, h, tzinfo=timezone.utc).astimezone(reloj.ZONA_SANTIAGO)  # noqa: E731
    assert stgo(2026, 12, 6, 13).hour == 10 and pub.toca_publicar(stgo(2026, 12, 6, 13))       # verano: 13:00 UTC = 10:00
    assert stgo(2026, 7, 5, 13).hour == 9 and not pub.toca_publicar(stgo(2026, 7, 5, 13))      # invierno: 13:00 UTC = 09:00
    assert pub.toca_publicar(stgo(2026, 7, 5, 14))                                              # invierno: 14:00 UTC = 10:00
    assert not pub.toca_publicar(stgo(2026, 12, 5, 14))                                         # sábado


def test_apagado_por_defecto_el_cron_hace_lo_de_siempre(monkeypatch):
    from datetime import datetime, timezone

    import publicar_informe_semanal as pub
    monkeypatch.delenv(pub.VARIABLE, raising=False)
    import actualizar_todo as at
    trece, catorce = datetime(2026, 12, 6, 13, tzinfo=timezone.utc), datetime(2026, 12, 6, 14, tzinfo=timezone.utc)
    assert not pub.automatico() and pub.FUENTE not in [p.fuente for p in at.PASOS]
    # El disparo de las 13:00 UTC nunca corre la actualización diaria ni el Brief (no duplica), esté o no activado el informe.
    assert at.pasos_para(trece) == [] and at.pasos_para(catorce) is at.PASOS
    monkeypatch.setenv(pub.VARIABLE, "si")
    assert at.pasos_para(trece) == [at.PASO_SEMANAL]
    assert all(p.fuente != "brief" for p in at.pasos_para(trece))


def _cargar_prueba(macro):
    return lambda: (macro, None, None)


def test_publica_una_vez_por_semana_y_no_duplica(carpeta):
    from datetime import datetime

    import publicar_informe_semanal as pub
    import reloj
    domingo = datetime(2026, 11, 22, 10, 5, tzinfo=reloj.ZONA_SANTIAGO)
    assert "no corresponde" in pub.publicar_semanal(datetime(2026, 11, 21, 10, tzinfo=reloj.ZONA_SANTIAGO), _cargar_prueba(_macro()))
    assert "publicada IS-2026-11-22-v1" in pub.publicar_semanal(domingo, _cargar_prueba(_macro()))
    assert "ya tiene edición" in pub.publicar_semanal(domingo.replace(hour=11), _cargar_prueba(_macro()))
    assert [(e.id, e.prueba, ok) for e, ok in arch.ediciones()] == [("IS-2026-11-22-v1", False, True)]


def test_sin_datos_recientes_no_publica_registra_y_conserva_lo_anterior(carpeta, monkeypatch):
    from datetime import datetime

    import publicar_informe_semanal as pub
    import reloj
    anterior = _publicar("2026-11-09", prueba=False)
    registrados = []
    monkeypatch.setattr(pub, "_registrar", registrados.append)
    viejo = _macro()
    viejo = viejo[pd.to_datetime(viejo["fecha"]) <= "2026-11-05"]
    with pytest.raises(pub.DatosInsuficientes):
        pub.publicar_semanal(datetime(2026, 11, 22, 10, tzinfo=reloj.ZONA_SANTIAGO), _cargar_prueba(viejo))
    assert len(registrados) == 1 and [e.id for e, _ in arch.ediciones()] == [anterior.id]


def test_si_falla_la_generacion_no_escribe_nada_y_registra(carpeta, monkeypatch):
    from datetime import datetime

    import publicar_informe_semanal as pub
    import reloj
    registrados = []
    monkeypatch.setattr(pub, "_registrar", registrados.append)
    monkeypatch.setattr(isem, "pdf", lambda ed: (_ for _ in ()).throw(RuntimeError("reportlab")))
    with pytest.raises(RuntimeError):
        pub.publicar_semanal(datetime(2026, 11, 22, 10, tzinfo=reloj.ZONA_SANTIAGO), _cargar_prueba(_macro()))
    assert registrados and arch.ediciones() == []


def _serie(nombre, fechas):
    return pd.DataFrame({"nombre": nombre, "fecha": pd.to_datetime(fechas).date, "valor": 1.0})


def test_frescura_segun_la_naturaleza_del_dato():
    import catalogo_fx as cfx
    import publicar_informe_semanal as pub
    tpm_antigua = _serie(cfx.NOMBRE_TASA_CHILE, ["2025-01-02"])             # último cambio hace casi dos años: sigue vigente
    obs_viernes = _serie(cfx.NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, ["2026-11-20"])
    assert pub.faltantes(pd.concat([tpm_antigua, obs_viernes]), "2026-11-22") == []              # domingo: el viernes basta
    feriados = _serie(cfx.NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, ["2026-09-16"])                      # 17, 18 y 19 de septiembre sin dato
    assert pub.faltantes(pd.concat([tpm_antigua, feriados]), "2026-09-20") == []
    viejo = _serie(cfx.NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, ["2026-11-10"])
    assert "días hábiles" in pub.faltantes(pd.concat([tpm_antigua, viejo]), "2026-11-22")[0]
    assert pub.faltantes(obs_viernes, "2026-11-22") == [f"{cfx.NOMBRE_TASA_CHILE}: sin datos"]
    futuro = _serie(cfx.NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, ["2026-11-27"])                        # posterior al corte: no cuenta
    assert pub.faltantes(pd.concat([tpm_antigua, futuro]), "2026-11-22")


def test_se_publica_exactamente_el_pdf_revisado(carpeta, tmp_path):
    import hashlib
    import json

    import generar_informe_semanal as gen
    ruta = tmp_path / "revision.pdf"
    ruta.write_bytes(b"%PDF-1.4 revisado")
    ficha = {"lunes": "2026-11-30", "domingo": "2026-12-06", "corte": "2026-12-06", "resumen": ["uno"], "paginas": 3, "prueba": False,
             "sha256": hashlib.sha256(b"%PDF-1.4 revisado").hexdigest()}
    (tmp_path / "revision.pdf.json").write_text(json.dumps(ficha), encoding="utf-8")
    e = gen.publicar_revisado(str(ruta))
    assert e.id == "IS-2026-12-06-v1" and arch.leer(e) == b"%PDF-1.4 revisado"
    ruta.write_bytes(b"%PDF-1.4 otro")
    with pytest.raises(SystemExit, match="no coincide"):
        gen.publicar_revisado(str(ruta))
    ruta.write_bytes(b"%PDF-1.4 revisado")
    (tmp_path / "revision.pdf.json").write_text(json.dumps({**ficha, "prueba": True}), encoding="utf-8")
    with pytest.raises(SystemExit, match="prueba"):
        gen.publicar_revisado(str(ruta))


# ---------------------------------------------------------------------------
# Observado, supuesto y teórico
# ---------------------------------------------------------------------------
def test_la_edicion_distingue_observado_supuesto_y_teorico():
    rng = np.random.default_rng(4)
    f = pd.bdate_range("2025-06-01", CORTE)
    precios = pd.concat([pd.DataFrame({"ticker": t, "fecha": f, "precio_cierre": 100 * np.exp(np.cumsum(rng.normal(0, .01, len(f)))), "volumen": 1})
                         for t, _ in isem.INDICES])
    ed = isem.construir(_macro(), precios, None, CORTE, prueba=False)
    texto = _textos(ed)
    assert "COTIZACIONES OBSERVADAS" in texto and "Cómo leer las cifras" not in texto   # la leyenda va en el PDF, al final
    if "Forward USD/CLP" in texto:
        assert "VALORIZACIÓN TEÓRICA" in texto and "SUPUESTOS" in texto and "OBSERVADO" in texto
    assert 3 <= isem.paginas(isem.pdf(ed)) <= 4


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
def test_el_generador_no_llama_a_modelos_externos():
    for f in ("informe_semanal.py", "archivo_semanal.py", os.path.join("scripts", "generar_informe_semanal.py"),
              os.path.join("scripts", "publicar_informe_semanal.py"), os.path.join("scripts", "crear_tabla_informes_semanales.py")):
        codigo = open(os.path.join(RAIZ, f), encoding="utf-8").read().lower()
        assert "genai" not in codigo and "gemini" not in codigo and "anthropic" not in codigo, f
