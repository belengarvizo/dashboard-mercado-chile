"""Formularios de contrato en lenguaje financiero para las familias 1.1 de Derivados (I-2b).

Reemplazan al formulario que exponía la estructura del JSON de la API. Cada instrumento pide sus datos con nombres de
mercado y unidades (tasas en % anual, spreads en pb, fechas y nocionales), y arma la solicitud del contrato 1.1.

PROCEDENCIA
    - OBSERVADO solo con datos oficiales de la base de FRI: dólar observado y UF del Banco Central de Chile.
    - MANUAL para todo lo que FRI no tiene (curvas, volatilidades, fijaciones, spots de acciones o materias primas):
      los campos empiezan vacíos y no se completan por el usuario.
    - SUPUESTO para el calendario de solo fines de semana (FRI no tiene feriados cargados para este uso).
    - «Ejemplo de demostración»: la solicitud sintética oficial del contrato (pricing_ejemplos.py), hipotética y rotulada.

ALCANCE DE LOS FORMULARIOS MANUALES
    Swaps (TAB, UF) y CCS: inicio posterior a la fecha de valorización (no requieren fijaciones pasadas). Los contratos ya
    iniciados exigen fijaciones observadas que FRI no tiene: se ven con el ejemplo de demostración, que trae las suyas.
"""
from __future__ import annotations
from formato_numerico import fmt_cl  # Fase H: separadores chilenos en textos

import math
import os
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import pricing_ejemplos
import renta_fija as rf
import renta_fija_ui as rfui

NOMBRE_DOLAR_OBSERVADO = "Tipo de cambio observado"
NOMBRE_UF = "Unidad de fomento (UF)"
FUENTE_BCCH = "Banco Central de Chile (base de FRI)"
SERIES_BCCH = {NOMBRE_DOLAR_OBSERVADO: "F073.TCO.PRE.Z.D", NOMBRE_UF: "F073.UFF.PRE.Z.D"}
FUENTE_SINTETICA = "base local SINTÉTICA de la vista previa (cifras inventadas; no es un dato del BCCh)"


def base_sintetica() -> bool:
    """True en la vista previa local (FRI-local/fri_local.py): sus «datos del BCCh» son inventados."""
    return os.environ.get("FRI_DATOS_LOCALES_SINTETICOS") == "1"
MANUAL = "ingresado por el usuario en FRI"
FDS = {"id": "calendario.FDS", "tipo": "calendario", "clave": "FDS", "origen": "SUPUESTO",
       "fuente": "solo fines de semana (FRI no tiene feriados cargados para este uso)", "fecha": None, "feriados": []}


# ---------------------------------------------------------------------------
# Piezas comunes
# ---------------------------------------------------------------------------
def dato_bcch(macro: pd.DataFrame | None, nombre: str, fv: date) -> tuple[float, str] | None:
    """Último valor oficial del BCCh en o antes de la fecha de valorización: (valor, fecha ISO) o None."""
    if macro is None or getattr(macro, "empty", True) or "nombre" not in macro.columns:
        return None
    s = macro[macro["nombre"] == nombre].copy()
    if s.empty:
        return None
    s["fecha"] = pd.to_datetime(s["fecha"])
    s = s[s["fecha"] <= pd.Timestamp(fv)].sort_values("fecha")
    if s.empty:
        return None
    return float(s["valor"].iloc[-1]), s["fecha"].iloc[-1].date().isoformat()


# Datos reales de FRI que pueden servir de SUPUESTO. Ninguno es una curva profesional de derivados.
NOTA_SPC = ("Swap Promedio Cámara a 90 días (BCCh, serie F022.SPC.TPR.D090.NO.Z.D), convertido de simple ACT/360 a continua y usado PLANO para todo el plazo: SUPUESTO")
NOTA_TESORO = "Tesoro de EE. UU. (H.15), rendimiento interpolado al plazo y usado como tasa continua plana: SUPUESTO. Es una tasa soberana, no SOFR"


def _hasta(macro: pd.DataFrame | None, fv: date) -> pd.DataFrame:
    """Solo lo conocido en la fecha de valorización: no se usan datos posteriores."""
    if macro is None or getattr(macro, "empty", True) or "nombre" not in macro.columns:
        return pd.DataFrame(columns=["nombre", "fecha", "valor"])
    return macro[pd.to_datetime(macro["fecha"]) <= pd.Timestamp(fv)]


def _fuente(nota: str) -> str:
    return f"{FUENTE_SINTETICA}. {nota}" if base_sintetica() else nota


def supuesto_clp(macro, fv: date) -> tuple[float, str, str] | None:
    """(tasa continua, fecha, fuente) desde el SPC a 90 días: la única tasa swap en pesos que tiene FRI."""
    d = dato_bcch(macro, rfui.NOMBRE_SWAP90, fv)
    return None if d is None else (math.log(1 + d[0] / 100 * 90 / 360) * 365 / 90, d[1], _fuente(NOTA_SPC))


def supuesto_usd(macro, fv: date, plazo_anios: float) -> tuple[float, str, str] | None:
    """(tasa continua supuesta, fecha, fuente) desde la curva del Tesoro conocida en la fecha de valorización."""
    actual = rfui._curva_actual(_hasta(macro, fv))
    if actual is None:
        return None
    _, fecha, curva = actual
    usado = min(max(plazo_anios, float(curva.index.min())), float(curva.index.max()))
    return rf.interpolar_tasa(curva, usado), pd.Timestamp(fecha).date().isoformat(), _fuente(NOTA_TESORO)


