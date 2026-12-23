"""FRI 2.0 · Derivados. Estadísticas oficiales del mercado (SIID-TR del Banco Central, fuente_bde.py) y valorización con el
Financial Pricing Engine de FRI (sin modificarlo).

Reglas: los montos nocionales son tamaño de mercado, nunca precios; cada cifra se rotula como OBSERVADO, PARÁMETRO CONTRACTUAL,
SUPUESTO, PROXY o VALORIZACIÓN TEÓRICA; las curvas aproximadas no se presentan como curvas OIS observadas. Sin Monte Carlo ni XVA."""
from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

import fuente_bde as b
from fri2 import componentes as c
from fri2 import datos as d

TABS = ["Panorama", "Monitor del mercado", "Tipo de cambio", "Tasas de interés", "UF/CLP", "Participantes", "Valorización", "Sensibilidades", "Coberturas", "Regulación"]
FUENTE = "Fuente: Banco Central de Chile, SIID-TR (Base de Datos Estadísticos). Montos nocionales: tamaño del mercado, no precios."


def pestanas(clasica):
    def hacer(t):
        if t == "Valorización":
            def valorizar(cargadores):
                c.texto(f"{c.etiqueta('obs')} {c.etiqueta('contr')} {c.etiqueta('sup')} {c.etiqueta('teo')} "
                        "La calculadora muestra el origen de cada insumo. Con «Comprender esta valorización» se ven el paso a paso, la metodología y la regulación.")
                return _calculadora(clasica, cargadores, 0)
            return valorizar
        if t == "Sensibilidades":
            return _sensibilidades_rutas(clasica)
        return lambda cargadores: _mostrar(t, cargadores)
    return [(t, hacer(t)) for t in TABS]


SUBPESTANA_CALCULADORA = "dv_subpestana"


def _calculadora(clasica, cargadores, indice: int):
    """La calculadora de Derivados en la subpestaña `indice` (0 Valorización, 1 Sensibilidades, 2 Mercado y volatilidad),
    sin su título ni su selector propios: la navegación es la de FRI 2.0 (antes se veían dos barras de pestañas)."""
    import derivados_ui
    import pricing_ui
    st.session_state[derivados_ui.CLAVE_SUBPESTANA_EXTERNA] = pricing_ui.SUBPESTANAS[indice]
    return clasica("Derivados")(cargadores)   # clave del selector de la calculadora original (derivados_ui.render_derivados)


def _sensibilidades_rutas(clasica):
    """Rutas a las sensibilidades: las del contrato de la calculadora (misma pantalla y mismo motor) y el mapa de referencia.
    Solo preselecciona la subpestaña de la calculadora; no la modifica."""
    import pricing_ui
    opciones = ["Sensibilidades y escenarios de tu contrato", "Mercado y volatilidad (cadena de opciones)", "Mapa de referencia: forward USD/CLP"]

    def accion(cargadores):
        elegido = st.segmented_control("Apartado", opciones, default=opciones[0], key="fri2_der_sens", label_visibility="collapsed") or opciones[0]
        if elegido == opciones[2]:
            return _mostrar("Sensibilidades", cargadores)
        destino = pricing_ui.SUBPESTANAS[1] if elegido == opciones[0] else pricing_ui.SUBPESTANAS[2]
        if st.session_state.get(SUBPESTANA_CALCULADORA) != destino:
            st.session_state[SUBPESTANA_CALCULADORA] = destino
        if elegido == opciones[0]:
            c.nota("Usan el mismo contrato definido en «Valorización». Si aún no defines uno, la pantalla lo indica.")
        return _calculadora(clasica, cargadores, 1 if elegido == opciones[0] else 2)
    accion.opciones, accion.clave = opciones, "fri2_der_sens"
    return accion


def _s(macro, codigo: str) -> pd.Series:
    return d.serie(macro, b.nombre(b.POR_CODIGO[codigo]))


def _cod(etiqueta_inicio: str) -> str:
    return next(x["codigo"] for x in b.CATALOGO if x["etiqueta"].startswith(etiqueta_inicio))


