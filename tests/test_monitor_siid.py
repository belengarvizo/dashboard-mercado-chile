"""Monitor SIID ampliado (08-12-2026): catálogo generado desde los cuadros oficiales, cron no crítico y semanal, cálculos puros
del monitor y la conexión acotada con el Financial Pricing Engine. Offline."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
from datetime import date

import pandas as pd

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import fuente_bde as b  # noqa: E402
from fri2 import monitor_siid as m  # noqa: E402


def test_catalogo_ampliado_sin_duplicados_y_con_codigos_oficiales():
    cods = [d["codigo"] for d in b.CATALOGO_AMPLIADO]
    assert len(cods) == len(set(cods)) and not set(cods) & {d["codigo"] for d in b.CATALOGO}
    assert all(c.startswith(("F099.DER.", "F029.DER.")) for c in cods)
    grupos = {d["grupo"] for d in b.CATALOGO_AMPLIADO}
    for g in ("vencimientos", "contrapartes", "sectores", "no_residentes", "tasas_camara", "ois_swaps_basis", "posicion_neta_diaria",
              "productos_basicos", "instrumentos"):
        assert f"monitor:{g}" in grupos
    assert {d["unidad"] for d in b.CATALOGO_AMPLIADO} <= {"millones de USD", "miles de millones de CLP", "miles de UF"}


def test_cron_actualiza_el_monitor_solo_los_lunes_y_sin_detener_el_paso():
    import scripts.actualizar_bcch as ab
    jobs = ab._construir_jobs()
    ampliados = [j for j in jobs if j.get("ampliado")]
    assert len(ampliados) == len(b.CATALOGO_AMPLIADO)
    assert ab._toca_siid_ampliado(date(2026, 12, 7)) and not ab._toca_siid_ampliado(date(2026, 12, 8))   # lunes / martes
    import inspect
    fuente = inspect.getsource(ab.actualizar_todas_las_series)
    assert "fallidas_ampliadas.append" in fuente and 'jobs = [j for j in jobs if not j.get("ampliado")]' in fuente


def _macro(cuadro, valores):
    ss = m.series_de(cuadro)
    filas = []
    for d, v in zip(ss, valores):
        filas.append({"nombre": b.nombre(d), "fecha": "2026-10-31", "valor": v})
    return pd.DataFrame(filas), ss


def test_perfil_de_vencimientos_toma_la_rama_pedida():
    macro, ss = _macro("DER_BM_PPR_01", list(range(1, 21)))
    pv = m.perfil(macro, "DER_BM_PPR_01", "Monto vigente total")
    assert len(pv) >= 9 and pv["tramo"].iloc[0] == "Hasta 7 días"
    assert all("total" in s["etiqueta"] for s in ss if s["codigo"] in set(pv["codigo"]))


def test_pv01_teorico_crece_con_el_plazo_y_usa_el_motor():
    pv = m.pv01_por_tramo(4.5, "2026-12-02", ["Hasta 2 años", "Mayor de 2 años", "mayor a 10 años"])
    assert pv["Hasta 2 años"] < pv["Mayor de 2 años"] < pv["mayor a 10 años"]
    assert 30_000 < pv["Hasta 2 años"] < 150_000                                 # orden de magnitud de 1.000 MM × ~1 año × 1 pb
