"""Derivados → «Valorización» y «Sensibilidades y escenarios» con el Financial Pricing Engine 1.1 (I-1 + I-2).

I-2 (contrato 1.1): instrumentos organizados por FAMILIAS (Forwards y FRA, Swaps, Opciones, Futuros). Los cuatro
formularios de I-1 siguen igual; las variantes nuevas (FRA, swap TAB, swaps en UF, CCS, opciones americanas con
dividendos, opciones sobre divisas, futuros) usan un formulario DINÁMICO generado desde la estructura del contrato, que
parte del ejemplo sintético oficial (pricing_ejemplos.py, rotulado y marcado como hipotético) y se edita campo a campo.
Las sensibilidades se presentan con la capa común fri/unidades.py (vega y rho por punto porcentual, theta por día).

QUÉ HACE Y QUÉ NO
    - Toda la matemática está en el motor (vendor/financial_pricing_engine, copia fijada con manifiesto). Este módulo
      solo arma la SOLICITUD del contrato 1.0 (fri_motor.api) y muestra la respuesta: no calcula precios ni griegas.
    - Solo instrumentos ESTABLES: forward sobre acción o ETF, forward de divisa, opción sobre acción o ETF y swap OIS.
      El CDS (EXPERIMENTAL) no se publica en esta etapa.
    - Cada dato de mercado lleva su ORIGEN: OBSERVADO (de la base de FRI, con fuente y fecha), MANUAL (ingresado por
      el usuario) o SUPUESTO (un dato observado usado con una convención que no es la suya; por ejemplo, el
      rendimiento del Tesoro usado como tasa continua plana). FRI no tiene curvas OIS ni cotizaciones swap: la curva
      del swap solo se construye con tasas que el usuario ingrese, rotuladas como MANUAL.
    - Los campos de mercado empiezan VACÍOS: no hay valores sugeridos que puedan confundirse con datos reales.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import pricing_ejemplos
import pricing_formularios
import renta_fija as rf
import renta_fija_ui as rfui
from catalogo_derivados import SUBYACENTES, nombre_de
from formato_numerico import cifra
from fri import motor
from fri import unidades

SUBPESTANAS = ["Valorización", "Sensibilidades y escenarios", "Mercado y volatilidad"]
NOMBRES = {"forward_accion": "Forward sobre acción o ETF", "forward_divisa": "Forward de divisa (USD/CLP)",
           "opcion_accion": "Opción sobre acción o ETF", "swap_ois": "Swap OIS (tasa fija contra overnight compuesta)"}
PLAZOS_SWAP = ["1M", "3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y"]
NATURALEZA_TEXTO = {
    "VALORIZACION_CON_DATOS_OBSERVADOS": "Valorización con datos observados",
    "ESTIMACION_CONDICIONADA": "Estimación condicionada a datos manuales o supuestos",
    "SIMULACION": "Simulación (escenarios)",
    "RESULTADO_HIPOTETICO": "Resultado hipotético",
}


# ---------------------------------------------------------------------------
# Constructores de solicitudes (sin Streamlit: se prueban aparte)
# ---------------------------------------------------------------------------
def insumo(tipo: str, clave: str, origen: str, fuente: str, fecha: str | None = None, **campos) -> dict:
    return {"id": f"{tipo}.{clave}", "tipo": tipo, "clave": clave, "origen": origen, "fuente": fuente, "fecha": fecha, **campos}


def solicitud(instrumento: str, fecha_valor: date, contrato: dict, insumos: list[dict]) -> dict:
    if instrumento not in motor.INSTRUMENTOS_PUBLICADOS:
        raise ValueError(f"{instrumento!r} no está publicado en FRI")
    return {"version_contrato": "1.1", "instrumento": instrumento, "fecha_valor": fecha_valor.isoformat(),
            "contrato": contrato, "mercado": {"insumos": insumos}}


def spot_observado(precios: pd.DataFrame, ticker: str) -> tuple[float, str] | None:
    """Último cierre de la base de FRI: (precio, fecha ISO) o None."""
    if precios is None or precios.empty or ticker not in precios.columns:
        return None
    serie = precios[ticker].dropna()
    if serie.empty:
        return None
    return float(serie.iloc[-1]), pd.Timestamp(serie.index[-1]).date().isoformat()


def tasa_tesoro_supuesta(macro: pd.DataFrame, plazo_anios: float) -> tuple[float, str, bool] | None:
    """Rendimiento del Tesoro de EE. UU. de la base de FRI interpolado al plazo: (tasa decimal, fecha, recortada)."""
    actual = rfui._curva_actual(macro)
    if actual is None:
        return None
    _, fecha, curva = actual
    minimo, maximo = float(curva.index.min()), float(curva.index.max())
    usado = min(max(plazo_anios, minimo), maximo)
    return rf.interpolar_tasa(curva, usado), pd.Timestamp(fecha).date().isoformat(), usado != plazo_anios


FUENTE_TESORO = ("Tesoro de EE. UU. (curva H.15 en la base de FRI), rendimiento interpolado al plazo y usado como tasa "
                 "continua plana: SUPUESTO de forma de curva y de capitalización")


# ---------------------------------------------------------------------------
# Llamadas al motor (cacheadas por solicitud)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False, max_entries=200)
def _llamar(funcion: str, solicitud_json: str, escenarios_json: str = "[]") -> dict:
    sol = json.loads(solicitud_json)
    if funcion == "valorizar":
        return motor.api.valorizar(sol)
    if funcion == "sensibilidades":
        return motor.api.sensibilidades(sol)
    return motor.api.escenarios(sol, json.loads(escenarios_json))


def llamar(funcion: str, sol: dict, escenarios: list | None = None) -> dict:
    return _llamar(funcion, json.dumps(sol, sort_keys=True, ensure_ascii=False), json.dumps(escenarios or [], ensure_ascii=False))


# ---------------------------------------------------------------------------
# Formularios
# ---------------------------------------------------------------------------
def _dato_mercado(etiqueta: str, clave: str, observado: tuple | None, unidad: str, fuente_obs: str,
                  origen_obs: str = "OBSERVADO", formato: str = "%.6f",
                  porcentaje: bool = False) -> tuple[float | None, str, str, str | None]:
    """Devuelve (valor, origen, fuente, fecha). Si hay dato de FRI, el usuario elige usarlo o ingresar uno manual.

    porcentaje=True: tasas y volatilidades se muestran y se ingresan en %; el valor devuelto (para el motor) es decimal."""
    opciones = (["Dato de FRI", "Ingreso manual"] if observado else ["Ingreso manual"])
    modo = st.radio(etiqueta, opciones, horizontal=True, key=f"pe_modo_{clave}")
    if modo == "Dato de FRI":
        valor, fecha = observado[0], observado[1]
        texto = f"{cifra(valor * 100, 4)} {unidad}" if porcentaje else f"{cifra(valor, 4)} {unidad}"
        st.caption(f"{texto} · {origen_obs} · {fuente_obs} · {fecha}")
        return valor, origen_obs, fuente_obs, fecha
    valor = st.number_input(f"{etiqueta} ({unidad}), ingreso manual", value=None, format="%.4f" if porcentaje else formato,
                            key=f"pe_val_{clave}", placeholder="sin valor: ingréselo")
    if porcentaje and valor is not None:
        valor = valor / 100.0
    return valor, "MANUAL", "ingresado por el usuario en FRI", None


def _elegir(col, etiqueta: str, opciones: dict, clave: str) -> str:
    """Radio con etiquetas financieras en español; devuelve el código del contrato del motor."""
    return opciones[col.radio(etiqueta, list(opciones), horizontal=True, key=clave)]


TASA_CONTINUA = "% anual, cero continua"
POS_COMPRA = {"Compra (larga)": "LARGA", "Venta (corta)": "CORTA"}
POS_SWAP = {"Pagador de tasa fija": "PAGADOR_FIJA", "Receptor de tasa fija": "RECEPTOR_FIJA"}
TIPO_OPCION = {"Call (derecho a comprar)": "CALL", "Put (derecho a vender)": "PUT"}
EJERCICIO = {"Europeo": "EUROPEO", "Americano": "AMERICANO"}


def _formulario_forward_accion(fv: date, macro, precios) -> dict | None:
    ticker = st.selectbox("Subyacente", list(SUBYACENTES), key="pe_fa_ticker", format_func=lambda t: f"{t} · {nombre_de(t)}")
    c1, c2, c3 = st.columns(3)
    venc = c1.date_input("Vencimiento", value=fv + timedelta(days=365), min_value=fv + timedelta(days=1), key="pe_fa_venc")
    k = c2.number_input("Precio pactado (USD por unidad)", value=None, min_value=0.0, key="pe_fa_k", placeholder="obligatorio")
    n = c3.number_input("Cantidad (unidades)", value=1.0, min_value=0.0001, key="pe_fa_n")
    pos = _elegir(st, "Posición", {"Compra a plazo (larga)": "LARGA", "Venta a plazo (corta)": "CORTA"}, "pe_fa_pos")
    spot = _dato_mercado("Precio del subyacente", "fa_spot", spot_observado(precios, ticker), "USD", "último cierre en la base de FRI")
    plazo = (venc - fv).days / 365.0
    tes = tasa_tesoro_supuesta(macro, plazo)
    tasa = _dato_mercado("Tasa de descuento", "fa_tasa", (tes[0], tes[1]) if tes else None, TASA_CONTINUA, FUENTE_TESORO,
                         origen_obs="SUPUESTO", porcentaje=True)
    if None in (k, spot[0], tasa[0]):
        return None
    return solicitud("forward_accion", fv,
                     {"subyacente": ticker, "moneda": "USD", "curva_descuento": "USD", "fecha_vencimiento": venc.isoformat(),
                      "precio_pactado": k, "cantidad": n, "posicion": pos},
                     [insumo("spot", ticker, spot[1], spot[2], spot[3], valor=spot[0], unidad="USD"),
                      insumo("curva_plana", "USD", tasa[1], tasa[2], tasa[3], tasa_continua=tasa[0])])


def _formulario_forward_divisa(fv: date, macro, precios) -> dict | None:
    c1, c2, c3 = st.columns(3)
    venc = c1.date_input("Vencimiento", value=fv + timedelta(days=180), min_value=fv + timedelta(days=1), key="pe_fd_venc")
    k = c2.number_input("Tipo de cambio pactado (CLP por USD)", value=None, min_value=0.0, key="pe_fd_k", placeholder="obligatorio")
    n = c3.number_input("Nocional (USD)", value=1_000_000.0, min_value=1.0, key="pe_fd_n")
    pos = _elegir(st, "Posición", {"Compra USD a plazo (larga)": "LARGA", "Vende USD a plazo (corta)": "CORTA"}, "pe_fd_pos")
    pfm = pricing_formularios
    observado = pfm.dato_bcch(macro, pfm.NOMBRE_DOLAR_OBSERVADO, fv)
    spot = _dato_mercado("Tipo de cambio spot", "fd_spot", observado, "CLP por USD",
                         pfm.FUENTE_SINTETICA if pfm.base_sintetica() else f"dólar observado: {pfm.FUENTE_BCCH}, serie {pfm.SERIES_BCCH[pfm.NOMBRE_DOLAR_OBSERVADO]}",
                         origen_obs="SUPUESTO" if pfm.base_sintetica() else "OBSERVADO")
    plazo = (venc - fv).days / 365.0
    tes = tasa_tesoro_supuesta(macro, plazo)
    usd = _dato_mercado("Tasa USD", "fd_usd", (tes[0], tes[1]) if tes else None, TASA_CONTINUA, FUENTE_TESORO, origen_obs="SUPUESTO",
                        porcentaje=True)
    sc = pfm.supuesto_clp(macro, fv)
    clp = _dato_mercado("Tasa CLP", "fd_clp", sc[:2] if sc else None, TASA_CONTINUA, sc[2] if sc else "", origen_obs="SUPUESTO", porcentaje=True)
    st.caption("FRI no tiene una curva CLP (OIS ni de depósitos): usa un solo plazo observado como aproximación, o ingresa tu tasa.")
    if None in (k, spot[0], usd[0], clp[0]):
        return None
    return solicitud("forward_divisa", fv,
                     {"par": "USD/CLP", "curva_base": "USD", "curva_cotizada": "CLP", "fecha_vencimiento": venc.isoformat(),
                      "tipo_cambio_pactado": k, "nocional_base": n, "posicion": pos},
                     [insumo("spot", "USD/CLP", spot[1], spot[2], spot[3], valor=spot[0], unidad="CLP por USD"),
                      insumo("curva_plana", "USD", usd[1], usd[2], usd[3], tasa_continua=usd[0]),
                      insumo("curva_plana", "CLP", clp[1], clp[2], clp[3], tasa_continua=clp[0])])


def _formulario_opcion(fv: date, macro, precios) -> dict | None:
    ticker = st.selectbox("Subyacente", list(SUBYACENTES), key="pe_op_ticker", format_func=lambda t: f"{t} · {nombre_de(t)}")
    c1, c2, c3 = st.columns(3)
    venc = c1.date_input("Vencimiento", value=fv + timedelta(days=90), min_value=fv, key="pe_op_venc")
    k = c2.number_input("Strike (USD)", value=None, min_value=0.0, key="pe_op_k", placeholder="obligatorio")
    n = c3.number_input("Cantidad (unidades del subyacente)", value=1.0, min_value=0.0001, key="pe_op_n")
    c4, c5, c6 = st.columns(3)
    tipo = _elegir(c4, "Tipo", TIPO_OPCION, "pe_op_tipo")
    ej = _elegir(c5, "Ejercicio", EJERCICIO, "pe_op_ej")
    pos = _elegir(c6, "Posición", POS_COMPRA, "pe_op_pos")
    spot = _dato_mercado("Precio del subyacente", "op_spot", spot_observado(precios, ticker), "USD", "último cierre en la base de FRI")
    vol_real = None
    if precios is not None and ticker in getattr(precios, "columns", []):
        v = rf.volatilidad_anualizada(precios[ticker].dropna())
        if v is not None:
            vol_real = (v / 100.0, pd.Timestamp(precios[ticker].dropna().index[-1]).date().isoformat())
    vol = _dato_mercado("Volatilidad", "op_vol", vol_real, "% anual",
                        "volatilidad REALIZADA del último año (base de FRI) usada como volatilidad futura: SUPUESTO",
                        origen_obs="SUPUESTO", porcentaje=True)
    tes = tasa_tesoro_supuesta(macro, max((venc - fv).days, 1) / 365.0)
    tasa = _dato_mercado("Tasa libre de riesgo", "op_tasa", (tes[0], tes[1]) if tes else None, TASA_CONTINUA, FUENTE_TESORO,
                         origen_obs="SUPUESTO", porcentaje=True)
    if None in (k, spot[0], vol[0], tasa[0]):
        return None
    return solicitud("opcion_accion", fv,
                     {"subyacente": ticker, "moneda": "USD", "curva_descuento": "USD", "fecha_vencimiento": venc.isoformat(),
                      "strike": k, "tipo": tipo, "ejercicio": ej, "cantidad": n, "posicion": pos},
                     [insumo("spot", ticker, spot[1], spot[2], spot[3], valor=spot[0], unidad="USD"),
                      insumo("volatilidad", ticker, vol[1], vol[2], vol[3], valor=vol[0]),
                      insumo("curva_plana", "USD", tasa[1], tasa[2], tasa[3], tasa_continua=tasa[0])])


def _formulario_swap(fv: date, macro, precios) -> dict | None:
    c1, c2, c3 = st.columns(3)
    moneda = c1.selectbox("Moneda", ["USD", "CLP"], key="pe_sw_mon")
    n = c2.number_input("Nocional", value=10_000_000.0, min_value=1.0, key="pe_sw_n")
    k = c3.number_input("Tasa fija (% anual simple, ACT/360)", value=None, format="%.4f", key="pe_sw_k", placeholder="obligatoria")
    c4, c5, c6 = st.columns(3)
    ini = c4.date_input("Inicio", value=fv + timedelta(days=2), min_value=fv, key="pe_sw_ini")
    fin = c5.date_input("Vencimiento", value=fv + timedelta(days=5 * 365), min_value=fv + timedelta(days=30), key="pe_sw_fin")
    frec = c6.selectbox("Frecuencia (meses)", [12, 6, 3], key="pe_sw_frec")
    pos = _elegir(st, "Posición", POS_SWAP, "pe_sw_pos")
    st.markdown("**Curva OIS: tasas swap par ingresadas manualmente.** FRI no tiene cotizaciones OIS; no se completa "
                "ninguna tasa por usted. Deje en blanco los plazos que no tenga.")
    tabla = st.data_editor(pd.DataFrame({"Plazo": PLAZOS_SWAP, "Tasa par (% anual)": [None] * len(PLAZOS_SWAP)}),
                           key="pe_sw_tasas", hide_index=True, disabled=["Plazo"], use_container_width=True)
    tasas = [[p, float(t) / 100.0] for p, t in zip(tabla["Plazo"], tabla["Tasa par (% anual)"]) if pd.notna(t)]   # % → decimal
    st.caption("Calibración del motor: inicio a 2 días hábiles, cupón cero hasta 1 año, anual después, log-lineal en DF. "
               "Calendario: solo fines de semana (SUPUESTO: FRI no tiene feriados cargados para este uso).")
    if k is None or len(tasas) < 2:
        return None
    return solicitud("swap_ois", fv,
                     {"moneda": moneda, "nocional": n, "tasa_fija": k / 100.0, "inicio": ini.isoformat(), "vencimiento": fin.isoformat(),
                      "frecuencia_meses": frec, "calendario": "FDS", "curva": "OIS", "posicion": pos},
                     [insumo("calendario", "FDS", "SUPUESTO", "solo fines de semana (sin feriados)", feriados=[]),
                      insumo("curva_swaps_isda_rfr", "OIS", "CALIBRADO", "calibrada por el motor desde tasas MANUALES",
                             calibrado_desde="MANUAL", calendario="FDS", tasas=tasas)])


FORMULARIOS = {"forward_accion": _formulario_forward_accion, "forward_divisa": _formulario_forward_divisa,
               "opcion_accion": _formulario_opcion, "swap_ois": _formulario_swap}

# I-2: familias → variantes. Una variante es un formulario de I-1 (clave del instrumento) o un ejemplo del contrato 1.1
# («ej:<clave>», formulario dinámico).
# I-2b: las variantes «pf:» usan formularios de contrato en lenguaje financiero (pricing_formularios.py), con un modo
# «Ejemplo de demostración» que muestra la solicitud sintética oficial como tablas legibles.
FAMILIAS = {
    "Forwards y FRA": ["forward_accion", "forward_divisa", "pf:fra"],
    "Swaps": ["swap_ois", "pf:swap_tab", "pf:swap_uf", "pf:ccs"],
    "Opciones": ["opcion_accion", "pf:opcion_dividendos", "pf:opcion_divisa"],
    "Futuros": ["pf:futuro"],
}


def nombre_variante(v: str) -> str:
    if v.startswith("pf:"):
        return pricing_formularios.VARIANTES[v[3:]][1]
    if v.startswith("ej:"):
        return pricing_ejemplos.EJEMPLOS[v[3:]]["nombre"]
    return NOMBRES[v] + (" (europea o americana)" if v == "opcion_accion" else "")


def _formulario_variante(clave: str, fv: date, macro) -> dict | None:
    """Formulario en lenguaje financiero o, si se elige, el ejemplo sintético de demostración (tablas legibles)."""
    form, _, ejemplo = pricing_formularios.VARIANTES[clave]
    modo = st.radio("Datos", ["Ingresar mis datos", "Ejemplo de demostración (sintético)"], horizontal=True, key=f"pe_modo_{clave}")
    if modo.startswith("Ejemplo"):
        if clave == "futuro":
            tipo = st.selectbox("Tipo de futuro del ejemplo", list(pricing_formularios.ejemplos_de_futuro()), key="pe_fut_ejemplo")
            ejemplo = pricing_formularios.ejemplos_de_futuro()[tipo]
        st.warning("**Ejemplo de demostración con datos sintéticos.** El resultado se rotula como hipotético; no es una "
                   "valorización de mercado.")
        pricing_formularios.ejemplo_legible(ejemplo)
        return pricing_ejemplos.EJEMPLOS[ejemplo]["solicitud"]
    return pricing_formularios.FORMULARIOS[form](fv, macro)


# ---------------------------------------------------------------------------
# Presentación de respuestas
# ---------------------------------------------------------------------------
def _presentable(df: pd.DataFrame) -> pd.DataFrame:
    """Fase H: las columnas numéricas de las tablas se escriben con la regla única (formato chileno; 2 decimales, 4 si el
    valor absoluto es menor que 1). Solo presentación: los valores del motor no cambian y se conservan en sus solicitudes."""
    salida = df.copy()
    for c in salida.columns:
        if pd.api.types.is_numeric_dtype(salida[c]) and not pd.api.types.is_bool_dtype(salida[c]):
            salida[c] = [("—" if pd.isna(v) else cifra(float(v), 4 if 0 < abs(float(v)) < 1 else 2)) for v in salida[c]]
    return salida


def _cabecera(r: dict) -> None:
    texto = NATURALEZA_TEXTO.get(r["naturaleza"], r["naturaleza"])
    detalle = (" · condicionado por: " + ", ".join(r["condicionado_por"])) if r["condicionado_por"] else ""
    (st.success if r["naturaleza"] == "VALORIZACION_CON_DATOS_OBSERVADOS" else st.warning)(f"**{texto}**{detalle}")


def _origen_mostrado(i: dict) -> str:
    """Los insumos de un ejemplo de demostración se rotulan SINTÉTICO aunque el caso del motor diga otra cosa."""
    return pricing_formularios.ORIGEN_EJEMPLO if "EJEMPLO SINTÉTICO" in str(i.get("fuente") or "") else i["origen"]


def _insumos(r: dict) -> None:
    st.dataframe(_presentable(pd.DataFrame([{"Insumo": i["id"], "Origen": _origen_mostrado(i), "Fuente": i.get("fuente") or "",
                                "Fecha": i.get("fecha") or ""} for i in r["insumos"]])), hide_index=True, use_container_width=True)


def _metodologia(nombre: str, r: dict) -> None:
    e = motor.api.explicar(nombre)
    with st.expander("Fundamentos matemáticos y convenciones"):
        st.markdown(f"**Modelo.** {e['modelo']}")
        st.markdown("**Campos del contrato:** " + "; ".join(f"{k} ({v})" for k, v in e["campos"].items()))
        st.caption(e["nota"])
    with st.expander("Advertencias y limitaciones"):
        for x in r.get("advertencias", []) + r.get("limitaciones", []):
            st.markdown(f"- {x}")
    with st.expander("Datos y trazabilidad"):
        _insumos(r)
        v = r["version_motor"]
        st.caption(f"Motor {v['version']} · commit {str(v['commit'])[:10]} · contrato {r['version_contrato']} · "
                   f"hash de la solicitud {r['traza']['hash_solicitud'][:16]}…")


def _error(r: dict) -> None:
    e = r["error"]
    st.error(f"El motor no pudo valorizar ({e['codigo']}): {e['mensaje']}" + (f" · campo {e['campo']}" if e.get("campo") else ""))


def render_valorizacion(macro: pd.DataFrame, precios: pd.DataFrame) -> None:
    st.markdown("Valorización con el **Financial Pricing Engine 1.1**. Cada dato muestra su origen. Donde FRI tiene un dato real lo usa con su fecha, "
                "rotulado SUPUESTO si no es la curva profesional que corresponde; lo que no tiene se ingresa manualmente.")
    c1, c2 = st.columns([1, 2])
    familia = c1.selectbox("Familia", list(FAMILIAS), key="pe_familia")
    variante = c2.selectbox("Instrumento", FAMILIAS[familia], format_func=nombre_variante, key=f"pe_variante_{familia}")
    fv = st.date_input("Fecha de valorización", value=pd.Timestamp.today().date(), key="pe_fv")
    referencias = pricing_formularios.tabla_de_referencias(macro, fv)
    if not referencias.empty:
        with st.expander("Datos reales de FRI para elegir tus supuestos"):
            st.dataframe(referencias, hide_index=True, use_container_width=True)
            st.caption("Último dato conocido en la fecha de valorización." + (" Base local SINTÉTICA: estas cifras son inventadas." if pricing_formularios.base_sintetica() else ""))
    if variante.startswith("pf:"):
        sol = _formulario_variante(variante[3:], fv, macro)
        ejemplo = pricing_formularios.VARIANTES[variante[3:]][2]
        nombre = sol["instrumento"] if sol else pricing_ejemplos.EJEMPLOS[ejemplo]["solicitud"]["instrumento"]
    else:
        nombre = variante
        sol = FORMULARIOS[nombre](fv, macro, precios)
    st.session_state["pe_solicitud"] = sol
    st.session_state["pe_variante"] = variante
    if sol is None:
        st.info("Complete los campos obligatorios para valorizar.")
        return
    r = llamar("valorizar", sol)
    if not r["ok"]:
        _error(r)
        return
    _cabecera(r)
    res = r["resultado"]
    tarjetas = pricing_formularios.metricas(nombre, sol, res)
    for col, (etiqueta, valor, ayuda) in zip(st.columns(len(tarjetas)), tarjetas):
        col.metric(etiqueta, valor, help=ayuda or None)
    with st.expander("Componentes del cálculo (detalle del motor)"):
        st.dataframe(_presentable(pd.DataFrame([{"Componente": k.replace("_", " "), "Valor": v} for k, v in res["componentes"].items()])),
                     hide_index=True, use_container_width=True)
    if nombre == "futuro":
        st.caption("Futuros: el **valor** es el margen de variación PENDIENTE desde la última liquidación (no el resultado "
                   "acumulado ni un P&L histórico); el **precio de contratación** es el precio teórico. La liquidación diaria "
                   "se refleja en «precio última liquidación»; el valor económico de la posición es ese margen pendiente.")
    if nombre == "ccs":
        st.caption("CCS: cada pata tiene su moneda, curva de proyección y curva de descuento (con su colateral); el basis "
                   "es el spread de la pata; los componentes separan intereses y principales de cada pata.")
    if r.get("flujos"):
        st.markdown("**Flujos contractuales y descontados** (proyectados por el motor" +
                    ("; en UF y en CLP" if nombre == "swap_uf" else "") + ")")
        st.dataframe(_presentable(pd.DataFrame(r["flujos"])), hide_index=True, use_container_width=True)
    from fri import comprender
    comprender.mostrar(nombre, sol, r, macro, llamar)
    _metodologia(nombre, r)


ESCENARIOS_BASE = {
    "forward_accion": lambda s: [{"nombre": f"spot {x:+d} %", "spot": {s["contrato"]["subyacente"]: x / 100}} for x in (-20, -10, -5, 5, 10, 20)],
    "forward_divisa": lambda s: [{"nombre": f"USD/CLP {x:+d} %", "spot": {"USD/CLP": x / 100}} for x in (-10, -5, 5, 10)]
                                + [{"nombre": f"tasa CLP {b:+d} pb", "curva": {"CLP": b}} for b in (-100, 100)],
    "opcion_accion": lambda s: [{"nombre": f"spot {x:+d} %", "spot": {s["contrato"]["subyacente"]: x / 100}} for x in (-20, -10, 10, 20)]
                               + [{"nombre": f"volatilidad {v:+d} pp", "volatilidad": {s["contrato"]["subyacente"]: v / 100}} for v in (-5, 5)]
                               + [{"nombre": "spot −10 % y volatilidad +5 pp", "spot": {s["contrato"]["subyacente"]: -0.10},
                                   "volatilidad": {s["contrato"]["subyacente"]: 0.05}}],
    "swap_ois": lambda s: [{"nombre": f"tasas {b:+d} pb", "curva": {"OIS": b}} for b in (-100, -50, -25, 25, 50, 100)],
}


def escenarios_genericos(sol: dict) -> list[dict]:
    """Escenarios desde los insumos de la solicitud: spot ±5 % y ±10 %, curvas ±25 y ±100 pb, volatilidad ±5 pp."""
    esc = []
    for i in sol["mercado"]["insumos"]:
        if i["tipo"] == "spot":
            esc += [{"nombre": f"{i['clave']} {x:+d} %", "spot": {i["clave"]: x / 100}} for x in (-10, -5, 5, 10)]
        elif i["tipo"] in ("curva_plana", "curva_nodos", "curva_swaps_isda_rfr"):
            esc += [{"nombre": f"curva {i['clave']} {b:+d} pb", "curva": {i["clave"]: b}} for b in (-100, -25, 25, 100)]
        elif i["tipo"] == "volatilidad":
            esc += [{"nombre": f"volatilidad {i['clave']} {v:+d} pp", "volatilidad": {i["clave"]: v / 100}} for v in (-5, 5)]
    return esc


def _grafico_escenarios(escenarios: list[dict]) -> None:
    """Barras horizontales con los tokens de FRI (fri/estilos.py), en el orden de los escenarios."""
    import plotly.graph_objects as go

    from fri.estilos import T
    nombres = [x["nombre"] for x in escenarios][::-1]
    pyg = [x["pyg"] for x in escenarios][::-1]
    # Fase H: naranja si gana, gris si pierde (sin rojo ni verde); el signo y la cifra siguen escritos en cada barra.
    fig = go.Figure(go.Bar(x=pyg, y=nombres, orientation="h", marker_color=[T["dorado"] if v >= 0 else T["azul_dato"] for v in pyg],
                           text=[cifra(v, 2, con_signo=True) for v in pyg], textposition="outside", cliponaxis=False,
                           hovertemplate="%{y}: %{x:,.2f}<extra></extra>"))
    fig.update_layout(height=60 + 34 * len(escenarios), margin=dict(l=6, r=70, t=8, b=6), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=dict(color=T["texto_2"], size=13), showlegend=False)
    # Margen a cada lado para que la cifra (fuera de la barra) no se monte sobre el nombre del escenario.
    bajo, alto = min(0.0, *pyg), max(0.0, *pyg)
    holgura = 0.35 * ((alto - bajo) or 1.0)
    fig.update_xaxes(gridcolor="rgba(151,174,185,0.14)", zerolinecolor=T["borde_fuerte"],
                     range=[bajo - (holgura if bajo < 0 else 0), alto + (holgura if alto > 0 else 0)])
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def render_sensibilidades(macro: pd.DataFrame, precios: pd.DataFrame) -> None:
    sol = st.session_state.get("pe_solicitud")
    if not sol:
        st.info("Defina y complete un instrumento en «Valorización»: las sensibilidades y los escenarios usan ese mismo contrato.")
        return
    nombre = sol["instrumento"]
    variante = st.session_state.get("pe_variante", nombre)
    s = llamar("sensibilidades", sol)
    if not s["ok"]:
        _error(s)
        return
    _cabecera(s)
    moneda = llamar("valorizar", sol).get("resultado", {}).get("moneda", "")
    st.markdown(f"**Sensibilidades** · {nombre_variante(variante)}")
    filas_pv01, comparacion = unidades.pv01(s["medidas"], moneda)
    if filas_pv01:
        st.dataframe(_presentable(pd.DataFrame(filas_pv01)), hide_index=True, use_container_width=True)
        if comparacion:
            st.caption(f"Suma de los PV01 por curva: {cifra(comparacion['suma_por_curva'], 2)} · PV01 paralelo: "
                       f"{cifra(comparacion['paralelo'], 2)}. No se asume que coincidan: mover todas las curvas a la vez no "
                       "equivale exactamente a sumar los movimientos de cada una.")
    if "griegas" in s["medidas"]:
        st.dataframe(_presentable(pd.DataFrame(unidades.griegas(s["medidas"]["griegas"], moneda))), hide_index=True, use_container_width=True)
        st.caption("Unidades de presentación comunes de FRI (fri/unidades.py): vega y rho por punto porcentual, theta por día "
                   "calendario (÷ 365). Se conserva el valor del motor (vega y rho por 1,00; theta por año).")
    otras = [{"Medida": k.replace("_", " "), "Valor": m["valor"], "Unidad y método": f"{m.get('unidad', '')} · {m.get('metodo', '')}"}
             for k, m in s["medidas"].items() if k not in ("griegas", "pv01_paralelo", "pv01_por_curva")]
    if otras:
        st.dataframe(_presentable(pd.DataFrame(otras)), hide_index=True, use_container_width=True)
    escenarios = ESCENARIOS_BASE[nombre](sol) if (nombre in ESCENARIOS_BASE and variante in ESCENARIOS_BASE) \
        else escenarios_genericos(sol)
    e = llamar("escenarios", sol, escenarios)
    if not e["ok"]:
        _error(e)
        return
    st.markdown(f"**Escenarios: P&G sobre el valor base ({cifra(e['valor_base'], 2)})** · revaluación completa con el mismo motor")
    _grafico_escenarios(e["escenarios"])
    st.dataframe(_presentable(pd.DataFrame(e["escenarios"])), hide_index=True, use_container_width=True)
    st.caption(f"Naturaleza: {NATURALEZA_TEXTO.get(e['naturaleza'], e['naturaleza'])}.")
