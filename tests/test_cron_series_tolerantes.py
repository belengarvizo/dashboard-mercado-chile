"""Incidente del cron del 10-12-2026: un 404 momentáneo de FRED en una serie secundaria (SONIA, IUDSOIA) cortó el paso
«Series del BCCh» y dejó 51 series sin actualizar. Ahora: un reintento por serie, las secundarias que fallan se registran y no
cortan el resto, y el paso falla solo por una serie central del BCCh o por muchas fallas a la vez. Offline (SQLite en memoria)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
from datetime import date

import pytest
import requests

sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.join(os.path.dirname(__file__), "..", "scripts")]


@pytest.fixture
def entorno(monkeypatch):
    import actualizar_bcch as ab
    import models
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    motor = create_engine("sqlite://")
    models.Base.metadata.create_all(motor)
    Sesion = sessionmaker(bind=motor)
    monkeypatch.setattr(ab, "get_session", lambda: Sesion())
    monkeypatch.setattr(ab.time, "sleep", lambda s: None)
    monkeypatch.setattr(ab, "PRESUPUESTO_REFRESH_SEG", -1)          # sin re-sync de historia en estas pruebas
    central = next(iter(ab.SERIES_A_DESCARGAR))
    jobs = [{"codigo": central, "nombre": "Central", "frecuencia": "diaria", "kind": "bcch", "ident": central, "first_date_completo": "2015-01-01"},
            {"codigo": "FRED.IUDSOIA", "nombre": "SONIA", "frecuencia": "diaria", "kind": "fred", "ident": "IUDSOIA", "first_date_completo": "2015-01-01"},
            {"codigo": "FRED.SOFR", "nombre": "SOFR", "frecuencia": "diaria", "kind": "fred", "ident": "SOFR", "first_date_completo": "2015-01-01"}]
    monkeypatch.setattr(ab, "_construir_jobs", lambda: jobs)
    return ab, models, Sesion, central


def _obs():
    return [{"fecha": date(2026, 12, 9), "valor": 1.0}]


def _404():
    return requests.HTTPError("404 Client Error: Not Found for url: https://fred.stlouisfed.org/graph/fredgraph.csv?id=IUDSOIA")


def test_el_404_momentaneo_se_resuelve_con_el_reintento(entorno, monkeypatch):
    ab, models, Sesion, _ = entorno
    intentos = {"IUDSOIA": 0}

    def descargar(job, incremental):
        if job["ident"] == "IUDSOIA":
            intentos["IUDSOIA"] += 1
            if intentos["IUDSOIA"] == 1:
                raise _404()
        return _obs()
    monkeypatch.setattr(ab, "_descargar_job", descargar)
    ab.actualizar_todas_las_series()
    s = Sesion()
    assert intentos["IUDSOIA"] == 2 and s.query(models.SerieMacro).count() == 3
    assert s.query(models.ErrorActualizacion).count() == 0


def test_una_serie_secundaria_caida_no_corta_las_que_vienen_despues(entorno, monkeypatch):
    ab, models, Sesion, _ = entorno

    def descargar(job, incremental):
        if job["ident"] == "IUDSOIA":
            raise _404()
        return _obs()
    monkeypatch.setattr(ab, "_descargar_job", descargar)
    ab.actualizar_todas_las_series()                                       # no lanza: el paso queda OK
    s = Sesion()
    guardadas = {c for (c,) in s.query(models.SerieMacro.codigo_serie)}
    assert "FRED.SOFR" in guardadas and "FRED.IUDSOIA" not in guardadas   # la que venía después sí se actualizó
    errores = s.query(models.ErrorActualizacion).filter_by(fuente="bcch").all()
    assert len(errores) == 1 and "FRED.IUDSOIA" in errores[0].mensaje      # queda registrada, en una sola fila
    assert s.query(models.MetadataActualizacion).filter_by(fuente="bcch").count() == 1


def test_una_serie_central_que_falla_si_marca_el_paso_como_fallido(entorno, monkeypatch):
    ab, models, Sesion, central = entorno

    def descargar(job, incremental):
        if job["codigo"] == central:
            raise RuntimeError("API del BCCh: HTTPError (HTTP 500); URL omitida")
        return _obs()
    monkeypatch.setattr(ab, "_descargar_job", descargar)
    with pytest.raises(RuntimeError, match="central"):
        ab.actualizar_todas_las_series()
    s = Sesion()
    assert {c for (c,) in s.query(models.SerieMacro.codigo_serie)} == {"FRED.IUDSOIA", "FRED.SOFR"}   # igual intentó el resto


def test_muchas_fallas_secundarias_a_la_vez_marcan_el_paso_como_fallido(entorno, monkeypatch):
    ab, models, Sesion, _ = entorno
    monkeypatch.setattr(ab, "MAX_FALLAS_SECUNDARIAS", 1)

    def descargar(job, incremental):
        if job["kind"] == "fred":
            raise requests.ConnectionError("sin red")
        return _obs()
    monkeypatch.setattr(ab, "_descargar_job", descargar)
    with pytest.raises(RuntimeError, match="secundaria"):
        ab.actualizar_todas_las_series()


def test_un_error_al_guardar_en_la_base_sigue_deteniendo_el_paso(entorno, monkeypatch):
    ab, *_ = entorno
    monkeypatch.setattr(ab, "_descargar_job", lambda job, incremental: _obs())

    def guardar(*a, **k):
        raise RuntimeError("la base no responde")
    monkeypatch.setattr(ab, "guardar_observaciones", guardar)
    monkeypatch.setattr(ab, "con_reintentos_db", lambda session, f: f())
    with pytest.raises(RuntimeError, match="la base no responde"):
        ab.actualizar_todas_las_series()


def test_las_centrales_son_las_del_bcch_y_no_las_de_fred_ni_del_siid():
    import actualizar_bcch as ab
    assert ab.es_central({"kind": "bcch", "codigo": "F022.TPM.TIN.D001.NO.Z.D"})
    assert not ab.es_central({"kind": "fred", "codigo": "FRED.IUDSOIA"})
    import fuente_bde
    assert not ab.es_central({"kind": "bcch", "codigo": fuente_bde.CATALOGO[0]["codigo"]})