def _mostrar(tab, cargadores):
    macro = cargadores["macro"]()
    if not any(str(n).startswith("BCCh derivados ·") for n in macro["nombre"].unique()):
        c.limite("La base no tiene las estadísticas de derivados del BCCh. Se descargan con el cron (API del BCCh, códigos en fuente_bde.py).")
    from fri2 import monitor_siid
    return {"Panorama": _panorama, "Monitor del mercado": monitor_siid.mostrar, "Tipo de cambio": _fx, "Tasas de interés": _tasas, "UF/CLP": _uf, "Participantes": _participantes,
            "Sensibilidades": _sensibilidades, "Coberturas": _coberturas, "Regulación": _regulacion}[tab](macro)


def _mmusd(s: pd.Series) -> pd.Series:
    return s / 1000          # millones → miles de millones de USD


def _panorama(macro):
    tot, tra = _s(macro, _cod("Bancos: monto vigente, total")), _s(macro, _cod("Bancos: monto transado en el mes, total"))
    ccs, spc = _s(macro, _cod("Bancos: monto vigente, cross")), _s(macro, _cod("Swap Promedio Cámara (CLP): monto vigente total"))
    neto = _s(macro, "F029.FWD.STO.Z.D")
    c.texto(f"{c.etiqueta('noc')} {FUENTE}")
    c.cifras([c.cifra_serie("Vigente total, bancos (moneda extranjera-pesos)", _mmusd(tot), "mil MM USD", 1, var_unidad="mil MM USD", mensual=True),
              c.cifra_serie("Transado en el mes, bancos", _mmusd(tra), "mil MM USD", 1, var_unidad="mil MM USD", mensual=True),
              c.cifra_serie("Cross currency swaps vigentes", _mmusd(ccs), "mil MM USD", 1, var_unidad="mil MM USD", mensual=True),
              c.cifra_serie("Swap Promedio Cámara vigente", spc / 1000, "bn CLP", 1, var_unidad="bn CLP"),
              c.cifra_serie("Posición neta en derivados (mercado cambiario formal)", neto, "MM USD", 0, var_unidad="MM USD")])
    c.seccion("Composición del monto vigente", "último mes, miles de millones de USD")
    ult = [(x["etiqueta"].replace("Bancos: monto vigente, ", ""), _s(macro, x["codigo"])) for x in b.CATALOGO
           if x["etiqueta"].startswith("Bancos: monto vigente, ") and "total" not in x["etiqueta"]]
    c.treemap([e[:1].upper() + e[1:] for e, s in ult if len(s)], [s.iloc[-1] / 1000 for _, s in ult if len(s)], "mil MM USD", "Bancos: vigente total", 1, 300)
    c.seccion("Composición por instrumento en el tiempo", "Montos vigentes de los bancos, miles de millones de USD")
    inst = [(x["etiqueta"].replace("Bancos: monto vigente, ", ""), _mmusd(_s(macro, x["codigo"])))
            for x in b.CATALOGO if x["etiqueta"].startswith("Bancos: monto vigente, ") and "total" not in x["etiqueta"]]
    c.grafico(inst, " mil MM", 300, 1)
    c.texto("Para valorizar se usan precios y tasas (dólar observado, Swap Promedio Cámara, bonos del BCCh), no estos montos. "
            '<a href="?s=derivados&p=valorizacion" target="_self">Ir a la valorización</a>.')


def _fx(macro):
    c.seccion("Montos vigentes por par de monedas", "bancos, miles de millones de USD · montos nocionales")
    c.grafico([(x["etiqueta"].replace(": monto vigente", ""), _mmusd(_s(macro, x["codigo"]))) for x in b.CATALOGO if x["grupo"] == "moneda"], " mil MM", 300, 1)
    c.seccion("Posición neta en derivados del mercado cambiario formal", "millones de USD, diaria · contrapartes: residentes no bancos y no residentes (nomenclatura oficial del BCCh)")
    c.grafico([(x["etiqueta"].replace("Posición neta en derivados", "Posición neta"), _s(macro, x["codigo"])) for x in b.CATALOGO if x["grupo"] == "posicion"], " MM", 300, 0)
    c.seccion("Forward USD/CLP a 3 meses", "Financial Pricing Engine")
    r = _forward(macro)
    if r:
        c.texto(f"{c.etiqueta('teo')} Forward justo a 3 meses: <b>{c.n(r['forward'])}</b> pesos por dólar ({c.n(r['puntos'], 2, True)} puntos forward). "
                f"{c.etiqueta('obs')} Spot: dólar observado {c.n(r['spot'])} (BCCh). {c.etiqueta('sup')} Tasas: Swap Promedio Cámara 90 días (pesos) y "
                "Treasury 3 meses (dólares), usadas planas: no son las curvas OIS de cada moneda. Es paridad cubierta: no es un pronóstico ni una cotización.")
    else:
        c.limite("Faltan el dólar observado, el Swap Promedio Cámara o el Treasury a 3 meses para valorizar.")


