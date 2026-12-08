"""Estadísticas de derivados del Banco Central de Chile (SIID-TR, publicadas en la Base de Datos Estadísticos) para FRI 2.0.

FUENTE. Cuadros públicos de https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_DERYSPOT/MN_DERYSPOT/<CUADRO>: cada fila trae
  su código oficial de serie (data-serie), su nombre y sus valores. En producción, las mismas series se descargan por la API
  del BCCh que ya usa el cron (BCCH_TOKEN), con esos códigos; este lector sirve para ubicar los códigos y para la vista local.
CONDICIONES. Reproducción permitida mencionando que la información es propiedad del Banco Central de Chile; sin costo.
QUÉ SON. Montos NOCIONALES (vigentes o transados) reportados por bancos y otros sectores. NO son precios de mercado ni
  sirven para valorizar: FRI los muestra como tamaño y composición del mercado, nunca como cotización.
FECHAS. Valor a fin de mes (o del día) al que se refiere; el BCCh los publica después."""
from __future__ import annotations

import html as _html
import re
from datetime import date

BASE = "https://si3.bcentral.cl/Siete/ES/Siete/Cuadro/CAP_DERYSPOT/MN_DERYSPOT/"
FUENTE = "Banco Central de Chile, SIID-TR (Base de Datos Estadísticos)"
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}


