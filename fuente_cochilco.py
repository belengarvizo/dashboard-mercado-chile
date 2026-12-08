"""Cochilco (Comisión Chilena del Cobre) como fuente de datos y de publicaciones de FRI.

QUÉ LEE (páginas públicas, sin credenciales)
    - https://www.cochilco.cl/web/informe-semanal-del-cobre/    → «Informe del Mercado Internacional del Cobre» (PDF, semanal).
    - https://www.cochilco.cl/web/informe-trimestal-del-cobre/  → «Informe de Tendencias del Mercado del Cobre» (PDF, trimestral,
      con proyecciones de precio y de balance del mercado).
    - https://boletin.cochilco.cl/estadisticas/ → la base estadística redirige a una aplicación web (bd-elec.cochilco.cl) que
      requiere navegador; los archivos históricos en Excel (precios, inventarios, producción) quedan para una etapa siguiente.
CÓMO SE USA
    `listar_informes(html)` cataloga los PDF de una página; `leer_semanal(texto)` extrae las cifras clave del informe semanal y
    devuelve un documento para referencias_institucionales.agregar() (naturaleza «Observado»). El informe trimestral se carga
    con revisión manual (sus proyecciones viven en el resumen ejecutivo, en formato de presentación).
REGLAS
    - No duplica las series del BCCh: el precio del cobre de FRI sigue siendo F019.PPB.PRE.100.D (BCCh). Las cifras de Cochilco
      se citan como su propia observación (LME al contado, inventarios por bolsa), con su fecha.
    - Observado ≠ proyectado: el semanal aporta observaciones; el trimestral, proyecciones institucionales.
    - Si el formato del PDF cambia y una cifra no se encuentra, se omite y se informa: nunca se rellena."""
from __future__ import annotations

import hashlib
import html as _html
import re
from datetime import date

PAGINA_SEMANAL = "https://www.cochilco.cl/web/informe-semanal-del-cobre/"
PAGINA_TRIMESTRAL = "https://www.cochilco.cl/web/informe-trimestal-del-cobre/"
FUENTE = "Comisión Chilena del Cobre (Cochilco)"
MESES = {m: i for i, m in enumerate(("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
                                     "octubre", "noviembre", "diciembre"), 1)}


def _num(txt: str) -> float:
    return float(txt.replace(".", "").replace(",", "."))


def listar_informes(html: str) -> list[dict]:
    """Informes semanales y trimestrales enlazados en una página de Cochilco: título, enlace, id de descarga y tipo."""
    salida, vistos = [], set()
    for href, txt in re.findall(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', html, re.S | re.I):
        titulo = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _html.unescape(txt))).strip()
        if href in vistos:
            continue
        if titulo.startswith("Informe del Mercado Internacional del Cobre"):
            tipo = "semanal"
        elif titulo.startswith("Informe de Tendencias del Mercado del Cobre"):
            tipo = "trimestral"
        else:
            continue
        m = re.search(r"/download/\d+/\d{4}/(\d+)/", href)
        vistos.add(href)
        salida.append({"tipo": tipo, "titulo": titulo, "url": href, "id_descarga": int(m.group(1)) if m else None})
    return salida


def _fecha_reporte(texto: str) -> date | None:
    m = re.search(r"Reporte al \w+ (\d{1,2}) de (\w+) de (\d{4})", texto)
    return date(int(m.group(3)), MESES[m.group(2).lower()], int(m.group(1))) if m else None


def leer_semanal(texto: str, url: str, sha256_pdf: str, titulo: str) -> tuple[dict, list[str]]:
    """(documento para referencias_institucionales.agregar(), cifras no encontradas)."""
    fecha = _fecha_reporte(texto)
    if fecha is None:
        raise ValueError("no se encontró «Reporte al …»: el formato del informe cambió")
    f = f"{fecha:%d-%m-%Y}"
    patrones = [
        ("Cobre LME al contado", f, r"Cotización LME al contado\s*US\$\s*([\d.,]+)/lb", "usd_por_lb"),
        ("Cobre LME, promedio anual " + str(fecha.year), f"01-01 al {f}", r"Promedio anual \d{4}\s*([\d.,]+)\s*US\$/lb", "usd_por_lb"),
        ("Inventarios en bolsas (LME, COMEX, SHFE)", f, r"Inventarios globales\s*([\d.]+)\s*t", "t"),
        ("Inventarios COMEX", f"semana al {f}", r"COMEX de Nueva York registró\s*([\d.]+)\s*toneladas", "t"),
        ("Inventarios LME", f"semana al {f}", r"Londres \(LME\),\s*([\d.]+)\s*toneladas", "t"),
        ("Inventarios SHFE", f"semana al {f}", r"Shanghái,\s*([\d.]+)\s*toneladas", "t"),
    ]
    cifras, faltantes = [], []
    plano = re.sub(r"\s+", " ", texto)
    for variable, horizonte, patron, unidad in patrones:
        m = re.search(patron, plano)
        if m:
            cifras.append({"variable": variable, "horizonte": horizonte, "valor": _num(m.group(1)), "unidad": unidad,
                           "naturaleza": "Observado", "texto": "", "nota": ""})
        else:
            faltantes.append(variable)
    m = re.search(r"([▲▼])\s*([+\-−]?[\d.,]+)%\s*respecto del viernes", plano)
    if m and cifras and cifras[0]["variable"] == "Cobre LME al contado":
        cifras[0]["nota"] = f"{m.group(2).replace('−', '-')} % respecto del viernes anterior"
    return {"id": f"cochilco_semanal_{fecha.isoformat()}", "institucion": "Cochilco", "titulo": titulo,
            "fecha_publicacion": fecha.isoformat(), "version": f"reporte al {f}",
            "fuente": "Informe semanal, Dirección de Estudios y Políticas Públicas (lectura automática)", "url": url,
            "sha256_fuente": sha256_pdf, "carga": "lector automático fuente_cochilco.leer_semanal", "cifras": cifras,
            "notas": ("Cifras no encontradas: " + ", ".join(faltantes) + ". ") if faltantes else ""}, faltantes


