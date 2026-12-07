"""Contratos del Financial Knowledge Brain por variante de paquete (FRI 2.0, Fase C1). Offline.

Las tres pruebas históricas de test_fri_entrega2.py (19 documentos, las cuatro clases con resultados, todas las citas con
página) son el contrato del PAQUETE COMPLETO y se conservan sin cambios en sus aserciones. Este archivo es el contrato del
PAQUETE DISTRIBUIBLE, que siempre está en el repositorio, y verifica con él:

    1. integridad de manifiesto y huellas        6. ausencia de filtraciones del texto de las referencias
    2. detección de alteraciones                 7. nada puede salir a un modelo externo
    3. detección de archivos faltantes           8. validez de citas
    4. detección de documentos no autorizados    9. referencias sin texto: ficha, enlace oficial y conexiones, nunca texto
    5. separación de clases de acceso

Se usa la autorización REAL del repositorio (fri/conocimiento_autorizacion.json), no una autorización total de prueba."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import json
import os
import shutil
import sqlite3
import sys

import pytest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

from fri import conocimiento as k, grafo, investigacion as inv  # noqa: E402
from _kb_variantes import COMPLETO, REFERENCIAS, VARIANTE_ACTIVA, variante  # noqa: E402

D = k.DISTRIBUIBLE
AUTORIZACION = json.loads((k.REPO / "fri" / "conocimiento_autorizacion.json").read_text(encoding="utf-8"))["documentos"]
CON_TEXTO = {i for i, d in AUTORIZACION.items() if d["modalidad"] == "texto"}
CLASES_CON_TEXTO = {"normativa_oficial", "guia_oficial_extranjera", "publicacion_banca_central", "documentacion_interna_fri"}


@pytest.fixture
def distribuible(monkeypatch):
    """La app ve exactamente lo que se publicaría: el distribuible con la autorización del repositorio."""
    monkeypatch.setenv("FRI_CONOCIMIENTO_DIR", str(D))
    monkeypatch.delenv("FRI_CONOCIMIENTO_AUTORIZACION", raising=False)
    return D


def _copia(tmp_path):
    copia = tmp_path / "kb"
    shutil.copytree(D, copia, ignore=shutil.ignore_patterns("__pycache__"))
    return copia


def _citas():
    return ({f for n in grafo.NODOS.values() for f in n.fuentes} | {f for r in grafo.RELACIONES for f in r.fuentes}
            | {f for n in inv.NORMAS.values() for f in n["fuentes"]})


# --- Variantes -------------------------------------------------------------------------------------------------------
def test_el_distribuible_esta_en_el_repositorio_y_la_variante_activa_es_una_aprobada():
    assert variante(D) == "distribuible"
    assert VARIANTE_ACTIVA in ("completo", "distribuible", "ausente")         # un manifiesto desconocido falla, no se omite
    assert variante(COMPLETO) in ("completo", "ausente")


# --- 1. Integridad -----------------------------------------------------------------------------------------------------
def test_1_el_manifiesto_del_distribuible_cuadra_con_la_autorizacion_y_el_catalogo():
    m = k.verificar(D)
    catalogo = {d["id"] for d in json.loads((D / "catalogo" / "catalogo.json").read_text(encoding="utf-8"))["documentos"]}
    assert m["contrato"] == k.CONTRATO and m["paquete"] == "fri-knowledge-distribuible"
    assert m["derivado_de"]["paquete_sha256"] == k.SHA256_PAQUETE
    assert set(m["documentos"]) == CON_TEXTO and len(CON_TEXTO) == 15
    assert set(m["solo_referencia"]) == REFERENCIAS == set(AUTORIZACION) - CON_TEXTO
    assert not set(m["documentos"]) & set(m["solo_referencia"]) and set(m["documentos"]) | set(m["solo_referencia"]) == catalogo
    assert all(not d["texto_en_repositorio"] or i in CON_TEXTO for i, d in AUTORIZACION.items())


# --- 2. Alteraciones ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("archivo", ["catalogo/categorias.json", "catalogo/catalogo.json", "indice_fri.sqlite"])
def test_2_cualquier_alteracion_de_un_archivo_lo_invalida_y_lo_nombra(tmp_path, archivo):
    copia = _copia(tmp_path)
    with open(copia / archivo, "ab") as f:
        f.write(b" ")
    with pytest.raises(k.ConocimientoNoDisponible, match=archivo.split("/")[-1].replace(".", r"\.")):
        k.verificar(copia)


def test_2_un_manifiesto_editado_no_se_acepta_aunque_sea_coherente_consigo_mismo(tmp_path):
    copia = _copia(tmp_path)
    m = json.loads((copia / "MANIFIESTO.json").read_text(encoding="utf-8"))
    (copia / "catalogo" / "categorias.json").write_text("{}", encoding="utf-8")
    m["archivos"]["catalogo/categorias.json"] = k._sha(copia / "catalogo" / "categorias.json")   # la huella se «arregla»
    (copia / "MANIFIESTO.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(k.ConocimientoNoDisponible, match="manifiesto"):
        k.verificar(copia)


# --- 3. Faltantes ------------------------------------------------------------------------------------------------------
def test_3_un_archivo_faltante_se_detecta_y_se_nombra(tmp_path):
    copia = _copia(tmp_path)
    (copia / "catalogo" / "glosario_kb4.json").unlink()
    with pytest.raises(k.ConocimientoNoDisponible, match="glosario_kb4"):
        k.verificar(copia)
    shutil.rmtree(copia)
    copia.mkdir()
    with pytest.raises(k.ConocimientoNoDisponible, match="no está instalado"):
        k.verificar(copia)


# --- 4. Documentos no autorizados --------------------------------------------------------------------------------------
def test_4_el_indice_solo_trae_texto_de_los_documentos_autorizados():
    assert k._con_texto(D) == CON_TEXTO
    con = sqlite3.connect(f"file:{(D / 'indice_fri.sqlite').as_posix()}?mode=ro", uri=True)
    try:
        for tabla in ("documentos", "paginas_texto", "paginas_meta", "fts"):
            assert {r[0] for r in con.execute(f"SELECT DISTINCT doc_id FROM {tabla}")} <= CON_TEXTO, tabla
    finally:
        con.close()


def test_4_texto_agregado_de_un_documento_no_autorizado_invalida_el_paquete(tmp_path):
    copia = _copia(tmp_path)
    con = sqlite3.connect(copia / "indice_fri.sqlite")
    con.execute("INSERT INTO paginas_texto (doc_id, pagina, etiqueta, texto, busqueda, calidad) VALUES (?, 1, '1', 'texto ajeno', 'texto ajeno', 1)",
                ("us-fr-sa-ccr-2020",))
    con.commit()
    con.close()
    with pytest.raises(k.ConocimientoNoDisponible, match="indice_fri.sqlite"):
        k.verificar(copia)


def test_4_autorizar_como_texto_una_referencia_no_hace_aparecer_un_texto_que_no_existe(distribuible, monkeypatch, tmp_path):
    ruta = tmp_path / "a.json"
    todo = {i: {"modalidad": "texto", "texto_en_repositorio": True, "mostrar_extractos": True, "mostrar_paginas": True} for i in AUTORIZACION}
    ruta.write_text(json.dumps({"paquete_sha256": k.SHA256_PAQUETE, "documentos": todo}), encoding="utf-8")
    monkeypatch.setenv("FRI_CONOCIMIENTO_AUTORIZACION", str(ruta))
    assert {d["id"] for d in k.documentos()} == CON_TEXTO
    assert all(k.pagina(i, 1) is None for i in REFERENCIAS)


# --- 5. Clases de acceso -----------------------------------------------------------------------------------------------
def test_5_cada_clase_con_texto_devuelve_solo_su_clase(distribuible):
    b = k.biblioteca()
    presentes = {d["clase"] for d in k.documentos()}
    assert presentes == CLASES_CON_TEXTO
    for clase in presentes - {"publicacion_banca_central"}:
        r = b.recuperar("derivatives exposure riesgo", clases={clase})
        assert r["resultados"] and {x["clase_fuente"] for x in r["resultados"]} == {clase}, clase


def test_5_la_norma_extranjera_solo_existe_como_referencia_rotulada(distribuible):
    r = k.biblioteca().recuperar("derivatives exposure riesgo", clases={"normativa_extranjera"})
    assert r["resultados"] == [] and r["evidencia_complementaria"] == []
    sa = [d for d in k.documentos(referencias=True) if d["id"].startswith("us-fr-sa-ccr")]
    assert len(sa) == 2 and all(not d["texto"] and d["clase"] == "normativa_extranjera" and "no rige en Chile" in d["etiqueta"] for d in sa)
    internos = [d for d in k.documentos() if d["clase"] == "documentacion_interna_fri"]
    assert internos and all("no es evidencia regulatoria" in d["etiqueta"] for d in internos)


# --- 6. Filtraciones ---------------------------------------------------------------------------------------------------
def test_6_ninguna_busqueda_ni_acceso_directo_devuelve_texto_de_una_referencia(distribuible):
    b = k.biblioteca()
    for consulta in ("SA-CCR replacement cost potential future exposure", "trading capital markets activities manual", "compendio normas contables bancos"):
        r = b.recuperar(consulta)
        assert not {x["documento"]["id"] for x in r["resultados"] + r["evidencia_complementaria"]} & REFERENCIAS, consulta
    for doc, pag in {c for c in _citas() if c[0] in REFERENCIAS}:
        assert k.pagina(doc, pag) is None
    assert all(k.indice_de(i) == [] for i in REFERENCIAS)


# --- 7. Modelos externos -----------------------------------------------------------------------------------------------
def test_7_nada_del_paquete_puede_salir_a_un_modelo_externo(distribuible):
    from bf.contrato import contexto_para_modelo_externo
    b = k.biblioteca()
    for clase in CLASES_CON_TEXTO | {"normativa_extranjera"}:
        assert contexto_para_modelo_externo(b.recuperar("derivatives exposure riesgo capital", clases={clase})) == [], clase
    assert contexto_para_modelo_externo(b.recuperar("riesgo de crédito equivalente")) == []
    for m in ("investigacion", "conocimiento", "comprender", "grafo"):
        fuente = open(os.path.join(RAIZ, "fri", f"{m}.py"), encoding="utf-8").read()
        assert "genai" not in fuente and "requests" not in fuente and "urllib" not in fuente, m


# --- 8 y 9. Citas y referencias sin texto ------------------------------------------------------------------------------
def test_8_cada_cita_tiene_pagina_o_es_una_referencia_declarada(distribuible):
    sin_pagina = {c for c in _citas() if not k.pagina(*c)}
    assert {c[0] for c in sin_pagina} <= REFERENCIAS                       # nunca una cita rota de un documento con texto
    assert all(k.pagina(*c) for c in _citas() if c[0] in CON_TEXTO)
    fichas = {d["id"]: d for d in k.documentos(referencias=True)}
    assert set(inv.NORMAS) == {i for i, d in fichas.items() if d["clase"] != "documentacion_interna_fri"}
    assert all(d["institucion"] for d in fichas.values())
    assert "2.3 Equivalentes de créditos" in " ".join(k.pagina(grafo.CMF_CRED, 2)["texto"].split())
    assert "SOBERANA" in k.pagina(grafo.V2, 11)["texto"] and "25%" in k.pagina(grafo.CMF_MERC, 11)["texto"]
    assert "supersedes" in k.pagina(grafo.FED_MOD, 1)["texto"]


def test_9_las_referencias_conservan_ficha_enlace_oficial_y_conexiones_sin_texto(distribuible):
    fichas = {d["id"]: d for d in k.documentos(referencias=True)}
    assert {i for i, d in fichas.items() if not d["texto"]} == REFERENCIAS
    assert all(fichas[i]["url"].startswith("https://") and fichas[i]["titulo"] for i in REFERENCIAS)
    citadas = {c[0] for c in _citas()} & REFERENCIAS
    assert citadas == REFERENCIAS                                           # siguen conectadas a la red y al observatorio
    assert all(AUTORIZACION[i]["modalidad"] == "referencia" and AUTORIZACION[i]["fundamento"] for i in REFERENCIAS)


def test_4_la_carpeta_versionada_del_distribuible_no_trae_archivos_fuera_del_manifiesto():
    """k.verificar() no rechaza archivos AGREGADOS que el manifiesto no lista (propuesta pendiente: que los rechace).
    Mientras tanto, esta prueba impide que un documento restringido o código ajeno entre al paquete que se versiona."""
    m = json.loads((D / "MANIFIESTO.json").read_text(encoding="utf-8"))
    presentes = {p.relative_to(D).as_posix() for p in D.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    assert presentes == set(m["archivos"]) | {"MANIFIESTO.json"}


# --- E1 (Fase E): el verificador rechaza en tiempo de carga lo que antes solo vigilaba la prueba de la carpeta ----------
def test_e1_un_archivo_agregado_impide_la_carga_y_el_bytecode_es_el_unico_auxiliar_permitido(tmp_path):
    copia = _copia(tmp_path)
    (copia / "bf" / "__pycache__").mkdir(exist_ok=True)
    (copia / "bf" / "__pycache__" / "motor.cpython-313.pyc").write_bytes(b"\0")      # auxiliar permitido
    k.verificar(copia)
    for agregado in ("bf/extra.py", "documento_restringido.pdf", "catalogo/otro.json"):
        p = copia / agregado
        p.write_bytes(b"x")
        with pytest.raises(k.ConocimientoNoDisponible, match="no autorizados") as e:
            k.verificar(copia)
        assert agregado in str(e.value) and "x" not in str(e.value).split(":")[-1].replace(agregado, "")   # nombra, no muestra contenido
        p.unlink()


def test_e1_rutas_inseguras_del_manifiesto_se_rechazan():
    raiz = os.path.realpath(D)
    for mala in ("../fuera.txt", "/etc/passwd", "C:/Windows/x", r"bf\motor.py", "a/../../b", ""):
        assert not k._ruta_segura(mala, raiz), mala
    assert k._ruta_segura("bf/motor.py", raiz) and k._ruta_segura("catalogo/catalogo.json", raiz)


def test_e1_un_enlace_que_sale_del_paquete_impide_la_carga(tmp_path, monkeypatch):
    """Un symlink o junction se detecta porque su ruta real sale de la carpeta. Se simula la resolución (sin crear un enlace
    real: el guardia de procesos prohíbe las API de sistema que lo crean) y se prueba la misma regla del verificador."""
    copia = _copia(tmp_path)
    enlace = copia / "catalogo" / "enlace"
    enlace.mkdir()
    afuera = str(tmp_path / "afuera")
    real = os.path.realpath
    monkeypatch.setattr(k.os.path, "realpath", lambda p: afuera if os.fspath(p) == os.fspath(enlace) else real(p))
    with pytest.raises(k.ConocimientoNoDisponible, match="salen del paquete"):
        k.verificar(copia)


def test_e1_texto_de_un_documento_restringido_en_el_distribuible_impide_la_carga(monkeypatch):
    real = k._con_texto
    monkeypatch.setattr(k, "_con_texto", lambda base: real(base) | {"us-fr-sa-ccr-2020"})
    with pytest.raises(k.ConocimientoNoDisponible, match="no autorizados para distribución"):
        k.verificar(D)


def test_e1_referencias_externas_solo_https_y_texto_de_procedencia_solo_en_documentacion_interna():
    assert k._referencia_segura("https://www.cmfchile.cl/x.pdf", "normativa_oficial")
    assert k._referencia_segura("repositorio local FRI-prototipos/v1@3bda5f1:docs/A.md", "documentacion_interna_fri")
    for mala in ("http://x.cl/a.pdf", "file:///C:/a.pdf", "javascript:alert(1)", "C:\\docs\\a.pdf", "/home/a.pdf"):
        assert not k._referencia_segura(mala, "normativa_oficial"), mala
    assert not k._referencia_segura("repositorio local x", "normativa_oficial")       # una norma oficial exige https


def test_e1_una_clase_de_fuente_desconocida_impide_la_carga(distribuible, monkeypatch):
    import bf.contrato as bc
    k._cargar.cache_clear()
    monkeypatch.setattr(bc, "clase_fuente", lambda d: "clase_inventada")
    try:
        ok, motivo = k.disponible()
        assert not ok and "clase de fuente no reconocida" in motivo
    finally:
        k._cargar.cache_clear()


# --- E4 y E5 ---------------------------------------------------------------------------------------------------------
TEMAS_MINUTAS = ("ran-21-1", "ran-21-6", "ran-21-7", "ran-21-8", "riesgo-contraparte", "pv01", "vega", "curva-derivados")


def test_e4_las_minutas_pueden_citar_referencias_autorizadas_con_los_componentes_existentes(distribuible):
    """Para cada tema de Banca y Derivados: cada cita de la red se resuelve a una página de un documento CON texto autorizado,
    o a una ficha de referencia (sin texto, con enlace oficial https). Nunca se afirma un respaldo que el paquete no tiene."""
    fichas = {d["id"]: d for d in k.documentos(referencias=True)}
    for tema in TEMAS_MINUTAS:
        citas = set(grafo.NODOS[tema].fuentes) | {f for r, _, _ in grafo.relaciones_de(tema) for f in r.fuentes}
        assert citas, tema
        for doc, pag in citas:
            ficha = fichas[doc]
            if ficha["texto"]:
                assert k.pagina(doc, pag), (tema, doc, pag)                                 # respaldo con texto verificable
            else:
                assert doc in REFERENCIAS and k.pagina(doc, pag) is None and ficha["url"].startswith("https://")
            assert ficha["institucion"] and ficha["etiqueta"]                               # clase rotulada (p. ej. «no rige en Chile»)


def test_e5_ningun_contenido_del_knowledge_brain_llega_a_gemini_ni_a_otro_modelo_externo():
    import pathlib
    raiz = pathlib.Path(RAIZ)
    brief = (raiz / "scripts" / "generar_brief.py").read_text(encoding="utf-8")
    assert not any(x in brief for x in ("conocimiento", "biblioteca", "indice_fri", "fri_knowledge", "investigacion", "grafo"))
    for p in list((raiz / "fri").glob("*.py")) + list((raiz / "fri2").glob("*.py")) + [raiz / "lecturas.py", raiz / "valorizacion_fri.py"]:
        fuente = p.read_text(encoding="utf-8")
        assert "genai" not in fuente and "generate_content" not in fuente and "openai" not in fuente.lower(), p.name


def test_e1_un_pyc_dentro_del_paquete_nunca_se_ejecuta_en_lugar_del_fuente_verificado(distribuible):
    """El único auxiliar permitido (__pycache__/*.pyc) no puede reemplazar código: tras cargar el paquete, Python resuelve el
    bytecode de bf/ fuera de la carpeta del paquete (sys.pycache_prefix)."""
    import importlib.util
    k.disponible()
    destino = importlib.util.cache_from_source(str(D / "bf" / "motor.py"))
    assert sys.pycache_prefix and not os.path.realpath(destino).startswith(os.path.realpath(D))
