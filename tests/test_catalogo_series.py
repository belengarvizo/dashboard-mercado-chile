"""Catálogo central de series (FRI 2.0, Fase C2). Offline: no descarga ni toca la base.

QUÉ SE PRUEBA
    - El catálogo coincide EXACTAMENTE con los registros del cron (no es un sistema paralelo): ninguna serie descargada sin
      describir y ninguna descrita que no se descargue.
    - Identificador interno único y distinto del código externo donde el proveedor usa otro (FRED, Yahoo).
    - Unidades de un vocabulario cerrado; porcentajes, puntos porcentuales y montos no se confunden.
    - Licencia asignada a cada serie; las series con derechos reservados excluidas no reaparecen.
    - Fechas de publicación y adquisición por observación: «no registrado», nunca inventadas.
    - Los consumidores se calculan desde el código y las series de las pantallas existen en el catálogo."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
from datetime import date

import pandas as pd

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "scripts")]

import catalogo_series as cs  # noqa: E402


def test_el_catalogo_es_exactamente_lo_que_descarga_el_cron():
    import actualizar_acciones as aa
    import actualizar_bcch as a
    macro = {s.id for s in cs.catalogo() if s.tabla == "series_macro" and not s.id.startswith("CMF.")}
    import fuente_cochilco as fc
    assert macro == {j["codigo"] for j in a._construir_jobs()} | {a.CODIGO_UST10, a.CODIGO_UST2} | set(fc.SERIES_EXCEL)
    assert {s.id for s in cs.catalogo() if s.tabla == "precios_acciones"} == set(aa.TICKERS_A_DESCARGAR)
    import fuente_cmf as cmf
    assert {s.id for s in cs.catalogo() if s.id.startswith("CMF.")} == {f"CMF.{k}.*" for k in cmf.ROTULOS}


def test_identificadores_unicos_y_codigo_externo_separado():
    ids = [s.id for s in cs.catalogo()]
    assert len(ids) == len(set(ids))
    nombres = [s.nombre for s in cs.catalogo() if s.tabla == "series_macro"]
    assert len(nombres) == len(set(nombres))                                   # las pantallas leen por nombre: no puede repetirse
    for s in cs.catalogo():
        if s.id.startswith("FRED."):
            assert s.codigo_externo == s.id[5:] and s.url_oficial == f"https://fred.stlouisfed.org/series/{s.codigo_externo}"
        if s.id.startswith("YF."):
            assert s.codigo_externo == s.id[3:]


def test_atributos_completos_con_vocabulario_cerrado():
    for s in cs.catalogo():
        assert s.unidad in cs.UNIDADES, (s.id, s.unidad)
        assert s.licencia in cs.LICENCIAS, (s.id, s.licencia)
        assert s.frecuencia in ("diaria", "semanal", "mensual", "trimestral"), s.id
        for campo in ("propietario", "proveedor", "conector", "categoria", "unidad_original", "url_oficial"):
            assert getattr(s, campo), (s.id, campo)
        assert s.fecha_publicacion == s.fecha_adquisicion == cs.NO_REGISTRADO      # la base no las guarda: no se inventan


def test_porcentajes_puntos_porcentuales_y_montos_no_se_confunden():
    por = {s.id: s for s in cs.catalogo()}
    assert por["FRED.BAA10Y"].unidad == "pp"                                     # un diferencial, no una tasa
    assert all(por[i].unidad == "pct" for i in ("F022.TPM.TIN.D001.NO.Z.D", "G073.IPC.V12.2023.M", "FRED.DFF", "F049.DES.TAS.INE9.10.M"))
    assert por["G073.IPC.IND.2023.M"].unidad == "indice" and por["F073.TCO.PRE.Z.D"].unidad == "clp_por_usd"
    der = [s for s in cs.catalogo() if s.categoria == "derivados"]
    import fuente_bde as bde
    assert len(der) == 30 + len(bde.CATALOGO_AMPLIADO) and {s.tipo_dato for s in der} == {"nocional", "precio_observado"}
    assert all(s.unidad in ("mm_usd", "mmm_clp", "miles_uf") for s in der if s.tipo_dato == "nocional")
    assert "puntos básicos" not in cs.UNIDADES["pp"].replace("no puntos básicos", "")


def test_los_oas_de_ice_entran_como_series_propias_sin_empalmarse_con_el_spread_baa():
    """Fase G: la propietaria trata las fuentes como autorizadas. Los OAS entran con su propia licencia (ICE, no Moody's),
    en pp, y como series DISTINTAS del BAA10Y; la tasa a 3 meses de China tampoco continúa la serie detenida."""
    externos = {s.codigo_externo for s in cs.catalogo()}
    assert "SP500" not in externos
    oas = [s for s in cs.catalogo() if s.codigo_externo.startswith("BAML")]
    assert {s.codigo_externo for s in oas} == {"BAMLC0A0CM", "BAMLH0A0HYM2"}
    assert all(s.licencia == "fred_ice" and s.unidad == "pp" and "no se empalma" in s.notas for s in oas)
    assert cs.por_id("FRED.BAA10Y").licencia == "fred_moodys" and cs.por_id("FRED.BAA10Y").nombre not in {s.nombre for s in oas}
    corto, tres = cs.por_id("FRED.IRSTCI01CNM156N"), cs.por_id("FRED.IR3TIB01CNM156N")
    assert corto and tres and corto.nombre != tres.nombre and "no la continúa" in corto.notas


def test_las_series_que_leen_las_pantallas_existen_en_el_catalogo():
    import catalogo_fx as fx
    from fri2.internacional import S
    for nombre in list(S.values()) + [fx.NOMBRE_TASA_EEUU, fx.NOMBRE_TASA_CHILE, fx.NOMBRE_TIPO_DE_CAMBIO_OBSERVADO, fx.NOMBRE_COBRE]:
        assert cs.por_nombre(nombre), nombre


def test_consumidores_se_calculan_desde_el_codigo():
    assert "catalogo_fx.py" in cs.consumidores(cs.por_nombre("Tipo de cambio observado"))
    assert cs.consumidores(cs.por_id("FRED.NFCI"))


def test_estado_de_actualizacion_usa_frescura_y_no_rellena():
    s = cs.por_id("FRED.CPIAUCSL")
    vacio = cs.estado(s, pd.Series(dtype=float), referencia=date(2026, 12, 4))
    assert vacio.estado == "no disponible"
    obs = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-09-01", "2026-10-01"]))
    e = cs.estado(s, obs, referencia=date(2026, 12, 4))
    assert e.estado in ("vigente", "posiblemente atrasado", "cobertura desconocida") and e.ultima == date(2026, 10, 1)


NUEVAS_D = {"efectivo": "mm_clp", "instrumentos_deuda": "mm_clp", "derivados_activo": "mm_clp", "coloc_comerciales": "mm_clp",
            "coloc_consumo": "mm_clp", "coloc_vivienda": "mm_clp", "depositos_vista": "mm_clp", "depositos_plazo": "mm_clp",
            "ingresos_intereses": "mm_clp", "gastos_intereses": "mm_clp", "atr": "mm_clp", "capital_nivel2": "mm_clp",
            "req_minimo_cb": "pct", "req_sistemico": "pct", "req_pilar2": "pct", "cb_disponible_colchones": "pct",
            "colchon_conservacion": "pct", "colchon_contraciclico": "pct", "exigido_pe_apr": "pct"}


def test_las_19_partidas_cmf_de_la_fase_d_estan_en_el_catalogo_con_unidad_definicion_y_restriccion():
    cmf_cat = {s.id.split(".")[1]: s for s in cs.catalogo() if s.id.startswith("CMF.")}
    assert len(NUEVAS_D) == 19 and len(cmf_cat) == 46
    for k, unidad in NUEVAS_D.items():
        s = cmf_cat[k]
        assert s.unidad == unidad and s.moneda == ("CLP" if unidad == "mm_clp" else "no aplica"), k
        assert s.licencia == "cmf" and cs.CONDICIONES["cmf"][0] == "A", k              # reproducción citando a la CMF
        assert s.codigo_externo.startswith("hoja «") and "columna «" in s.codigo_externo, k   # definición: hoja y columna oficiales
        assert s.tipo_dato == "estadística_regulatoria" and s.metodologia.startswith("Reporte"), k
    assert "» o «" in cmf_cat["capital_nivel2"].codigo_externo                        # encabezado oficial antes y desde dic-2025
