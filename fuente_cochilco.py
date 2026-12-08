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