def _forward(macro):
    try:
        import informe_semanal as isem
        return isem.forward_usdclp(macro, pd.Timestamp.today().normalize())
    except Exception:  # noqa: BLE001
        return None


def _tasas(macro):
    import renta_fija_ui as rfui
    spc90 = d.serie(macro, rfui.NOMBRE_SWAP90)
    c.seccion("Tasa observada: Swap Promedio Cámara a 90 días", "BCCh")
    c.bloque(rfui.NOMBRE_SWAP90, spc90, "Swap Promedio Cámara 90 días", comentario="Tasa fija de los swaps contra el índice cámara promedio: es una tasa "
             "de mercado observada para 90 días. FRI no tiene la curva swap completa: los demás plazos del motor son SUPUESTOS o proxies.",
             meta={"unidad": "% anual, base 360"})
    c.seccion("Swap Promedio Cámara en pesos: montos vigentes", "miles de millones de CLP · montos nocionales")
    c.grafico([(x["etiqueta"].replace("Swap Promedio Cámara (CLP): ", ""), _s(macro, x["codigo"]) / 1000)
               for x in b.CATALOGO if x["etiqueta"].startswith("Swap Promedio Cámara (CLP)")], " bn", 300, 1)
    c.seccion("Swap Promedio Cámara en UF: monto transado en el mes", "miles de UF · monto nocional")
    c.grafico([("Transado", _s(macro, _cod("Swap Promedio Cámara en UF")))], "", 260, 0, barras=True)
    c.nota("Ninguna curva aproximada se presenta como curva OIS observada. En la valorización, cada tasa indica si es observada, supuesta o proxy.")


def _uf(macro):
    from fri.macro import UF
    precio = _s(macro, _cod("Precio forward UF a 12 meses"))
    uf = d.serie(macro, UF)
    c.seccion("Precio forward de la UF a 12 meses", "interbancario, promedio de operaciones del mes")
    c.texto(f"{c.etiqueta('obs')} Precio de operaciones reales informadas al SIID-TR (pesos por UF a 12 meses).")
    if len(precio) and len(uf):
        uf_mes = uf.reindex(precio.index, method="ffill")
        implicita = (precio / uf_mes - 1).dropna() * 100
        a, bcol = st.columns(2, gap="large")
        with a:
            c.grafico([("Forward UF 12 meses", precio), ("UF del día (fin de mes)", uf_mes)], " $", 280, 0)
        with bcol:
            c.grafico([("Variación de la UF implícita en 12 meses", implicita)], " %", 280, 2, referencias=[(3, "Meta de inflación 3 %")])
        c.nota("Variación implícita = forward / UF de fin de mes − 1 (cálculo FRI). Aproxima la inflación que se paga en el mercado de forwards; incluye primas "
               "y el desfase de la UF respecto del IPC. No es una encuesta de expectativas.")
        c.ficha(b.nombre(b.POR_CODIGO[_cod("Precio forward UF a 12 meses")]), precio, unidad="CLP por UF", codigo=_cod("Precio forward UF a 12 meses"))
    c.seccion("UF-CLP: montos vigentes", "miles de UF · montos nocionales")
    c.grafico([(x["etiqueta"].replace("UF-CLP: ", ""), _s(macro, x["codigo"])) for x in b.CATALOGO
               if x["grupo"] == "uf" and x["tipo"] == "nocional" and "vigente" in x["etiqueta"]], "", 280, 0)