def supuesto_vol_usdclp(macro, fv: date) -> tuple[float, str, str] | None:
    """Volatilidad REALIZADA del dólar observado en el último año: referencia histórica, no la volatilidad implícita del mercado."""
    m = _hasta(macro, fv)
    m = m[m["nombre"] == NOMBRE_DOLAR_OBSERVADO]
    s = pd.Series(m["valor"].to_numpy(dtype=float), index=pd.to_datetime(m["fecha"])).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    v = rf.volatilidad_anualizada(s) if len(s) > 30 else None
    return None if v is None else (v / 100, s.index[-1].date().isoformat(), _fuente("volatilidad realizada del dólar observado (BCCh) en el último año, usada como futura: SUPUESTO"))


def tabla_de_referencias(macro, fv: date) -> pd.DataFrame:
    """Datos reales de la base para elegir supuestos, con su fecha y para qué NO sirven."""
    soberana = "Tasa soberana: no es una curva de swaps; el motor la rechaza para descontar un swap"
    filas = [("Dólar observado", NOMBRE_DOLAR_OBSERVADO, "CLP", "Dato observado: spot (operaciones del día hábil anterior)"), ("UF", NOMBRE_UF, "CLP", "Dato observado: conversión y fijaciones en UF"),
             ("TPM", rfui.NOMBRE_TPM_CHILE, "%", "Tasa de política de hoy: no es una curva"), ("Swap Promedio Cámara 90 días", rfui.NOMBRE_SWAP90, "%", "Tasa swap observada de un solo plazo"),
             *((f"BCP {a} años", s, "%", soberana) for a, s in rfui.CURVA_CHILE["BCP (pesos)"].items()), *((f"BCU {a} años (real)", s, "%", soberana) for a, s in rfui.CURVA_CHILE["BCU (UF, tasa real)"].items()),
             ("Treasury 1 año", rfui.nombre_treasury("1 año"), "%", soberana), ("Treasury 10 años", rfui.nombre_treasury("10 años"), "%", soberana)]
    salida = []
    for rotulo, serie, unidad, uso in filas:
        d = dato_bcch(macro, serie, fv)
        if d:
            salida.append({"Dato": rotulo, "Valor": f"{fmt_cl(d[0], ',.2f')} {unidad}", "Fecha": d[1], "Para qué sirve y para qué no": uso})
    return pd.DataFrame(salida)


def _ins(tipo: str, clave: str, origen: str, fuente: str, fecha: str | None = None, **campos) -> dict:
    return {"id": f"{tipo}.{clave}", "tipo": tipo, "clave": clave, "origen": origen, "fuente": fuente, "fecha": fecha, **campos}


def _pct(col, etiqueta: str, clave: str, ayuda: str = "") -> float | None:
    """Tasa en % anual en pantalla; decimal para el motor. Vacía hasta que se ingrese."""
    v = col.number_input(etiqueta, value=None, format="%.4f", key=clave, placeholder="obligatoria", help=ayuda)
    return None if v is None else v / 100.0


def _curva(col, etiqueta: str, clave_ui: str, clave_curva: str, fri: tuple | None = None, preferir_fri: bool = False, **extra) -> dict | None:
    """Curva plana: manual o, si `fri` trae (tasa, fecha, fuente), un dato real de FRI usado como SUPUESTO.

    `preferir_fri` solo en forwards y opciones; en swaps y FRA el valor predeterminado sigue siendo el ingreso manual."""
    if fri:
        opciones = ["Dato real de FRI (supuesto)", "Ingreso manual"]
        if col.radio(etiqueta, opciones, index=0 if preferir_fri else 1, horizontal=True, key=f"{clave_ui}_modo") == opciones[0]:
            col.caption(f"{fmt_cl(fri[0] * 100, ',.4f')} % continua · SUPUESTO · {fri[2]} · {fri[1]}")
            return _ins("curva_plana", clave_curva, "SUPUESTO", fri[2], fri[1], tasa_continua=fri[0], **extra)
    t = _pct(col, f"{etiqueta} (% anual, cero continua)", clave_ui,
             "Curva plana: una sola tasa cero continua para todos los plazos. FRI no tiene esta curva: ingrese la suya.")
    return None if t is None else _ins("curva_plana", clave_curva, "MANUAL", MANUAL, None, tasa_continua=t, **extra)


def _observado_o_manual(col, etiqueta: str, clave_ui: str, observado: tuple | None, unidad: str, serie: str = ""):
    """(valor, origen, fuente, fecha) con el dato oficial del BCCh si existe, o ingreso manual.

    OBSERVADO solo si el dato viene de la serie oficial del BCCh (con su fecha y código de serie). En la vista previa con
    base sintética el mismo dato se rotula SUPUESTO y «base local SINTÉTICA»: nunca se presenta como observado."""
    sintetica = base_sintetica()
    primera = "Dato de la base local (SINTÉTICO)" if sintetica else "Dato oficial del BCCh"
    opciones = [primera, "Ingreso manual"] if observado else ["Ingreso manual"]
    modo = col.radio(etiqueta, opciones, horizontal=True, key=f"{clave_ui}_modo")
    if modo == primera:
        if sintetica:
            col.caption(f"{fmt_cl(observado[0], ',.2f')} {unidad} · SUPUESTO · {FUENTE_SINTETICA} · {observado[1]}")
            return observado[0], "SUPUESTO", FUENTE_SINTETICA, observado[1]
        fuente = f"{FUENTE_BCCH}, serie {SERIES_BCCH.get(serie, serie)}" if serie else FUENTE_BCCH
        col.caption(f"{fmt_cl(observado[0], ',.2f')} {unidad} · OBSERVADO · {fuente} · {observado[1]}")
        return observado[0], "OBSERVADO", fuente, observado[1]
    v = col.number_input(f"{etiqueta} ({unidad})", value=None, key=f"{clave_ui}_val", placeholder="obligatorio")
    return v, "MANUAL", MANUAL, None