CATALOGO = [  # generado el 03-12-2026 desde los cuadros públicos (FRI-local/fri2_bde_local.py); códigos oficiales del BCCh
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto vigente, total moneda extranjera-pesos", "unidad": "millones de USD", "grupo": "instrumento", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_VIG_INST_01"},
    {"codigo": "F099.DER.STO.Z.40.R.Z.TOT.FWD.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto vigente, forwards y FX swaps", "unidad": "millones de USD", "grupo": "instrumento", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_VIG_INST_01"},
    {"codigo": "F099.DER.STO.Z.40.R.Z.TOT.CCS.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto vigente, cross currency swaps", "unidad": "millones de USD", "grupo": "instrumento", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_VIG_INST_01"},
    {"codigo": "F099.DER.STO.Z.40.R.Z.TOT.OTR.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto vigente, opciones y otros", "unidad": "millones de USD", "grupo": "instrumento", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_VIG_INST_01"},
    {"codigo": "F099.DER.FLU.Z.40.Z.Z.TOT.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto transado en el mes, total", "unidad": "millones de USD", "grupo": "instrumento", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_TRA_INST_01"},
    {"codigo": "F099.DER.FLU.Z.40.R.Z.TOT.FWD.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto transado, forwards y FX swaps", "unidad": "millones de USD", "grupo": "instrumento", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_TRA_INST_01"},
    {"codigo": "F099.DER.FLU.Z.40.R.Z.TOT.CCS.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto transado, cross currency swaps", "unidad": "millones de USD", "grupo": "instrumento", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_TRA_INST_01"},
    {"codigo": "F099.DER.FLU.Z.40.R.Z.TOT.OTR.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto transado, opciones y otros", "unidad": "millones de USD", "grupo": "instrumento", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_TRA_INST_01"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.NET.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Bancos: monto vigente neto (comprador − vendedor de USD)", "unidad": "millones de USD", "grupo": "contraparte", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPC_01"},
    {"codigo": "F099.DER.STO.Z.40.R.40.TOT.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Contraparte: interbancario", "unidad": "millones de USD", "grupo": "contraparte", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPC_01"},
    {"codigo": "F099.DER.STO.Z.40.R.63.TOT.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Contraparte: residentes no bancos", "unidad": "millones de USD", "grupo": "contraparte", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPC_01"},
    {"codigo": "F099.DER.STO.Z.40.R.42.TOT.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Contraparte: fondos de pensiones", "unidad": "millones de USD", "grupo": "contraparte", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPC_01"},
    {"codigo": "F099.DER.STO.Z.40.R.55A.TOT.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Contraparte: empresas del sector real", "unidad": "millones de USD", "grupo": "contraparte", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPC_01"},
    {"codigo": "F099.DER.STO.Z.40.R.44.TOT.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Contraparte: compañías de seguros", "unidad": "millones de USD", "grupo": "contraparte", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPC_01"},
    {"codigo": "F099.DER.STO.Z.40.N.NR.TOT.Z.MMUSD.MLME.Z.Z.0.M", "etiqueta": "Contraparte: no residentes", "unidad": "millones de USD", "grupo": "contraparte", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPC_01"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.Z.MMUSD.CLPUSD.Z.Z.0.M", "etiqueta": "Par USD-CLP: monto vigente", "unidad": "millones de USD", "grupo": "moneda", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPM_01"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.Z.MMUSD.CLPOME.Z.Z.0.M", "etiqueta": "Par otras monedas-CLP: monto vigente", "unidad": "millones de USD", "grupo": "moneda", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPM_01"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.Z.MMUSD.CLFUSD.Z.Z.0.M", "etiqueta": "Par USD-UF: monto vigente", "unidad": "millones de USD", "grupo": "moneda", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPM_01"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.Z.MMUSD.CLFOME.Z.Z.0.M", "etiqueta": "Par otras monedas-UF: monto vigente", "unidad": "millones de USD", "grupo": "moneda", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_BM_PPM_01"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.SWP.MMMCLP.SPC.R.Z.0.D", "etiqueta": "Swap Promedio Cámara (CLP): monto vigente total", "unidad": "miles de millones de CLP", "grupo": "tasas", "tipo": "nocional", "frecuencia": "diaria", "cuadro": "DER_IR_SPC_P5"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.SWP.MMMCLP.SPC.R.HA02.0.D", "etiqueta": "Swap Promedio Cámara (CLP): vigente hasta 2 años", "unidad": "miles de millones de CLP", "grupo": "tasas", "tipo": "nocional", "frecuencia": "diaria", "cuadro": "DER_IR_SPC_P5"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.SWP.MMMCLP.SPC.R.MA02.0.D", "etiqueta": "Swap Promedio Cámara (CLP): vigente a más de 2 años", "unidad": "miles de millones de CLP", "grupo": "tasas", "tipo": "nocional", "frecuencia": "diaria", "cuadro": "DER_IR_SPC_P5"},
    {"codigo": "F099.DER.FLU.Z.40.Z.Z.TOT.SWP.MUF.SPCR.C.Z.0.M", "etiqueta": "Swap Promedio Cámara en UF: monto transado en el mes", "unidad": "miles de UF", "grupo": "tasas", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_IR_SPCR_01"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.Z.MUF.MLML.Z.Z.0.D", "etiqueta": "UF-CLP: monto vigente total", "unidad": "miles de UF", "grupo": "uf", "tipo": "nocional", "frecuencia": "diaria", "cuadro": "DER_FX_MLML_P7"},
    {"codigo": "F099.DER.STO.Z.40.Z.Z.TOT.FWD.MUF.MLML.Z.Z.0.D", "etiqueta": "UF-CLP: forwards vigentes", "unidad": "miles de UF", "grupo": "uf", "tipo": "nocional", "frecuencia": "diaria", "cuadro": "DER_FX_MLML_P7"},
    {"codigo": "F099.DER.PRE.PRO.40.R.40.TOT.FWD.CLP.MLML.C.ME12.0.M", "etiqueta": "Precio forward UF a 12 meses, interbancario (promedio de operaciones)", "unidad": "CLP por UF", "grupo": "uf", "tipo": "precio_observado", "frecuencia": "mensual", "cuadro": "DER_FX_MLML_10"},
    {"codigo": "F099.DER.FLU.Z.40.R.40.TOT.FWD.MUF.MLML.C.ME12.0.M", "etiqueta": "UF-CLP: monto transado forward 12 meses, interbancario", "unidad": "miles de UF", "grupo": "uf", "tipo": "nocional", "frecuencia": "mensual", "cuadro": "DER_FX_MLML_10"},
    {"codigo": "F029.FWD.STO.Z.D", "etiqueta": "Posición neta en derivados del mercado cambiario formal, total", "unidad": "millones de USD", "grupo": "posicion", "tipo": "nocional", "frecuencia": "diaria", "cuadro": "DER_MON_01"},
    {"codigo": "F029.FWD.STO.ML.D", "etiqueta": "Posición neta en derivados: con residentes no bancos", "unidad": "millones de USD", "grupo": "posicion", "tipo": "nocional", "frecuencia": "diaria", "cuadro": "DER_MON_01"},
    {"codigo": "F029.FWD.STO.ME.D", "etiqueta": "Posición neta en derivados: con no residentes", "unidad": "millones de USD", "grupo": "posicion", "tipo": "nocional", "frecuencia": "diaria", "cuadro": "DER_MON_01"},
]
# Monitor SIID ampliado (08-12-2026): 595 series de 37 cuadros priorizados (vencimientos, contrapartes y sectores, no
# residentes, swaps cámara, OIS/fijo-variable/basis, posición neta diaria, instrumentos USD-CLP y derivados de productos
# básicos). Generado desde los cuadros públicos (FRI-local/siid_catalogo_ampliado.py); clasificación completa de los 132
# cuadros en docs/FRI/FRI2_SIID_CLASIFICACION_CUADROS.csv. Mismo conector y token; en el cron son NO críticas y semanales.
def _ampliado() -> list[dict]:
    import json
    from pathlib import Path
    ruta = Path(__file__).resolve().parent / "datos_referencia" / "siid_catalogo_ampliado.json"
    return json.loads(ruta.read_text(encoding="utf-8"))["series"] if ruta.exists() else []


CATALOGO_AMPLIADO = _ampliado()
POR_CODIGO = {d["codigo"]: d for d in CATALOGO + CATALOGO_AMPLIADO}


def nombre(d: dict) -> str:
    return f"BCCh derivados · {d['etiqueta']}"


def url(cuadro: str) -> str:
    return BASE + cuadro


def _fecha(etiqueta: str) -> date | None:
    t = etiqueta.strip().lower().replace(" ", "")
    m = re.fullmatch(r"(\d{1,2})\.([a-z]{3})\.(\d{4})", t)
    if m and m.group(2) in MESES:
        return date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
    m = re.fullmatch(r"([a-z]{3})\.(\d{4})", t)
    if m and m.group(1) in MESES:
        anio, mes = int(m.group(2)), MESES[m.group(1)]
        sig = date(anio + (mes == 12), mes % 12 + 1, 1)
        return date.fromordinal(sig.toordinal() - 1)                # fin de mes
    return None


def _numero(texto: str) -> float | None:
    t = texto.strip().replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def parsear(html: str) -> list[dict]:
    """[{codigo, nombre, observaciones: [{fecha, valor}]}] tal como están en el cuadro (sin rellenar)."""
    encabezados = [_fecha(x) for x in re.findall(r'<th class="thData"[^>]*>([^<]*)</th>', html)]
    fechas = [f for f in encabezados if f is not None]
    salida = []
    for fila in re.findall(r"<tr>\s*<td class=\"nw ac\">(.*?)</tr>", html, flags=re.S):
        m = re.search(r'data-serie="([^"]+)"', fila)
        n = re.search(r'data-name="([^"]+)"', fila)
        if not m or not n:
            continue
        valores = re.findall(r'<td class="ar col">([^<]*)</td>', fila)
        obs = [{"fecha": f, "valor": v} for f, v in zip(fechas, (_numero(x) for x in valores)) if v is not None]
        salida.append({"codigo": m.group(1), "nombre": _html.unescape(n.group(1)).strip(), "observaciones": obs})
    return salida
