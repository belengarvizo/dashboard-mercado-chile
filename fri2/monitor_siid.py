"""Derivados → «Monitor del mercado»: estadísticas ampliadas del SIID-TR (fuente_bde.CATALOGO_AMPLIADO), con visualización propia.

DIMENSIONES: perfil de vencimientos (plazo residual), contrapartes y sectores (montos vigentes y posición neta), no residentes
(NDF por plazo), swaps en pesos sobre cámara por plazo, OIS / fijo-variable / basis de bancos y no bancos, y derivados de
productos básicos (serie legada).
NATURALEZA: los montos son NOCIONALES observados (tamaño del mercado). No son precios ni exposiciones: un nocional bruto no
dice de qué lado está el riesgo. La única conexión con el Financial Pricing Engine es metodológicamente acotada: el PV01 por
cada 1.000 millones de nocional de un swap en pesos «a la par» de plazo representativo de cada tramo (VALORIZACIÓN TEÓRICA con
curva plana SUPUESTA). Sirve para leer cuánto valor por punto básico representa cada tramo POR UNIDAD de nocional, no para
calcular la exposición del sistema.
Las funciones de datos son puras (testeables); `mostrar` solo presenta."""
from __future__ import annotations

import re

import pandas as pd

import fuente_bde as b

# Plazo REPRESENTATIVO de cada tramo (SUPUESTO de FRI, para el PV01 ilustrativo): punto medio; en los tramos abiertos, un valor
# declarado. Claves en minúsculas (el BCCh varía las mayúsculas entre cuadros).
TRAMOS_ANIOS = {"361 a 720 días": 1.5, "mayor que 2 y hasta 5 años": 3.5, "mayor a 5 y hasta 10 años": 7.5, "mayor a 10 años": 12.0,
                "hasta 2 años": 1.0, "mayor de 2 años": 5.0}


def series_de(cuadro: str) -> list[dict]:
    return [x for x in b.CATALOGO_AMPLIADO if x["cuadro"] == cuadro]


def _ultimo(macro: pd.DataFrame, d: dict):
    x = macro[macro["nombre"] == b.nombre(d)]
    if x.empty:
        return None, None
    x = x.assign(fecha=pd.to_datetime(x["fecha"])).sort_values("fecha")
    return float(x["valor"].iloc[-1]), x["fecha"].iloc[-1]


def _hoja(etiqueta: str) -> str:
    """Último nivel de la etiqueta (sin el código del cuadro): «Hasta 7 días», «Fondos de pensiones», etc."""
    return re.sub(r"\s*\[[A-Z0-9_]+\]$", "", etiqueta).split(" · ")[-1]


def perfil(macro: pd.DataFrame, cuadro: str, prefijo_rama: str) -> pd.DataFrame:
    """Último dato de cada tramo de una rama del cuadro (p. ej., «Monto vigente total»): columnas tramo, valor, fecha."""
    filas = []
    for d in series_de(cuadro):
        partes = re.sub(r"\s*\[[A-Z0-9_]+\]$", "", d["etiqueta"]).split(" · ")
        if len(partes) >= 3 and partes[-2].startswith(prefijo_rama):
            v, f = _ultimo(macro, d)
            if v is not None:
                filas.append({"tramo": partes[-1], "valor": v, "fecha": f, "unidad": d["unidad"], "codigo": d["codigo"]})
    return pd.DataFrame(filas)


def totales_por_sector(macro: pd.DataFrame) -> pd.DataFrame:
    """Monto vigente total (primera fila de cada cuadro sectorial ME-ML) por sector, en millones de USD."""
    sectores = {"DER_MON_SR_141_A": "Empresas del sector real", "DER_MON_CS_161_A": "Compañías de seguros",
                "DER_MON_CB_181_A": "Corredoras y agencias de valores", "DER_MON_AG_201_A": "Administradoras generales de fondos",
                "DER_MON_OT_221_A": "Otros sectores"}
    filas = []
    for cuadro, sector in sectores.items():
        ss = series_de(cuadro)
        if ss:
            v, f = _ultimo(macro, ss[0])
            if v is not None:
                filas.append({"sector": sector, "valor": v, "fecha": f, "codigo": ss[0]["codigo"]})
    return pd.DataFrame(filas)