POS_SWAP = {"Pagador de tasa fija": "PAGADOR_FIJA", "Receptor de tasa fija": "RECEPTOR_FIJA"}
POS_COMPRA = {"Compra (larga)": "LARGA", "Venta (corta)": "CORTA"}
TIPO_OPCION = {"Call (derecho a comprar)": "CALL", "Put (derecho a vender)": "PUT"}


def _elegir(col, etiqueta: str, opciones: dict, clave: str) -> str:
    return opciones[col.radio(etiqueta, list(opciones), horizontal=True, key=clave)]


def _posicion(col, clave: str, opciones: dict) -> str:
    etiqueta = col.radio("Posición", list(opciones), horizontal=True, key=clave)
    return opciones[etiqueta]


def _sol(instrumento: str, fv: date, contrato: dict, insumos: list[dict | None]) -> dict | None:
    if any(i is None for i in insumos) or any(v is None for v in contrato.values()):
        return None
    return {"version_contrato": "1.1", "instrumento": instrumento, "fecha_valor": fv.isoformat(),
            "contrato": contrato, "mercado": {"insumos": insumos}}


# ---------------------------------------------------------------------------
# Formularios por contrato
# ---------------------------------------------------------------------------
def fra(fv: date, macro) -> dict | None:
    c1, c2, c3 = st.columns(3)
    moneda = c1.selectbox("Moneda", ["CLP", "USD"], key="pf_fra_mon")
    nocional = c2.number_input("Nocional", value=1_000_000_000.0, min_value=1.0, key="pf_fra_n")
    tasa = _pct(c3, "Tasa pactada (% anual simple, ACT/360)", "pf_fra_k")
    c4, c5, c6 = st.columns(3)
    ini = c4.date_input("Inicio del período", value=fv + timedelta(days=180), min_value=fv + timedelta(days=1), key="pf_fra_ini")
    fin = c5.date_input("Fin del período", value=fv + timedelta(days=360), min_value=fv + timedelta(days=2), key="pf_fra_fin")
    pos = _posicion(c6, "pf_fra_pos", {"Pagador de tasa fija (comprador del FRA)": "LARGA", "Receptor de tasa fija (vendedor del FRA)": "CORTA"})
    curva = _curva(st, f"Curva {moneda}", f"pf_fra_curva{'' if moneda == 'CLP' else '_usd'}", moneda, supuesto_clp(macro, fv) if moneda == "CLP" else None)
    return _sol("fra", fv, {"moneda": moneda, "curva_proyeccion": moneda, "fecha_inicio": ini.isoformat(),
                            "fecha_fin": fin.isoformat(), "tasa_pactada": tasa, "nocional": nocional, "posicion": pos}, [curva])


def swap_tab(fv: date, macro) -> dict | None:
    c1, c2, c3 = st.columns(3)
    nocional = c1.number_input("Nocional (CLP)", value=1_000_000_000.0, min_value=1.0, key="pf_tab_n")
    tasa = _pct(c2, "Tasa fija (% anual simple, ACT/360)", "pf_tab_k")
    frec = c3.selectbox("Frecuencia de pago (meses)", [6, 3, 12], key="pf_tab_frec")
    c4, c5, c6 = st.columns(3)
    ini = c4.date_input("Inicio", value=fv + timedelta(days=2), min_value=fv + timedelta(days=1), key="pf_tab_ini")
    fin = c5.date_input("Vencimiento", value=fv + timedelta(days=2 * 365), min_value=fv + timedelta(days=60), key="pf_tab_fin")
    pos = _posicion(c6, "pf_tab_pos", POS_SWAP)
    curva = _curva(st, "Curva CLP (proyecta la TAB y descuenta)", "pf_tab_curva", "CLP", supuesto_clp(macro, fv))
    return _sol("swap_ois", fv, {"moneda": "CLP", "nocional": nocional, "tasa_fija": tasa, "inicio": ini.isoformat(),
                                 "vencimiento": fin.isoformat(), "frecuencia_meses": frec, "calendario": "FDS", "curva": "CLP",
                                 "posicion": pos, "pata_flotante": "PLAZO", "indice": "TAB"}, [dict(FDS), curva])


def swap_uf(fv: date, macro) -> dict | None:
    c1, c2, c3 = st.columns(3)
    nocional = c1.number_input("Nocional (UF)", value=1_000_000.0, min_value=1.0, key="pf_uf_n")
    tasa = _pct(c2, "Tasa real fija (% anual simple, ACT/360)", "pf_uf_k")
    frec = c3.selectbox("Frecuencia de pago (meses)", [6, 3, 12], key="pf_uf_frec")
    c4, c5, c6 = st.columns(3)
    ini = c4.date_input("Inicio", value=fv + timedelta(days=2), min_value=fv + timedelta(days=1), key="pf_uf_ini")
    fin = c5.date_input("Vencimiento", value=fv + timedelta(days=2 * 365), min_value=fv + timedelta(days=60), key="pf_uf_fin")
    pos = _posicion(c6, "pf_uf_pos", {"Receptor de tasa fija": "RECEPTOR_FIJA", "Pagador de tasa fija": "PAGADOR_FIJA"})
    fuente = st.radio("Fuente de la tasa real de la pata flotante", ["ICP Real publicado (predeterminada)", "ICP nominal y UF (solo si está pactada)"],
                      horizontal=True, key="pf_uf_fuente")
    c7, c8 = st.columns(2)
    real = _curva(c7, "Curva real (UF)", "pf_uf_real", "REAL", moneda="CLF")
    nominal = _curva(c8, "Curva nominal (CLP)", "pf_uf_nom", "NOM", supuesto_clp(macro, fv), moneda="CLP")
    uf = _observado_o_manual(st, "UF de la fecha de valorización", "pf_uf_uf", dato_bcch(macro, NOMBRE_UF, fv), "CLP por UF", NOMBRE_UF)
    fij = None if uf[0] is None else _ins("fijaciones", "UF", uf[1], uf[2], uf[3], valores=[[fv.isoformat(), uf[0]]])
    return _sol("swap_uf", fv, {"nocional_uf": nocional, "tasa_real_fija": tasa, "inicio": ini.isoformat(),
                                "vencimiento": fin.isoformat(), "frecuencia_meses": frec, "calendario": "FDS",
                                "curva_real": "REAL", "curva_nominal": "NOM", "posicion": pos,
                                "fuente_tasa_real": "ICP_REAL_PUBLICADO" if fuente.startswith("ICP Real") else "ICP_NOMINAL_Y_UF"},
                [dict(FDS), real, nominal, fij])


