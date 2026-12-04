"""Entrega 2 de FRI: Knowledge Brain, red de conexiones, «Comprender esta valorización» e Investigación (offline).

QUÉ SE PRUEBA
    - El paquete se verifica contra un manifiesto anclado en el código; sin él, FRI lo dice y sigue funcionando.
    - Ningún documento entra a Git ni sale a un modelo externo; CMF y metodología interna no se mezclan; SA-CCR es norma extranjera.
    - La red de conexiones es coherente: nodos, tipos, series y citas existentes.
    - Cada sustitución numérica de «Paso a paso» reproduce el resultado del motor en todos los ejemplos del contrato.
    - Los datos reales entran como SUPUESTO donde no son la curva correspondiente, sin usar datos posteriores a la fecha de valorización.
    - Los expedientes conservan versiones, se reproducen con el motor y rechazan archivos ajenos.
Las pruebas que leen los documentos se omiten si el paquete no está instalado (no se guarda en el repositorio).
Las marcadas @solo_completo son el contrato del paquete completo (19 documentos con texto) y se omiten, con su motivo, cuando
la variante activa es el distribuible; su contrato equivalente está en test_kb_contratos.py."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import json
import math
import os
import shutil
import sys
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import pricing_ejemplos as pe  # noqa: E402
import pricing_formularios as pform  # noqa: E402
import renta_fija_ui as rfui  # noqa: E402
from fri import comprender, conocimiento as k, grafo, investigacion as inv, motor  # noqa: E402
from _kb_variantes import solo_completo  # noqa: E402  (contrato del paquete completo; el distribuible: test_kb_contratos.py)

INSTALADO = k.raiz().joinpath("MANIFIESTO.json").exists()
TODOS = {"paquete_sha256": k.SHA256_PAQUETE, "documentos": {}}
TEXTO = {"modalidad": "texto", "texto_en_repositorio": False, "mostrar_extractos": True, "mostrar_paginas": True}
REFERENCIA = {"modalidad": "referencia", "texto_en_repositorio": False, "mostrar_extractos": False, "mostrar_paginas": False}
DISTRIBUIBLE = k.DISTRIBUIBLE
CON_DISTRIBUIBLE = (DISTRIBUIBLE / "MANIFIESTO.json").exists()
REFERENCIAS = {"cmf-compendio-normas-contables-bancos", "fed-manual-trading-capital-markets", "us-fr-sa-ccr-2020", "us-fr-sa-ccr-correccion-2020"}


@pytest.fixture(autouse=True)
def _todo_autorizado(tmp_path_factory, monkeypatch):
    """Las pruebas de contenido usan una autorización completa de PRUEBA; las de autorización la cambian."""
    if INSTALADO and not TODOS["documentos"]:
        catalogo = json.loads((k.raiz() / "catalogo" / "catalogo.json").read_text(encoding="utf-8"))["documentos"]
        TODOS["documentos"] = {d["id"]: dict(TEXTO) for d in catalogo}
    ruta = tmp_path_factory.getbasetemp() / "autorizacion_prueba.json"
    ruta.write_text(json.dumps(TODOS), encoding="utf-8")
    monkeypatch.setenv("FRI_CONOCIMIENTO_AUTORIZACION", str(ruta))
con_paquete = pytest.mark.skipif(not INSTALADO, reason="El paquete fri-knowledge no se guarda en el repositorio y no está instalado en esta máquina.")


# ---------------------------------------------------------------------------
# Knowledge Brain
# ---------------------------------------------------------------------------
def test_sin_paquete_lo_dice_y_no_falla(monkeypatch, tmp_path):
    monkeypatch.setenv("FRI_CONOCIMIENTO_DIR", str(tmp_path))
    ok, motivo = k.disponible()
    assert not ok and "no está instalado" in motivo


@solo_completo
def test_el_paquete_se_verifica_y_una_alteracion_lo_invalida(monkeypatch, tmp_path):
    m = k.verificar(k.raiz())
    assert m["contrato"] == k.CONTRATO and len(m["documentos"]) == 19 and len(k.documentos()) == 19
    copia = tmp_path / "kb"
    shutil.copytree(k.raiz(), copia, ignore=shutil.ignore_patterns("__pycache__"))
    with open(copia / "catalogo" / "categorias.json", "a", encoding="utf-8") as f:
        f.write(" ")
    with pytest.raises(k.ConocimientoNoDisponible, match="categorias.json"):
        k.verificar(copia)
    (copia / "MANIFIESTO.json").write_text("{}", encoding="utf-8")
    with pytest.raises(k.ConocimientoNoDisponible, match="manifiesto"):
        k.verificar(copia)


def test_los_textos_de_los_documentos_no_entran_a_git():
    assert "vendor/fri_knowledge/" in open(os.path.join(RAIZ, ".gitignore"), encoding="utf-8").read()
    assert not list((k.REPO / "vendor").glob("*.zip")), "el zip original no va al repositorio"
    # Sin conversión de fin de línea: Git debe guardar los bytes exactos que verifica el manifiesto (si no, en el servidor no carga).
    assert "vendor/fri-knowledge-distribuible/** -text" in open(os.path.join(RAIZ, ".gitattributes"), encoding="utf-8").read()


@pytest.mark.skipif(not CON_DISTRIBUIBLE, reason="paquete distribuible no generado")
def test_el_distribuible_solo_trae_el_texto_autorizado_y_se_verifica(monkeypatch, tmp_path):
    m = k.verificar(DISTRIBUIBLE)
    aut = json.loads((k.REPO / "fri" / "conocimiento_autorizacion.json").read_text(encoding="utf-8"))["documentos"]
    con_texto = {i for i, d in aut.items() if d["texto_en_repositorio"]}
    assert set(m["documentos"]) == con_texto and set(m["solo_referencia"]) == REFERENCIAS and len(con_texto) == 15
    assert k._con_texto(DISTRIBUIBLE) == con_texto
    assert m["derivado_de"]["paquete_sha256"] == k.SHA256_PAQUETE
    # El catálogo viaja sin cambios: el mismo archivo que el del paquete original.
    original = k.REPO / "vendor" / "fri_knowledge" / "catalogo" / "catalogo.json"
    if original.exists():
        assert m["archivos"]["catalogo/catalogo.json"] == k._sha(original)
    copia = tmp_path / "kb"
    shutil.copytree(DISTRIBUIBLE, copia)
    with open(copia / "indice_fri.sqlite", "ab") as f:
        f.write(b"0")
    with pytest.raises(k.ConocimientoNoDisponible, match="indice_fri.sqlite"):
        k.verificar(copia)


@pytest.mark.skipif(not CON_DISTRIBUIBLE, reason="paquete distribuible no generado")
def test_con_el_distribuible_las_referencias_conservan_ficha_y_conexiones(monkeypatch):
    monkeypatch.setenv("FRI_CONOCIMIENTO_DIR", str(DISTRIBUIBLE))
    monkeypatch.delenv("FRI_CONOCIMIENTO_AUTORIZACION")
    fichas = {d["id"]: d for d in k.documentos(referencias=True)}
    assert {i for i, d in fichas.items() if not d["texto"]} == REFERENCIAS and len(fichas) == 19
    assert all(fichas[i]["url"].startswith("https://") for i in REFERENCIAS)
    assert k.pagina("us-fr-sa-ccr-2020", 14) is None and k.indice_de("cmf-compendio-normas-contables-bancos") == []
    assert k.pagina(grafo.CMF_CRED, 2)["texto"]
    r = k.biblioteca().recuperar("SA-CCR exposure derivatives replacement cost")
    assert not {x["documento"]["id"] for x in r["resultados"] + r["evidencia_complementaria"]} & REFERENCIAS
    assert any(f[0] == grafo.SACCR for n in grafo.NODOS.values() for f in n.fuentes)   # la conexión sigue en la red


def test_la_autorizacion_exige_modalidad_y_permisos_coherentes():
    with pytest.raises(k.ConocimientoNoDisponible, match="solo referencia"):
        k.validar_autorizacion({"x": {**REFERENCIA, "mostrar_paginas": True}})
    with pytest.raises(k.ConocimientoNoDisponible, match="mal formada"):
        k.validar_autorizacion({"x": {"mostrar_en_fri": True}})
    with pytest.raises(k.ConocimientoNoDisponible, match="ningún modo"):
        k.validar_autorizacion({"x": {**TEXTO, "mostrar_extractos": False, "mostrar_paginas": False}})
    aut = json.loads((k.REPO / "fri" / "conocimiento_autorizacion.json").read_text(encoding="utf-8"))
    k.validar_autorizacion(aut["documentos"])
    assert {i for i, d in aut["documentos"].items() if d["modalidad"] == "referencia"} == REFERENCIAS and all(d["fundamento"] for d in aut["documentos"].values())


@solo_completo
def test_nada_puede_salir_a_un_modelo_externo_y_las_clases_no_se_mezclan():
    b = k.biblioteca()
    from bf.contrato import contexto_para_modelo_externo
    for clase in ("normativa_oficial", "guia_oficial_extranjera", "normativa_extranjera", "documentacion_interna_fri"):
        r = b.recuperar("derivatives exposure riesgo", clases={clase})
        assert r["resultados"] and {x["clase_fuente"] for x in r["resultados"]} == {clase}
        assert contexto_para_modelo_externo(r) == []
    sa = [d for d in k.documentos() if d["id"].startswith("us-fr-sa-ccr")]
    assert len(sa) == 2 and all(d["clase"] == "normativa_extranjera" and "no rige en Chile" in d["etiqueta"] for d in sa)
    for m in ("investigacion", "conocimiento", "comprender", "grafo"):
        fuente = open(os.path.join(RAIZ, "fri", f"{m}.py"), encoding="utf-8").read()
        assert "genai" not in fuente and "requests" not in fuente and "urllib" not in fuente


@con_paquete
def test_cada_instrumento_publicado_tiene_metodologia_directa():
    for i in motor.INSTRUMENTOS_PUBLICADOS:
        docs = [d for d in k.biblioteca().metodologia(i) if d["motor"]["estado"] != "EXPERIMENTAL"]
        assert docs and docs[0]["motor"]["version"] == motor.api.explicar(i)["version_motor"]["version"], i
    assert "cds" not in motor.INSTRUMENTOS_PUBLICADOS


@con_paquete
def test_las_circulares_por_hoja_salen_del_texto_oficial():
    c = k.circulares_por_hoja(grafo.CMF_MERC)
    assert c[0] == {"circular": "2.378", "fecha": "2026-09-11", "hojas": [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14]}


# ---------------------------------------------------------------------------
# Red de conexiones
# ---------------------------------------------------------------------------
def test_la_red_es_coherente():
    import actualizar_bcch
    series = {j["nombre"] for j in actualizar_bcch._construir_jobs()}
    import fri.interfaz as fri
    for n in grafo.NODOS.values():
        assert n.clase in grafo.CLASES and n.definicion and grafo.relaciones_de(n.id), n.id
        assert not n.serie or n.serie in series, n.serie
        assert set(n.motor) <= set(motor.INSTRUMENTOS_PUBLICADOS)
        if n.lugar[0]:
            assert fri._slug(fri.pestana_inicial(*n.lugar)) == n.lugar[1], n.id
    for r in grafo.RELACIONES:
        assert r.origen in grafo.NODOS and r.destino in grafo.NODOS and r.origen != r.destino and r.tipo in grafo.TIPOS and r.explicacion
        assert r.tipo != "regulatoria" or r.fuentes, (r.origen, r.destino)          # ninguna afirmación normativa sin fuente
    assert all(grafo.nodo_del_instrumento(i) for i in motor.INSTRUMENTOS_PUBLICADOS)
    assert "no es causalidad" in grafo.TIPOS["transmision"]


@solo_completo
def test_todas_las_citas_de_la_red_y_del_observatorio_existen():
    citas = {f for n in grafo.NODOS.values() for f in n.fuentes} | {f for r in grafo.RELACIONES for f in r.fuentes} | {f for n in inv.NORMAS.values() for f in n["fuentes"]}
    assert [c for c in citas if not k.pagina(*c)] == []
    oficiales = {d["id"] for d in k.documentos() if d["clase"] != "documentacion_interna_fri"}
    assert all(d["institucion"] for d in k.documentos())
    assert oficiales == set(inv.NORMAS)                                              # cada norma del paquete está en el Observatorio
    # Las disposiciones citadas dicen lo que FRI afirma.
    assert "2.3 Equivalentes de créditos" in " ".join(k.pagina(grafo.CMF_CRED, 2)["texto"].split())
    assert "SOBERANA" in k.pagina(grafo.V2, 11)["texto"] and "25%" in k.pagina(grafo.CMF_MERC, 11)["texto"]
    assert "supersedes" in k.pagina(grafo.FED_MOD, 1)["texto"]


# ---------------------------------------------------------------------------
# Comprender esta valorización
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("clave", list(pe.EJEMPLOS))
def test_cada_paso_reproduce_el_resultado_del_motor(clave):
    sol = pe.EJEMPLOS[clave]["solicitud"]
    r = motor.api.valorizar(sol)
    pasos = comprender.pasos(sol["instrumento"], sol, r)
    assert pasos and all(p.coherente for p in pasos), [(p.titulo, p.control, p.resultado) for p in pasos if not p.coherente]
    assert any(p.resultado == r["resultado"]["valor"] for p in pasos)
    assert "sintético" in " ".join(comprender.interpretacion(sol["instrumento"], sol, r))


def _forward(pos="LARGA", pactado=1040.0):
    import pricing_ui as pu
    return pu.solicitud("forward_divisa", date(2026, 12, 3), {"par": "USD/CLP", "curva_base": "USD", "curva_cotizada": "CLP", "fecha_vencimiento": "2027-06-03", "tipo_cambio_pactado": pactado,
                                                              "nocional_base": 1e6, "posicion": pos},
                        [pu.insumo("spot", "USD/CLP", "OBSERVADO", "BCCh", "2026-12-03", valor=1031.9), pu.insumo("curva_plana", "USD", "SUPUESTO", "x", "2026-12-01", tasa_continua=.045),
                         pu.insumo("curva_plana", "CLP", "SUPUESTO", "x", "2026-12-01", tasa_continua=.047)])


@pytest.mark.parametrize("pos", ["LARGA", "CORTA"])
def test_los_pasos_de_los_forwards_y_su_interpretacion(pos):
    sol = _forward(pos)
    r = motor.api.valorizar(sol)
    pasos = comprender.pasos("forward_divisa", sol, r)
    assert len(pasos) == 2 and all(p.coherente for p in pasos)
    texto = " ".join(comprender.interpretacion("forward_divisa", sol, r))
    assert ("en contra" in texto) == (r["resultado"]["valor"] < 0) and "2 datos que no son observados" in texto


def test_un_paso_que_no_cuadra_no_se_muestra():
    assert not comprender.Paso("x", "", "", 100.0, 101.0).coherente


def test_equivalente_de_credito_solo_donde_la_norma_es_inequivoca():
    sol = json.loads(json.dumps(pe.EJEMPLOS["swap_tasa_plazo_iniciado"]["solicitud"]))
    r = motor.api.valorizar(sol)
    assert comprender.equivalente_credito("swap_ois", sol, r) is None                # ejemplo sintético: no se ilustra
    sol["hipotetico"] = False
    e = comprender.equivalente_credito("swap_ois", sol, r)
    assert e["factor"] == .005 and e["equivalente"] == pytest.approx(max(r["resultado"]["valor"], 0) + .005 * sol["contrato"]["nocional"])
    f = _forward()
    assert comprender.equivalente_credito("forward_divisa", f, motor.api.valorizar(f)) is None


# ---------------------------------------------------------------------------
# Datos reales en las calculadoras
# ---------------------------------------------------------------------------
def _macro() -> pd.DataFrame:
    f = pd.bdate_range("2025-06-01", "2026-12-02")
    rng = np.random.default_rng(1)
    partes = [pd.DataFrame({"nombre": pform.NOMBRE_DOLAR_OBSERVADO, "fecha": f.date, "valor": 950 * np.exp(np.cumsum(rng.normal(0, .006, len(f))))}),
              pd.DataFrame({"nombre": rfui.NOMBRE_SWAP90, "fecha": f.date, "valor": np.linspace(5, 4.64, len(f))})]
    partes += [pd.DataFrame({"nombre": rfui.nombre_treasury(p), "fecha": f.date, "valor": 4.0 + i * .05}) for i, p in enumerate(rfui.et.PLAZOS_ANIOS)]
    return pd.concat(partes)


def test_los_supuestos_no_usan_datos_posteriores_a_la_valorizacion(monkeypatch):
    monkeypatch.delenv("FRI_DATOS_LOCALES_SINTETICOS", raising=False)
    m, fv = _macro(), date(2026, 3, 16)
    for s in (pform.supuesto_clp(m, fv), pform.supuesto_usd(m, fv, 1.0), pform.supuesto_vol_usdclp(m, fv)):
        assert s[1] <= "2026-03-16" and "SUPUESTO" in s[2]
    clp = pform.supuesto_clp(m, date(2026, 12, 2))
    assert clp[0] == pytest.approx(math.log(1 + .0464 * .25) * 365 / 90) and clp[1] == "2026-12-02"
    assert all(x <= "2026-03-16" for x in pform.tabla_de_referencias(m, fv)["Fecha"])
    assert pform.supuesto_clp(pd.DataFrame(), fv) is None and pform.supuesto_usd(None, fv, 1) is None


def test_en_swaps_el_predeterminado_es_manual_y_nunca_se_ofrece_una_tasa_soberana():
    import inspect
    for f in (pform.swap_tab, pform.swap_uf, pform.ccs, pform.fra):
        fuente = inspect.getsource(f)
        assert "supuesto_usd" not in fuente and "True)" not in fuente.replace("(True)", ""), f.__name__
    assert '_curva(c7, "Curva real (UF)", "pf_uf_real", "REAL", moneda="CLF")' in inspect.getsource(pform.swap_uf)


def _app_derivados():
    import numpy as np
    import pandas as pd
    import pricing_formularios as pform
    import pricing_ui
    import renta_fija_ui as rfui
    f = pd.bdate_range("2025-06-01", "2026-12-02")
    rng = np.random.default_rng(1)
    partes = [pd.DataFrame({"nombre": pform.NOMBRE_DOLAR_OBSERVADO, "fecha": f.date, "valor": 950 * np.exp(np.cumsum(rng.normal(0, .006, len(f))))}),
              pd.DataFrame({"nombre": rfui.NOMBRE_SWAP90, "fecha": f.date, "valor": 4.64})]
    partes += [pd.DataFrame({"nombre": rfui.nombre_treasury(p), "fecha": f.date, "valor": 4.5}) for p in rfui.et.PLAZOS_ANIOS]
    pricing_ui.render_valorizacion(pd.concat(partes), pd.DataFrame())


def test_opcion_usdclp_con_datos_reales_solo_pide_el_strike(monkeypatch):
    monkeypatch.delenv("FRI_DATOS_LOCALES_SINTETICOS", raising=False)
    at = AppTest.from_function(_app_derivados, default_timeout=120)
    at.run()
    at.selectbox(key="pe_familia").set_value("Opciones").run()
    at.selectbox(key="pe_variante_Opciones").set_value("pf:opcion_divisa").run()
    at.number_input(key="pf_od_k").set_value(1000.0).run()
    assert not at.exception, at.exception
    ins = {i["id"]: i["origen"] for i in at.session_state["pe_solicitud"]["mercado"]["insumos"]}
    assert ins == {"spot.USD/CLP": "OBSERVADO", "volatilidad.USD/CLP": "SUPUESTO", "curva_plana.USD": "SUPUESTO", "curva_plana.CLP": "SUPUESTO"}
    assert any("Estimación condicionada" in w.value for w in at.warning)
    texto = " ".join(m.value for m in at.markdown)
    assert "cobertura delta" in texto and "Qué es." in texto and at.latex


# ---------------------------------------------------------------------------
# Investigación
# ---------------------------------------------------------------------------
def _app_inv(pestaña, concepto):
    import os
    import pandas as pd
    import streamlit as st
    import fri.interfaz as fri
    os.environ["FRI_INTERFAZ"] = "fri"
    st.query_params["s"] = "investigacion"
    if concepto:
        st.query_params["c"] = concepto
    st.session_state.setdefault("fri_pestana_investigacion", pestaña)
    meta = pd.DataFrame({"fuente": ["bcch"], "ultima_actualizacion": [pd.Timestamp("2026-11-24 21:00")]})
    macro = pd.DataFrame({"nombre": ["Tasa de política monetaria (TPM)"], "fecha": ["2026-12-02"], "valor": [4.5]})
    st.session_state["_devuelta"] = fri.navegar(lambda: meta, "Autora", cargadores={"macro": lambda: macro, "precios": lambda **_: pd.DataFrame()})


def _correr(pestaña, concepto=""):
    at = AppTest.from_function(_app_inv, args=(pestaña, concepto), default_timeout=120)
    at.run()
    assert not at.exception and not at.error, (at.exception, [e.value for e in at.error])
    return at


def _texto(at):
    return " ".join(x.value for t in (at.markdown, at.caption, at.info, at.warning) for x in t)


def test_investigador_conceptos_con_datos_y_enlace_directo():
    at = _correr("Investigador", "irs")
    texto = _texto(at)
    assert at.selectbox(key="inv_concepto").value == "irs" and "4.50 % (02-12-2026)" in texto and "Relación regulatoria" in texto
    assert "PENDIENTE" not in texto
    assert _correr("Investigador", "<script>").selectbox(key="inv_concepto").value == "inflacion"


@pytest.mark.parametrize("pestaña", ["Investigador", "Regulación financiera", "Investigaciones guardadas"])
def test_investigacion_funciona_sin_el_paquete(pestaña, monkeypatch, tmp_path):
    monkeypatch.setenv("FRI_CONOCIMIENTO_DIR", str(tmp_path))
    texto = _texto(_correr(pestaña))
    assert "PENDIENTE" not in texto and ("no está disponible" in texto or pestaña == "Investigaciones guardadas")


@con_paquete
def test_busqueda_en_dos_bloques_con_limitaciones_visibles():
    at = _correr("Investigador")
    at.session_state["inv_modo"] = "Buscar en la biblioteca"
    at.run()
    at.text_input(key="inv_pregunta").set_value("equivalente de crédito <b>derivados</b>").run()
    assert not at.exception and not at.error
    texto = _texto(at)
    assert "Normativa y fuentes oficiales" in texto and "Cómo lo calcula FRI" in texto and "podrían" in texto and "no fue evaluado" in texto
    assert "Vigencia declarada" in texto and "Jurisdicción" in texto
    for modo in ("Documentos", "Metodología del motor"):
        at.session_state["inv_modo"] = modo
        at.run()
        assert not at.exception and not at.error, modo


@con_paquete
def test_observatorio_muestra_que_cambio_y_sus_brechas():
    texto = _texto(_correr("Regulación financiera"))
    for x in ("Qué cambió", "Por qué importa", "Circular N° 2.378", "SR 11-7", "NO RIGE EN CHILE", "HISTÓRICA", "NIIF 9, 13 y 7", "vigila cambios normativos"):
        assert x in texto, x


def test_expediente_versiones_reproduccion_y_validacion():
    sol = _forward()
    r = motor.api.valorizar(sol)
    a = inv.nuevo_expediente("T", "Expediente técnico", "nota 1", "", ["x"], sol, {"valor": r["resultado"]["valor"]}, None, datetime(2026, 12, 3, 10))
    a2 = inv.leer_expediente(json.dumps(a).encode())
    b = inv.nuevo_expediente("T", "Expediente técnico", "nota 2", "", ["x"], sol, a2["resultado_motor"], a2, datetime(2026, 12, 4, 10))
    d = inv.nuevo_expediente("T", "Expediente técnico", "nota 3", "", [], sol, a2["resultado_motor"], b, datetime(2026, 12, 5, 10))
    assert (a["version"], b["version"], d["version"]) == (1, 2, 3) and [v["notas"] for v in d["historial"]] == ["nota 1", "nota 2"]
    assert inv.reproducir(d)[0] is True
    d["resultado_motor"] = {"valor": 1.0}
    assert inv.reproducir(d)[0] is False
    for malo in (b"no json", b"[]", b'{"formato": "otro"}', json.dumps({**a, "historial": "x"}).encode(), b" " * (inv.MAX_EXPEDIENTE + 1)):
        with pytest.raises(ValueError):
            inv.leer_expediente(malo)


def test_las_pantallas_financieras_muestran_sus_conexiones():
    import fri.macro as fm
    assert set(grafo.POR_PANTALLA) - {"riesgo", "correlaciones"} == set(fm.VISTAS)
    assert all(i in grafo.NODOS for ids in grafo.POR_PANTALLA.values() for i in ids)
    assert "comprender.mostrar(nombre, sol, r, macro, llamar)" in open(os.path.join(RAIZ, "pricing_ui.py"), encoding="utf-8").read()


# ---------------------------------------------------------------------------
# Autorización por documento y entrega del paquete
# ---------------------------------------------------------------------------
@con_paquete
def test_sin_autorizacion_no_se_muestra_ningun_documento(monkeypatch, tmp_path):
    monkeypatch.setenv("FRI_CONOCIMIENTO_AUTORIZACION", str(tmp_path / "no_existe.json"))
    ok, motivo = k.disponible()
    assert not ok and "no autorizó" in motivo


@con_paquete
def test_solo_los_documentos_autorizados_se_buscan_citan_y_abren(monkeypatch, tmp_path):
    ruta = tmp_path / "a.json"
    ruta.write_text(json.dumps({"paquete_sha256": k.SHA256_PAQUETE, "documentos": {grafo.CMF_CRED: TEXTO, grafo.V2: REFERENCIA}}), encoding="utf-8")
    monkeypatch.setenv("FRI_CONOCIMIENTO_AUTORIZACION", str(ruta))
    assert [d["id"] for d in k.documentos()] == [grafo.CMF_CRED]
    assert [d["id"] for d in k.documentos(referencias=True) if not d["texto"]] == [grafo.V2]
    assert k.pagina(grafo.V2, 11) is None and k.indice_de(grafo.V2) == [] and k.circulares_por_hoja(grafo.CMF_MERC) == []
    r = k.biblioteca().recuperar("swap curva soberana derivados")
    assert {x["documento"]["id"] for x in r["resultados"] + r["evidencia_complementaria"]} <= {grafo.CMF_CRED}
    assert k.biblioteca().metodologia("swap_ois") == []
    ruta.write_text(json.dumps({"paquete_sha256": "otro", "documentos": {}}), encoding="utf-8")
    with pytest.raises(k.ConocimientoNoDisponible, match="otro paquete"):
        k.autorizacion()


def test_los_expedientes_no_se_guardan_en_el_servidor():
    """Investigaciones guardadas: sin escritura a disco ni a la base, sin estado global; solo descarga al navegador y lectura del archivo subido."""
    fuente = open(os.path.join(RAIZ, "fri", "investigacion.py"), encoding="utf-8").read()
    for prohibido in ("open(", "write_", "to_sql", "engine", "session(", "cache_resource", "global ", "Path("):
        assert prohibido not in fuente, prohibido
    assert "st.download_button" in fuente and "st.file_uploader" in fuente