def pv01_por_tramo(tasa_anual_pct: float, fecha_valor: str, tramos: list[str] | None = None) -> dict[str, float]:
    """PV01 (CLP por +1 pb) de un swap en pesos a la par de 1.000 millones, por tramo, con el Financial Pricing Engine.
    Curva plana SUPUESTA a la tasa dada (p. ej., Swap Promedio Cámara a 90 días). Contrato hipotético."""
    import copy
    import math

    import pricing_ejemplos as pe
    import valorizacion_fri as vf
    base = pe.EJEMPLOS["swap_tasa_plazo_iniciado"]["solicitud"]
    r = math.log(1 + tasa_anual_pct / 100)
    salida = {}
    fv = pd.Timestamp(fecha_valor)
    for tramo in (tramos or list(TRAMOS_ANIOS)):
        anios = TRAMOS_ANIOS.get(tramo.lower())
        if anios is None:
            continue
        s = copy.deepcopy(base)
        venc = fv + pd.DateOffset(months=int(round(anios * 12)))
        s.update({"fecha_valor": fv.date().isoformat(), "hipotetico": True})
        s["contrato"].update({"inicio": fv.date().isoformat(), "vencimiento": venc.date().isoformat(), "nocional": 1e9,
                              "tasa_fija": tasa_anual_pct / 100})
        for ins in s["mercado"]["insumos"]:
            ins["fuente"] = "SUPUESTO de FRI: curva plana a la tasa indicada; contrato hipotético a la par"
            if ins["tipo"] == "curva_plana":
                ins["tasa_continua"] = r
            if ins["tipo"] == "fijaciones":
                ins["valores"] = [[fv.date().isoformat(), tasa_anual_pct / 100]]
        res = vf.evaluar(s)
        if res.ok and res.sensibilidades:
            salida[tramo] = abs(float(res.sensibilidades["pv01_por_curva"]["valor"]["CLP"]))
    return salida