def _participantes(macro):
    c.seccion("Montos vigentes de los bancos por contraparte", "moneda extranjera-pesos, miles de millones de USD · montos nocionales")
    filas = [x for x in b.CATALOGO if x["etiqueta"].startswith("Contraparte: ")]
    ultimos = []
    for x in filas:
        s = _s(macro, x["codigo"])
        if len(s):
            ultimos.append({"Contraparte": x["etiqueta"].replace("Contraparte: ", ""), "Vigente (mil MM USD)": s.iloc[-1] / 1000,
                            "Mes": f"{s.index[-1]:%m-%Y}"})
    if ultimos:
        c.treemap([u["Contraparte"] for u in ultimos], [u["Vigente (mil MM USD)"] for u in ultimos], "mil MM USD", "Bancos: vigente por contraparte", 1, 320)
        for u in ultimos:
            u["Últimos 24 meses"] = _mmusd(_s(macro, next(x["codigo"] for x in filas if x["etiqueta"].replace("Contraparte: ", "").lower() == u["Contraparte"].lower()))).tail(24)
        c.tabla(pd.DataFrame(ultimos).sort_values("Vigente (mil MM USD)", ascending=False), {"Vigente (mil MM USD)": lambda v: c.n(v, 1)}, destacar="Vigente (mil MM USD)")
    c.grafico([(x["etiqueta"].replace("Contraparte: ", ""), _mmusd(_s(macro, x["codigo"]))) for x in filas], " mil MM", 320, 1)
    c.nota("Los no residentes y los fondos de pensiones son las principales contrapartes de los bancos en derivados cambiarios. " + FUENTE)


def _sensibilidades(macro):
    r = _forward(macro)
    c.seccion("Sensibilidades de un forward USD/CLP a 3 meses", "posición larga en USD por 1 dólar de nocional, pactada al forward justo de hoy")
    if not r:
        c.limite("Faltan datos para armar el contrato de ejemplo.")
        return
    import valorizacion_fri as vf     # contrato interno (D7): una sola evaluación del motor para tabla, escenarios y mapa
    choques_spot, choques_clp = [-10, -5, -2.5, 0, 2.5, 5, 10], [-200, -100, -50, 0, 50, 100, 200]
    lista = ([{"nombre": f"Dólar {x:+d} %", "spot": {"USD/CLP": x / 100}} for x in (-10, -5, 5, 10)]
             + [{"nombre": "Tasa en pesos +100 pb", "curva": {"CLP": 100}}, {"nombre": "Tasa en dólares +100 pb", "curva": {"USD": 100}}])
    grilla_pedida = [{"nombre": f"{x}|{y}", "spot": {"USD/CLP": x / 100}, "curva": {"CLP": y}} for y in choques_clp for x in choques_spot]
    res = vf.evaluar(r["solicitud"], lista + grilla_pedida)
    sens = {"ok": res.ok and bool(res.sensibilidades), "medidas": res.sensibilidades}
    esc = {"ok": res.ok and bool(res.escenarios), "escenarios": [{"nombre": n, "valor": v, "pyg": p} for n, v, p in res.escenarios[:len(lista)]]}
    grilla = {"ok": res.ok and bool(res.escenarios), "escenarios": [{"nombre": n, "valor": v, "pyg": p} for n, v, p in res.escenarios[len(lista):]]}
    if sens.get("ok"):
        m = sens["medidas"]
        filas = [{"Medida": f"PV01 curva {k}", "Valor (CLP por 1 USD de nocional)": v, "Lectura": "cambio de valor por +1 pb en esa curva"}
                 for k, v in m["pv01_por_curva"]["valor"].items()]
        c.tabla(pd.DataFrame(filas), {"Valor (CLP por 1 USD de nocional)": lambda v: c.n(v, 5, True)})
    if esc.get("ok"):
        c.seccion("Escenarios", "revaluación completa con el motor; por 1 USD de nocional")
        c.tabla(pd.DataFrame([{"Escenario": e["nombre"], "Valor (CLP)": e["valor"], "Pérdida o ganancia (CLP)": e["pyg"]} for e in esc["escenarios"]]),
                {"Valor (CLP)": lambda v: c.n(v, 2, True), "Pérdida o ganancia (CLP)": lambda v: c.n(v, 2, True)}, destacar="Pérdida o ganancia (CLP)")
    c.seccion("Mapa de sensibilidad: dólar y tasa en pesos", "resultado por USD 1 millón de nocional, millones de CLP · revaluación completa con el motor")
    if grilla.get("ok"):
        z = np.array([e["pyg"] for e in grilla["escenarios"]]).reshape(len(choques_clp), len(choques_spot))
        c.contorno(choques_spot, choques_clp, z, "Variación del dólar (%)", "Cambio de la tasa en pesos (pb)", "MM CLP", marca=(0, 0))
        c.nota("Cada punto es una revaluación del motor (no una aproximación lineal). Por 1 USD de nocional el resultado está en pesos; "
               "por USD 1 millón, en millones de pesos: es el mismo número.")
    c.texto(f"{c.etiqueta('teo')} {c.etiqueta('obs')} spot · {c.etiqueta('sup')} curvas planas. Multiplica por el nocional para un contrato real. "
            'Las demás familias (FRA, swaps, CCS, opciones, futuros) tienen sus sensibilidades en <a href="?s=derivados&p=valorizacion" target="_self">Valorización</a>.')
    from fri import grafo
    grafo.bloque(["pv01", "delta", "gamma", "vega", "theta", "riesgo-tasa"])


