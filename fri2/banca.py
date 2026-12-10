"""FRI 2.0 · Banca. Fuente: Comisión para el Mercado Financiero (CMF), archivos mensuales públicos (fuente_cmf.py).

Sistema completo o una institución, cualquier mes disponible y comparación entre entidades. Lo que la CMF no publica en estos
archivos (LCR y NSFR por banco) se dice y no se reemplaza. Conecta con la normativa (RAN 21-1, 21-6, 21-7, 21-8) y el
Observatorio regulatorio."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import fuente_cmf as cmf
import lecturas
from fri2 import componentes as c

TABS = ["Panorama", "Entidades", "Estados financieros", "Rentabilidad", "Crédito", "Liquidez", "Solvencia", "Riesgos", "Regulación"]
FUENTE = "Fuente: Comisión para el Mercado Financiero (CMF), Reporte Mensual de Información Financiera y Adecuación Consolidada de Capital."


def pestanas():
    return [(t, (lambda t: lambda cargadores: _mostrar(t, cargadores))(t)) for t in TABS]


def _datos(macro: pd.DataFrame) -> pd.DataFrame:
    """Tabla larga: indicador, institución, fecha, valor (solo series CMF)."""
    f = macro[macro["nombre"].astype(str).str.startswith("CMF · ")].copy()
    if f.empty:
        return pd.DataFrame(columns=["indicador", "institucion", "fecha", "valor"])
    partes = f["nombre"].str.split(" · ", n=2, expand=True)
    rotulo_a_clave = {r: k for k, (r, _) in cmf.ROTULOS.items()}
    f["indicador"] = partes[1].map(rotulo_a_clave)
    f["institucion"] = partes[2]
    f["fecha"] = pd.to_datetime(f["fecha"])
    f["valor"] = pd.to_numeric(f["valor"], errors="coerce")
    return f.dropna(subset=["indicador", "valor"])[["indicador", "institucion", "fecha", "valor"]]


def _serie(t: pd.DataFrame, indicador: str, inst: str) -> pd.Series:
    x = t[(t["indicador"] == indicador) & (t["institucion"] == inst)]
    return pd.Series(x["valor"].to_numpy(), index=x["fecha"]).sort_index()


def _corte(t: pd.DataFrame, fecha) -> pd.DataFrame:
    """Valores de todas las instituciones en un mes (columnas = indicadores)."""
    x = t[t["fecha"] == fecha].pivot_table(index="institucion", columns="indicador", values="valor", aggfunc="last")
    return x


def _mm(v) -> str:
    return c.n(v / 1_000_000, 1) + " bn"      # MM$ → billones de pesos (10^12)


PESTANAS_CON_COMPARACION = ("Estados financieros", "Rentabilidad", "Crédito", "Liquidez", "Solvencia", "Riesgos")


def _mostrar(tab: str, cargadores: dict):
    macro = cargadores["macro"]()
    t = _datos(macro)
    if t.empty:
        c.limite("La base no tiene estadísticas de la CMF. Se cargan con scripts/actualizar_cmf.py (archivos públicos, sin costo).")
        return None
    fechas_fin = sorted(t.loc[t["indicador"] == "activos", "fecha"].unique(), reverse=True)
    fechas_cap = sorted(t.loc[t["indicador"] == "solvencia", "fecha"].unique(), reverse=True)
    instituciones = sorted(set(t["institucion"]) - {cmf.SISTEMA})
    # «Comparar con» solo agrega bancos a los gráficos históricos: se muestra únicamente en las pestañas que los tienen (10-12-2026).
    con_comparacion = tab in PESTANAS_CON_COMPARACION
    a, b, e = st.columns([1.4, 1, 1.6]) if con_comparacion else (*st.columns([1.4, 1, 1.6])[:2], None)
    inst = a.selectbox("Institución", [cmf.SISTEMA] + instituciones, key="fri2_banca_inst")
    fecha = b.selectbox("Mes", fechas_fin, format_func=lambda f: pd.Timestamp(f).strftime("%m-%Y"), key="fri2_banca_mes")
    comparar = e.multiselect("Comparar con", [x for x in instituciones if x != inst], key="fri2_banca_comp",
                             placeholder="Elige bancos para comparar en los gráficos",
                             default=[x for x in ("Banco de Chile", "Banco Santander-Chile", "Banco de Crédito e Inversiones") if x != inst and x in instituciones][:2]) \
        if con_comparacion else []
    fecha = pd.Timestamp(fecha)
    fecha_cap = next((pd.Timestamp(f) for f in fechas_cap if pd.Timestamp(f) <= fecha), None)
    c.nota(f"{FUENTE} Cifras a fin de cada mes (fecha económica); la CMF las publica semanas después. Montos en billones de pesos (bn = 10¹² CLP).")
    vista = {"Panorama": _panorama, "Entidades": _entidades, "Estados financieros": _estados, "Rentabilidad": _rentabilidad, "Crédito": _credito,
             "Liquidez": _liquidez, "Solvencia": _solvencia, "Riesgos": _riesgos, "Regulación": _regulacion}[tab]
    vista(t, inst, fecha, fecha_cap, comparar)
    return None


def _historia(t, indicador, inst, comparar, sufijo=" %", dec=2, divisor=1.0):
    series = [(i, _serie(t, indicador, i) / divisor) for i in [inst] + list(comparar)]
    c.grafico(series, sufijo, 300, dec)


def _panorama(t, inst, fecha, fecha_cap, comparar):
    v = lambda k, f=fecha: _serie(t, k, inst)[lambda s: s.index <= f]  # noqa: E731
    vc = lambda k: v(k, fecha_cap) if fecha_cap is not None else pd.Series(dtype=float)  # noqa: E731
    c.seccion(inst, f"Fin de {fecha:%m-%Y}")
    act, col, dep, pat = v("activos"), v("colocaciones"), v("depositos"), v("patrimonio")
    c.cifras([c.cifra("Activos", _mm(act.iloc[-1]) if len(act) else "—", "", meta=f"{fecha:%m-%Y}"),
              c.cifra("Colocaciones", _mm(col.iloc[-1]) if len(col) else "—", "", meta=f"{fecha:%m-%Y}"),
              c.cifra("Depósitos", _mm(dep.iloc[-1]) if len(dep) else "—", "", meta=f"{fecha:%m-%Y}"),
              c.cifra("Patrimonio", _mm(pat.iloc[-1]) if len(pat) else "—", "", meta=f"{fecha:%m-%Y}"),
              c.cifra_serie("ROAE (12 meses)", v("roae"), dec=1, mensual=True), c.cifra_serie("Eficiencia", v("eficiencia"), dec=1, mensual=True),
              c.cifra_serie("Morosidad 90 días o más", v("mora90"), mensual=True), c.cifra_serie("Patrimonio efectivo / APR", vc("solvencia"), dec=1, mensual=True)])
    x = _corte(t, fecha)
    c.seccion("Participación en los activos del sistema", f"Fin de {fecha:%m-%Y}, billones de pesos")
    bancos = x.drop(index=[cmf.SISTEMA], errors="ignore").sort_values("activos", ascending=False)
    c.treemap(list(bancos.index), list(bancos["activos"] / 1e6), "bn", "Sistema bancario", 1, 380)
    c.seccion("Principales bancos", f"Fin de {fecha:%m-%Y}, ordenados por activos")
    cap = _corte(t, fecha_cap) if fecha_cap is not None else pd.DataFrame()
    filas = []
    for i in x.sort_values("activos", ascending=False).index:
        r = x.loc[i]
        filas.append({"Institución": i, "Activos (bn)": r.get("activos", float("nan")) / 1e6, "Participación %": r.get("activos", float("nan")) / x.loc[cmf.SISTEMA, "activos"] * 100 if cmf.SISTEMA in x.index else None,
                      "ROAE %": r.get("roae"), "Eficiencia %": r.get("eficiencia"), "Mora 90d %": r.get("mora90"),
                      "PE/APR %": cap.loc[i, "solvencia"] if i in cap.index and "solvencia" in cap.columns else None,
                      "ROAE, 24 meses": _serie(t, "roae", i)[lambda s: s.index <= fecha].tail(24)})
    df = pd.DataFrame(filas)
    sistema = df[df["Institución"] == cmf.SISTEMA]
    df = pd.concat([df[df["Institución"] != cmf.SISTEMA].head(12), sistema])
    f2 = lambda v: c.n(v, 2)  # noqa: E731
    c.tabla(df, {"Activos (bn)": lambda v: c.n(v, 1), "Participación %": lambda v: c.n(v, 1), "ROAE %": lambda v: c.n(v, 1), "Eficiencia %": lambda v: c.n(v, 1),
                 "Mora 90d %": f2, "PE/APR %": lambda v: c.n(v, 1)}, destacar="ROAE %", total=cmf.SISTEMA)
    c.nota(f"PE/APR: patrimonio efectivo sobre activos ponderados por riesgo, a fin de {fecha_cap:%m-%Y} (último archivo de capital disponible)." if fecha_cap is not None else "")


def _entidades(t, inst, fecha, fecha_cap, comparar):
    c.seccion("Todas las instituciones", f"Fin de {fecha:%m-%Y} · clic en un encabezado para ordenar")
    x = _corte(t, fecha)
    cap = _corte(t, fecha_cap) if fecha_cap is not None else pd.DataFrame()
    nombres = {k: cmf.ROTULOS[k][0] for k in cmf.ROTULOS}
    extra = [k for k in ("solvencia", "cet1", "apalancamiento") if k in cap.columns and k not in x.columns]
    tabla = x.join(cap[extra], how="left") if not cap.empty and extra else x
    tabla = tabla.rename(columns=nombres)
    for col in tabla.columns:
        if cmf.ROTULOS.get(next((k for k, v in nombres.items() if v == col), ""), ("", ""))[1] == "MM$":
            tabla[col] = tabla[col] / 1e6
    # Formato chileno (coma decimal, punto de miles) solo en lo que se ve: las columnas siguen siendo numéricas, así que
    # ordenar por un encabezado ordena por la cifra. La columna de nombres se fija a la izquierda y con ancho suficiente.
    tabla.index.name = "Institución"
    vista = tabla.style.format("{:.2f}", subset=list(tabla.select_dtypes("number").columns), na_rep="",
                               decimal=",", thousands=".")
    st.dataframe(vista, use_container_width=True, height=560,
                 column_config={"_index": st.column_config.TextColumn("Institución", width="large", pinned=True)})
    c.nota("Montos en billones de pesos (bn); indicadores en %. Celdas vacías: la institución no informa ese indicador ese mes.")


def _estados(t, inst, fecha, fecha_cap, comparar):
    c.seccion(f"Balance · {inst}", f"Fin de {fecha:%m-%Y}, billones de pesos")
    b = {k: _serie(t, k, inst)[lambda s: s.index <= fecha] for k in ("activos", "colocaciones", "pasivos", "depositos", "patrimonio")}
    filas = [{"Partida": cmf.ROTULOS[k][0], "Monto (bn)": s.iloc[-1] / 1e6 if len(s) else None,
              "Var. 12 meses %": _var12(s)} for k, s in b.items()]
    c.tabla(pd.DataFrame(filas), {"Monto (bn)": lambda v: c.n(v, 2), "Var. 12 meses %": lambda v: c.n(v, 1, True)})
    c.nota("Variación nominal en pesos (la CMF publica también la variación real en su archivo).")
    c.seccion(f"Estado de resultados · {inst}", f"Acumulado del año a {fecha:%m-%Y}, billones de pesos")
    r = {k: _serie(t, k, inst)[lambda s: s.index <= fecha] for k in ("margen", "comisiones", "ingresos_op", "gastos_op", "perdidas_crediticias", "resultado")}
    c.tabla(pd.DataFrame([{"Partida": cmf.ROTULOS[k][0], "Monto (bn)": s.iloc[-1] / 1e6 if len(s) else None} for k, s in r.items()]),
            {"Monto (bn)": lambda v: c.n(v, 3, True)})
    c.nota("Signos como en la CMF: gastos y pérdidas en negativo. Montos acumulados desde enero del año.")
    c.seccion("Activos en el tiempo", "billones de pesos")
    _historia(t, "activos", inst, comparar, " bn", 1, 1e6)


def _var12(s: pd.Series) -> float | None:
    """Variación % del último dato contra el MISMO mes del año anterior (fecha exacta). Sin ese mes, no hay variación."""
    v = lecturas.variacion_anual(s)
    return float(v.iloc[-1]) if len(v) and v.index[-1] == s.index[-1] else None


BANCOESTADO = "Banco del Estado de Chile"
NOTA_BANCOESTADO = ("Nota (4) de la CMF en sus reportes de rentabilidad: «Esta institución está afecta a un régimen impositivo distinto "
                    "que el del resto de la banca.» El ROAE y el ROAA después de impuestos de BancoEstado no son directamente comparables.")


def _rentabilidad(t, inst, fecha, fecha_cap, comparar):
    if BANCOESTADO in [inst, *comparar]:
        c.nota(NOTA_BANCOESTADO)
    c.seccion("ROAE", "Utilidad de 12 meses sobre patrimonio promedio, después de impuestos")
    _historia(t, "roae", inst, comparar, " %", 1)
    c.seccion("ROAA", "Utilidad de 12 meses sobre activos promedio, después de impuestos")
    _historia(t, "roaa", inst, comparar, " %", 2)
    c.seccion("Eficiencia", "Gastos operacionales sobre ingresos operacionales (menor es más eficiente)")
    _historia(t, "eficiencia", inst, comparar, " %", 1)


def _credito(t, inst, fecha, fecha_cap, comparar):
    c.seccion("Colocaciones", "billones de pesos")
    _historia(t, "colocaciones", inst, comparar, " bn", 1, 1e6)
    s = _serie(t, "colocaciones", inst)
    var = lecturas.variacion_anual(s)                # emparejada por fecha: un mes faltante no desalinea la comparación
    c.seccion("Crecimiento nominal de las colocaciones", "variación en 12 meses")
    c.grafico([(inst, var)], " %", 260, 1, referencias=[(0, "")])
    c.seccion("Calidad de la cartera", "morosidad de 90 días o más y cartera deteriorada, % de colocaciones")
    c.grafico([("Morosidad 90 días", _serie(t, "mora90", inst)), ("Cartera deteriorada", _serie(t, "deteriorada", inst)),
               ("Provisiones / colocaciones", _serie(t, "provisiones", inst))], " %", 280)


def _liquidez(t, inst, fecha, fecha_cap, comparar):
    c.limite("LCR y NSFR: la CMF no los publica por banco en los archivos mensuales que usa FRI. No se estiman ni se reemplazan. "
             "Referencia oficial: Informe de Estabilidad Financiera del BCCh y la normativa de liquidez (Compendio de Normas Financieras III.B.2.1).")
    c.seccion("Depósitos sobre colocaciones", "financiamiento con depósitos; cálculo FRI con el balance de la CMF")
    series = []
    for i in [inst] + list(comparar):
        dep, col = _serie(t, "depositos", i), _serie(t, "colocaciones", i)
        series.append((i, (dep / col * 100).dropna()))
    c.grafico(series, " %", 300, 1, referencias=[(100, "100 %")])
    c.nota("No es un indicador regulatorio: aproxima cuánto de las colocaciones se financia con depósitos.")


def _solvencia(t, inst, fecha, fecha_cap, comparar):
    if fecha_cap is None:
        c.limite("Sin archivo de adecuación de capital para ese mes o anterior.")
        return
    v = lambda k: _serie(t, k, inst)[lambda s: s.index <= fecha_cap]  # noqa: E731
    c.cifras([c.cifra_serie("Patrimonio efectivo / APR", v("solvencia"), mensual=True), c.cifra_serie("Capital nivel 1 / APR", v("nivel1"), mensual=True),
              c.cifra_serie("Capital básico (CET1) / APR", v("cet1"), mensual=True), c.cifra_serie("Capital básico / activos totales", v("apalancamiento"), mensual=True),
              c.cifra_serie("PE / APR exigido (CMF)", v("exigido_pe_apr"), mensual=True)])
    c.seccion("Patrimonio efectivo sobre APR", "Basilea III, consolidado")
    _historia(t, "solvencia", inst, comparar, " %", 1)
    c.seccion("Capital básico (CET1) sobre APR", "")
    _historia(t, "cet1", inst, comparar, " %", 1)
    c.nota("«PE / APR exigido» es el nivel que la CMF publica para cada banco en su clasificación de solvencia (LGB arts. 59-62; RAN 1-13 y "
           "21-13); el Sistema no tiene exigido. Requerimientos que informa la CMF: mínimo de capital básico 4,5 % de los APR, cargo sistémico, "
           "Pilar II («una estimación acorde a las instrucciones entregadas a cada entidad», según la propia CMF) y colchones de conservación y "
           "contracíclico (RAN 21-11, 21-12, 21-13). Un índice agregado no prueba que cada banco cumpla todos sus requerimientos.")
    from fri import grafo
    grafo.bloque(["ran-21-1", "ran-21-6", "ran-21-7", "ran-21-8"], conservar_en_fri2=True)   # Banca se mantiene (10-12-2026)


def _riesgos(t, inst, fecha, fecha_cap, comparar):
    if fecha_cap is None:
        c.limite("Sin archivo de adecuación de capital para ese mes o anterior.")
        return
    c.seccion("Activos ponderados por riesgo", f"{inst}, composición a {fecha_cap:%m-%Y}")
    comp = {k: _serie(t, k, inst)[lambda s: s.index <= fecha_cap] for k in ("apr_credito", "apr_mercado", "apr_operacional")}
    total = sum(s.iloc[-1] for s in comp.values() if len(s))
    if total:
        c.tabla(pd.DataFrame([{"Riesgo": cmf.ROTULOS[k][0], "APR (bn)": s.iloc[-1] / 1e6, "Participación %": s.iloc[-1] / total * 100}
                              for k, s in comp.items() if len(s)]), {"APR (bn)": lambda v: c.n(v, 2), "Participación %": lambda v: c.n(v, 1)})
    c.grafico([(cmf.ROTULOS[k][0], s / 1e6) for k, s in {k: _serie(t, k, inst) for k in comp}.items()], " bn", 280, 1)
    c.texto('Crédito: <a href="?s=investigacion&p=investigador&c=ran-21-6" target="_self">RAN 21-6</a> (incluye el equivalente de crédito de los derivados) · '
            'Mercado: <a href="?s=investigacion&p=investigador&c=ran-21-7" target="_self">RAN 21-7</a> · '
            'Operacional: <a href="?s=investigacion&p=investigador&c=ran-21-8" target="_self">RAN 21-8</a>. '
            "El riesgo de contraparte de los derivados entra en los APR de crédito.")
    c.seccion("Gasto en pérdidas crediticias", "acumulado del año, billones de pesos")
    _historia(t, "perdidas_crediticias", inst, comparar, " bn", 2, 1e6)
    from fri import grafo
    grafo.bloque(["riesgo-contraparte", "ran-21-6"], conservar_en_fri2=True)


def _regulacion(t, inst, fecha, fecha_cap, comparar):
    from fri import grafo
    c.texto("Las cifras de esta sección se conectan con la normativa de capital de la CMF (Basilea III en Chile) y con el Observatorio regulatorio de FRI.")
    grafo.bloque([x for x in ("ran-21-1", "ran-21-6", "ran-21-7", "ran-21-8", "riesgo-contraparte") if x in grafo.NODOS])
    c.enlaces([("Estadísticas de bancos (CMF)", "https://www.cmfchile.cl/portal/estadisticas/626/w4-propertyname-733.html"),
               ("Recopilación Actualizada de Normas (CMF)", "https://www.cmfchile.cl/portal/principal/613/w3-propertyvalue-29006.html")])
    c.texto('<a href="?s=investigacion&p=regulacion" target="_self">Abrir el Observatorio regulatorio</a>')