def ccs(fv: date, macro) -> dict | None:
    c1, c2, c3 = st.columns(3)
    recibe_usd = c1.radio("Usted recibe", ["USD (SOFR)", "CLP (ICP)"], horizontal=True, key="pf_ccs_lado") == "USD (SOFR)"
    n_usd = c2.number_input("Nocional USD", value=10_000_000.0, min_value=1.0, key="pf_ccs_nusd")
    tc0 = c3.number_input("Tipo de cambio inicial pactado (CLP por USD)", value=None, key="pf_ccs_tc0", placeholder="obligatorio")
    c4, c5, c6 = st.columns(3)
    spread_pb = c4.number_input("Spread sobre ICP de la pata CLP (pb)", value=0.0, key="pf_ccs_spread")
    ini = c5.date_input("Inicio", value=fv + timedelta(days=2), min_value=fv + timedelta(days=1), key="pf_ccs_ini")
    fin = c6.date_input("Vencimiento", value=fv + timedelta(days=2 * 365), min_value=fv + timedelta(days=60), key="pf_ccs_fin")
    frec = st.selectbox("Frecuencia de pago (meses)", [6, 3, 12], key="pf_ccs_frec")
    spot = _observado_o_manual(st, "Tipo de cambio spot", "pf_ccs_spot", dato_bcch(macro, NOMBRE_DOLAR_OBSERVADO, fv), "CLP por USD",
                                  NOMBRE_DOLAR_OBSERVADO)
    st.caption("Curvas: SOFR (colateral USD), ICP (colateral CLP) y descuento CLP con colateral USD; el basis es el spread.")
    c7, c8, c9 = st.columns(3)
    usd = _curva(c7, "USD (SOFR)", "pf_ccs_cusd", "USD", moneda="USD", moneda_colateral="USD")
    ois = _curva(c8, "CLP (ICP, colateral CLP)", "pf_ccs_cois", "CLP_OIS", supuesto_clp(macro, fv), moneda="CLP", moneda_colateral="CLP")
    desc = _curva(c9, "CLP descontado con colateral USD", "pf_ccs_cdesc", "CLP_USD", moneda="CLP", moneda_colateral="USD")
    if tc0 is None or spot[0] is None:
        return None
    pata_usd = {"moneda": "USD", "tipo": "OVERNIGHT", "nocional": n_usd, "indice": "SOFR", "curva_proyeccion": "USD", "curva_descuento": "USD"}
    pata_clp = {"moneda": "CLP", "tipo": "OVERNIGHT", "nocional": n_usd * tc0, "indice": "ICP", "curva_proyeccion": "CLP_OIS",
                "spread": spread_pb / 10_000, "curva_descuento": "CLP_USD"}
    return _sol("ccs", fv, {"par": "USD/CLP", "moneda_colateral": "USD", "moneda_reporte": "CLP", "inicio": ini.isoformat(),
                            "vencimiento": fin.isoformat(), "frecuencia_meses": frec, "calendario": "FDS",
                            "recibe": pata_usd if recibe_usd else pata_clp, "paga": pata_clp if recibe_usd else pata_usd,
                            "pata_cotizada": "PAGA" if recibe_usd else "RECIBE"},
                [dict(FDS), _ins("spot", "USD/CLP", spot[1], spot[2], spot[3], valor=spot[0]), usd, ois, desc])


def opcion_divisa(fv: date, macro) -> dict | None:
    c1, c2, c3 = st.columns(3)
    tipo = _elegir(c1, "Tipo", TIPO_OPCION, "pf_od_tipo")
    ejercicio = _elegir(c2, "Ejercicio", {"Europeo": "EUROPEO", "Americano": "AMERICANO"}, "pf_od_ej")
    pos = _posicion(c3, "pf_od_pos", POS_COMPRA)
    c4, c5, c6 = st.columns(3)
    k = c4.number_input("Strike (CLP por USD)", value=None, key="pf_od_k", placeholder="obligatorio")
    n = c5.number_input("Nocional (USD)", value=1_000_000.0, min_value=1.0, key="pf_od_n")
    venc = c6.date_input("Vencimiento", value=fv + timedelta(days=180), min_value=fv + timedelta(days=1), key="pf_od_venc")
    spot = _observado_o_manual(st, "Tipo de cambio spot", "pf_od_spot", dato_bcch(macro, NOMBRE_DOLAR_OBSERVADO, fv), "CLP por USD",
                                  NOMBRE_DOLAR_OBSERVADO)
    c7, c8, c9 = st.columns(3)
    sv, vol, ivol = supuesto_vol_usdclp(macro, fv), None, None
    if sv and c7.radio("Volatilidad", ["Realizada de FRI (supuesto)", "Ingreso manual"], horizontal=True, key="pf_od_vol_modo").startswith("Realizada"):
        c7.caption(f"{fmt_cl(sv[0] * 100, ',.2f')} % anual · SUPUESTO · {sv[2]} · {sv[1]}. No es la volatilidad implícita del mercado.")
        ivol = _ins("volatilidad", "USD/CLP", "SUPUESTO", sv[2], sv[1], valor=sv[0])
    else:
        vol = _pct(c7, "Volatilidad (% anual)", "pf_od_vol", "FRI no tiene volatilidades implícitas de USD/CLP: ingrese la suya.")
        ivol = None if vol is None else _ins("volatilidad", "USD/CLP", "MANUAL", MANUAL, None, valor=vol)
    plazo = (venc - fv).days / 365
    usd = _curva(c8, "Tasa USD", "pf_od_usd", "USD", supuesto_usd(macro, fv, plazo), True)
    clp = _curva(c9, "Tasa CLP", "pf_od_clp", "CLP", supuesto_clp(macro, fv), True)
    contrato = {"par": "USD/CLP", "curva_base": "USD", "curva_cotizada": "CLP", "fecha_vencimiento": venc.isoformat(), "strike": k,
                "tipo": tipo, "nocional_base": n, "ejercicio": ejercicio, "posicion": pos}
    if ejercicio == "AMERICANO":
        contrato["pasos_arbol"] = 300
    return _sol("opcion_divisa", fv, contrato,
                [None if spot[0] is None else _ins("spot", "USD/CLP", spot[1], spot[2], spot[3], valor=spot[0]),
                 ivol, usd, clp])


