"""Estadísticas bancarias de la CMF (Chile) para FRI 2.0 · Banca.

FUENTE. Archivos Excel públicos de www.cmfchile.cl (sin clave ni registro), uno por mes:
  - «Reporte Mensual de Información Financiera del Sistema Bancario» (Reportes Financieros Mensuales, listado 28910):
    balance, resultados, rentabilidad, eficiencia, provisiones, morosidad y cartera deteriorada, por banco y del sistema.
  - «Adecuación Consolidada de Capital» (Indicadores, listado 29870): solvencia de Basilea III (patrimonio efectivo, capital
    nivel 1 y capital básico sobre APR; capital básico sobre activos totales), componentes del capital y APR de crédito,
    mercado y operacional.
CONDICIONES. Reproducción permitida mencionando la fuente («Fuente: Comisión para el Mercado Financiero»); sin costo.
NO DISPONIBLE en estos archivos: LCR y NSFR (no se publican por banco aquí) ni series diarias. No se reemplazan.
FECHAS. Cada valor se fecha al último día del mes al que se refiere (fecha económica). La CMF lo publica semanas después
  (fecha de disponibilidad): por eso cada observación guarda también el mes de publicación en su código de origen.
ALMACENAMIENTO. Como filas de series_macro (sin tablas nuevas): codigo_serie «CMF.<indicador>.<institución>», nombre
  «CMF · <Indicador> · <Institución>», frecuencia «mensual»."""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date

BASE = "https://www.cmfchile.cl/portal/estadisticas/626/"
LISTADOS = {"financiero": 28910, "capital": 29870}
MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8, "septiembre": 9,
         "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
TITULOS = {"financiero": r"Reporte Mensual de Informaci[oó]n Financiera del Sistema Bancario\s*-\s*(\w+)\s+(\d{4})",
           "capital": r"Adecuaci[oó]n Consolidada de Capital\s+(\w+)\s+(\d{4})"}
SISTEMA = "Sistema Bancario"
FUENTE = "Comisión para el Mercado Financiero (CMF), Chile"

