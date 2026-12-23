"""API oficial de FRED con clave y CSV público sin ella (23-12-2026). Sin red: requests.get simulado."""
import _guardia_bd  # noqa: F401
import pytest

import scripts.actualizar_bcch as ab


class R:
    def __init__(self, status, json=None, text=""):
        self.status_code, self._json, self.text = status, json, text

    def json(self):
        if self._json is None:
            raise ValueError
        return self._json


@pytest.fixture(autouse=True)
def limpio(monkeypatch):
    monkeypatch.setattr(ab, "_FRED_CLAVE_RECHAZADA", False)
    monkeypatch.delenv("FRED_API_KEY", raising=False)


def test_con_clave_usa_la_api_y_pide_solo_desde_la_fecha(monkeypatch):
    pedidos = []

    def get(url, params, timeout):
        pedidos.append((url, params))
        return R(200, {"observations": [{"date": "2026-12-17", "value": "4.14"}, {"date": "2026-12-18", "value": "."}]})
    monkeypatch.setenv("FRED_API_KEY", " clave-secreta ")
    monkeypatch.setattr(ab.requests, "get", get)
    obs = ab.descargar_serie_fred("DFF", "2026-12-01")
    assert [o["valor"] for o in obs] == [4.14]
    url, params = pedidos[0]
    assert url == ab.FRED_API_URL and params["api_key"] == "clave-secreta" and params["observation_start"] == "2026-12-01"


def test_sin_clave_usa_el_csv_con_fecha_de_inicio(monkeypatch):
    pedidos = []

    def get(url, params, timeout):
        pedidos.append((url, params))
        return R(200, text="observation_date,DFF\n2026-11-30,3.89\n2026-12-01,.\n2026-12-02,3.90")
    monkeypatch.setattr(ab.requests, "get", get)
    assert [o["valor"] for o in ab.descargar_serie_fred("DFF", "2026-12-01")] == [3.9]
    assert pedidos == [(ab.FRED_URL, {"id": "DFF", "cosd": "2026-12-01"})]


def test_clave_rechazada_avisa_sin_mostrar_la_clave_y_sigue_con_el_csv(monkeypatch, capsys):
    pedidos = []

    def get(url, params, timeout):
        pedidos.append(url)
        if url == ab.FRED_API_URL:
            return R(400, {"error_message": "Bad Request. The value for variable api_key is not registered: clave-secreta"})
        return R(200, text="observation_date,DGS10\n2026-12-18,4.98")
    monkeypatch.setenv("FRED_API_KEY", "clave-secreta")
    monkeypatch.setattr(ab.requests, "get", get)
    assert ab.descargar_serie_fred("DGS10", "2026-12-01")[0]["valor"] == 4.98
    assert ab.descargar_serie_fred("DGS2", "2026-12-01") is not None
    salida = capsys.readouterr().out
    assert "rechazó la clave" in salida and "clave-secreta" not in salida and "***" in salida
    assert pedidos == [ab.FRED_API_URL, ab.FRED_URL, ab.FRED_URL]          # la API se deja de intentar en esa corrida


def test_bloqueo_del_csv_da_un_mensaje_claro(monkeypatch):
    monkeypatch.setattr(ab.requests, "get", lambda url, params, timeout: R(403))
    with pytest.raises(ab.FredError, match="403.*FRED_API_KEY"):
        ab.descargar_serie_fred("DFF", "2026-12-01")


def test_falla_de_red_de_la_api_no_expone_la_url_con_la_clave(monkeypatch):
    def get(url, params, timeout):
        raise ab.requests.ConnectionError(f"fallo en {url}?api_key={params.get('api_key')}")
    monkeypatch.setenv("FRED_API_KEY", "clave-secreta")
    monkeypatch.setattr(ab.requests, "get", get)
    with pytest.raises(ab.FredError) as e:
        ab.descargar_serie_fred("DFF", "2026-12-01")
    assert "clave-secreta" not in str(e.value) and e.value.__cause__ is None and e.value.__suppress_context__