def opcion_dividendos(fv: date, macro) -> dict | None:
    c1, c2, c3 = st.columns(3)
    sub = c1.text_input("Subyacente (nombre o nemotécnico)", value="", key="pf_odv_sub", placeholder="obligatorio")
    moneda = c2.selectbox("Moneda", ["CLP", "USD"], key="pf_odv_mon")
    pos = _posicion(c3, "pf_odv_pos", POS_COMPRA)
    c4, c5, c6 = st.columns(3)
    tipo = _elegir(c4, "Tipo", TIPO_OPCION, "pf_odv_tipo")
    ejercicio = _elegir(c5, "Ejercicio", {"Americano": "AMERICANO", "Europeo": "EUROPEO"}, "pf_odv_ej")
    cantidad = c6.number_input("Cantidad (acciones)", value=1.0, min_value=0.0001, key="pf_odv_n")
    c7, c8, c9 = st.columns(3)
    k = c7.number_input(f"Strike ({moneda})", value=None, key="pf_odv_k", placeholder="obligatorio")
    venc = c8.date_input("Vencimiento", value=fv + timedelta(days=365), min_value=fv + timedelta(days=1), key="pf_odv_venc")
    spot = c9.number_input(f"Precio de la acción ({moneda})", value=None, key="pf_odv_spot", placeholder="obligatorio",
                           help="Precio ingresado por usted (MANUAL): los precios bursátiles no están disponibles en FRI.")
    c10, c11 = st.columns(2)
    vol = _pct(c10, "Volatilidad (% anual)", "pf_odv_vol")
    curva = _curva(c11, f"Tasa {moneda}", f"pf_odv_tasa_{moneda}", moneda, supuesto_clp(macro, fv) if moneda == "CLP" else supuesto_usd(macro, fv, (venc - fv).days / 365), True)
    st.markdown("**Dividendos discretos** (fecha ex, monto por acción y fecha de pago opcional; deje la tabla vacía si no hay)")
    tabla = st.data_editor(pd.DataFrame({"Fecha ex": pd.Series(dtype="datetime64[ns]"), "Monto": pd.Series(dtype=float),
                                         "Fecha de pago": pd.Series(dtype="datetime64[ns]")}),
                           num_rows="dynamic", key="pf_odv_div", use_container_width=True)
    if not sub:
        return None
    divs = []
    for _, f in tabla.dropna(subset=["Fecha ex", "Monto"]).iterrows():
        extra = {} if pd.isna(f["Fecha de pago"]) else {"fecha_pago": pd.Timestamp(f["Fecha de pago"]).date().isoformat()}
        divs.append({**_ins("dividendo_discreto", sub, "MANUAL", MANUAL, None, fecha_ex=pd.Timestamp(f["Fecha ex"]).date().isoformat(),
                            monto=float(f["Monto"]), **extra), "id": f"dividendo_discreto.{sub}.{len(divs) + 1}"})
    contrato = {"subyacente": sub, "moneda": moneda, "curva_descuento": moneda, "fecha_vencimiento": venc.isoformat(), "strike": k,
                "tipo": tipo, "ejercicio": ejercicio, "cantidad": cantidad, "posicion": pos}
    if ejercicio == "AMERICANO":
        contrato["pasos_arbol"] = 300
    return _sol("opcion_accion", fv, contrato,
                [None if spot is None else _ins("spot", sub, "MANUAL", MANUAL, None, valor=spot),
                 None if vol is None else _ins("volatilidad", sub, "MANUAL", MANUAL, None, valor=vol), curva] + divs)


TIPOS_FUTURO = {"Acción o índice": "ACCION", "Divisa (USD/CLP)": "DIVISA", "Materia prima": "MATERIA_PRIMA",
                "SOFR a tres meses (SR3, CME)": "TASA_COMPUESTA", "Tasa a plazo (por ejemplo, TAB)": "TASA_PLAZO"}


def _especificacion(tipo: str, moneda_def: str) -> dict | None:
    st.markdown("**Especificación del contrato** (su fuente es obligatoria: bolsa o reglamento)")
    c1, c2, c3, c4 = st.columns(4)
    nombre = c1.text_input("Nombre del contrato", key=f"pf_fut_esp_n_{tipo}", placeholder="obligatorio")
    moneda = c2.selectbox("Moneda", [moneda_def, "USD" if moneda_def == "CLP" else "CLP"], key=f"pf_fut_esp_m_{tipo}")
    mult = c3.number_input("Multiplicador", value=None, min_value=0.0001, key=f"pf_fut_esp_x_{tipo}", placeholder="obligatorio")
    fuente = c4.text_input("Fuente de la especificación", key=f"pf_fut_esp_f_{tipo}", placeholder="obligatoria")
    if not (nombre and fuente) or mult is None:
        return None
    return {"nombre": nombre, "moneda": moneda, "multiplicador": mult,
            "cotizacion": "INDICE_100_MENOS_TASA" if tipo == "TASA_PLAZO" else "PRECIO", "fuente": fuente}


