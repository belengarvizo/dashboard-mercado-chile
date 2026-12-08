"""Minuta de Riesgo Financiero (FRI 2.0, Fase F). Offline, con datos SINTÉTICOS rotulados (fixture) y el motor fijado (vendor/).

QUÉ SE PRUEBA
    - Estructura: las 12 secciones; borrador rotulado; extensión razonable.
    - Reproducibilidad: un dato posterior al corte no cambia la edición; el registro guarda corte, series, versiones y supuestos.
    - Sin datos no hay cifras: los apartados dicen «sin información suficiente» (nunca ceros).
    - Derivados: los nocionales del SIID se rotulan como tales; el forward usa el contrato interno (mismo resultado que el motor).
    - Archivo: no reemplaza ediciones; aprobar exige un borrador íntegro y conserva la misma huella.
    - Sin IA: el módulo no llama a modelos externos."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
from datetime import date

import numpy as np
import pandas as pd
import pytest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import catalogo_series as cs  # noqa: E402
import fuente_bde as bde  # noqa: E402
import fuente_cmf as cmf  # noqa: E402
import minuta_riesgo as mr  # noqa: E402

CORTE = date(2026, 11, 30)


def _macro():
    """Fixture SINTÉTICO (valores inventados con semilla fija), con los nombres reales del catálogo."""
    rng = np.random.default_rng(3)
    dias, meses = pd.bdate_range("2023-01-02", "2026-11-30"), pd.date_range("2023-01-31", "2026-11-30", freq="ME")
    partes = []
    def agregar(nombre, fechas, base, ruido):
        partes.append(pd.DataFrame({"nombre": nombre, "fecha": fechas.date, "valor": base + np.cumsum(rng.normal(0, ruido, len(fechas)))}))
    for clave, base in (("tpm", 5.0), ("effr", 4.5), ("ust10", 4.2), ("ust2", 4.0), ("bcp10", 5.5), ("bcu10", 2.3), ("nfci", -0.4), ("baa", 1.7),
                        ("usd", 940.0), ("cobre", 4.2), ("spc90", 5.0), ("bcp2", 5.0), ("dolar_global", 120.0), ("tips10", 2.0)):
        agregar(mr.nombre(clave), dias, base, 0.01 if base < 10 else 1.0)
    agregar(cs.por_id("FRED.DGS3MO").nombre, dias, 4.3, 0.01)
    for clave, base in (("ipc12", 4.0), ("imacec12", 2.0), ("des", 8.5)):
        agregar(mr.nombre(clave), meses.to_period("M").to_timestamp(), base, 0.1)
    agregar(mr.nombre("cpi"), meses.to_period("M").to_timestamp(), 300.0, 0.8)
    for k in ("activos", "colocaciones", "depositos", "depositos_vista", "efectivo", "coloc_comerciales", "coloc_consumo", "coloc_vivienda",
              "mora90", "deteriorada", "provisiones", "solvencia", "nivel1", "cet1", "apalancamiento", "roae"):
        for inst, factor in ((cmf.SISTEMA, 3.0), ("Banco Uno", 1.0), ("Banco Dos", 2.0)):
            base = {"mora90": 2, "deteriorada": 5, "provisiones": 2.5, "solvencia": 16, "nivel1": 13, "cet1": 12, "apalancamiento": 8, "roae": 14}.get(k, 1e5 * factor)
            agregar(cmf.nombre(k, inst), meses, base, 0.05 if base < 100 else 100)
    for inst in ("Banco Uno", "Banco Dos"):
        partes.append(pd.DataFrame({"nombre": cmf.nombre("exigido_pe_apr", inst), "fecha": meses.date, "valor": 11.0}))
    for d in bde.CATALOGO:
        agregar(bde.nombre(d), meses, 40000.0, 50.0)
    return pd.concat(partes, ignore_index=True)


def _texto(piezas) -> str:
    """Texto de todos los párrafos, también los que van dentro de bloques agrupados (KeepTogether), sin las etiquetas de
    formato (Fase H: el número de capítulo va en <font color> naranja)."""
    import re
    salida = []
    for p in piezas:
        if hasattr(p, "_content"):
            salida.append(_texto(p._content))
        elif hasattr(p, "text"):
            salida.append(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", " ", p.text)))
    return " ".join(salida)


@pytest.fixture(scope="module")
def minuta():
    return mr.construir(_macro(), CORTE)


def test_estructura_completa_y_borrador_rotulado(minuta):
    texto = _texto(mr.portada(minuta) + minuta.piezas)          # Fase H: la identificación va en la portada editorial
    for n in range(1, 13):
        assert f"{n}. " in texto.upper() or f"{n}. " in texto, n
    assert "BORRADOR" in texto and "no tiene afiliación" in texto and minuta.id == "MRF-2026-11-30-v1"
    assert mr.OBS in texto and mr.CALC in texto and mr.ESC in texto
    paginas = __import__("informe_semanal").paginas(mr.pdf(minuta))
    assert 9 <= paginas <= 17   # Fase H: + portada, índice y contraportada
    assert _texto(mr.portada(minuta) + minuta.piezas) == texto and __import__("informe_semanal").paginas(mr.pdf(minuta)) == paginas   # el PDF no consume la edición


def test_un_dato_posterior_al_corte_no_cambia_la_edicion(minuta):
    m = _macro()
    futuro = pd.DataFrame({"nombre": [mr.nombre("tpm"), mr.nombre("usd")], "fecha": [date(2026, 12, 5)] * 2, "valor": [99.0, 9999.0]})
    otra = mr.construir(pd.concat([m, futuro]), CORTE)
    assert otra.resumen == minuta.resumen
    assert all(u["ultima"] is None or u["ultima"] <= CORTE.isoformat() for u in otra.registro["series"].values())


def test_el_registro_permite_reproducir_la_edicion(minuta):
    r = minuta.registro
    assert r["corte"] == CORTE.isoformat() and r["estado"] == "borrador" and r["generador"] == mr.GENERADOR
    assert r["valorizacion"]["version_motor"]["version"] and r["valorizacion"]["hash_solicitud"]
    assert set(r["supuestos"]) == {"curva_plana.USD (SUPUESTO)", "curva_plana.CLP (SUPUESTO)"}
    assert "PROMEDIO mensual" in r["metodologias"]["real_ex_post_chile"] and r["limitaciones"]
    assert all(set(u) >= {"id", "fuente", "unidad", "ultima"} for u in r["series"].values())


def test_el_forward_es_el_del_contrato_interno_y_los_nocionales_se_rotulan(minuta):
    import valorizacion_fri as vf
    from fri import motor
    texto = _texto(minuta.piezas)
    assert "Montos nocionales agregados" in texto and "no permiten inferir riesgos de bancos individuales" in texto
    h = minuta.registro["valorizacion"]["hash_solicitud"]
    import informe_semanal as isem
    fwd = isem.forward_usdclp(_macro(), pd.Timestamp(CORTE))
    sol = mr.contrato_de_referencia(fwd)
    assert sol["contrato"]["tipo_cambio_pactado"] == fwd["forward"] != fwd["solicitud"]["contrato"]["tipo_cambio_pactado"]
    assert vf.evaluar(sol).hash_solicitud == h == motor.api.valorizar(sol)["traza"]["hash_solicitud"]


def test_el_contrato_de_referencia_esta_pactado_al_forward_justo():
    """G3: el texto dice «pactado al forward justo». Con K = F, el valor inicial es ≈ 0 y, por paridad cubierta,
    ∂V/∂r_CLP = K·T·e^(−r_CLP·T) = S·T·e^(−r_USD·T) = −∂V/∂r_USD: los PV01 de ambas curvas son simétricos."""
    import informe_semanal as isem
    import valorizacion_fri as vf
    fwd = isem.forward_usdclp(_macro(), pd.Timestamp(CORTE))
    r = vf.evaluar(mr.contrato_de_referencia(fwd))
    assert r.ok
    pv = r.sensibilidades["pv01_por_curva"]["valor"]
    assert pv["CLP"] == pytest.approx(-pv["USD"], rel=1e-6)
    al_spot = vf.evaluar(fwd["solicitud"]).sensibilidades["pv01_por_curva"]["valor"]
    assert al_spot["CLP"] != pytest.approx(-al_spot["USD"], rel=1e-6)      # pactado al spot NO es simétrico: la prueba distingue


def test_las_tasas_reales_se_comparan_en_un_mismo_mes(minuta):
    texto = _texto(minuta.piezas)
    assert "Tasas reales ex post en un mismo mes" in texto and minuta.registro["mes_comun_tasas_reales"]
    assert "en términos ex post en términos" not in texto


def test_sin_datos_no_hay_cifras():
    vacio = pd.DataFrame(columns=["nombre", "fecha", "valor"])
    m = mr.construir(vacio, CORTE)
    texto = _texto(m.piezas)
    assert texto.count(mr.SIN_INFO) >= 5 and m.resumen == [mr.SIN_INFO + "."]


def test_archivo_no_reemplaza_y_aprobar_conserva_la_huella(minuta, tmp_path):
    a = mr.ArchivoMinutas(tmp_path)
    datos = mr.pdf(minuta)
    e = a.guardar_borrador(minuta, datos)
    with pytest.raises(FileExistsError):
        a.guardar_borrador(minuta, datos)
    with pytest.raises(KeyError):
        a.aprobar("MRF-otra", "x")
    ap = a.aprobar(e.id, "Revisora")
    assert ap.estado == "aprobada" and ap.sha256 == e.sha256 and ap.aprobada_por == "Revisora"
    with pytest.raises(FileExistsError):
        a.aprobar(e.id, "Revisora")
    assert [x.estado for x, integra in a.ediciones() if integra] == ["borrador", "aprobada"]


def test_la_minuta_no_llama_a_modelos_externos():
    fuente = open(os.path.join(RAIZ, "minuta_riesgo.py"), encoding="utf-8").read()
    assert "genai" not in fuente and "generate_content" not in fuente and "requests" not in fuente


def test_las_revisiones_y_los_datos_preliminares_conocidos_quedan_en_el_registro(minuta):
    assert any("series_macro_eventos ausente" in x for x in minuta.registro["limitaciones"])           # sin tabla: se declara
    cod = cmf.codigo("solvencia", cmf.SISTEMA)
    ev = pd.DataFrame([{"codigo_serie": cod, "fecha": date(2026, 9, 30), "tipo": "nota", "valor_anterior": None, "valor_nuevo": None,
                        "nota": "Información en revisión.", "condicion": "preliminar", "detectado_en": pd.Timestamp("2026-11-01")},
                       {"codigo_serie": cod, "fecha": date(2026, 9, 30), "tipo": "revision", "valor_anterior": 16.0, "valor_nuevo": 16.2,
                        "nota": None, "condicion": None, "detectado_en": pd.Timestamp("2026-12-20")}])            # detectada DESPUÉS del corte
    m = mr.construir(_macro(), CORTE, eventos=ev)
    assert len(m.registro["revisiones_conocidas"]) == 1 and m.registro["revisiones_conocidas"][0]["tipo"] == "nota"
    assert any("preliminares" in x for x in m.registro["limitaciones"])


def test_si_falta_un_mes_del_ipc_de_eeuu_la_comparacion_usa_el_ultimo_mes_comun_y_lo_dice():
    m = _macro()
    cpi = m["nombre"] == mr.nombre("cpi")
    fuera = cpi & pd.to_datetime(m["fecha"]).isin([pd.Timestamp("2025-10-01"), pd.Timestamp("2025-11-01")])
    e = mr.construir(m[~fuera], CORTE)
    texto = _texto(e.piezas)
    assert e.registro["mes_comun_tasas_reales"] == "2026-09-01"
    assert "falta en la base el IPC de EE. UU. de 11-2025" in texto


def test_cada_tema_regulatorio_cita_primero_sus_propias_fuentes(minuta):
    from fri import conocimiento as k, grafo
    if not k.disponible()[0]:
        pytest.skip("Knowledge Brain no disponible en este entorno")
    refs = minuta.registro["referencias"]
    for nodo in ("ran-21-1", "ran-21-6", "ran-21-7", "ran-21-8", "sa-ccr"):
        propias = list(grafo.NODOS[nodo].fuentes)[:3]
        citadas = [(r["doc"], r["pagina"]) for r in refs if r["tema"] == nodo]
        assert citadas[:len(propias)] == propias and len(citadas) <= 3, nodo
