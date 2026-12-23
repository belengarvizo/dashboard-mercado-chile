"""FRI 2.0 (offline): identidad visual, navegación, fuentes nuevas (CMF, BCCh derivados, FRED) y preservación de FRI 1.0.

QUÉ SE PRUEBA
    - FRI 1.0 queda intacta: su hoja de estilos es byte a byte la de fri-v1.0 y su modo sigue igual.
    - Los lectores de la CMF y del BCCh entienden la estructura real de sus archivos y no inventan lo que no encuentran.
    - El cron no consulta la CMF si el último mes guardado es reciente; las series con derechos reservados no se descargan.
    - Cada sección y pestaña de FRI 2.0 se dibuja sin errores con datos de prueba (sin red ni base)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import hashlib
import re
import io
import os
import sys
from datetime import date

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


@pytest.fixture(autouse=True)
def _entorno_aislado():
    """Las apps de prueba fijan FRI_INTERFAZ y FRI_YAHOO_AUTORIZADO en el proceso; se restauran al terminar cada prueba
    para que no contaminen las suites que corren después (p. ej. las de FRI 1.0, que esperan su propio entorno)."""
    claves = ("FRI_INTERFAZ", "FRI_YAHOO_AUTORIZADO")
    antes = {k: os.environ.get(k) for k in claves}
    yield
    for k, v in antes.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import fuente_bde as bde  # noqa: E402
import fuente_cmf as cmf  # noqa: E402

CSS_FRI_V1 = "95d513d5488303003ae8b61f1557ee33a41a8b7396cc42e84412fa25af9a90fa"   # fri-v1.0


# ---------------------------------------------------------------------------
# FRI 1.0 intacta
# ---------------------------------------------------------------------------
def test_la_hoja_de_estilos_de_fri_1_es_la_de_fri_v1():
    from fri import estilos
    assert hashlib.sha256(estilos.CSS.encode()).hexdigest() == CSS_FRI_V1
    assert estilos.css() == estilos.CSS


def test_los_modos_existentes_no_cambian(monkeypatch):
    from fri import interfaz
    monkeypatch.delenv("FRI_INTERFAZ", raising=False)
    assert interfaz.modo_configurado() == "clasica" and not interfaz.modo_activo({})
    monkeypatch.setenv("FRI_INTERFAZ", "fri")
    assert interfaz.modo_activo({}) and interfaz.modo_configurado() == "fri"
    monkeypatch.setenv("FRI_INTERFAZ", "fri2")
    assert interfaz.modo_configurado() == "fri2" and not interfaz.modo_activo({"ui": "clasica"})


def test_la_paleta_de_fri_2_es_la_aprobada():
    from fri2 import estilos
    aprobada = {"#FD5108", "#FFFFFF", "#000000", "#FE7C39", "#FFAA72", "#FFCDA8", "#FFE8D4", "#A1A8B3", "#B5BCC4", "#CBD1D6", "#DFE3E6", "#EEEFF1",
                "#FF9F00", "#FA143C", "#F05596"}
    assert set(estilos.PALETA.values()) == aprobada
    colores = {v for v in estilos.TOKENS.values() if v.startswith("#")} | set(estilos.COLORES_SERIES)
    assert colores <= aprobada and estilos.TOKENS["fondo"] == "#FFFFFF"
    assert not (colores & {"#FF9F00", "#F05596"})                       # restringidos: no identifican nada
    assert "cordillera" not in estilos.css()                            # sin la portada fotográfica


# ---------------------------------------------------------------------------
# Fuentes nuevas
# ---------------------------------------------------------------------------
def _libro_cmf() -> bytes:
    """Hoja con la estructura real del Reporte Mensual de la CMF (encabezados en tres filas, bancos en la columna B)."""
    filas = [[None] * 6 for _ in range(6)]
    filas += [[None, "Instituciones (*)", "Total activos ", "Colocaciones ", None, "Patrimonio"],
              [None, None, None, "Total", "Colocaciones a costo amortizado ", None],
              [None, None, None, None, None, None],
              [None, "Banco Uno", 100.0, 60.0, 59.0, 10.0], [None, "Banco Dos", 50.0, 30.0, 29.0, 5.0], [None, None, None, None, None, None],
              [None, "Sistema Bancario", 150.0, 90.0, 88.0, 15.0], [None, "Notas:", None, None, None, None]]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as w:
        pd.DataFrame(filas).to_excel(w, sheet_name="Est. Situación Financ. Bancos", header=False, index=False)
    return buf.getvalue()


def test_el_lector_cmf_ubica_los_indicadores_por_encabezado_y_no_inventa():
    filas, faltan = cmf.parsear(_libro_cmf(), "financiero", date(2026, 10, 31))
    por = {(f["codigo"]): f["valor"] for f in filas}
    assert por["CMF.activos.banco_uno"] == 100 and por["CMF.colocaciones.sistema_bancario"] == 90 and por["CMF.patrimonio.banco_dos"] == 5
    assert "CMF.colocaciones.banco_uno" in por and por["CMF.colocaciones.banco_uno"] == 60      # «Colocaciones | Total», no la subcolumna
    assert "pasivos" in faltan and "roae" in faltan                                             # lo que no está se informa
    assert all(f["fecha"] == date(2026, 10, 31) for f in filas)


OFICIALES = os.path.join(RAIZ, "tests", "datos_oficiales", "cmf")
HUELLAS_OFICIALES = {"articles-101122_recurso_1.xlsx": "58b1416e6cc2328127e7b93d8ef20c10d42b7c20fd7c17d3f6ed8ade5140c53e",
                     "articles-115274_recurso_1.xlsx": "5ea04598c128bae4048182cbab32522e029ffb06be9a41028516caaf08d66b7d"}


def _oficial(nombre: str) -> bytes:
    """Archivo OFICIAL de la CMF (tests/datos_oficiales/cmf/FUENTE.md), verificado por SHA-256 antes de usarse."""
    b = open(os.path.join(OFICIALES, nombre), "rb").read()
    assert hashlib.sha256(b).hexdigest() == HUELLAS_OFICIALES[nombre], f"{nombre} no es el archivo oficial registrado"
    return b


def test_archivo_oficial_cmf_financiero_oct_2026():
    filas, faltan = cmf.parsear(_oficial("articles-115274_recurso_1.xlsx"), "financiero", date(2026, 10, 31))
    por = {f["codigo"]: f for f in filas}
    assert faltan == [] and len({f["nombre"].split(" · ")[-1] for f in filas}) == 19
    assert len([f for f in filas if f["codigo"].split(".")[1] in {k for k, *_ in cmf.INDICADORES["financiero"][:18]}]) == 340
    assert por["CMF.activos.sistema_bancario"]["valor"] == pytest.approx(452733925.761635)          # MM$
    assert por["CMF.roae.banco_del_estado_de_chile"]["valor"] == pytest.approx(11.335571389657597)
    assert "régimen impositivo distinto" in por["CMF.roae.banco_del_estado_de_chile"]["nota"]          # nota (4) conservada
    assert not any(re.search(r"\((\*+|\d{1,2})\)\s*$", f["nombre"]) for f in filas)            # ningún nombre con marca
    assert "CMF.activos.tenpo_bank_chile" in por and not any("security" in c for c in por)          # Tenpo entra; Security fusionado
    assert por["CMF.activos.jp_morgan_chase_bank_n_a"]["nombre"].endswith("· JP Morgan Chase Bank, N.A.")  # un solo nombre por entidad
    v = lambda k: por[f"CMF.{k}.sistema_bancario"]["valor"]                                       # noqa: E731
    assert v("depositos_vista") + v("depositos_plazo") == pytest.approx(v("depositos"), rel=1e-9)   # identidad contable oficial
    assert v("coloc_comerciales") + v("coloc_consumo") + v("coloc_vivienda") <= v("colocaciones")  # el total incluye bancos y VR
    assert v("gastos_intereses") < 0 < v("ingresos_intereses")                                      # signos tal como publica la CMF


def test_archivo_oficial_cmf_capital_sep_2025_conserva_la_nota_en_revision():
    filas, faltan = cmf.parsear(_oficial("articles-101122_recurso_1.xlsx"), "capital", date(2025, 9, 30))
    por = {f["codigo"]: f for f in filas}
    assert faltan == [] and len([f for f in filas if f["codigo"].split(".")[1] in {k for k, *_ in cmf.INDICADORES["capital"][:9]}]) == 161
    be = lambda k: por[f"CMF.{k}.banco_del_estado_de_chile"]["valor"]                              # noqa: E731
    assert be("apr_credito") + be("apr_mercado") + be("apr_operacional") == pytest.approx(be("apr"), rel=1e-9)
    assert be("solvencia") > be("exigido_pe_apr") > 8                                               # alcanzado vs exigido publicado
    assert "CMF.exigido_pe_apr.sistema_bancario" not in por                                          # sin requerimiento: no se inventa
    itau, sistema = por["CMF.solvencia.banco_itau_chile"], por["CMF.solvencia.sistema_bancario"]
    assert itau["valor"] == pytest.approx(17.7219130689851) and itau["nota"] == "Información en revisión."
    assert sistema["nombre"] == "CMF · Patrimonio efectivo / APR · Sistema Bancario" and sistema["nota"] == "Información en revisión."
    solv = [f for f in filas if f["codigo"].startswith("CMF.solvencia.")]
    assert solv[-1]["nombre"].endswith("Sistema Bancario")                                          # se detiene en el sistema


def test_el_listado_cmf_da_el_fin_de_mes_de_cada_reporte():
    html = ('<a href="w4-article-115274.html">Reporte Mensual de Información Financiera del Sistema Bancario - Octubre 2026</a>'
            '<a href="w4-article-114567.html">Reporte Mensual de Información Financiera del Sistema Bancario - Septiembre 2026</a>'
            '<a href="w4-article-1.html">Otra cosa</a>')
    assert cmf.reportes(html, "financiero") == [(date(2026, 10, 31), 115274), (date(2026, 9, 30), 114567)]
    # formato del sitio nuevo de la CMF (dic-2026)
    nuevo = ('<a href="/cmf/estadisticas/Reportes/115274:Reporte-Mensual-Octubre-2026">Reporte Mensual de Información Financiera '
             'del Sistema Bancario - Octubre 2026</a><a href="/cmf/estadisticas/Reportes/9:Otra">Otra cosa</a>')
    assert cmf.reportes(nuevo, "financiero") == [(date(2026, 10, 31), 115274)]


def test_cmf_avisa_si_no_reconoce_ningun_reporte():
    import pytest
    from scripts import actualizar_cmf
    with pytest.raises(RuntimeError, match="no se reconoció ningún reporte"):
        actualizar_cmf.obtener(1, {}, descargar=lambda u: b"<html></html>")


def test_el_lector_bde_lee_codigos_nombres_y_valores():
    html = ('<th class="thData">Sel.</th><th class="thData al">Serie</th><th class="thData">Sep.2026</th><th class="thData">Oct.2026</th>'
            '<tbody><tr> <td class="nw ac"> <input data-serie="F099.X.M" data-name="Monto vigente total" /> </td> <td><span class="sname">x</span></td>'
            '<td class="ar col">303.240</td> <td class="ar col">1.234,5</td> </tr></tbody>')
    s = bde.parsear(html)
    assert s == [{"codigo": "F099.X.M", "nombre": "Monto vigente total",
                  "observaciones": [{"fecha": date(2026, 9, 30), "valor": 303240.0}, {"fecha": date(2026, 10, 31), "valor": 1234.5}]}]


def test_el_catalogo_de_derivados_distingue_nocionales_de_precios():
    tipos = {d["tipo"] for d in bde.CATALOGO}
    assert tipos == {"nocional", "precio_observado"}
    assert [d["etiqueta"] for d in bde.CATALOGO if d["tipo"] == "precio_observado"] == ["Precio forward UF a 12 meses, interbancario (promedio de operaciones)"]
    assert len({d["codigo"] for d in bde.CATALOGO}) == len(bde.CATALOGO) == 30


def test_el_cron_no_consulta_la_cmf_si_el_ultimo_mes_es_reciente():
    import actualizar_cmf as a
    ya = {"financiero": {date(2026, 10, 31)}, "capital": {date(2026, 9, 30)}}
    assert not a.hay_que_consultar(ya, hoy=date(2026, 11, 5))
    assert a.hay_que_consultar(ya, hoy=date(2026, 11, 15))
    assert a.hay_que_consultar({"financiero": set(), "capital": set()}, hoy=date(2026, 11, 5))


def test_las_series_con_derechos_reservados_no_se_descargan():
    import actualizar_bcch as ab
    idents = {j["ident"] for j in ab._construir_jobs()}
    assert not idents & {"SP500", "LRHUTTTTEZM156S", "JPNCPIALLMINMEI"}
    assert {"BAMLC0A0CM", "BAMLH0A0HYM2", "IR3TIB01CNM156N"} <= idents          # Fase G: fuentes tratadas como autorizadas
    assert {"SOFR", "DTWEXBGS", "CP0000EZ19M086NEST", "IRLTLT01JPM156N"} <= idents
    assert {d["codigo"] for d in bde.CATALOGO} <= idents


# ---------------------------------------------------------------------------
# Navegación de FRI 2.0
# ---------------------------------------------------------------------------
def _app(seccion, pestana, yahoo=False):
    import os
    import numpy as np
    import pandas as pd
    import streamlit as st
    import fuente_bde as bde
    import fuente_cmf as cmf
    import fri2.interfaz as fri2
    from fri2.internacional import S
    os.environ["FRI_INTERFAZ"] = "fri2"
    os.environ["FRI_YAHOO_AUTORIZADO"] = "si" if yahoo else ""
    st.query_params["s"] = seccion
    st.query_params["p"] = pestana
    rng = np.random.default_rng(5)
    partes = []
    for n in list(S.values()) + ["Tasa de política monetaria (TPM)", "Tipo de cambio observado", "Unidad de fomento (UF)"]:
        f = pd.bdate_range("2019-01-01", "2026-11-30")
        partes.append(pd.DataFrame({"nombre": n, "fecha": f.date, "valor": 3 + np.cumsum(rng.normal(0, .01, len(f)))}))
    meses = pd.date_range("2024-09-30", "2026-10-31", freq="ME")
    for k in cmf.ROTULOS:
        for inst in ("Banco Uno", cmf.SISTEMA):
            partes.append(pd.DataFrame({"nombre": cmf.nombre(k, inst), "fecha": meses.date, "valor": 10 + np.arange(len(meses), dtype=float)}))
    for d in bde.CATALOGO:
        partes.append(pd.DataFrame({"nombre": bde.nombre(d), "fecha": meses.date, "valor": 1000 + np.arange(len(meses), dtype=float)}))
    macro = pd.concat(partes)
    vacio = lambda *a, **k: pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "volumen"])  # noqa: E731
    meta = pd.DataFrame({"fuente": ["bcch"], "ultima_actualizacion": [pd.Timestamp("2026-12-02 21:00")]})
    st.session_state["_devuelta"] = fri2.navegar(lambda: meta, "Autora", cargadores={
        "macro": lambda: macro, "precios": vacio, "briefs": lambda: pd.DataFrame({"fecha": ["2026-12-02", "2026-12-03"], "contenido": ["viejo", "**Global Overview**\n- Item uno cuesta $5\n" + "x" * 3000],
                                         "generado_en": pd.Timestamp("2026-12-03 11:00")}),
        "noticias": lambda: pd.DataFrame({"fuente": ["x"], "titulo": ["Titular"], "link": ["https://example.org"], "fecha_publicacion": [pd.Timestamp("2026-12-01")]}),
        "pdf_brief": lambda: b"%PDF-1.4 prueba", "pdf_brief_fecha": lambda f: b"%PDF-1.4 " + f.encode()})


PANTALLAS = [("sintesis", "")] + [("internacional", p) for p in ("panorama", "actividad", "inflacion", "empleo", "politica", "tasas")] + \
            [("banca", p) for p in ("panorama", "entidades", "estados", "rentabilidad", "credito", "liquidez", "solvencia", "riesgos", "regulacion")] + \
            [("derivados", p) for p in ("panorama", "tipo", "tasas", "uf/clp", "participantes", "coberturas", "regulacion")]


@pytest.mark.parametrize("seccion,pestana", PANTALLAS)
def test_cada_pantalla_de_fri_2_se_dibuja_sin_errores(seccion, pestana):
    at = AppTest.from_function(_app, args=(seccion, pestana), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    texto = " ".join(m.value for m in at.markdown)
    assert "fri2-barra" in texto and "class=\"fri2-cabecera\"" not in texto   # 10-12-2026: sin cabecera grande; el menú indica la sección


def test_las_secciones_clasicas_se_devuelven_al_dashboard():
    at = AppTest.from_function(_app, args=("derivados", "valorizacion"), default_timeout=120)
    at.run()
    assert not at.exception and at.session_state["_devuelta"] == "Derivados"


# ---------------------------------------------------------------------------
# Fase B: rutas de preservación (cada herramienta de FRI 1.0 tiene una ruta en FRI 2.0)
# ---------------------------------------------------------------------------
LAB = "fri2_orig_Laboratorio Financiero"
RUTAS = [  # (sección, pestaña, valores de los selectores, sección clásica que debe ejecutarse)
    ("nacional", "mercados", {"fri2_nac_mercados": "Acciones IPSA"}, "Acciones IPSA"),
    ("nacional", "mercados", {"fri2_nac_mercados": "Atribución IPSA"}, "Atribución IPSA"),
    ("nacional", "mercados", {"fri2_nac_mercados": "ETF y renta variable"}, "Renta Variable y ETFs"),
    ("nacional", "mercados", {"fri2_nac_mercados": "Divisas y carry trade"}, "FX y Carry Trade"),
    ("nacional", "mercados", {"fri2_nac_mercados": "Materias primas"}, "Commodities"),
    ("nacional", "mercados", {"fri2_nac_mercados": "VaR, volatilidad y stress test"}, "Riesgo"),
    ("nacional", "estabilidad", {"fri2_nac_estabilidad": "Stress testing y peor escenario (IPSA)"}, "Riesgo"),
    ("nacional", "tasas", {}, "Renta Fija"),
    ("internacional", "actividad", {"fri2_orig_Modelo de Recesión EEUU": True}, "Modelo de Recesión EEUU"),
    ("internacional", "mercados", {}, "Renta Variable y ETFs"),
    ("internacional", "mercados", {"fri2_ap_Renta _Accion_Benchm": "Acciones Dow Jones"}, "Acciones Dow Jones"),
    ("internacional", "mercados", {"fri2_ap_Renta _Accion_Benchm": "Comparación internacional"}, "Benchmark"),
    ("derivados", "valorizacion", {}, "Derivados"),
    ("derivados", "sensibilidades", {}, "Derivados"),
    ("derivados", "sensibilidades", {"fri2_der_sens": "Mercado y volatilidad (cadena de opciones)"}, "Derivados"),
    ("investigacion", "explorador", {}, "Indicadores macro"),
    ("informes", "especializados", {"fri2_orig_Brief Premercado": True}, "Brief Premercado"),
]
OCULTAS = ("Divisas", "Simulación Mesa de Dinero", "Defensa Top-Down")
SIN_RUTA_EN_FRI2 = {"Laboratorio Financiero"}   # oculto a pedido (10-12-2026); ver LABORATORIO_VISIBLE en fri2/interfaz.py


def _correr_ruta(seccion, pestana, valores, yahoo=True):
    at = AppTest.from_function(_app, args=(seccion, pestana, yahoo), default_timeout=120)
    for k, v in valores.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    return at


@pytest.mark.parametrize("seccion,pestana,valores,esperada", RUTAS)
def test_cada_herramienta_de_fri_1_tiene_una_ruta_en_fri_2(seccion, pestana, valores, esperada):
    at = _correr_ruta(seccion, pestana, valores)
    assert at.session_state["_devuelta"] == esperada


def test_las_rutas_cubren_todas_las_secciones_publicas_y_ninguna_privada():
    import re
    codigo = open(os.path.join(RAIZ, "app", "dashboard.py"), encoding="utf-8").read()
    todas = re.findall(r'"([^"]+)"', re.search(r"SECCIONES_TODAS = \[(.*?)\]", codigo, re.S).group(1))
    ocultas = tuple(re.findall(r'"([^"]+)"', re.search(r"SECCIONES_FUERA_DEL_SELECTOR = \((.*?)\)", codigo, re.S).group(1)))
    assert ocultas == OCULTAS                                               # restricciones originales intactas
    publicas = set(todas) - set(ocultas) - SIN_RUTA_EN_FRI2
    assert {r[3] for r in RUTAS} == publicas, publicas ^ {r[3] for r in RUTAS}


def test_el_laboratorio_financiero_no_se_ofrece_pero_su_codigo_sigue(monkeypatch):
    """10-12-2026: la autora pidió quitarlo de FRI 2.0 sin borrarlo. Oculto por omisión; con el interruptor vuelve a sus rutas."""
    import fri2.interfaz
    assert fri2.interfaz.LABORATORIO_VISIBLE is False
    at = _correr_ruta("nacional", "mercados", {"fri2_nac_mercados": "Correlaciones y carteras"})
    assert at.session_state["_devuelta"] is None and not any("Laboratorio" in t.label for t in at.toggle)
    monkeypatch.setattr(fri2.interfaz, "LABORATORIO_VISIBLE", True)
    for seccion, pestana, valores in (("nacional", "mercados", {"fri2_nac_mercados": "Correlaciones y carteras", LAB: True}),
                                      ("internacional", "riesgo", {"fri2_int_riesgo": "Laboratorio Financiero (S&P 500)", LAB: True})):
        assert _correr_ruta(seccion, pestana, valores).session_state["_devuelta"] == "Laboratorio Financiero"


def test_las_sensibilidades_abren_la_subpestana_de_la_calculadora():
    at = _correr_ruta("derivados", "sensibilidades", {})
    assert at.session_state["dv_subpestana"] == "Sensibilidades y escenarios"
    at = _correr_ruta("derivados", "sensibilidades", {"fri2_der_sens": "Mercado y volatilidad (cadena de opciones)"})
    assert at.session_state["dv_subpestana"] == "Mercado y volatilidad"


def test_el_riesgo_chileno_esta_en_nacional_y_no_en_internacional():
    at = _correr_ruta("nacional", "mercados", {"fri2_nac_mercados": "Panorama de riesgo del IPSA"})
    assert at.session_state["_devuelta"] is None
    for geo_tab in ({"fri2_int_riesgo": "Condiciones financieras y crédito"}, {"fri2_int_riesgo": "Correlaciones entre activos"}):
        at = _correr_ruta("internacional", "riesgo", geo_tab)
        assert at.session_state["_devuelta"] is None
    import inspect

    import fri2.internacional as intl
    fuente = inspect.getsource(intl)
    assert 'v1("riesgo", "Panorama general")' not in fuente and 'return "Riesgo"' not in fuente


def test_investigacion_es_un_acceso_transversal_visible():
    at = _correr_ruta("sintesis", "", {})
    barra = " ".join(m.value for m in at.markdown if "fri2-barra" in m.value)
    assert ">Investigación<" in barra and ">Informes<" in barra and "Conocimiento" not in barra


def test_fri_2_no_dibuja_la_red_de_conceptos_y_conserva_su_contenido():
    at = _correr_ruta("investigacion", "investigador", {})
    texto = " ".join(m.value for m in at.markdown) + " ".join(e.label for e in at.expander)
    assert not at.get("plotly_chart"), "el mapa de conexiones no debe dibujarse en FRI 2.0"
    assert "Conceptos relacionados" in texto and "Inflación (IPC)" in texto


def test_fri_1_conserva_su_mapa_de_conceptos():
    def app():
        import os
        import pandas as pd
        import streamlit as st
        from fri import investigacion
        os.environ["FRI_INTERFAZ"] = "fri"
        investigacion.investigador({"macro": lambda: pd.DataFrame(columns=["nombre", "fecha", "valor"])})
    at = AppTest.from_function(app, default_timeout=120)
    at.run()
    assert not at.exception and at.get("plotly_chart")


def test_sintesis_muestra_el_resumen_completo_del_ultimo_brief_sin_llamar_a_gemini():
    """Pedido del 10-12-2026: el resumen de noticias del Brief se muestra entero (no un extracto en un desplegable)."""
    at = _correr_ruta("sintesis", "", {}, yahoo=True)
    textos = " ".join(m.value for m in at.markdown)
    assert not any(e.label == "Leer el extracto" for e in at.expander)
    assert "Edición del 03-12-2026, solo en inglés" in textos and "Global Overview" in textos and "&#36;5" in textos
    assert "x" * 3000 in textos                                               # completo, sin cortar
    fuente = open(os.path.join(RAIZ, "fri2", "sintesis.py"), encoding="utf-8").read()
    assert "genai" not in fuente and "generar_brief" not in fuente
    at = _correr_ruta("sintesis", "", {}, yahoo=False)                       # misma regla que la sección original
    assert "Global Overview" not in " ".join(m.value for m in at.markdown)


def test_el_brief_se_muestra_en_espanol_con_su_estructura_y_sin_el_glosario():
    from fri2.sintesis import resumen_en_espanol
    texto = resumen_en_espanol("## Global Overview <<<ES>>> Panorama Global\n- Stocks rose 1.2%. <<<ES>>> Las acciones subieron 1,2%.\n\n"
                               "### Chile <<<ES>>> Chile\n- Congress passed X. <<<ES>>> El Congreso aprobó X.\n"
                               "## Glossary <<<ES>>> Glosario\n- **GDP** — PIB — definición")
    assert texto == "## Panorama Global\n- Las acciones subieron 1,2%.\n\n### Chile\n- El Congreso aprobó X."


def test_sintesis_en_el_orden_pedido_sin_condiciones_monetarias_ni_coyuntura():
    import re
    at = _correr_ruta("sintesis", "", {}, yahoo=True)
    textos = " ".join(m.value for m in at.markdown)
    assert "Condiciones monetarias" not in textos and ">Coyuntura<" not in textos
    titulos = re.findall(r'<div class="t">([^<]+)</div>', textos)                 # títulos de sección de la página
    assert "Chile en cifras" not in titulos and "Entorno internacional" not in titulos and "Key Indicators" in titulos
    for rotulo in ("Dow Jones", "Nasdaq Composite", "VIX", "Petróleo WTI", "Cobre", "Treasury a 10 años"):
        assert rotulo in textos, rotulo
    orden = [titulos.index(t) for t in ("Key Indicators", "Brief Premercado", "Noticias")]
    assert orden == sorted(orden) and textos.rindex("Titular") > textos.index(">Noticias<")
    for quitado in ("Publicaciones", "Financial Knowledge Brain"):   # pedido 10-12-2026
        assert quitado not in titulos and quitado not in textos, quitado
    assert textos.index("Agenda económica de la semana</div>") < textos.index('<div class="t">Noticias</div>')   # agenda antes de noticias
    assert "Cobertura incompleta" not in textos                            # sin ese aviso (10-12-2026)


def test_el_brief_va_en_tarjetas_por_seccion_con_subtitulos_y_vinetas():
    from fri2.sintesis import brief_html
    h = brief_html("## Panorama Global\n- Sube **1,2%** y cuesta $5\n\n## Eventos políticos\n### Chile\n- El Congreso aprobó X\n"
                   "### Global\n- [Fuente](https://example.org) dice algo")
    assert h.count('class="fri2-brief-tarjeta"') == 2 and '<div class="titulo">Panorama Global</div>' in h
    assert '<div class="sub">Chile</div>' in h and '<div class="sub">Global</div>' in h
    assert "<li>Sube <b>1,2%</b> y cuesta &#36;5</li>" in h and '<a href="https://example.org"' in h
    assert "<script" not in brief_html("## T\n- <script>alert(1)</script>")      # el texto se escapa


def test_nacional_sin_agenda_ni_comprender_ni_conceptos_relacionados():
    at = _correr_ruta("nacional", "actividad", {})
    etiquetas = [e.label for e in at.expander]
    assert "Comprender estos indicadores" not in etiquetas and "Conceptos relacionados" not in etiquetas


def test_el_pdf_del_daily_se_descarga_en_sintesis_y_el_semanal_sigue_en_informes():
    at = _correr_ruta("sintesis", "", {}, yahoo=True)
    botones = at.get("download_button")
    assert len(botones) == 1 and botones[0].proto.label == "Descargar el Daily Brief en PDF"
    assert botones[0].proto.deferred_file_id                                 # el PDF se genera recién al hacer clic
    import fri2.interfaz as fi
    import fri2.publicaciones as pub
    assert ("Perspectivas Macrofinancieras", pub.mostrar) in fi._pestanas()["informes"]
    fuente = open(os.path.join(RAIZ, "app", "dashboard.py"), encoding="utf-8").read()
    assert '"pdf_brief": lambda: generar_pdf_brief_premercado()' in fuente


def test_el_aviso_de_fuente_no_disponible_conserva_su_contraste_en_fri_2():
    """La regla general de párrafos en negro no debe dejar ilegible el aviso oscuro de politica_fuentes."""
    import politica_fuentes as pf
    from fri2 import estilos
    assert "background:#2a2517" in pf.html_no_disponible()
    # El navegador normaliza el estilo en línea a rgb(); la regla cubre ambas formas
    assert 'div[style*="background: rgb(42, 37, 23)"] p { color: inherit !important; }' in estilos.css()


def test_banca_no_compara_contra_un_mes_equivocado_cuando_falta_el_del_anio_anterior():
    """Antes, sin el mismo mes del año anterior, se tomaba en silencio un mes más antiguo (y el crecimiento se desalineaba)."""
    from fri2 import banca
    meses = pd.date_range("2024-09-30", periods=26, freq="ME")
    s = pd.Series(range(100, 126), index=meses, dtype=float)
    assert banca._var12(s) == pytest.approx((125 / 113 - 1) * 100)                       # oct-2026 contra oct-2025
    hueco = s.drop(pd.Timestamp("2025-10-31"))
    assert banca._var12(hueco) is None                                                    # no se usa sep-2025 en su lugar
    assert banca.BANCOESTADO in banca.NOTA_BANCOESTADO or "régimen impositivo distinto" in banca.NOTA_BANCOESTADO


def test_las_posiciones_netas_del_mcf_usan_la_nomenclatura_oficial_de_contraparte():
    """Lista oficial «Códigos series para API» del SIID (2026-12-04): F029…ML = «Residentes no bancos», F029…ME = «No residentes»."""
    et = {d["codigo"]: d["etiqueta"] for d in bde.CATALOGO}
    assert et["F029.FWD.STO.ML.D"].endswith("con residentes no bancos") and et["F029.FWD.STO.ME.D"].endswith("con no residentes")
    assert not any("mercado local" in e or "mercado externo" in e for e in et.values())


def test_el_panorama_de_mercados_no_muestra_el_bloque_vacio_del_ipsa():
    """10-12-2026: el bloque «IPSA: evolución y volumen» solo decía «No disponible»; en FRI 2.0 se quita (FRI 1.0 lo conserva)."""
    at = _correr_ruta("nacional", "mercados", {"fri2_nac_mercados": "Panorama de mercados"})
    textos = " ".join(m.value for m in at.markdown)
    assert "IPSA: evolución y volumen" not in textos and "IPSA (Chile)" in textos      # el aviso sigue en la tarjeta
    assert "Comentario interpretativo pendiente" not in textos and "Principales índices" in textos
    import inspect
    from fri import panoramas
    assert '_titulo_panel("IPSA: evolución y volumen")' in inspect.getsource(panoramas.panorama_mercados)


def test_todas_las_pantallas_llevan_el_aviso_de_derechos_de_autor():
    from fri2 import estilos
    texto = estilos.aviso_derechos("Autora")
    assert texto.startswith("© 2026 Autora. Todos los derechos reservados.")
    codigo = open(os.path.join(RAIZ, "app", "dashboard.py"), encoding="utf-8").read()
    assert "pie_derechos(AUTORA)" in codigo.split("_estilos_fri2_final.volcar_metodologia()")[1]   # al final de cada pantalla


def _app_historial(con_nueva):
    import os
    import pandas as pd
    import streamlit as st
    import daily_brief as db
    import fri2.historial_brief as hb
    os.environ["FRI_YAHOO_AUTORIZADO"] = "si"
    doc = db.documento([], "2026-12-08", [], [], "modelo") if con_nueva else None
    df = pd.DataFrame({"fecha": ["2026-12-03", "2026-12-08"], "contenido": ["**Global Overview** en inglés", "versión web"],
                       "contenido_bilingue": [None, __import__("json").dumps(doc) if doc else None],
                       "generado_en": [pd.Timestamp("2026-12-03 07:00"), pd.Timestamp("2026-12-08 07:00")]})
    hb.mostrar({"briefs": lambda: df, "pdf_brief_fecha": lambda f: b"%PDF " + f.encode()})


def test_informes_muestra_el_historial_del_daily_con_pdf_de_cada_edicion_nueva():
    at = AppTest.from_function(_app_historial, args=(True,), default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    caja = at.selectbox(key="fri2_historial_brief")
    assert caja.options == ["08-12-2026", "03-12-2026"]                                    # la más reciente primero
    assert at.get("download_button")[0].proto.label == "Descargar esta edición en PDF"
    caja.select_index(1).run()                                                 # edición antigua: texto, sin PDF
    assert at.get("download_button")[0].proto.label == "Descargar esta edición (texto)"
    assert any("formato anterior" in c.value for c in at.caption)


def test_daily_brief_en_informes_tiene_historial_y_el_brief_del_dia_sigue_disponible():
    at = _correr_ruta("informes", "daily", {})
    assert at.selectbox(key="fri2_historial_brief") is not None
    assert any(t.label == "Abrir el Brief del día con indicadores en vivo" for t in at.toggle)