def futuro(fv: date, macro) -> dict | None:
    tipo = TIPOS_FUTURO[st.selectbox("Tipo de futuro", list(TIPOS_FUTURO), key="pf_fut_tipo")]
    c1, c2, c3, c4 = st.columns(4)
    contratos = c1.number_input("Contratos", value=1, min_value=1, step=1, key="pf_fut_n")
    pos = _posicion(c2, "pf_fut_pos", {"Larga (compra)": "LARGA", "Corta (venta)": "CORTA"})
    liq = c3.number_input("Precio de la última liquidación", value=None, key="pf_fut_liq", placeholder="obligatorio",
                          help="Precio oficial de la última liquidación diaria (margen ya liquidado hasta ese precio).")
    entrada = c4.number_input("Precio de entrada (opcional, informativo)", value=None, key="pf_fut_ent")
    base = {"tipo_futuro": tipo, "contratos": int(contratos), "posicion": pos, "precio_ultima_liquidacion": liq}
    if entrada is not None:
        base["precio_entrada"] = entrada
    if tipo == "TASA_COMPUESTA":
        c5, c6, c7 = st.columns(3)
        ini = c5.date_input("Inicio del período de referencia", value=fv + timedelta(days=30), key="pf_fut_ini")
        fin = c6.date_input("Fin del período de referencia", value=fv + timedelta(days=121), key="pf_fut_fin")
        conv = c7.number_input("Ajuste de convexidad (pb)", value=0.0, key="pf_fut_conv")
        curva = _curva(st, "Curva USD (SOFR)", "pf_fut_cusd", "USD")
        ins = [curva]
        if ini <= fv:
            c8, c9 = st.columns(2)
            i0 = c8.number_input(f"Índice SOFR al inicio ({ini.isoformat()})", value=None, format="%.8f", key="pf_fut_i0")
            i1 = c9.number_input(f"Índice SOFR a la fecha de valorización ({fv.isoformat()})", value=None, format="%.8f", key="pf_fut_i1")
            ins.append(None if None in (i0, i1) else _ins("fijaciones", "SOFR_IDX", "MANUAL", MANUAL, None,
                                                          valores=[[ini.isoformat(), i0], [fv.isoformat(), i1]]))
        return _sol("futuro", fv, {**base, "especificacion": "SR3_CME", "indice": "SOFR_IDX", "curva_proyeccion": "USD",
                                   "inicio_referencia": ini.isoformat(), "fin_referencia": fin.isoformat(),
                                   "ajuste_convexidad_pb": conv}, ins)
    if tipo == "TASA_PLAZO":
        c5, c6, c7 = st.columns(3)
        ini = c5.date_input("Inicio del período de referencia", value=fv + timedelta(days=150), min_value=fv + timedelta(days=1), key="pf_fut_tini")
        fin = c6.date_input("Fin del período de referencia", value=fv + timedelta(days=240), key="pf_fut_tfin")
        sigma = _pct(c7, "Volatilidad de la tasa corta, Ho-Lee (% anual, normal)", "pf_fut_sigma",
                     "Volatilidad absoluta de la tasa corta: 1 % = 100 pb por año. FRI no la tiene: ingrese la suya.")
        curva = _curva(st, "Curva CLP", "pf_fut_cclp", "CLP")
        esp = _especificacion(tipo, "CLP")
        return _sol("futuro", fv, {**base, "especificacion": esp, "indice": "TAB", "curva_proyeccion": "CLP",
                                   "inicio_referencia": ini.isoformat(), "fin_referencia": fin.isoformat(), "sigma_ho_lee": sigma},
                    [curva])
    c5, c6 = st.columns(2)
    venc = c5.date_input("Vencimiento", value=fv + timedelta(days=180), min_value=fv + timedelta(days=1), key="pf_fut_venc")
    if tipo == "DIVISA":
        spot = _observado_o_manual(c6, "Tipo de cambio spot", "pf_fut_spot", dato_bcch(macro, NOMBRE_DOLAR_OBSERVADO, fv), "CLP por USD",
                                  NOMBRE_DOLAR_OBSERVADO)
        c7, c8 = st.columns(2)
        usd = _curva(c7, "Tasa USD", "pf_fut_dusd", "USD", supuesto_usd(macro, fv, (venc - fv).days / 365), True)
        clp = _curva(c8, "Tasa CLP", "pf_fut_dclp", "CLP", supuesto_clp(macro, fv), True)
        esp = _especificacion(tipo, "CLP")
        return _sol("futuro", fv, {**base, "especificacion": esp, "par": "USD/CLP", "curva_base": "USD", "curva_cotizada": "CLP",
                                   "fecha_vencimiento": venc.isoformat()},
                    [None if spot[0] is None else _ins("spot", "USD/CLP", spot[1], spot[2], spot[3], valor=spot[0]), usd, clp])
    sub = c6.text_input("Subyacente", value="", key="pf_fut_sub", placeholder="obligatorio")
    c7, c8 = st.columns(2)
    spot = c7.number_input("Precio spot del subyacente", value=None, key="pf_fut_sspot", placeholder="obligatorio",
                           help="Precio ingresado por usted (MANUAL).")
    curva = _curva(c8, "Tasa de financiamiento", "pf_fut_cfin", "CLP", supuesto_clp(macro, fv), True)
    contrato = {**base, "subyacente": sub, "curva_financiamiento": "CLP", "fecha_vencimiento": venc.isoformat()}
    if tipo == "MATERIA_PRIMA":
        c9, c10 = st.columns(2)
        alm = _pct(c9, "Costo de almacenamiento (% anual continuo)", "pf_fut_alm")
        conv = _pct(c10, "Rendimiento de conveniencia (% anual continuo)", "pf_fut_conv2")
        contrato["carry"] = None if None in (alm, conv) else {"costo_almacenamiento_continuo": alm, "costos_almacenamiento": [],
                                                              "rendimiento_conveniencia": conv}
    contrato["especificacion"] = _especificacion(tipo, "CLP")
    if not sub:
        return None
    return _sol("futuro", fv, contrato, [None if spot is None else _ins("spot", sub, "MANUAL", MANUAL, None, valor=spot), curva])