def _coberturas(macro):
    r = _forward(macro)
    c.seccion("Cobertura económica de un exportador", "ilustración: recibe USD 1.000.000 en 3 meses y vende ese monto a forward hoy")
    if not r:
        c.limite("Faltan datos para la ilustración.")
        return
    f, spot, nocional = r["forward"], r["spot"], 1_000_000
    filas = []
    for x in (-10, -5, 0, 5, 10):
        st_ = spot * (1 + x / 100)
        filas.append({"Dólar al vencimiento": f"{c.n(st_, 2)} ({x:+d} %)", "Sin cobertura (MM CLP)": nocional * st_ / 1e6,
                      "Resultado del forward (MM CLP)": nocional * (f - st_) / 1e6, "Con cobertura (MM CLP)": nocional * f / 1e6})
    c.tabla(pd.DataFrame(filas), {k: (lambda v: c.n(v, 1, True)) for k in ("Sin cobertura (MM CLP)", "Resultado del forward (MM CLP)", "Con cobertura (MM CLP)")},
            destacar="Con cobertura (MM CLP)")
    c.texto(f"{c.etiqueta('contr')} El forward fija el tipo de cambio en {c.n(f)} ({c.etiqueta('teo')} forward justo de hoy). Con la cobertura, el ingreso "
            "en pesos queda fijo en cualquier escenario: se renuncia a la ganancia si el dólar sube a cambio de no perder si baja. "
            "Es aritmética del contrato al vencimiento, sin costos de transacción ni riesgo de contraparte.")
    obs = d.serie(macro, "Tipo de cambio observado")
    if len(obs) > 300:
        cambios = (obs.pct_change(63).dropna() * 100)
        c.seccion("Riesgo sin cobertura: cambios históricos del dólar a 3 meses", f"dólar observado, {obs.index[0]:%Y}–{obs.index[-1]:%Y}, ventanas de 63 días hábiles")
        q = c.distribucion(cambios, "% de variación del dólar en 3 meses", 0.05)
        if q is not None:
            c.nota(f"Zona naranja: el 5 % de las ventanas con mayor caída del dólar. En ellas, un exportador sin cobertura habría perdido más de {c.n(abs(q), 1)} % "
                   f"de su ingreso en pesos (USD 1 millón ≈ {c.n(abs(q) / 100 * spot, 1)} millones de CLP al tipo de cambio de hoy). "
                   "Distribución histórica, no pronóstico; las ventanas se superponen.")
    c.seccion("Contabilidad de coberturas (educativo)", "")
    c.texto("Para que la cobertura se refleje en resultados al mismo tiempo que la partida cubierta, la NIIF 9 exige designarla y documentar su eficacia; "
            "para los bancos, el Compendio de Normas Contables de la CMF remite a las NIIF. FRI no reproduce el texto de las NIIF (derechos reservados). "
            '<a href="?s=investigacion&p=investigador&c=cobertura" target="_self">Conceptos relacionados</a>.')


def _regulacion(macro):
    from fri import grafo
    c.texto("Los derivados consumen capital por riesgo de mercado (RAN 21-7) y por riesgo de contraparte mediante el equivalente de crédito (RAN 21-6). "
            "El reporte de operaciones al SIID-TR es obligatorio (Compendio de Normas Financieras del BCCh, capítulo III.D.3).")
    grafo.bloque([x for x in ("ran-21-6", "ran-21-7", "sa-ccr", "riesgo-contraparte") if x in grafo.NODOS])
    c.enlaces([("SIID-TR (Banco Central de Chile)", "https://www.siid.cl/web/siid"),
               ("Estadísticas de derivados en la BDE", "https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_DERYSPOT/MN_DERYSPOT/DER_MON_01")])
    c.texto('<a href="?s=investigacion&p=regulacion" target="_self">Abrir el Observatorio regulatorio</a>')
