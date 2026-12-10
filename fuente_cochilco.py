"""Cochilco (Comisión Chilena del Cobre) como fuente de datos de FRI: archivos históricos en Excel, públicos y sin credenciales.

QUÉ SE CARGA (10-12-2026, decisión de la propietaria)
    Solo la producción chilena de cobre de mina, mensual (desde 2014, al día). Los Excel de precios (cobre BML/COMEX, oro, plata)
    e inventarios existen pero Cochilco dejó de actualizarlos en dic-2024: no se cargan, para no mostrar cifras viejas como
    actuales. El precio del cobre de FRI sigue siendo el diario del BCCh (F019.PPB.PRE.100.D).
CÓMO
    El enlace del Excel cambia de id cuando Cochilco lo actualiza: se busca por su TÍTULO en la página oficial (enlace_por_titulo)
    y se lee la columna por su encabezado (leer_serie_excel). Si el formato cambia, se informa el error: nunca se rellena.
Origen: versión reducida de fuente_cochilco.py de la rama publicaciones-fri (f27cee2)."""
from __future__ import annotations

import html as _html
import re

FUENTE = "Comisión Chilena del Cobre (Cochilco)"

PAGINAS_EXCEL = {
    "produccion": "https://www.cochilco.cl/web/historico-produccion-de-cobre-y-molibdeno/",
}
# código FRI → (página, título del enlace, columna (encabezado), unidad FRI, factor a la unidad FRI, nombre en series_macro)
SERIES_EXCEL = {
    "COCHILCO.PROD.CU.CHILE.M": ("produccion", "Producción de Cobre Mina por Empresa Mensual", "TOTAL CHILE", "miles_toneladas", 1.0,
                                 "Cochilco: producción chilena de cobre de mina comerciable, mensual (miles de t de cobre fino)"),
}
NOMBRE_PRODUCCION = SERIES_EXCEL["COCHILCO.PROD.CU.CHILE.M"][5]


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
    """[{fecha, valor}] mensual de la columna indicada. Encabezado: la fila que contiene `columna`; fechas en la primera columna.
    Se omiten «N.D.» y vacíos, y los ceros FINALES (meses futuros que la planilla trae como plantilla en cero): solo cuentan
    hasta el último mes con dato positivo."""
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