FORMULARIOS = {"fra": fra, "swap_tasa_plazo_iniciado": swap_tab, "swap_uf": swap_uf, "ccs": ccs,
               "opcion_divisa": opcion_divisa, "opcion_accion_americana_dividendo": opcion_dividendos, "futuro": futuro}

# Variantes que la pantalla ofrece en la familia correspondiente: (clave de formulario, nombre, ejemplo de demostración)
VARIANTES = {
    "fra": ("fra", "FRA (acuerdo de tasa futura)", "fra"),
    "swap_tab": ("swap_tasa_plazo_iniciado", "Swap fijo contra TAB", "swap_tasa_plazo_iniciado"),
    "swap_uf": ("swap_uf", "Swap Promedio Cámara en UF", "swap_uf"),
    "ccs": ("ccs", "Cross Currency Swap USD/CLP", "ccs"),
    "opcion_dividendos": ("opcion_accion_americana_dividendo", "Opción sobre acción con dividendos discretos (americana o europea)",
                          "opcion_accion_americana_dividendo"),
    "opcion_divisa": ("opcion_divisa", "Opción sobre divisa USD/CLP (europea o americana)", "opcion_divisa_europea"),
    "futuro": ("futuro", "Futuros (acciones, índices, divisas, materias primas, SR3 y tasa a plazo)", "futuro_accion"),
}


# Presentación del ejemplo: códigos del contrato → español; tasas en %, spreads y convexidad en pb (el motor no cambia).
CODIGOS = {"LARGA": "Larga (compra)", "CORTA": "Corta (venta)", "PAGADOR_FIJA": "Pagador de tasa fija",
           "RECEPTOR_FIJA": "Receptor de tasa fija", "CALL": "Call", "PUT": "Put", "EUROPEO": "Europeo", "AMERICANO": "Americano",
           "OVERNIGHT": "overnight", "PLAZO": "a plazo", "PAGA": "la pata que paga", "RECIBE": "la pata que recibe",
           "ICP_REAL_PUBLICADO": "ICP Real publicado", "ICP_NOMINAL_Y_UF": "ICP nominal y UF", "ACCION": "acción o índice",
           "DIVISA": "divisa", "MATERIA_PRIMA": "materia prima", "TASA_COMPUESTA": "tasa compuesta (SR3)",
           "TASA_PLAZO": "tasa a plazo", "PRECIO": "precio", "INDICE_100_MENOS_TASA": "100 − tasa",
           "FDS": "solo fines de semana", "SR3_CME": "SOFR a tres meses (CME)"}
CAMPOS_TASA = {"tasa_fija", "tasa_real_fija", "tasa_pactada", "tasa_continua", "costo_almacenamiento_continuo",
               "rendimiento_conveniencia", "sigma_ho_lee"}
CAMPOS_PB = {"spread"}
NOMBRES_CAMPO = {"sigma_ho_lee": "volatilidad de la tasa corta (Ho-Lee)", "ajuste_convexidad_pb": "ajuste de convexidad",
                 "posicion": "posición", "pata_cotizada": "pata cotizada", "fecha_vencimiento": "vencimiento",
                 "frecuencia_meses": "frecuencia de pago (meses)", "pasos_arbol": "pasos del árbol binomial",
                 "nocional_uf": "nocional (UF)", "nocional_base": "nocional (moneda base)"}
TIPOS_DATO = {"curva_plana": "Curva plana", "spot": "Precio spot", "volatilidad": "Volatilidad", "fijaciones": "Fijaciones",
              "calendario": "Calendario", "dividendo_discreto": "Dividendo discreto", "curva_swaps_isda_rfr": "Curva swap"}
ORIGEN_EJEMPLO = "SINTÉTICO (ejemplo)"


def _campo(k: str) -> str:
    return NOMBRES_CAMPO.get(k, k.replace("_", " "))


def valor_legible(k: str, v) -> str:
    """Valor de un campo del contrato tal como lo lee una persona: %, pb, códigos en español."""
    if isinstance(v, dict):
        return "; ".join(f"{_campo(a)}: {valor_legible(a, b)}" for a, b in v.items())
    if isinstance(v, bool) or v is None:
        return "" if v is None else ("sí" if v else "no")
    if isinstance(v, (int, float)):
        if k in CAMPOS_TASA:
            return f"{fmt_cl(v * 100, ',.4f')} %"
        if k in CAMPOS_PB:
            return f"{fmt_cl(v * 10_000, ',.2f')} pb"
        if k == "ajuste_convexidad_pb":
            return f"{fmt_cl(v, ',.2f')} pb"
        if isinstance(v, float):
            return f"{fmt_cl(v, ',.2f')}" if abs(v) >= 1_000 else f"{v:,.6g}"      # nocionales sin notación científica
        return f"{v:,}"
    if isinstance(v, list):
        return ", ".join(valor_legible(k, x) for x in v) if v else "ninguno"
    return CODIGOS.get(str(v), str(v))


