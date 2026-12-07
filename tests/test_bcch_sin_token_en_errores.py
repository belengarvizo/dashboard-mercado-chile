"""G5: un error de la API del BCCh no debe dejar la credencial en el mensaje ni en la traza (actualizar_todo los imprime). Offline."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
import traceback

import pytest
import requests

sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.join(os.path.dirname(__file__), "..", "scripts")]
import actualizar_bcch as ab  # noqa: E402

FALSO = "token-falso-de-prueba-123"


def _con_url(exc):
    def get(url, params=None, timeout=None):
        completa = requests.Request("GET", url, params=params).prepare().url
        assert FALSO in completa                      # la URL real sí lleva el token: por eso no puede salir en el error
        if exc is requests.HTTPError:
            r = requests.Response()
            r.status_code, r.url, r.reason = 401, completa, "Unauthorized"
            return r
        raise exc(f"Max retries exceeded with url: {completa}")
    return get


@pytest.mark.parametrize("exc", [requests.HTTPError, requests.ConnectionError, requests.Timeout])
def test_el_error_de_la_api_no_muestra_el_token(monkeypatch, exc):
    monkeypatch.setenv("BCCH_TOKEN", FALSO)
    monkeypatch.setattr(ab.requests, "get", _con_url(exc))
    with pytest.raises(RuntimeError) as info:
        ab.descargar_serie("F073.TCO.PRE.Z.D")
    traza = "".join(traceback.format_exception(info.value))
    assert FALSO not in str(info.value) and FALSO not in traza and "token=" not in traza
    assert "F073.TCO.PRE.Z.D" in str(info.value)