# (clave, hoja, encabezado normalizado exacto, rótulo, unidad)
INDICADORES = {
    "financiero": [
        ("activos", "Est. Situación Financ. Bancos", "total activos", "Activos totales", "MM$"),
        ("colocaciones", "Est. Situación Financ. Bancos", "colocaciones | total", "Colocaciones totales", "MM$"),
        ("pasivos", "Est. Situación Financ. Bancos", "total pasivos", "Pasivos totales", "MM$"),
        ("depositos", "Est. Situación Financ. Bancos", "depositos totales", "Depósitos totales", "MM$"),
        ("patrimonio", "Est. Situación Financ. Bancos", "patrimonio", "Patrimonio", "MM$"),
        ("utilidad", "Est. Situación Financ. Bancos", "utilidad (perdida) del ejercicio", "Utilidad del ejercicio (acumulada)", "MM$"),
        ("margen", "Est. del Resultado Bancos", "margen de intereses y reajustes", "Margen de intereses y reajustes (acumulado)", "MM$"),
        ("comisiones", "Est. del Resultado Bancos", "ingreso neto por comisiones", "Ingreso neto por comisiones (acumulado)", "MM$"),
        ("ingresos_op", "Est. del Resultado Bancos", "total ingresos operacionales", "Ingresos operacionales (acumulado)", "MM$"),
        ("gastos_op", "Est. del Resultado Bancos", "total gastos operacionales", "Gastos operacionales (acumulado)", "MM$"),
        ("perdidas_crediticias", "Est. del Resultado Bancos", "gasto por perdidas crediticias", "Gasto por pérdidas crediticias (acumulado)", "MM$"),
        ("resultado", "Est. del Resultado Bancos", "resultado del ejercicio consolidado", "Resultado del ejercicio (acumulado)", "MM$"),
        ("roae", "Ind. de Rentab. y Eficiencia", "rentabilidad sobre patrimonio promedio | despues de impuestos (roae) | impuestos", "ROAE (después de impuestos, 12 meses)", "%"),
        ("roaa", "Ind. de Rentab. y Eficiencia", "rentabilidad sobre activos promedio | despues de impuestos (roaa) | impuestos", "ROAA (después de impuestos, 12 meses)", "%"),
        ("eficiencia", "Ind. de Rentab. y Eficiencia", "eficiencia operativa | total gastos operacionales | a total ingresos operacionales", "Eficiencia: gastos / ingresos operacionales", "%"),
        ("provisiones", "Ind. R. Crédito Provisiones", "provisiones por clasificacion | total", "Provisiones por clasificación / colocaciones", "%"),
        ("mora90", "Ind. Mora y Deteriorada", "cartera con morosidad de 90 dias o mas | colocaciones a costo amortizado | total", "Morosidad de 90 días o más / colocaciones", "%"),
        ("deteriorada", "Ind. Mora y Deteriorada", "cartera deteriorada | colocaciones a costo amortizado | total", "Cartera deteriorada / colocaciones", "%"),
        # Fase D (D2-D3): partidas del mismo reporte oficial, ya publicadas por institución (estados CONSOLIDADOS)
        ("efectivo", "Activos Bancos 1", "efectivo y depositos en bancos", "Efectivo y depósitos en bancos", "MM$"),
        ("instrumentos_deuda", "Est. Situación Financ. Bancos", "instrumentos financieros de deuda", "Instrumentos financieros de deuda (activo)", "MM$"),
        ("derivados_activo", "Activos Bancos 1", "instrumentos financieros derivados (activos)", "Instrumentos financieros derivados (activo)", "MM$"),
        ("coloc_comerciales", "Activos Bancos 2", "colocaciones a costo amortizado | comerciales | total", "Colocaciones comerciales (costo amortizado, brutas)", "MM$"),
        ("coloc_consumo", "Activos Bancos 2", "colocaciones a costo amortizado | consumo | total", "Colocaciones de consumo (costo amortizado, brutas)", "MM$"),
        ("coloc_vivienda", "Activos Bancos 2", "colocaciones a costo amortizado | vivienda | total", "Colocaciones de vivienda (costo amortizado, brutas)", "MM$"),
        ("depositos_vista", "Pasivos Bancos 1", "depositos totales | depositos y otras obligaciones a la vista | total", "Depósitos y obligaciones a la vista", "MM$"),
        ("depositos_plazo", "Pasivos Bancos 1", "depositos totales | depositos y otras captaciones a plazo", "Depósitos y captaciones a plazo", "MM$"),
        ("ingresos_intereses", "Intereses", "ingreso neto por intereses | ingresos por intereses | total", "Ingresos por intereses (acumulado)", "MM$"),
        ("gastos_intereses", "Intereses", "ingreso neto por intereses | gastos por intereses | total", "Gastos por intereses (acumulado)", "MM$"),
    ],
    "capital": [
        ("solvencia", "INDICADORES CONSOLIDADO", "indicadores de solvencia (%) | patrimonio efectivo / activos ponderados por riesgo", "Patrimonio efectivo / APR", "%"),
        ("nivel1", "INDICADORES CONSOLIDADO", "indicadores de solvencia (%) | capital nivel 1 / activos ponderados por riesgo", "Capital nivel 1 / APR", "%"),
        ("cet1", "INDICADORES CONSOLIDADO", "indicadores de solvencia (%) | capital basico / activos ponderados por riesgo", "Capital básico (CET1) / APR", "%"),
        ("apalancamiento", "INDICADORES CONSOLIDADO", "indicadores de solvencia (%) | capital basico / activos totales regulatorios", "Capital básico / activos totales regulatorios", "%"),
        ("patrimonio_efectivo", "CAPITAL REGULATORIO Y ACTIVOS", "componentes del capital regulatorio (mm$) | patrimonio efectivo | capital nivel 1 + capital nivel 2", "Patrimonio efectivo", "MM$"),
        ("apr", "CAPITAL REGULATORIO Y ACTIVOS", "activos (mm$) | activos ponderados por riesgo (apr)", "APR totales", "MM$"),
        ("apr_credito", "CAPITAL REGULATORIO Y ACTIVOS", "activos (mm$) | activos ponderados por riesgo (apr) | activos ponderados por riesgo de credito (aprc)", "APR de crédito", "MM$"),
        ("apr_mercado", "CAPITAL REGULATORIO Y ACTIVOS", "activos (mm$) | activos ponderados por riesgo de mercado (aprm)", "APR de mercado", "MM$"),
        ("apr_operacional", "CAPITAL REGULATORIO Y ACTIVOS", "activos (mm$) | activos ponderados por riesgo operacional (apro)", "APR operacional", "MM$"),
        # Fase D (D4): activos regulatorios, requerimientos y colchones tal como los publica la CMF por institución
        ("atr", "CAPITAL REGULATORIO Y ACTIVOS", "activos (mm$) | activos totales regulatorios (atr)", "Activos totales regulatorios (ATR)", "MM$"),
        ("capital_nivel2", "CAPITAL REGULATORIO Y ACTIVOS", ("componentes del capital regulatorio (mm$) | capital nivel 2",              # desde dic-2025
                                                          "componentes del capital regulatorio (mm$) | capital nivel 2 | (l)"),     # hasta nov-2025 (transición)
         "Capital nivel 2", "MM$"),
        ("req_minimo_cb", "REQUERIMIENTOS Y COLCHONES", "uso de capital basico (cb) respecto de apr | requerimientos minimos | capital basico", "Uso de CB: requerimiento mínimo / APR", "%"),
        ("req_sistemico", "REQUERIMIENTOS Y COLCHONES", "uso de capital basico (cb) respecto de apr | sistemico", "Uso de CB: cargo sistémico / APR", "%"),
        ("req_pilar2", "REQUERIMIENTOS Y COLCHONES", "uso de capital basico (cb) respecto de apr | por proceso de supervision", "Uso de CB: requerimiento por proceso de supervisión / APR", "%"),
        ("cb_disponible_colchones", "REQUERIMIENTOS Y COLCHONES", "uso de capital basico (cb) respecto de apr | cb disponible para cubrir colchones", "CB disponible para cubrir colchones / APR", "%"),
        ("colchon_conservacion", "REQUERIMIENTOS Y COLCHONES", "uso de capital basico (cb) respecto de apr | colchones | conservacion", "Colchón de conservación exigido / APR", "%"),
        ("colchon_contraciclico", "REQUERIMIENTOS Y COLCHONES", "uso de capital basico (cb) respecto de apr | contra ciclico", "Colchón contracíclico exigido / APR", "%"),
        ("exigido_pe_apr", "CLASIFICACIÓN", "indicadores para la clasificacion de solvencia (%) | exigido", "Patrimonio efectivo / APR exigido (clasificación de solvencia)", "%"),
    ],
}
ROTULOS = {clave: (rotulo, unidad) for lista in INDICADORES.values() for clave, _, _, rotulo, unidad in lista}