def dato_legible(i: dict) -> str:
    """Valor de un insumo de mercado: tasas y volatilidades en %, fijaciones con su fecha."""
    if "tasa_continua" in i:
        return f"{fmt_cl(i['tasa_continua'] * 100, ',.4f')} % (cero continua)"
    if i["tipo"] == "volatilidad" and "valor" in i:
        return f"{fmt_cl(i['valor'] * 100, ',.2f')} % anual"
    if "valores" in i:
        return "; ".join(f"{f}: {fmt_cl(v, ',.2f')}" if abs(v) >= 1_000 else f"{f}: {v:,.6g}" for f, v in i["valores"])
    if "tasas" in i:
        return "; ".join(f"{p}: {fmt_cl(v * 100, ',.4f')} %" for p, v in i["tasas"])
    if i["tipo"] == "calendario":
        return "solo fines de semana" if not i.get("feriados") else f"{len(i['feriados'])} feriados"
    if "monto" in i:
        return f"{i['monto']:,.6g} (fecha ex {i.get('fecha_ex', '')})"
    if "valor" in i:
        return f"{i['valor']:,.6g}"
    return ""


def ejemplo_legible(clave_ejemplo: str) -> None:
    """Muestra el ejemplo de demostración como tablas legibles (contrato y datos de mercado), no como JSON.

    Todos sus datos se rotulan SINTÉTICO, aunque el caso oficial del motor les asigne otro origen (p. ej., OBSERVADO):
    en FRI solo es observado lo que viene de una fuente real autorizada."""
    sol = pricing_ejemplos.EJEMPLOS[clave_ejemplo]["solicitud"]
    filas = [{"Campo": _campo(k).capitalize(), "Valor": valor_legible(k, v)} for k, v in sol["contrato"].items()]
    st.dataframe(pd.DataFrame(filas), hide_index=True, use_container_width=True)
    datos = [{"Dato": f"{TIPOS_DATO.get(i['tipo'], i['tipo'].replace('_', ' '))} · {i['clave']}", "Valor": dato_legible(i),
              "Origen": ORIGEN_EJEMPLO} for i in sol["mercado"]["insumos"]]
    st.dataframe(pd.DataFrame(datos), hide_index=True, use_container_width=True)
    st.caption(f"Todos los datos son sintéticos ({pricing_ejemplos.ROTULO}).")


def ejemplos_de_futuro() -> dict:
    return {"Acción o índice": "futuro_accion", "Divisa (USD/CLP)": "futuro_divisa", "Materia prima": "futuro_materia_prima",
            "SOFR a tres meses (SR3, CME)": "futuro_sr3_iniciado", "Tasa a plazo (por ejemplo, TAB)": "futuro_tasa_plazo"}


# ---------------------------------------------------------------------------
# Resultado con nombres financieros
# ---------------------------------------------------------------------------
def _p(x: float) -> str:
    return f"{fmt_cl(x * 100, ',.4f')} %"


def metricas(nombre: str, sol: dict, res: dict) -> list[tuple[str, str, str]]:
    """(etiqueta, valor, ayuda): distingue valor de la posición, precio unitario, precio contractual, precio justo y margen."""
    m, c, comp = res["moneda"], sol["contrato"], res.get("componentes", {})
    valor = (f"Valor de la posición ({m})", f"{fmt_cl(res['valor'], ',.2f')}", res.get("signo", ""))
    pc = res["precio_contratacion"]
    if nombre in ("forward_accion", "forward_divisa"):
        pactado = c.get("precio_pactado", c.get("tipo_cambio_pactado"))
        return [valor, ("Precio forward justo", f"{fmt_cl(pc, ',.6f')}", res["unidad_precio"]), ("Precio contractual (pactado)", f"{fmt_cl(pactado, ',.6f')}", "")]
    if nombre == "fra":
        return [valor, ("Tasa forward justa", _p(pc), res["unidad_precio"]), ("Tasa contractual (pactada)", _p(c["tasa_pactada"]), "")]
    if nombre in ("swap_ois", "swap_uf"):
        k = c.get("tasa_fija", c.get("tasa_real_fija"))
        return [valor, ("Tasa justa (de equilibrio)", _p(pc), res["unidad_precio"]), ("Tasa contractual", _p(k), "")]
    if nombre == "ccs":
        return [valor, ("Spread justo de la pata cotizada", f"{fmt_cl(pc * 10_000, ',.2f')} pb", res["unidad_precio"])]
    if nombre in ("opcion_accion", "opcion_divisa"):
        return [valor, ("Precio unitario (prima justa por unidad)", f"{fmt_cl(pc, ',.6f')}", res["unidad_precio"]),
                ("Strike (precio contractual)", f"{fmt_cl(c['strike'], ',.4f')}", "")]
    if nombre == "futuro":
        filas = [(f"Margen pendiente ({m})", f"{fmt_cl(res['valor'], ',.2f')}",
                  "Valor de la posición: margen de variación aún no liquidado desde la última liquidación; no es el P&G acumulado."),
                 ("Precio justo (teórico)", f"{fmt_cl(comp.get('precio_teorico', pc), ',.6f')}", res["unidad_precio"]),
                 ("Precio de la última liquidación", f"{fmt_cl(comp.get('precio_ultima_liquidacion', c.get('precio_ultima_liquidacion')), ',.6f')}", "")]
        if "precio_entrada" in c:
            filas.append(("Precio de entrada (informativo)", f"{fmt_cl(c['precio_entrada'], ',.6f')}", "No interviene en el valor."))
        return filas
    return [valor, ("Precio de contratación", f"{fmt_cl(pc, ',.6f')}", res["unidad_precio"])]