# ---------------------------------------------------------------------------- presentación
def mostrar(macro: pd.DataFrame) -> None:
    from fri2 import componentes as c
    if not b.CATALOGO_AMPLIADO:
        c.limite("El catálogo ampliado del SIID no está disponible.")
        return
    presentes = set(macro["nombre"].unique())
    cargadas = sum(1 for d in b.CATALOGO_AMPLIADO if b.nombre(d) in presentes)
    c.texto(f"{c.etiqueta('noc')} Montos nocionales observados del SIID-TR (BCCh): tamaño y composición del mercado, no precios ni "
            f"exposiciones. Series del monitor en la base: {cargadas} de {len(b.CATALOGO_AMPLIADO)} (se actualizan los lunes).")
    if not cargadas:
        c.limite("La base aún no tiene las series del monitor ampliado: entran en la próxima actualización semanal del cron.")
        return

    c.seccion("Perfil de vencimientos", "bancos, moneda extranjera-pesos, monto vigente por plazo residual · millones de USD")
    pv = perfil(macro, "DER_BM_PPR_01", "Monto vigente total")
    if len(pv):
        c.tabla(pv[["tramo", "valor", "fecha"]].rename(columns={"tramo": "Plazo residual", "valor": "Monto vigente (MM USD)", "fecha": "Dato de"}),
                {"Monto vigente (MM USD)": lambda v: c.n(v, 0), "Dato de": lambda f: f"{f:%m-%Y}"})

    c.seccion("Swaps en pesos (cámara) por plazo", "monto vigente total, miles de millones de CLP · con el PV01 teórico por tramo")
    sw = perfil(macro, "DER_POS_MVCP_01", "Monto vigente total")
    if len(sw):
        spc = macro[macro["nombre"].astype(str).str.contains("Swap Promedio Cámara nominal", na=False)]
        pv01 = {}
        if len(spc):
            ult = spc.assign(fecha=pd.to_datetime(spc["fecha"])).sort_values("fecha").iloc[-1]
            pv01 = pv01_por_tramo(float(ult["valor"]), ult["fecha"].date().isoformat(), sw["tramo"].tolist())
        sw["PV01 por 1.000 MM CLP de nocional (CLP/pb)"] = sw["tramo"].map(pv01)
        c.tabla(sw[["tramo", "valor", "PV01 por 1.000 MM CLP de nocional (CLP/pb)"]].rename(columns={"tramo": "Plazo", "valor": "Vigente (mil MM CLP)"}),
                {"Vigente (mil MM CLP)": lambda v: c.n(v, 0), "PV01 por 1.000 MM CLP de nocional (CLP/pb)": lambda v: c.n(v, 0)})
        c.nota(f"{c.etiqueta('teo')} PV01 calculado con el Financial Pricing Engine para un swap hipotético a la par por tramo, con curva plana "
               f"{c.etiqueta('sup')} a la Swap Promedio Cámara a 90 días y plazo representativo {c.etiqueta('sup')} (hasta 2 años: 1 año; "
               "mayor de 2 años: 5 años). Es valor por punto básico por unidad de nocional: el nocional del "
               "mercado es bruto (comprados y vendidos) y no permite calcular la exposición del sistema.")

    c.seccion("Contrapartes no bancarias por sector", "monto vigente total, moneda extranjera-pesos · millones de USD")
    se = totales_por_sector(macro)
    if len(se):
        c.treemap(se["sector"].tolist(), se["valor"].tolist(), "MM USD", "Sectores no bancarios", 0, 300)

    c.seccion("No residentes: NDF USD-CLP por plazo contractual", "monto vigente neto con bancos · millones de USD")
    nr = perfil(macro, "DER_BD_PPC_04", "Monto vigente neto")
    if len(nr):
        c.tabla(nr[["tramo", "valor", "fecha"]].rename(columns={"tramo": "Plazo contractual", "valor": "Neto (MM USD)", "fecha": "Dato de"}),
                {"Neto (MM USD)": lambda v: c.n(v, 0, True), "Dato de": lambda f: f"{f:%m-%Y}"})

    c.seccion("Swaps de tasas externas: OIS, fijo-variable y basis", "bancos, monto vigente total · millones de USD")
    series = []
    for cuadro, rotulo in (("DER_TIE_OIS_P1", "OIS"), ("DER_TIE_SFV_P1", "Fijo-variable"), ("DER_TIE_BASW_P1", "Basis")):
        ss = series_de(cuadro)
        if ss:
            x = macro[macro["nombre"] == b.nombre(ss[0])]
            if len(x):
                series.append((rotulo, x.assign(fecha=pd.to_datetime(x["fecha"])).set_index("fecha")["valor"].sort_index()))
    if series:
        c.grafico(series, " MM", 280, 0)

    c.seccion("Derivados de productos básicos", "cobre, oro y plata · serie legada del BCCh (F029), últimos datos de 2025")
    pb = []
    for cuadro, rotulo in (("DER_PRB_01", "Cobre"), ("DER_PRB_02", "Oro"), ("DER_PRB_03", "Plata")):
        ss = series_de(cuadro)
        if ss:
            x = macro[macro["nombre"] == b.nombre(ss[0])]
            if len(x):
                pb.append((rotulo, x.assign(fecha=pd.to_datetime(x["fecha"])).set_index("fecha")["valor"].sort_index()))
    if pb:
        c.grafico(pb, " MM USD", 260, 0)
    c.nota("Fuente: Banco Central de Chile, Base de Datos Estadísticos, cuadros CAP_DERYSPOT (clasificación de los 132 cuadros en "
           "docs/FRI/FRI2_SIID_CLASIFICACION_CUADROS.csv). Visualización propia de FRI.")
