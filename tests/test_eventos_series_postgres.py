"""Migración de eventos de series en PostgreSQL LOCAL de pruebas (FRI 2.0, Fase E). Integración: solo corre con la base fri_test
autorizada por el guardia (FRI_PRUEBAS_POSTGRES=1); en cualquier otro entorno se omite por conftest.

Recorre el flujo real del cron con un archivo OFICIAL de la CMF (capital, sep-2025, con notas «Información en revisión»):
crea la tabla con el script de migración, guarda las observaciones con sus notas, simula una revisión y verifica lo registrado.
Borra al final solo las filas que creó (series de prueba con prefijo propio)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import hashlib
import os
import sys
from collections import defaultdict
from datetime import date

from sqlalchemy import text

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import actualizar_bcch as a  # noqa: E402
import crear_tabla_eventos_series as mig  # noqa: E402
import fuente_cmf as cmf  # noqa: E402
import models  # noqa: E402

OFICIAL = os.path.join(RAIZ, "tests", "datos_oficiales", "cmf", "articles-101122_recurso_1.xlsx")
PREFIJO = "PRUEBA_EVENTOS."


def test_migracion_y_registro_de_notas_y_revisiones_con_un_archivo_oficial():
    engine = models.get_engine()
    assert engine.url.host == "127.0.0.1" and str(engine.url.database).endswith("_test")
    mig.crear(engine)
    assert mig.verificar(engine) == []
    datos = open(OFICIAL, "rb").read()
    assert hashlib.sha256(datos).hexdigest() == "58b1416e6cc2328127e7b93d8ef20c10d42b7c20fd7c17d3f6ed8ade5140c53e"
    filas, _ = cmf.parsear(datos, "capital", date(2025, 9, 30))
    filas = [dict(f, codigo=PREFIJO + f["codigo"]) for f in filas if f["codigo"].startswith(("CMF.solvencia.", "CMF.cet1."))]
    por, notas = defaultdict(list), defaultdict(dict)
    for f in filas:
        por[(f["codigo"], f["nombre"])].append({"fecha": f["fecha"], "valor": f["valor"]})
        if f["nota"]:
            notas[f["codigo"]][f["fecha"]] = f["nota"]
    s = models.get_session()
    try:
        for (cod, nom), obs in por.items():                                  # 1.ª carga (igual que actualizar_cmf)
            a.guardar_observaciones(s, cod, nom, "mensual", obs, notas.get(cod))
        s.commit()
        itau = PREFIJO + "CMF.solvencia.banco_itau_chile"
        anterior = next(f["valor"] for f in filas if f["codigo"] == itau)
        a.guardar_observaciones(s, itau, "x", "mensual", [{"fecha": date(2025, 9, 30), "valor": anterior + 0.1}], notas.get(itau))
        s.commit()                                                             # 2.ª carga: la CMF «revisó» el dato
        ev = s.execute(text("SELECT codigo_serie, tipo, valor_anterior, valor_nuevo, nota, condicion FROM series_macro_eventos "
                            "WHERE codigo_serie LIKE :p"), {"p": PREFIJO + "%"}).fetchall()
        revisiones = [e for e in ev if e.tipo == "revision"]
        notas_g = [e for e in ev if e.tipo == "nota"]
        assert len(revisiones) == 1 and revisiones[0].codigo_serie == itau
        assert abs(float(revisiones[0].valor_anterior) - anterior) < 1e-9 and abs(float(revisiones[0].valor_nuevo) - anterior - 0.1) < 1e-9
        assert notas_g and all(e.nota == "Información en revisión." and e.condicion == "preliminar" for e in notas_g)
        assert len(notas_g) == len({(c, f) for c, d in notas.items() for f in d})                       # la 2.ª carga no duplicó notas
        valor = s.execute(text("SELECT valor FROM series_macro WHERE codigo_serie = :c"), {"c": itau}).scalar()
        assert abs(float(valor) - anterior - 0.1) < 1e-9                                                   # la serie queda con el nuevo
    finally:
        s.execute(text("DELETE FROM series_macro_eventos WHERE codigo_serie LIKE :p"), {"p": PREFIJO + "%"})
        s.execute(text("DELETE FROM series_macro WHERE codigo_serie LIKE :p"), {"p": PREFIJO + "%"})
        s.commit()
        s.close()