def sha256(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


# ---------------------------------------------------------------------------- históricos en Excel (series mensuales)
# Páginas oficiales con los Excel (los enlaces cambian de id al actualizarse: se buscan por TÍTULO en la página, no por URL fija).
PAGINAS_EXCEL = {
    "precios": "https://www.cochilco.cl/web/historico-precio-de-los-metales/",
    "inventarios": "https://www.cochilco.cl/web/historico-inventarios-mundiales-de-cobre/",
    "produccion": "https://www.cochilco.cl/web/historico-produccion-de-cobre-y-molibdeno/",
}
# código FRI → (página, título del enlace, columna (encabezado), unidad FRI, factor a la unidad FRI, nombre)
SERIES_EXCEL = {
    "COCHILCO.CU.BML.M": ("precios", "Precios del Cobre Refinado Mensual", "BML (cUS$/lb)", "usd_por_lb", 0.01,
                          "Cochilco: cobre refinado BML, promedio mensual (USD/lb)"),
    "COCHILCO.CU.COMEX.M": ("precios", "Precios del Cobre Refinado Mensual", "COMEX (cUS$/lb)", "usd_por_lb", 0.01,
                            "Cochilco: cobre refinado COMEX, promedio mensual (USD/lb)"),
    "COCHILCO.AU.M": ("precios", "Precios del Oro Mensual", "London Fix AM (US$/tr oz)", "usd_por_oz_troy", 1.0,
                      "Cochilco: oro, London Fix AM, promedio mensual (USD/oz troy)"),
    "COCHILCO.AG.M": ("precios", "Precios de la Plata Mensual", "Londox Fix (US$/tr oz)", "usd_por_oz_troy", 1.0,
                      "Cochilco: plata, London Fix, promedio mensual (USD/oz troy)"),
    "COCHILCO.INV.TOTAL.M": ("inventarios", "Inventarios Mundiales del Cobre Mensual", "TOTAL BOLSAS", "toneladas", 1.0,
                             "Cochilco: inventarios de cobre en bolsas (LME, COMEX, Shanghái), fin de mes (t)"),
    "COCHILCO.PROD.CU.CHILE.M": ("produccion", "Producción de Cobre Mina por Empresa Mensual", "TOTAL CHILE", "miles_toneladas", 1.0,
                                 "Cochilco: producción chilena de cobre de mina comerciable, mensual (miles de t de cobre fino)"),
}


def _norm(texto: str) -> str:
    import unicodedata
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", texto)).strip().casefold()


def enlace_por_titulo(html: str, titulo: str) -> str | None:
    """Enlace del Excel cuyo texto es `titulo` (comparación con Unicode normalizado: el sitio a veces escribe los acentos en
    forma descompuesta)."""
    for href, txt in re.findall(r'<a[^>]+href="([^"]+\.xlsx?)"[^>]*>(.*?)</a>', html, re.S | re.I):
        if _norm(re.sub(r"<[^>]+>", " ", _html.unescape(txt))) == _norm(titulo):
            return href
    return None


def leer_serie_excel(datos: bytes, columna: str, factor: float = 1.0) -> list[dict]:
    """[{fecha, valor}] mensual de la columna indicada. Encabezado: la fila que contiene `columna` (para TOTAL BOLSAS, la de nivel
    superior); fechas en la primera columna. Se omiten «N.D.» y vacíos, y los ceros FINALES (meses futuros que la planilla trae
    como plantilla en cero): solo cuentan hasta el último mes con dato positivo."""
    import io
    from datetime import datetime as _dt

    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(datos), read_only=True, data_only=True).worksheets[0]
    filas = [r for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
    col = None
    for r in filas:
        for j, c in enumerate(r):
            if isinstance(c, str) and c.strip() == columna:
                col = j
        if col is not None:
            break
    if col is None:
        raise ValueError(f"columna «{columna}» no encontrada: el formato del Excel cambió")
    serie = []
    for r in filas:
        if isinstance(r[0], _dt) and col < len(r) and isinstance(r[col], (int, float)):
            serie.append({"fecha": r[0].date(), "valor": float(r[col]) * factor})
    while serie and serie[-1]["valor"] == 0:
        serie.pop()
    return serie