def _norm(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\(\d{1,2}\)|\(\*\)", "", t)          # notas al pie: (1) … (12), (*)
    return re.sub(r"\s+", " ", t).strip(" :")


MARCA_NOTA = re.compile(r"\s*\((\*+|\d{1,2})\)\s*$")          # «(*)», «(**)» o «(4)» al final del nombre


def institucion_y_marca(texto: str) -> tuple[str, str]:
    """('Banco X', '*') desde 'Banco X (*)'. La marca remite a una nota al pie del mismo archivo (p. ej. «Información en
    revisión», una fusión o un cambio de nombre): se quita del NOMBRE para no partir la serie, y la nota se conserva aparte."""
    t = str(texto).strip()
    m = MARCA_NOTA.search(t)
    return (t[:m.start()].strip(), m.group(1)) if m else (t, "")


# Variantes de escritura de una MISMA institución entre reportes de la CMF (mismo código; distinta capitalización). Se fija un
# nombre único para que la interfaz no la muestre como dos entidades. Evidencia: reportes oficiales sep-2024 a oct-2026
# («Jp Morgan …» en Información Financiera, «JP Morgan …» en Adecuación de Capital). Solo variantes verificadas.
NOMBRE_CANONICO = {"jp_morgan_chase_bank_n_a": "JP Morgan Chase Bank, N.A."}


def _notas(hoja) -> dict[str, str]:
    """{'*': texto, '4': texto, …} de las notas al pie de una hoja (filas que empiezan con «(*)», «(**)», «(4)», …).
    Las notas numéricas también definen columnas (p. ej. «(2) ROAE y ROAA corresponden…»): se guardan todas."""
    salida = {}
    for c in range(min(3, hoja.shape[1])):
        for v in hoja.iloc[:, c].tolist():
            m = re.match(r"^\s*\((\*+|\d{1,2})\)\s*(.+)$", str(v))
            if m:
                salida.setdefault(m.group(1), re.sub(r"\s+", " ", m.group(2)).strip())
    return salida


def slug(institucion: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _norm(institucion)).strip("_")


def codigo(indicador: str, institucion: str) -> str:
    return f"CMF.{indicador}.{slug(institucion)}"


def nombre(indicador: str, institucion: str) -> str:
    return f"CMF · {ROTULOS[indicador][0]} · {institucion}"


def reportes(html: str, tipo: str) -> list[tuple[date, int]]:
    """[(fin de mes, id del artículo)] de un listado, del más reciente al más antiguo."""
    salida = {}
    # Dos formatos de enlace: «w4-article-115274.html» (hasta 2026) y «.../115274:Titulo-del-reporte» (sitio nuevo, dic-2026)
    for aid, titulo in re.findall(r'href="(?:w4-article-|[^"]*/)(\d+)(?:\.html|:[^"]*)"[^>]*>([^<]{5,200})<', html):
        m = re.search(TITULOS[tipo], titulo.strip(), flags=re.I)
        if m and m.group(1).lower() in MESES:
            mes, anio = MESES[m.group(1).lower()], int(m.group(2))
            fin = date(anio + (mes == 12), mes % 12 + 1, 1)
            salida.setdefault(date.fromordinal(fin.toordinal() - 1), int(aid))
    return sorted(salida.items(), reverse=True)


def url_archivo(aid: int, ext: str = "xlsx") -> str:
    return f"{BASE}articles-{aid}_recurso_1.{ext}"


def _encabezados(hoja) -> tuple[int, list[str]]:
    h = next(i for i in range(len(hoja)) if _norm(hoja.iat[i, 1]).startswith("instituciones"))
    filas = []
    for r in range(h, min(h + 4, len(hoja))):
        if r > h and str(hoja.iat[r, 1]).strip() not in ("", "nan"):
            break                                  # empezaron las instituciones: los encabezados terminaron
        v = ["" if str(x) == "nan" else re.sub(r"\s+", " ", str(x)).strip() for x in hoja.iloc[r].tolist()]
        if r == h:
            ultimo = ""
            for j in range(2, len(v)):
                ultimo = v[j] or ultimo
                v[j] = ultimo
        filas.append(v)
    return h, [_norm(" | ".join(x for x in (f[j] for f in filas) if x)) for j in range(hoja.shape[1])]


def parsear(contenido: bytes, tipo: str, fecha: date) -> tuple[list[dict], list[str]]:
    """(filas para series_macro, indicadores no encontrados). No inventa: lo que no se encuentra se informa."""
    import pandas as pd
    libro = pd.read_excel(io.BytesIO(contenido), sheet_name=None, header=None)
    hojas = {_norm(k): v for k, v in libro.items()}
    filas, faltan = [], []
    for clave, hoja, encabezado, _, _ in INDICADORES[tipo]:
        d = hojas.get(_norm(hoja))
        if d is None:
            faltan.append(clave)
            continue
        h, enc = _encabezados(d)
        alternativas = encabezado if isinstance(encabezado, tuple) else (encabezado,)   # la CMF cambió algunos encabezados
        cols = next(([j for j, t in enumerate(enc) if t == _norm(e)] for e in alternativas if _norm(e) in enc), [])
        if not cols:
            faltan.append(clave)
            continue
        notas = _notas(d)
        for r in range(h + 1, len(d)):
            inst = str(d.iat[r, 1]).strip()
            if inst in ("", "nan") or inst.lower().startswith(("notas", "(", "fuente")):
                if inst.lower().startswith("notas"):
                    break
                continue
            try:
                valor = float(d.iat[r, cols[0]])
            except (TypeError, ValueError):
                continue
            if valor != valor:   # NaN
                continue
            limpio, marca = institucion_y_marca(inst)
            limpio = NOMBRE_CANONICO.get(slug(limpio), limpio)
            filas.append({"codigo": codigo(clave, limpio), "nombre": nombre(clave, limpio), "fecha": fecha, "valor": valor,
                          "frecuencia": "mensual", "nota": notas.get(marca, f"nota ({marca}) sin texto en el archivo") if marca else ""})
            if limpio == SISTEMA:
                break
    return filas, faltan
