"""Controles de calidad de datos (FRI 2.0, Fase C7). Offline, con fixtures sintéticos ROTULADOS como tales.

Cada prueba construye el defecto que el control debe detectar y verifica que (1) lo detecta, (2) no corrige nada en silencio
y (3) no da falsos positivos en una serie sana."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
from datetime import date

import numpy as np
import pandas as pd

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import calidad_datos as q  # noqa: E402
import catalogo_series as cs  # noqa: E402


def _mensual(n=36, desde="2023-01-01", valor=4.0):
    return pd.Series(np.full(n, valor) + np.linspace(0, 0.5, n), index=pd.date_range(desde, periods=n, freq="MS"))


def test_faltantes_se_informan_y_no_se_rellenan():
    s = _mensual().drop(pd.Timestamp("2024-10-01"))
    h = q.faltantes(s, "mensual", "x")
    assert len(h) == 1 and "2024-10" in h[0].detalle and h[0].severidad == q.ADVERTENCIA
    assert len(s) == 35                                                       # la serie no se tocó
    assert q.faltantes(_mensual(), "mensual") == [] and q.faltantes(_mensual(), "diaria") == []


def test_duplicados_y_fechas_inconsistentes():
    f = pd.Series(pd.to_datetime(["2026-01-01", "2026-02-01", "2026-02-01"]))
    assert q.duplicados(f, "x")[0].control == "duplicados"
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-01-15", "2026-03-01"]))
    assert any("ni fin de mes" in h.detalle for h in q.fechas(s, "mensual"))
    assert q.fechas(s, "mensual", corte=date(2026, 2, 1))[0].severidad == q.ERROR


def test_porcentaje_como_decimal_y_puntos_basicos_como_puntos_porcentuales():
    tpm_decimal = _mensual(valor=0.045) * 0 + 0.0475
    assert any("decimal" in h.detalle for h in q.unidades(tpm_decimal, "pct", "F022.TPM.TIN.D001.NO.Z.D"))
    assert q.unidades(_mensual(valor=4.75), "pct", "F022.TPM.TIN.D001.NO.Z.D") == []
    spread_pb = _mensual(valor=155.0)
    assert any("puntos básicos" in h.detalle for h in q.unidades(spread_pb, "pp", "FRED.BAA10Y"))
    assert q.unidades(_mensual(valor=1.55), "pp", "FRED.BAA10Y") == []
    dolar_mal = _mensual(valor=0.00105)
    assert q.unidades(dolar_mal, "clp_por_usd", "F073.TCO.PRE.Z.D")[0].severidad == q.ERROR


def test_monedas_unidades_y_frecuencias_incompatibles_no_se_operan():
    por = {s.id: s for s in cs.catalogo()}
    ok, _ = q.compatibles(por["F022.BCLP.TIS.AN10.NO.Z.D"], por["F022.BUF.TIS.AN10.UF.Z.D"])
    assert ok                                                                  # BCP − BCU: ambas pct diarias
    ok, motivo = q.compatibles(por["F073.TCO.PRE.Z.D"], por["F073.UFF.PRE.Z.D"])
    assert not ok and "unidades" in motivo
    ok, motivo = q.compatibles(por["FRED.DFF"], por["FRED.CPIAUCSL"])
    assert not ok
    ok, motivo = q.compatibles(por["F022.TPM.TIN.D001.NO.Z.D"], por["G073.IPC.V12.2023.M"])
    assert not ok and "frecuencias" in motivo                                  # la tasa real exige agregar a mensual antes


def test_rupturas_se_marcan_sin_afirmar_la_causa():
    s = _mensual(60)
    s.iloc[40:] += 30                                                         # cambio de base simulado
    h = q.rupturas(s, "x")
    assert h and h[0].severidad == q.INFORMATIVO and "revisar" in h[0].detalle
    assert q.rupturas(_mensual(60), "x") == []


def test_sesgo_de_anticipacion():
    s = _mensual()
    assert q.anticipacion(s, date(2024, 6, 30))[0].severidad == q.ERROR
    assert q.anticipacion(s[s.index <= "2024-06-30"], date(2024, 6, 30)) == []


def test_revisiones_entre_dos_cargas_quedan_registradas():
    antes = _mensual()
    despues = antes.copy()
    despues.iloc[-3:] += 0.1                                                  # preliminar → revisado
    despues = despues.drop(antes.index[0])
    h = {x.control + x.severidad: x for x in q.revisiones(antes, despues, "x")}
    assert "3 valores revisados" in h["revisionesinformativo"].detalle and "revisionesadvertencia" in h


def test_datos_sinteticos_no_pueden_llegar_a_una_base_de_la_interfaz():
    assert q.sinteticos(["F073.TCO.PRE.Z.D", "SINTETICO.prueba"])[0].serie == "SINTETICO.prueba"
    assert q.sinteticos(["F073.TCO.PRE.Z.D"]) == []
    # el aviso de base sintética existe en FRI 2.0 (no solo en 1.0)
    assert "_aviso_base_local()" in open(os.path.join(RAIZ, "fri2", "interfaz.py"), encoding="utf-8").read()


def test_auditar_una_base_completa_no_modifica_la_tabla():
    m = pd.DataFrame({"codigo_serie": "FRED.CPIAUCSL", "nombre": cs.por_id("FRED.CPIAUCSL").nombre,
                      "fecha": pd.date_range("2023-01-01", periods=30, freq="MS").date, "valor": np.linspace(300, 320, 30)})
    m = m.drop(index=10)
    copia = m.copy()
    h = q.auditar(m, corte=date(2025, 8, 1))
    assert any(x.control == "faltantes" and x.serie == "FRED.CPIAUCSL" for x in h)
    assert any(x.control == "desactualizada" and x.detalle == "sin datos en esta base" for x in h)   # las demás series
    pd.testing.assert_frame_equal(m, copia)
