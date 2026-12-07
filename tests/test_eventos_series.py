"""Revisiones y notas oficiales de las series (FRI 2.0, Fase E · migración mínima). Offline: SQLite en memoria.

QUÉ SE PRUEBA
    - Sin la tabla series_macro_eventos (como hoy en producción), guardar_observaciones se comporta exactamente como antes.
    - Con la tabla: un cambio de un valor ya guardado deja la revisión (anterior → nuevo); las notas oficiales se guardan una
      vez, y «Información en revisión» marca la condición preliminar.
    - La migración es aditiva (CREATE ... IF NOT EXISTS; nada de ALTER ni DROP sobre otras tablas)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import actualizar_bcch as a  # noqa: E402
import crear_tabla_eventos_series as mig  # noqa: E402
from models import Base, SerieMacro, SerieMacroEvento  # noqa: E402

COD = "CMF.solvencia.banco_uno"


def _sesion(con_eventos: bool):
    engine = create_engine("sqlite://")
    tablas = [SerieMacro.__table__] + ([SerieMacroEvento.__table__] if con_eventos else [])
    Base.metadata.create_all(engine, tables=tablas)
    return sessionmaker(bind=engine)()


def _guardar(s, valores, notas=None):
    a.guardar_observaciones(s, COD, "CMF · x · Banco Uno", "mensual", [{"fecha": f, "valor": v} for f, v in valores], notas)
    s.commit()


def test_sin_la_tabla_de_eventos_todo_funciona_como_antes():
    s = _sesion(False)
    _guardar(s, [(date(2025, 9, 30), 17.0), (date(2025, 10, 31), 16.0)], {date(2025, 9, 30): "Información en revisión."})
    _guardar(s, [(date(2025, 9, 30), 17.5)])
    assert {(r.fecha, float(r.valor)) for r in s.query(SerieMacro)} == {(date(2025, 9, 30), 17.5), (date(2025, 10, 31), 16.0)}


def test_la_revision_de_un_valor_queda_registrada_con_el_valor_anterior():
    s = _sesion(True)
    _guardar(s, [(date(2025, 9, 30), 17.0), (date(2025, 10, 31), 16.0)])
    _guardar(s, [(date(2025, 9, 30), 17.5), (date(2025, 10, 31), 16.0)])          # solo septiembre cambia
    ev = s.query(SerieMacroEvento).all()
    assert len(ev) == 1 and ev[0].tipo == "revision" and ev[0].fecha == date(2025, 9, 30)
    assert float(ev[0].valor_anterior) == 17.0 and float(ev[0].valor_nuevo) == 17.5
    assert float(s.query(SerieMacro).filter_by(fecha=date(2025, 9, 30)).one().valor) == 17.5   # la serie queda con el valor nuevo


def test_las_notas_oficiales_se_guardan_una_vez_y_marcan_lo_preliminar():
    s = _sesion(True)
    notas = {date(2025, 9, 30): "Información en revisión.",
             date(2025, 10, 31): "Esta institución está afecta a un régimen impositivo distinto que el del resto de la banca."}
    _guardar(s, [(date(2025, 9, 30), 17.0), (date(2025, 10, 31), 16.0)], notas)
    _guardar(s, [(date(2025, 9, 30), 17.0), (date(2025, 10, 31), 16.0)], notas)          # re-corrida: no duplica
    ev = {e.fecha: e for e in s.query(SerieMacroEvento).filter_by(tipo="nota")}
    assert len(ev) == 2
    assert ev[date(2025, 9, 30)].condicion == "preliminar" and ev[date(2025, 10, 31)].condicion is None


def test_la_migracion_es_aditiva():
    sentencias = " ".join(mig.sql()).upper()
    assert "CREATE TABLE IF NOT EXISTS SERIES_MACRO_EVENTOS" in sentencias and "CREATE INDEX IF NOT EXISTS" in sentencias
    assert "ALTER" not in sentencias and "DROP" not in sentencias and "SERIES_MACRO " not in sentencias.replace("SERIES_MACRO_EVENTOS", "")
