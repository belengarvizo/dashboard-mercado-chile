"""Hotfix del incidente del cron del 08-12-2026 (FRI 1.0): verificación previa de la base, token del BCCh fuera de los
errores y corte del paso de acciones ante una falla de conexión. Offline."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys

import pytest
import requests

sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.join(os.path.dirname(__file__), "..", "scripts")]


def test_clasifica_la_falla_de_conexion_sin_datos_sensibles():
    import actualizar_todo as at
    e = Exception('connection to server at "h.example" failed: FATAL:  password authentication failed for user "postgres"')
    assert "autenticación rechazada" in at.clasificar_error_conexion(e)
    assert "tiempo de espera" in at.clasificar_error_conexion(Exception("timeout expired"))
    raro = at.clasificar_error_conexion(ValueError("postgresql://u:secreto@h/db"))
    assert "secreto" not in raro and "ValueError" in raro


def test_sin_base_el_cron_termina_de_inmediato(monkeypatch):
    import actualizar_todo as at
    import models
    monkeypatch.setattr(at.time, "sleep", lambda s: None)

    class _Motor:
        def connect(self):
            raise Exception("password authentication failed")
    monkeypatch.setattr(models, "get_engine", lambda: _Motor())
    with pytest.raises(SystemExit) as salida:
        at.verificar_base()
    assert salida.value.code == 1


def test_el_token_del_bcch_no_aparece_en_el_error(monkeypatch):
    import actualizar_bcch as ab
    monkeypatch.setenv("BCCH_TOKEN", "token-secreto-123")

    def _get(url, params=None, timeout=None):
        completa = requests.Request("GET", url, params=params).prepare().url
        raise requests.ConnectionError(f"Max retries exceeded with url: {completa}")
    monkeypatch.setattr(ab.requests, "get", _get)
    with pytest.raises(RuntimeError) as e:
        ab.descargar_serie("F073.TCO.PRE.Z.D")
    assert "token-secreto-123" not in str(e.value) and e.value.__cause__ is None and e.value.__suppress_context__


def test_una_falla_de_conexion_corta_el_paso_de_acciones():
    import actualizar_acciones as aa
    from sqlalchemy.exc import OperationalError

    class _Sesion:
        def rollback(self):
            pass
    original = aa.descargar_ticker
    aa.descargar_ticker = lambda t, p: (_ for _ in ()).throw(OperationalError("SELECT 1", {}, Exception("conexión")))
    try:
        with pytest.raises(RuntimeError, match="Base de datos no disponible"):
            aa._descargar_y_guardar(_Sesion(), "CHILE.SN", "5d", [])
    finally:
        aa.descargar_ticker = original
