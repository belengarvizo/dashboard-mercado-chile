"""Minuta de Riesgo Financiero — Financial Risk Minutes (FRI 2.0, Fase F). Publicación independiente, A PEDIDO y con revisión manual.

No sugiere afiliación institucional: toma como referencia la profundidad de las minutas y los informes de estabilidad
financiera, no su autoría.

REUTILIZA (no hay motores nuevos)
    informe_base (PDF) · lecturas + catalogo_series (cifras con corte reproducible) · fuente_cmf / fuente_bde (banca y SIID) ·
    informe_semanal.forward_usdclp + valorizacion_fri (forward, PV01 y escenarios del Pricing Engine por su contrato 1.1) ·
    fri/grafo + fri/conocimiento (citas autorizadas) · calidad_datos.anticipacion (ningún dato posterior al corte).
REGLAS
    - Cada afirmación lleva su naturaleza: [Observado] dato publicado · [Cálculo FRI] fórmula sobre datos observados ·
      [Interpretación] lectura de FRI · [Escenario hipotético] revaluación con shocks supuestos.
    - Sin datos, el apartado dice «sin información suficiente»: nunca se rellena. No hay PD, LGD, exposiciones ni requerimientos
      inventados. Los montos del SIID son NOCIONALES agregados: no se infieren riesgos de bancos individuales.
    - No llama a modelos de IA ni envía contenido del Knowledge Brain fuera de FRI.
    - Edición = PDF + registro (JSON) de corte, datos disponibles, fuentes, versiones, supuestos, limitaciones y referencias.
ARCHIVO
    Carpeta local (FRI_ARCHIVO_MINUTAS o FRI-local/minutas): indice.json con SHA-256, como archivo_semanal.Carpeta. Una edición no
    se reemplaza; aprobarla agrega un registro «aprobada» que apunta al MISMO PDF (misma huella). En producción requeriría una
    tabla propia: propuesta pendiente de autorización."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import catalogo_series as cs
import fuente_bde as bde
import fuente_cmf as cmf
import informe_base as ib
import lecturas as L

TITULO = "Minuta de Riesgo Financiero"
TITULO_EN = "Financial Risk Minutes"
GENERADOR = "minuta_riesgo 1.0"
OBS, CALC, INTERP, ESC = "[Observado]", "[Cálculo FRI]", "[Interpretación]", "[Escenario hipotético]"
SIN_INFO = "Sin información suficiente en la base de FRI a la fecha de corte"

# Series por identificador interno del catálogo (el nombre sale del catálogo: no se escribe a mano)
ID = {"tpm": "F022.TPM.TIN.D001.NO.Z.D", "ipc12": "G073.IPC.V12.2023.M", "imacec12": "F032.IMC.V12.Z.Z.2018.Z.Z.0.M",
      "des": "F049.DES.TAS.INE9.10.M", "usd": "F073.TCO.PRE.Z.D", "cobre": "F019.PPB.PRE.100.D", "bcp10": "F022.BCLP.TIS.AN10.NO.Z.D",
      "bcu10": "F022.BUF.TIS.AN10.UF.Z.D", "bcp2": "F022.BCLP.TIS.AN02.NO.Z.D", "spc90": "F022.SPC.TPR.D090.NO.Z.D",
      "effr": "FRED.DFF", "ust10": "FRED.DGS10", "ust2": "FRED.DGS2", "cpi": "FRED.CPIAUCSL", "nfci": "FRED.NFCI",
      "baa": "FRED.BAA10Y", "dolar_global": "FRED.DTWEXBGS", "tips10": "FRED.DFII10"}


def nombre(clave: str) -> str:
    return cs.por_id(ID[clave]).nombre


@dataclass
class Minuta:
    id: str
    corte: str
    elaborada: str
    piezas: list = field(default_factory=list)
    registro: dict = field(default_factory=dict)
    resumen: list = field(default_factory=list)
    portada: list = field(default_factory=list)          # Fase H: portada editorial de página completa (texto de identificación)


def portada(m: Minuta) -> list:
    """Piezas de la portada editorial (Fase H): identificación, corte, estado BORRADOR y la independencia institucional."""
    return ib.portada_editorial(TITULO, f"{TITULO_EN} · edición {m.id}", m.portada)


def contraportada(m: Minuta) -> list:
    return ib.contraportada([f"Edición {m.id} · corte {ib.fecha(m.corte)} · **borrador para revisión manual, no aprobado**.",
                             "Publicación independiente de FRI; no tiene afiliación con el Banco Central de Chile, la CMF ni otra institución. "
                             "Cada cifra se rastrea en el registro JSON de la edición (series, fuentes, corte y supuestos)."])


def _destacadas(lx: "_Lector") -> list[tuple[str, str, str]]:
    """Cifras destacadas del resumen (mismas lecturas con corte que las secciones): valor, dirección en 12 meses y fecha."""
    salida = []
    for rotulo, x, dec, unidad, var_u in (("TPM", lx.s("tpm"), 2, " %", "pp"), ("IPC, 12 meses", lx.s("ipc12"), 1, " %", "pp"),
                                          ("Tasa efectiva de fondos federales", lx.s("effr"), 2, " %", "pp"),
                                          ("Dólar observado", lx.s("usd"), 2, " CLP", "CLP"),
                                          ("Patrimonio efectivo / APR (sistema)", _cmf(lx, "solvencia"), 2, " %", "pp"),
                                          ("Morosidad 90 días o más", _cmf(lx, "mora90"), 2, " %", "pp")):
        if not len(x):
            continue
        v, antes = float(x.iloc[-1]), lx.hace(x, 12)
        var = "" if antes is None else f"{ib.flecha(v - antes, dec)} {ib.num(v - antes, dec, True)} {var_u} en 12 meses · "
        salida.append((rotulo, f"{ib.num(v, dec)}<font size=11 color='#000000'>{unidad}</font>", f"{var}{ib.fecha(x.index[-1])}"))
    return salida

# --- utilidades de lectura (todas con corte) ---------------------------------------------------------------------------
class _Lector:
    def __init__(self, macro: pd.DataFrame, corte: pd.Timestamp):
        self.macro, self.corte, self.usadas = macro, corte, {}

    def s(self, clave_o_nombre: str) -> pd.Series:
        n = nombre(clave_o_nombre) if clave_o_nombre in ID else clave_o_nombre
        x = L.serie(self.macro, n, self.corte)
        f = cs.por_nombre(n)
        ident = f.id if f else n
        if n.startswith("CMF · "):                       # series CMF: el catálogo las describe por indicador; el código es por institución
            _, rotulo, inst = n.split(" · ", 2)
            clave = next((k for k, (r, _) in cmf.ROTULOS.items() if r == rotulo), None)
            ident = cmf.codigo(clave, inst) if clave else n
            f = next((x for x in cs.catalogo() if clave and x.id == f"CMF.{clave}.*"), None)
        self.usadas[n] = {"id": ident, "fuente": f"{f.propietario} · {f.proveedor}" if f else "no registrada",
                          "unidad": f.unidad_original if f else "no registrada", "observaciones": int(len(x)),
                          "ultima": x.index[-1].date().isoformat() if len(x) else None}
        return x

    def ultimo(self, clave: str):
        x = self.s(clave)
        return (float(x.iloc[-1]), x.index[-1].date()) if len(x) else (None, None)

    def hace(self, x: pd.Series, meses: int):
        p = x[x.index <= x.index[-1] - pd.DateOffset(months=meses)] if len(x) else x
        return float(p.iloc[-1]) if len(p) else None


def _f(v, dec=2, signo=False, suf=""):
    return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{ib.num(v, dec, signo)}{suf}"


def _p(txt: str):
    return ib.parrafo(txt)


def _con_nota(filas: list[dict], texto: str):
    """Tabla corta: junto a su nota (no se separan). Tabla larga: puede partirse entre páginas y la nota va después; si no,
    el bloque entero salta de página y deja el título de la sección solo en una página casi vacía."""
    if len(filas) <= 8:
        return ib.con_su_nota(_tabla(filas), texto)
    t = _tabla(filas)
    t.repeatRows = 1
    return [t, ib.nota(texto)]


def _agregar(piezas: list, bloque) -> None:
    piezas.extend(bloque if isinstance(bloque, list) else [bloque])


def _tabla(filas: list[dict]):
    """Primera columna (la etiqueta) más ancha: el resto se reparte en partes iguales."""
    df = pd.DataFrame(filas)
    n = len(df.columns)
    primera = ib.ANCHO_UTIL * (0.42 if n > 2 else 0.6)
    return ib.tabla(df, [primera] + [(ib.ANCHO_UTIL - primera) / (n - 1)] * (n - 1) if n > 1 else None)


# --- secciones -----------------------------------------------------------------------------------------------------------
def _internacional(lx: _Lector, piezas: list, res: list):
    piezas += ib.titulo_seccion("2. Entorno macrofinanciero internacional")
    effr, f_effr = lx.ultimo("effr")
    u10, u2 = lx.s("ust10"), lx.s("ust2")
    real_us = L.real_ex_post_eeuu(lx.s("effr"), lx.s("cpi"))
    nfci, baa, dxy = lx.s("nfci"), lx.s("baa"), lx.s("dolar_global")
    if effr is None and u10.empty:
        piezas.append(_p(SIN_INFO + "."))
        return
    pend = (u10 - u2).dropna()
    filas = [{"Indicador": "Tasa efectiva de fondos federales", "Último": _f(effr, 2, suf=" %"), "Fecha": ib.fecha(f_effr) if f_effr else "—",
              "Hace 12 meses": _f(lx.hace(lx.s("effr"), 12), 2, suf=" %")},
             {"Indicador": "Tesoro 10 años", "Último": _f(u10.iloc[-1] if len(u10) else None, 2, suf=" %"), "Fecha": ib.fecha(u10.index[-1]) if len(u10) else "—",
              "Hace 12 meses": _f(lx.hace(u10, 12), 2, suf=" %")},
             {"Indicador": "Pendiente 10a − 2a (pp)", "Último": _f(pend.iloc[-1] if len(pend) else None, 2, True), "Fecha": ib.fecha(pend.index[-1]) if len(pend) else "—",
              "Hace 12 meses": _f(lx.hace(pend, 12), 2, True)},
             {"Indicador": "Tasa real ex post (promedio mensual)", "Último": _f(real_us.iloc[-1] if len(real_us) else None, 2, True, " pp"),
              "Fecha": ib.fecha(real_us.index[-1]) if len(real_us) else "—", "Hace 12 meses": _f(lx.hace(real_us, 12), 2, True, " pp")},
             {"Indicador": "NFCI (0 = promedio; > 0 más restrictivo)", "Último": _f(nfci.iloc[-1] if len(nfci) else None, 2, True),
              "Fecha": ib.fecha(nfci.index[-1]) if len(nfci) else "—", "Hace 12 meses": _f(lx.hace(nfci, 12), 2, True)},
             {"Indicador": "Spread Baa − Tesoro 10a (pp)", "Último": _f(baa.iloc[-1] if len(baa) else None, 2), "Fecha": ib.fecha(baa.index[-1]) if len(baa) else "—",
              "Hace 12 meses": _f(lx.hace(baa, 12), 2)}]
    _agregar(piezas, _con_nota(filas, f"{OBS} FRED (Fed, NY Fed, Chicago Fed, Moody's). {CALC} pendiente y tasa real ex post "
                                 "(promedio mensual de la EFFR menos la variación anual del IPC; convención homogénea desde el 07-12-2026)."))
    if len(nfci) and len(baa):
        lect = ("más holgadas que su promedio histórico" if nfci.iloc[-1] < 0 else "más restrictivas que su promedio histórico")
        piezas.append(_p(f"{INTERP} Las condiciones financieras de EE. UU. (NFCI) están {lect}; el diferencial corporativo Baa "
                         f"{'se amplió' if (lx.hace(baa, 12) or baa.iloc[-1]) < baa.iloc[-1] else 'se redujo o se mantuvo'} frente a un año atrás. "
                         "Son mecanismos posibles de transmisión al costo de financiamiento externo de Chile, no pronósticos."))
    res.append(f"**Internacional.** EFFR {_f(effr, 2)} %; Tesoro 10 años {_f(u10.iloc[-1] if len(u10) else None, 2)} %; NFCI "
               f"{_f(nfci.iloc[-1] if len(nfci) else None, 2, True)}.")


def _nacional(lx: _Lector, piezas: list, res: list, registro: dict):
    piezas += ib.titulo_seccion("3. Entorno macrofinanciero nacional")
    tpm, ipc = lx.s("tpm"), lx.s("ipc12")
    if tpm.empty:
        piezas.append(_p(SIN_INFO + "."))
        return
    real_cl = L.real_ex_post_chile(tpm, ipc)
    bcp, bcu = lx.s("bcp10"), lx.s("bcu10")
    dif = (bcp - bcu).dropna()
    corte_c, vig = L.vigentes_al_corte(lx.macro, {"tpm": nombre("tpm"), "effr": nombre("effr")}, lx.corte)
    filas = []
    for et, x, suf, dec in (("TPM", tpm, " %", 2), ("IPC, variación 12 meses", ipc, " %", 1), ("Imacec, variación 12 meses", lx.s("imacec12"), " %", 1),
                            ("Desocupación (sin ajuste)", lx.s("des"), " %", 1), ("Dólar observado", lx.s("usd"), "", 2), ("Cobre (USD/lb)", lx.s("cobre"), "", 2),
                            ("BCP 10 años", bcp, " %", 2), ("BCU 10 años (real)", bcu, " %", 2), ("BCP − BCU 10 años (pp)", dif, "", 2),
                            ("Tasa real ex post (promedio mensual)", real_cl, " pp", 2)):
        filas.append({"Indicador": et, "Último": _f(x.iloc[-1] if len(x) else None, dec, suf=suf), "Fecha": ib.fecha(x.index[-1]) if len(x) else "—",
                      "Hace 12 meses": _f(lx.hace(x, 12), dec, suf=suf)})
    _agregar(piezas, _con_nota(filas, f"{OBS} BCCh (con IPC y desocupación del INE). {CALC} BCP − BCU en pp (compensación inflacionaria "
                                 "aproximada, con primas) y tasa real ex post con promedio mensual de la TPM."))
    if corte_c and vig["tpm"].disponible and vig["effr"].disponible:
        piezas.append(_p(f"{OBS}/{CALC} A una fecha de corte común ({ib.fecha(corte_c)}): TPM {_f(vig['tpm'].valor)} % y tasa efectiva de "
                         f"fondos federales {_f(vig['effr'].valor)} %; diferencial {_f(vig['tpm'].valor - vig['effr'].valor, 2, True)} pp."))
        registro["corte_comun_tasas"] = corte_c.isoformat()
    real_us = L.real_ex_post_eeuu(lx.s("effr"), lx.s("cpi"))
    comun = real_cl.index.intersection(real_us.index)
    if len(comun):                                   # G3: comparar las tasas reales en un MISMO mes, no cada una a su última fecha
        mes = comun[-1]
        falta = ""
        if len(real_cl) and real_cl.index[-1] > mes:
            hueco = (real_cl.index[-1] - pd.DateOffset(months=12)).to_period("M")
            cpi = lx.s("cpi")
            if hueco not in set(cpi.index.to_period("M")):
                falta = f" Para {real_cl.index[-1]:%m-%Y} no hay tasa de EE. UU.: falta en la base el IPC de EE. UU. de {hueco.strftime('%m-%Y')}, necesario para la variación anual."
        piezas.append(_p(f"{CALC} Tasas reales ex post en un mismo mes ({mes:%m-%Y}) y con la misma convención (promedio mensual): Chile "
                         f"{_f(float(real_cl[mes]), 2, True)} pp y EE. UU. {_f(float(real_us[mes]), 2, True)} pp.{falta}"))
        registro["mes_comun_tasas_reales"] = mes.date().isoformat()
    if len(real_cl):
        # Revisión editorial 08-12-2026: la tasa real EX POST sola no permite calificar la orientación de la política monetaria
        # (contractiva/neutral/expansiva): eso exige la tasa real ex ante (TPM menos inflación esperada) y una estimación de la
        # tasa neutral, que FRI no registra. Se informa la cifra y su límite, sin calificar.
        piezas.append(_p(f"{INTERP} La tasa real ex post ({_f(real_cl.iloc[-1], 2, True)} pp) descuenta la inflación ya ocurrida. No basta para "
                         "calificar la política monetaria como contractiva, neutral o expansiva: para eso se necesita la tasa real ex ante "
                         "(TPM menos la inflación esperada, p. ej., la EEE a 11 meses) y una estimación de la tasa neutral, que FRI no registra."))
    res.append(f"**Nacional.** TPM {_f(tpm.iloc[-1])} %, IPC {_f(ipc.iloc[-1] if len(ipc) else None, 1)} % anual, tasa real ex post "
               f"{_f(real_cl.iloc[-1] if len(real_cl) else None, 2, True)} pp; BCP − BCU 10 años {_f(dif.iloc[-1] if len(dif) else None, 2)} pp.")


def _vol(x: pd.Series, n: int):
    r = np.log(x).diff().dropna()
    return float(r.tail(n).std() * math.sqrt(252) * 100) if len(r) >= n else None


def _mercado(lx: _Lector, piezas: list, res: list, limitaciones: list):
    piezas += ib.titulo_seccion("4. Riesgo de mercado")
    usd, cobre, bcp, u10 = lx.s("usd"), lx.s("cobre"), lx.s("bcp10"), lx.s("ust10")
    filas = []
    for et, x in (("Dólar observado (USD/CLP)", usd), ("Cobre", cobre)):
        if len(x) > 260:
            peor = (x.pct_change(63).dropna() * 100)
            filas.append({"Factor": et, "Vol. 1 mes (anual.)": _f(_vol(x, 21), 1, suf=" %"), "Vol. 3 meses (anual.)": _f(_vol(x, 63), 1, suf=" %"),
                          "Peor caída en 63 días (desde 2015)": _f(peor.min(), 1, True, " %"), "Mayor alza en 63 días": _f(peor.max(), 1, True, " %")})
    if filas:
        _agregar(piezas, _con_nota(filas, f"{CALC} Volatilidad realizada: desviación estándar de los retornos logarítmicos diarios × √252. "
                                     "Ventanas móviles de 63 observaciones: distribución histórica, no pronóstico."))
    filas_t = [{"Tasa": et, "Último": _f(x.iloc[-1] if len(x) else None, 2, suf=" %"), "Cambio 12 meses": _f((x.iloc[-1] - lx.hace(x, 12)) * 100 if len(x) and lx.hace(x, 12) is not None else None, 0, True, " pb")}
               for et, x in (("BCP 10 años", bcp), ("Tesoro 10 años", u10))]
    _agregar(piezas, _con_nota(filas_t, f"{OBS} BCCh y Fed (H.15). {CALC} cambio en puntos básicos."))
    piezas.append(_p("**Renta variable:** sin precios de acciones e índices en la base de esta edición. El VaR, el drawdown y las correlaciones del IPSA "
                     "no se informan (los motores existen en FRI, pero no se ejecutan sin datos)."))
    limitaciones.append("Riesgo de mercado de renta variable omitido: la base de la edición no tiene precios de acciones ni de índices.")
    if filas:
        res.append(f"**Mercado.** Volatilidad realizada del dólar a 3 meses {filas[0]['Vol. 3 meses (anual.)']} (anualizada).")


def _cmf(lx: _Lector, k: str, inst: str = cmf.SISTEMA) -> pd.Series:
    return lx.s(cmf.nombre(k, inst))


def _bancos(lx: _Lector, corte_cmf) -> list[str]:
    nombres = lx.macro["nombre"].astype(str)
    insts = sorted({n.split(" · ", 2)[2] for n in nombres[nombres.str.startswith("CMF · ")].unique()} - {cmf.SISTEMA})
    return insts


def _credito_liquidez_solvencia(lx: _Lector, piezas: list, res: list, limitaciones: list, registro: dict):
    act = _cmf(lx, "activos")
    if act.empty:
        for t in ("5. Riesgo de crédito", "6. Riesgo de liquidez", "7. Sistema bancario y solvencia"):
            piezas += ib.titulo_seccion(t)
            piezas.append(_p(SIN_INFO + " (estadísticas de la CMF)."))
        return
    mes = act.index[-1]
    registro["corte_cmf_financiero"] = mes.date().isoformat()
    # 5. Crédito
    piezas += ib.titulo_seccion("5. Riesgo de crédito")
    col = _cmf(lx, "colocaciones")
    filas = []
    for et, k in (("Morosidad 90 días o más / colocaciones", "mora90"), ("Cartera deteriorada / colocaciones", "deteriorada"),
                  ("Provisiones / colocaciones", "provisiones")):
        x = _cmf(lx, k)
        filas.append({"Sistema bancario": et, "Último": _f(x.iloc[-1] if len(x) else None, 2, suf=" %"), "Mes": ib.fecha(x.index[-1]) if len(x) else "—",
                      "Hace 12 meses": _f(lx.hace(x, 12), 2, suf=" %")})
    cartera = {k: _cmf(lx, k) for k in ("coloc_comerciales", "coloc_consumo", "coloc_vivienda")}
    total = sum(float(s.iloc[-1]) for s in cartera.values() if len(s))
    for et, k in (("Comerciales", "coloc_comerciales"), ("Consumo", "coloc_consumo"), ("Vivienda", "coloc_vivienda")):
        s = cartera[k]
        filas.append({"Sistema bancario": f"Participación en la cartera: {et}", "Último": _f(float(s.iloc[-1]) / total * 100 if len(s) and total else None, 1, suf=" %"),
                      "Mes": ib.fecha(s.index[-1]) if len(s) else "—", "Hace 12 meses": "—"})
    var = L.variacion_anual(col)
    filas.append({"Sistema bancario": "Colocaciones, variación nominal 12 meses", "Último": _f(var.iloc[-1] if len(var) else None, 1, True, " %"),
                  "Mes": ib.fecha(var.index[-1]) if len(var) else "—", "Hace 12 meses": "—"})
    _agregar(piezas, _con_nota(filas, f"{OBS} CMF, Reporte Mensual de Información Financiera (consolidado). {CALC} participaciones y variación "
                                 "nominal (la CMF publica también la variación real). Las colocaciones por cartera son brutas, a costo amortizado."))
    m90 = _cmf(lx, "mora90")
    if len(m90) and lx.hace(m90, 12) is not None:
        piezas.append(_p(f"{INTERP} La morosidad de 90 días del sistema {'subió' if m90.iloc[-1] > lx.hace(m90, 12) else 'bajó o se mantuvo'} frente a un año "
                         "atrás. FRI no estima probabilidades de incumplimiento (PD), pérdidas dado incumplimiento (LGD) ni exposiciones: no hay datos para hacerlo."))
    # 6. Liquidez
    piezas += ib.titulo_seccion("6. Riesgo de liquidez")
    dep, vista, plazo, efec = _cmf(lx, "depositos"), _cmf(lx, "depositos_vista"), _cmf(lx, "depositos_plazo"), _cmf(lx, "efectivo")
    filas = [{"Sistema bancario": "Depósitos / colocaciones", "Último": _f(float(dep.iloc[-1]) / float(col.iloc[-1]) * 100 if len(dep) and len(col) else None, 1, suf=" %")},
             {"Sistema bancario": "Depósitos a la vista / depósitos totales", "Último": _f(float(vista.iloc[-1]) / float(dep.iloc[-1]) * 100 if len(vista) and len(dep) else None, 1, suf=" %")},
             {"Sistema bancario": "Efectivo y depósitos en bancos / activos", "Último": _f(float(efec.iloc[-1]) / float(act.iloc[-1]) * 100 if len(efec) else None, 1, suf=" %")}]
    _agregar(piezas, _con_nota(filas, f"{CALC} con partidas del balance consolidado de la CMF ({ib.fecha(mes)}). **No son el LCR ni el NSFR**: "
                                 "esas razones regulatorias no están en las estadísticas que usa FRI y no se estiman."))
    limitaciones.append("Liquidez: sin LCR ni NSFR (no disponibles en las estadísticas usadas); solo estructura de financiamiento.")
    # 7. Solvencia
    piezas += ib.titulo_seccion("7. Sistema bancario y solvencia")
    solv = _cmf(lx, "solvencia")
    if solv.empty:
        piezas.append(_p(SIN_INFO + " (adecuación de capital)."))
        return
    mes_cap = solv.index[-1]
    registro["corte_cmf_capital"] = mes_cap.date().isoformat()
    filas = [{"Sistema bancario": et, "Último": _f(float(_cmf(lx, k).iloc[-1]) if len(_cmf(lx, k)) else None, 2, suf=" %"), "Hace 12 meses": _f(lx.hace(_cmf(lx, k), 12), 2, suf=" %")}
             for et, k in (("Patrimonio efectivo / APR", "solvencia"), ("Capital nivel 1 / APR", "nivel1"), ("Capital básico (CET1) / APR", "cet1"),
                           ("Apalancamiento regulatorio: capital básico / activos totales regulatorios", "apalancamiento"), ("ROAE (12 meses, después de impuestos)", "roae"))]
    _agregar(piezas, _con_nota(filas, f"{OBS} CMF, Adecuación Consolidada de Capital ({ib.fecha(mes_cap)}) y Reporte de Información Financiera (ROAE)."))
    holguras = []
    for inst in _bancos(lx, mes_cap):
        a, e = _cmf(lx, "solvencia", inst), _cmf(lx, "exigido_pe_apr", inst)
        if len(a) and len(e) and a.index[-1] == e.index[-1] == mes_cap:
            holguras.append(float(a.iloc[-1] - e.iloc[-1]))
    if holguras:
        piezas.append(_p(f"{CALC} Holgura de patrimonio efectivo sobre APR respecto del nivel **exigido publicado por la CMF** para cada banco "
                         f"({len(holguras)} bancos con ambos datos a {ib.fecha(mes_cap)}): mínima {_f(min(holguras), 2)} pp, mediana "
                         f"{_f(float(np.median(holguras)), 2)} pp. Se informa la distribución, no bancos individuales."))
        piezas.append(_p(f"{INTERP} Un índice agregado no prueba que cada banco cumpla todos sus requerimientos; el requerimiento por proceso de supervisión "
                         "(Pilar II) es, según la propia CMF, «una estimación acorde a las instrucciones entregadas a cada entidad»."))
    res.append(f"**Banca.** Patrimonio efectivo / APR del sistema {_f(float(solv.iloc[-1]), 2)} % ({ib.fecha(mes_cap)}); morosidad 90+ "
               f"{_f(float(m90.iloc[-1]) if len(m90) else None, 2)} %.")


def contrato_de_referencia(fwd: dict) -> dict:
    """Solicitud del contrato de referencia: el forward del informe semanal (pactado al spot, para obtener el forward justo)
    pactado ahora AL FORWARD JUSTO, como lo describe la minuta: valor inicial ≈ 0 y PV01 de ambas curvas simétricos (G3)."""
    sol = copy.deepcopy(fwd["solicitud"])
    sol["contrato"]["tipo_cambio_pactado"] = float(fwd["forward"])
    return sol


def _derivados(lx: _Lector, piezas: list, res: list, registro: dict, motor_api, limitaciones: list):
    piezas += ib.titulo_seccion("8. Mercado de derivados")
    cat = {d["codigo"]: d for d in bde.CATALOGO}
    s = lambda cod: lx.s(bde.nombre(cat[cod]))  # noqa: E731
    total = s("F099.DER.STO.Z.40.Z.Z.TOT.Z.MMUSD.MLME.Z.Z.0.M")
    if total.empty:
        piezas.append(_p(SIN_INFO + " (SIID-TR)."))
    else:
        filas = []
        for cod in ("F099.DER.STO.Z.40.Z.Z.TOT.Z.MMUSD.MLME.Z.Z.0.M", "F099.DER.STO.Z.40.R.Z.TOT.FWD.MMUSD.MLME.Z.Z.0.M",
                    "F099.DER.STO.Z.40.R.Z.TOT.CCS.MMUSD.MLME.Z.Z.0.M", "F099.DER.STO.Z.40.Z.Z.NET.Z.MMUSD.MLME.Z.Z.0.M",
                    "F099.DER.STO.Z.40.N.NR.TOT.Z.MMUSD.MLME.Z.Z.0.M", "F099.DER.STO.Z.40.Z.Z.TOT.SWP.MMMCLP.SPC.R.Z.0.D",
                    "F099.DER.PRE.PRO.40.R.40.TOT.FWD.CLP.MLML.C.ME12.0.M"):
            x = s(cod)
            filas.append({"Serie (SIID-TR)": cat[cod]["etiqueta"], "Último": _f(float(x.iloc[-1]) if len(x) else None, 0 if cat[cod]["tipo"] == "nocional" else 2),
                          "Unidad": cat[cod]["unidad"], "Fecha": ib.fecha(x.index[-1]) if len(x) else "—",
                          "Hace 12 meses": _f(lx.hace(x, 12), 0 if cat[cod]["tipo"] == "nocional" else 2)})
        _agregar(piezas, _con_nota(filas, f"{OBS} BCCh, SIID-TR (BDE). **Montos nocionales agregados**: miden el tamaño y la composición del mercado, "
                                     "no exposición, valor razonable ni pérdida potencial; no permiten inferir riesgos de bancos individuales. "
                                     "Las cifras se revisan con un desfase de unos 3 meses y 23 días."))
        res.append(f"**Derivados.** Monto vigente de bancos en derivados de monedas: {_f(float(total.iloc[-1]), 0)} millones de USD ({ib.fecha(total.index[-1])}).")
    # Valorización y sensibilidades del contrato de referencia (Pricing Engine 1.1 por su contrato)
    import informe_semanal as isem
    import valorizacion_fri as vf
    fwd = isem.forward_usdclp(lx.macro, lx.corte, motor_api)
    piezas.append(_p("**Contrato de referencia:** forward USD/CLP a 3 meses, posición larga en USD, pactado al forward justo de la fecha de corte."))
    if not fwd:
        piezas.append(_p(SIN_INFO + " para armar el contrato de referencia."))
        return None
    esc = [{"nombre": f"Dólar {x:+d} %", "spot": {"USD/CLP": x / 100}} for x in (-10, -5, 5, 10)] + \
          [{"nombre": "Tasa en pesos +100 pb", "curva": {"CLP": 100}}, {"nombre": "Tasa en pesos −100 pb", "curva": {"CLP": -100}},
           {"nombre": "Tasa en dólares +100 pb", "curva": {"USD": 100}}]
    sol = contrato_de_referencia(fwd)
    r = vf.evaluar(sol, esc)
    if not r.ok:
        piezas.append(_p(f"El motor no valorizó el contrato de referencia ({r.error.get('mensaje', '')})."))
        return None
    pv = r.sensibilidades.get("pv01_por_curva", {}).get("valor", {})
    piezas.append(_p(f"{CALC} Spot {_f(fwd['spot'])}, forward justo {_f(fwd['forward'])} (puntos forward {_f(fwd['puntos'])}). PV01 por USD 1 millón de nocional: "
                     + "; ".join(f"curva {k} {_f(v * 1e6, 0, True)} CLP por +1 pb" for k, v in pv.items()) + ". El PV01 es una derivada (diferencia central); "
                     "los escenarios son revaluaciones completas."))
    registro["valorizacion"] = {"hash_solicitud": r.hash_solicitud, "version_motor": r.version_motor,
                                "insumos": [{"id": i["id"], "origen": i["origen"], "clase": i["clase"]} for i in r.insumos], "metodologia": r.metodologia}
    return r


def _regulacion(piezas: list, registro: dict, limitaciones: list):
    piezas += ib.titulo_seccion("9. Regulación financiera")
    from fri import conocimiento as k, grafo
    ok, motivo = k.disponible()
    if not ok:
        piezas.append(_p(f"Referencias normativas no disponibles en esta edición: {motivo}."))
        limitaciones.append("Knowledge Brain no disponible: sin citas normativas verificadas.")
        return
    fichas = {d["id"]: d for d in k.documentos(referencias=True)}
    filas, refs = [], []
    for nodo in ("ran-21-1", "ran-21-6", "ran-21-7", "ran-21-8", "sa-ccr"):
        n = grafo.NODOS[nodo]
        # G3: primero las fuentes PROPIAS del tema (en su orden) y después las de sus relaciones regulatorias; antes un orden
        # alfabético dejaba fuera páginas propias del tema (RAN 21-6 p. 3) y citaba otras normas bajo su nombre.
        relacionadas = sorted({f for r, _, _ in grafo.relaciones_de(nodo) for f in r.fuentes if r.tipo == "regulatoria"} - set(n.fuentes))
        citas = list(dict.fromkeys(n.fuentes)) + relacionadas
        for doc, pag in citas[:3]:
            f = fichas.get(doc)
            if not f:
                continue
            pagina = k.pagina(doc, pag) if f["texto"] else None
            propia = (doc, pag) in n.fuentes
            filas.append({"Documento": f["titulo"], "Tema": n.nombre + ("" if propia else " (norma relacionada)"), "Clase": f["etiqueta"],
                          "Ubicación": f"p. {pag}",
                          "Texto en FRI": "sí" if pagina else "solo referencia"})
            refs.append({"tema": nodo, "relacion": "propia" if propia else "relacionada", "doc": doc, "pagina": pag, "texto_disponible": bool(pagina), "url": f["url"]})
    _agregar(piezas, _con_nota(filas, "Documentos del paquete autorizado del Knowledge Brain. «Solo referencia»: FRI no publica su texto; se cita con su "
                                 "ficha y enlace oficial. «Norma relacionada»: otra norma que el tema usa o con la que se compara (p. ej., el APR que entra en el patrimonio efectivo). SA-CCR es un estándar del Comité de Basilea; el documento citado es su implementación en EE. UU. y Chile no lo ha adoptado (la RAN 21-6 usa el equivalente de crédito). FRI no calcula requerimientos de capital completos."))
    registro["referencias"] = refs


def _escenarios(r, piezas: list, res: list):
    piezas += ib.titulo_seccion("10. Escenarios adversos")
    if r is None or not r.escenarios:
        piezas.append(_p(SIN_INFO + " para revaluar escenarios."))
        return
    filas = [{"Escenario": n, "Resultado por USD 1 millón (millones de CLP)": _f(p_ * 1e6 / 1e6, 2, True)} for n, _, p_ in r.escenarios]
    _agregar(piezas, _con_nota(filas, f"{ESC} Revaluación completa del contrato de referencia con el Financial Pricing Engine 1.1 (versión "
                                 f"{r.version_motor.get('version', '—')}). Shocks supuestos, no pronósticos; no es un stress test regulatorio ni del sistema."))
    peor = min(r.escenarios, key=lambda e: e[2])
    res.append(f"**Escenarios.** En el contrato de referencia, el escenario más adverso es «{peor[0]}» ({_f(peor[2] * 1e6 / 1e6, 2, True)} millones de CLP por USD 1 millón).")


def _anexo(lx: _Lector, piezas: list, registro: dict, limitaciones: list):
    piezas += ib.titulo_seccion("12. Anexo metodológico y fuentes")
    filas = [{"Serie": n, "Identificador": u["id"], "Última obs. ≤ corte": u["ultima"] or "sin datos", "Obs.": u["observaciones"]}
             for n, u in sorted(lx.usadas.items()) if not n.startswith("CMF · ") or n.endswith(cmf.SISTEMA)][:40]
    _agregar(piezas, _con_nota(filas, "Series leídas con fecha de corte (lecturas.serie): ningún dato posterior al corte entra en la edición. "
                                 "La lista completa, con fuentes y unidades, está en el registro JSON de la edición."))
    piezas.append(_p("**Convenciones:** tasas en % anual; diferenciales en puntos porcentuales (pp) o básicos (pb) según se indica; tasa real ex post con promedio "
                     "mensual (Chile y EE. UU.); montos CMF en millones de pesos; SIID en la unidad de cada serie. **Naturaleza de cada afirmación:** "
                     f"{OBS}, {CALC}, {INTERP}, {ESC}."))
    piezas.append(_p("**Limitaciones de esta edición:** " + " ".join(f"({i}) {x}" for i, x in enumerate(limitaciones, 1))))


def construir(macro: pd.DataFrame, corte, version: int = 1, motor_api=None, eventos: pd.DataFrame | None = None) -> Minuta:
    """`eventos`: filas de series_macro_eventos (codigo_serie, fecha, tipo, valor_anterior, valor_nuevo, nota, condicion,
    detectado_en) si la base las tiene; None si la tabla no existe (se declara como limitación)."""
    corte = pd.Timestamp(corte).normalize()
    lx = _Lector(macro, corte)
    elaborada = datetime.now().isoformat(timespec="minutes")
    mid = f"MRF-{corte:%Y-%m-%d}-v{version}"
    piezas, res, limitaciones, registro = [], [], [], {"supuestos": [], "revisiones_conocidas": []}
    datos_portada = [f"Fecha de corte de los datos: {ib.fecha(corte)}", f"Elaborada: {elaborada.replace('T', ' ')}",
                     "**BORRADOR para revisión manual**",
                     "Publicación independiente de FRI; no tiene afiliación con el Banco Central de Chile, la CMF ni otra institución."]
    cuerpo = []
    _internacional(lx, cuerpo, res)
    _nacional(lx, cuerpo, res, registro)
    _mercado(lx, cuerpo, res, limitaciones)
    _credito_liquidez_solvencia(lx, cuerpo, res, limitaciones, registro)
    r = _derivados(lx, cuerpo, res, registro, motor_api, limitaciones)
    _regulacion(cuerpo, registro, limitaciones)
    _escenarios(r, cuerpo, res)
    cuerpo += ib.titulo_seccion("11. Vulnerabilidades, mitigadores y perspectivas")
    cuerpo.append(_p(f"{INTERP} Esta sección la redacta y firma quien revisa la edición: FRI no genera conclusiones automáticas sobre el sistema ni "
                     "sobre entidades. Insumos para la revisión: las secciones 2 a 10 y su registro."))
    if r is not None:
        registro["supuestos"] = [f"{i['id']} ({i['origen']})" for i in r.insumos if i["clase"] != "observado"]
    limitaciones.append("Sección 11 a cargo del revisor (sin texto automático).")
    if eventos is None:
        limitaciones.append("Revisiones: la base de esta edición no registra revisiones ni notas oficiales (tabla series_macro_eventos ausente); "
                            "los últimos meses del SIID (revisión a ~3 meses y 23 días) y los datos que la CMF marca «en revisión» pueden cambiar.")
    else:
        ids = {u["id"] for u in lx.usadas.values()}
        ev = eventos[(eventos["codigo_serie"].isin(ids)) & (pd.to_datetime(eventos["fecha"]) <= corte)
                     & (pd.to_datetime(eventos["detectado_en"]) <= corte + pd.Timedelta(days=1))]
        registro["revisiones_conocidas"] = [{k_: (str(v) if v is not None else None) for k_, v in fila.items()} for fila in ev.to_dict("records")]
        preliminares = ev[ev["condicion"] == "preliminar"]
        if len(preliminares):
            limitaciones.append(f"{len(preliminares)} observaciones usadas están marcadas por la fuente como preliminares («en revisión»).")
    _anexo(lx, cuerpo, registro, limitaciones)
    resumen = res or [SIN_INFO + "."]
    piezas += ib.titulo_seccion("1. Resumen ejecutivo")
    destacadas = _destacadas(lx)
    if destacadas:
        piezas += [ib.cifras_destacadas(destacadas), ib.Spacer(1, 8)]
    piezas += [ib.conclusion(x) for x in resumen]
    piezas.append(_p(f"{INTERP} Resumen de cifras observadas y cálculos de las secciones siguientes; no contiene pronósticos ni recomendaciones."))
    piezas += cuerpo
    import calidad_datos as q
    for n in lx.usadas:                                     # control explícito: ningún dato posterior al corte
        x = L.serie(macro, n, corte)
        assert not q.anticipacion(x, corte, n), f"dato posterior al corte en {n}"
    registro.update({"id": mid, "corte": corte.date().isoformat(), "elaborada": elaborada, "generador": GENERADOR, "estado": "borrador",
                     "series": lx.usadas, "limitaciones": limitaciones, "metodologias": {k_: L.METODOLOGIAS[k_] for k_ in
                                                                                          ("real_ex_post_chile", "real_ex_post_eeuu", "vigentes_al_corte", "variacion_anual")}})
    return Minuta(mid, corte.date().isoformat(), elaborada, piezas, registro, resumen, datos_portada)


def pdf(m: Minuta) -> bytes:
    """PDF de la edición. ReportLab consume las piezas al armar el documento: se arma con una copia para que la edición sea
    reproducible (el mismo objeto produce el mismo PDF las veces que se pida)."""
    import copy
    return ib.construir_pdf(copy.deepcopy(m.piezas), f"{TITULO} · {m.id} · BORRADOR", f"{TITULO} {m.id}",
                            portada=portada(m), indice=True, contraportada=contraportada(m))


# --- archivo local (borrador / aprobada) -----------------------------------------------------------------------------------
@dataclass
class EdicionMinuta:
    id: str
    corte: str
    elaborada: str
    estado: str            # borrador | aprobada
    sha256: str
    paginas: int
    archivo: str
    registro: str
    aprobada_por: str = ""
    aprobada_en: str = ""


class ArchivoMinutas:
    def __init__(self, ruta: Path | None = None):
        self.ruta = Path(ruta or os.environ.get("FRI_ARCHIVO_MINUTAS") or Path.home() / "FRI-local" / "minutas")

    def _indice(self) -> list[dict]:
        i = self.ruta / "indice.json"
        return json.loads(i.read_text(encoding="utf-8")) if i.exists() else []

    def _escribir(self, filas: list[dict]) -> None:
        (self.ruta / "indice.json").write_text(json.dumps(filas, ensure_ascii=False, indent=1), encoding="utf-8")

    def ediciones(self) -> list[tuple[EdicionMinuta, bool]]:
        salida = []
        for d in self._indice():
            e = EdicionMinuta(**d)
            p = self.ruta / e.archivo
            salida.append((e, p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == e.sha256))
        return salida

    def guardar_borrador(self, m: Minuta, datos: bytes) -> EdicionMinuta:
        self.ruta.mkdir(parents=True, exist_ok=True)
        archivo, registro = f"{m.id}.pdf", f"{m.id}.json"
        if (self.ruta / archivo).exists() or any(d["id"] == m.id for d in self._indice()):
            raise FileExistsError(f"ya existe {m.id}: una edición no se reemplaza (usa otra versión)")
        from informe_semanal import paginas
        (self.ruta / archivo).write_bytes(datos)
        (self.ruta / registro).write_text(json.dumps(m.registro, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        e = EdicionMinuta(m.id, m.corte, m.elaborada, "borrador", hashlib.sha256(datos).hexdigest(), paginas(datos), archivo, registro)
        self._escribir(self._indice() + [asdict(e)])
        return e

    def aprobar(self, id_: str, revisora: str) -> EdicionMinuta:
        """Revisión manual: agrega el registro «aprobada» para el MISMO PDF (misma huella). No reescribe el borrador."""
        filas = self._indice()
        base = next((d for d in filas if d["id"] == id_ and d["estado"] == "borrador"), None)
        if base is None:
            raise KeyError(f"no hay borrador {id_}")
        if any(d["id"] == id_ and d["estado"] == "aprobada" for d in filas):
            raise FileExistsError(f"{id_} ya está aprobada")
        datos = (self.ruta / base["archivo"]).read_bytes()
        if hashlib.sha256(datos).hexdigest() != base["sha256"]:
            raise ValueError("el PDF no coincide con su huella: no se aprueba")
        e = EdicionMinuta(**{**base, "estado": "aprobada", "aprobada_por": revisora, "aprobada_en": datetime.now().isoformat(timespec="minutes")})
        self._escribir(filas + [asdict(e)])
        return e
