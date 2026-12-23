"""Catálogo central de series de FRI (Fase C2). Solo lectura: no descarga, no escribe en la base, no cambia el cron.

NO ES UN SISTEMA PARALELO. Las series y sus identificadores salen de los registros que ya usa el cron:
    - scripts/actualizar_bcch._construir_jobs()   → tabla series_macro (BCCh, FRED, Yahoo-macro, BDE/SIID)
    - fuente_cmf.INDICADORES                      → tabla series_macro, códigos CMF.<indicador>.<institución>
    - scripts/actualizar_acciones.TICKERS_A_DESCARGAR → tabla precios_acciones (Yahoo Finance)
Este módulo solo les AGREGA atributos (propietario, unidades, ajuste estacional, fuente oficial, licencia, consumidores).
Una prueba exige que el catálogo y esos registros coincidan exactamente: si el cron agrega una serie, el catálogo falla
hasta que se describa.

IDENTIFICADORES
    - `id` (interno, estable): el `codigo_serie` que guarda la base (o el ticker en precios_acciones). No se cambia.
    - `codigo_externo`: el código del proveedor (DFF en FRED, F073.TCO.PRE.Z.D en el BCCh, ^TNX en Yahoo). Si el proveedor
      renombra una serie, cambia `codigo_externo` y la historia sigue bajo el mismo `id` (requiere una decisión documentada).
    - `nombre`: el nombre con que la consumen las pantallas (series_macro.nombre).

FECHAS. La base guarda solo la FECHA DE OBSERVACIÓN. No registra fecha de publicación ni de adquisición por observación:
esos campos valen NO_REGISTRADO y no se inventan. El estado de actualización se calcula con frescura.py (fuente única).

VALORES DESCONOCIDOS. Todo atributo sin evidencia vale NO_REGISTRADO; nunca cero ni un supuesto silencioso."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
NO_REGISTRADO = "no registrado"

# --- Unidades normalizadas (vocabulario cerrado: C7 las usa para detectar mezclas) --------------------------------------
UNIDADES = {
    "pct": "porcentaje expresado como número (5,25 = 5,25 %); NO es decimal",
    "pp": "puntos porcentuales de diferencia entre dos tasas (no puntos básicos)",
    "indice": "índice (base indicada en la unidad original)",
    "clp_por_usd": "pesos chilenos por dólar",
    "clp": "pesos chilenos",
    "clp_por_uf": "pesos chilenos por UF",
    "usd_por_lb": "dólares por libra",
    "mm_usd": "millones de dólares",
    "mmm_clp": "miles de millones de pesos",
    "mm_clp": "millones de pesos",
    "miles_uf": "miles de UF",
    "miles_personas": "miles de personas",
    "personas": "número de personas",
    "mmm_usd_encadenados": "miles de millones de USD encadenados (volumen real)",
    "mm_eur_encadenados": "millones de euros encadenados (volumen real)",
    "precio": "precio de cierre en la moneda de cotización del instrumento",
    "nivel_indice_bursatil": "puntos de índice bursátil",
    "usd_por_oz_troy": "dólares por onza troy",
    "toneladas": "toneladas métricas",
    "miles_toneladas": "miles de toneladas métricas",
}

# Claves de la matriz de licencias (C3: docs/FRI/FRI2_FASE_C3_LICENCIAS.md). Aquí solo se asignan; el estado se decide allá.
LICENCIAS = ("bcch", "bcch_siid", "ine_via_bcch", "cmf", "fred_fed_junta", "fred_fed_ny", "fred_fed_chicago", "fred_bls",
             "fred_bea", "fred_dol", "fred_moodys", "fred_ocde", "fred_eurostat", "fred_bce", "fred_boe", "fred_derivada",
             "fred_ice", "yahoo", "damodaran", "cochilco")

# Clase y condición resumida de cada licencia según la auditoría C3 (consulta 2026-12-04). A = respaldada por condiciones
# verificables; B = sujeta a condiciones; C = permiso no confirmado; D = restringida; E = descartada. No es opinión jurídica.
_FRED = " FRED (intermediario) exige permiso del propietario para usos distintos del personal y prohíbe almacenar su contenido."
CONDICIONES = {
    "bcch": ("B", "Reproducción permitida mencionando que la información es propiedad del Banco Central de Chile (términos BDE)."),
    "ine_via_bcch": ("B", "INE: licencia CC BY-SA 4.0 (atribución, aviso de transformaciones y compartir igual); se obtiene vía BCCh."),
    "cmf": ("A", "La CMF autoriza la reproducción mencionando la fuente."),
    "bcch_siid": ("C", "BDE permite reproducir con mención; el portal SIID limita al uso personal y prohíbe distribuir sin "
                       "autorización. Permiso no confirmado para publicación."),
    "fred_fed_junta": ("B", "Dato de origen de dominio público (Reserva Federal)." + _FRED),
    "fred_fed_ny": ("B", "Dato de origen de la Fed de Nueva York (dominio público según FRED)." + _FRED),
    "fred_fed_chicago": ("B", "Uso con cita (Chicago Fed)." + _FRED),
    "fred_ocde": ("B", "Uso con cita en el formato de la OCDE." + _FRED),
    "fred_boe": ("B", "Uso con cita (Bank of England)." + _FRED),
    "fred_bls": ("C", "Agencia federal de EE. UU.; condiciones no verificadas serie por serie." + _FRED),
    "fred_bea": ("C", "Agencia federal de EE. UU.; condiciones no verificadas serie por serie." + _FRED),
    "fred_dol": ("C", "Agencia federal de EE. UU.; condiciones no verificadas serie por serie." + _FRED),
    "fred_eurostat": ("C", "Etiquetas contradictorias en FRED; aviso de copyright de la UE no leído." + _FRED),
    "fred_bce": ("C", "Condiciones no verificadas." + _FRED),
    "fred_derivada": ("C", "Calculada por FRED; condiciones no verificadas." + _FRED),
    "fred_ice": ("B", "ICE Data Indices: reproducción sujeta a su permiso; tratada como autorizada por decisión de la propietaria "
                      "(07-12-2026). FRED entrega solo ~3 años de historia." + _FRED),
    "fred_moodys": ("D", "Moody's prohíbe copiar o reproducir su información sin consentimiento escrito previo."),
    "yahoo": ("D", "Los términos de Yahoo prohíben la descarga automatizada, el uso comercial y la redistribución."),
    "damodaran": ("B", "Uso informal permitido con reconocimiento; sin licencia formal."),
    "cochilco": ("B", "Organismo público chileno; incorporado como fuente oficial de FRI por decisión de la propietaria (08-12-2026). "
                      "No se encontraron términos de reproducción en las páginas leídas: se cita la fuente."),
}


@dataclass(frozen=True)
class Serie:
    id: str
    nombre: str
    codigo_externo: str
    tabla: str                       # series_macro | precios_acciones
    proveedor: str                   # quién se la entrega a FRI
    conector: str                    # función que la descarga
    propietario: str                 # institución dueña del dato
    frecuencia: str
    categoria: str
    geografia: str
    unidad_original: str
    unidad: str                      # clave de UNIDADES
    moneda: str
    ajuste_estacional: str
    convencion: str
    licencia: str                    # clave de LICENCIAS
    url_oficial: str
    metodologia: str = NO_REGISTRADO
    entidad: str = ""                # institución financiera (CMF) o instrumento
    transformaciones: tuple = ()     # transformaciones que FRI aplica (autorizadas por su metodología)
    inicio_historia: str = NO_REGISTRADO
    tipo_dato: str = "observación"   # observación | nocional | precio_observado | precio_de_mercado | estadística_regulatoria
    notas: str = ""
    fecha_publicacion: str = NO_REGISTRADO   # por observación: la base no la guarda
    fecha_adquisicion: str = NO_REGISTRADO   # por observación: la base no la guarda


def _fred_url(i):
    return f"https://fred.stlouisfed.org/series/{i}"


# --- Atributos por serie de series_macro (id → atributos). Lo que no tiene evidencia queda NO_REGISTRADO. ---------------
_BCCH_API = "https://si3.bcentral.cl/SieteRestWS/SieteRestWS.ashx (API del BCCh, con token)"
_M = {  # id: (propietario, categoria, geografia, unidad_original, unidad, moneda, ajuste, convencion, licencia, notas)
    "F073.TCO.PRE.Z.D": ("Banco Central de Chile", "tipo_de_cambio", "Chile", "pesos por dólar", "clp_por_usd", "CLP", "no aplica",
                         "dólar observado del día hábil (publicado por el BCCh)", "bcch", ""),
    "F073.UFF.PRE.Z.D": ("Banco Central de Chile", "indexacion", "Chile", "pesos por UF", "clp_por_uf", "CLP", "no aplica",
                         "valor diario de la UF", "bcch", ""),
    "F022.TPM.TIN.D001.NO.Z.D": ("Banco Central de Chile", "politica_monetaria", "Chile", "porcentaje anual", "pct", "CLP", "no aplica",
                                 "tasa de política monetaria vigente cada día hábil", "bcch", ""),
    "G073.IPC.IND.2023.M": ("Instituto Nacional de Estadísticas (publicada por el BCCh)", "inflacion", "Chile", "índice 2023=100 (empalme)",
                            "indice", "CLP", "no ajustada", "índice empalmado base 2023=100", "ine_via_bcch",
                            "Reemplaza a la base 2018 discontinuada en dic-2023."),
    "G073.IPC.V12.2023.M": ("Instituto Nacional de Estadísticas (publicada por el BCCh)", "inflacion", "Chile", "porcentaje, variación 12 meses",
                            "pct", "CLP", "no ajustada", "variación del índice respecto del mismo mes del año anterior", "ine_via_bcch", ""),
    "F032.IMC.IND.Z.Z.EP18.Z.Z.0.M": ("Banco Central de Chile", "actividad", "Chile", "índice 2018=100 (empalme)", "indice", "CLP",
                                      NO_REGISTRADO, "índice empalmado base 2018=100", "bcch", "Ajuste estacional no verificado en el catálogo del BCCh."),
    "F032.IMC.V12.Z.Z.2018.Z.Z.0.M": ("Banco Central de Chile", "actividad", "Chile", "porcentaje, variación 12 meses", "pct", "CLP",
                                      "no ajustada (variación interanual)", "variación interanual del Imacec", "bcch",
                                      "Verificada contra el comunicado del BCCh (jul-2026: −1,49 % vs −1,5 % publicado)."),
    "F019.PPB.PRE.100.D": ("Banco Central de Chile (dato de origen: mercado internacional del cobre; origen exacto no registrado)", "materias_primas",
                           "Global", "dólares por libra", "usd_por_lb", "USD", "no aplica", "precio diario del cobre", "bcch",
                           "La unidad se verificó comparando con LME y COMEX (la etiqueta antigua decía oz troy)."),
    "F022.SPC.TPR.D090.NO.Z.D": ("Banco Central de Chile", "tasas", "Chile", "porcentaje anual", "pct", "CLP", "no aplica",
                                 "tasa swap promedio cámara a 90 días", "bcch", ""),
    "F022.PDBC.TIN.D014.NO.Z.D": ("Banco Central de Chile", "tasas", "Chile", "porcentaje anual", "pct", "CLP", "no aplica",
                                  "tasa de los pagarés descontables del BCCh a 14 días", "bcch", ""),
    "F022.BCLP.TIS.AN10.NO.Z.D": ("Banco Central de Chile", "tasas", "Chile", "porcentaje anual", "pct", "CLP", "no aplica",
                                  "tasa de mercado secundario del BCP a 10 años", "bcch", ""),
    "F022.BUF.TIS.AN10.UF.Z.D": ("Banco Central de Chile", "tasas", "Chile", "porcentaje anual sobre UF (tasa real)", "pct", "UF", "no aplica",
                                 "tasa de mercado secundario del BCU a 10 años", "bcch", "El BCP−BCU se mide en puntos porcentuales (decisión vigente)."),
    "F022.BCLP.TIS.AN02.NO.Z.D": ("Banco Central de Chile", "tasas", "Chile", "porcentaje anual", "pct", "CLP", "no aplica",
                                  "tasa de mercado secundario del BCP a 2 años", "bcch", "Transa poco: días sin dato."),
    "F022.BCLP.TIS.AN05.NO.Z.D": ("Banco Central de Chile", "tasas", "Chile", "porcentaje anual", "pct", "CLP", "no aplica",
                                  "tasa de mercado secundario del BCP a 5 años", "bcch", ""),
    "F022.BUF.TIS.AN05.UF.Z.D": ("Banco Central de Chile", "tasas", "Chile", "porcentaje anual sobre UF (tasa real)", "pct", "UF", "no aplica",
                                 "tasa de mercado secundario del BCU a 5 años", "bcch", ""),
    "F022.BUF.TIS.AN30.UF.Z.D": ("Banco Central de Chile", "tasas", "Chile", "porcentaje anual sobre UF (tasa real)", "pct", "UF", "no aplica",
                                 "tasa de mercado secundario del BCU a 30 años", "bcch", ""),
    "F049.DES.TAS.INE.10.M": ("Instituto Nacional de Estadísticas (publicada por el BCCh)", "empleo", "Chile", "porcentaje", "pct", "no aplica",
                              "desestacionalizada", "trimestre móvil fechado con su último mes", "ine_via_bcch", ""),
    "F049.DES.TAS.INE9.10.M": ("Instituto Nacional de Estadísticas (publicada por el BCCh)", "empleo", "Chile", "porcentaje", "pct", "no aplica",
                               "no ajustada", "trimestre móvil fechado con su último mes", "ine_via_bcch",
                               "Es la cifra del Boletín ENE (verificada con el N.° 334)."),
    "YF.^TNX": ("Cboe (índice de rendimiento); dato entregado por Yahoo Finance", "tasas", "EE. UU.", "porcentaje anual", "pct", "USD", "no aplica",
                "rendimiento del Tesoro a 10 años (índice Cboe)", "yahoo", "Solo con autorización de Yahoo (politica_fuentes)."),
    "YF.2YY=F": ("CME Group (futuro de rendimiento); dato entregado por Yahoo Finance", "tasas", "EE. UU.", "porcentaje anual", "pct", "USD",
                 "no aplica", "proxy del Tesoro a 2 años vía futuro 2YY=F", "yahoo", "Proxy, no es la tasa H.15."),
    "FRED.DFF": ("Federal Reserve Bank of New York", "politica_monetaria", "EE. UU.", "porcentaje anual", "pct", "USD", "no aplica",
                 "Effective Federal Funds Rate diaria", "fred_fed_ny", ""),
    "FRED.DGS1": ("Board of Governors of the Federal Reserve System (H.15)", "tasas", "EE. UU.", "porcentaje anual", "pct", "USD", "no aplica",
                  "Treasury constant maturity a 1 año", "fred_fed_junta", ""),
    "FRED.UNRATE": ("U.S. Bureau of Labor Statistics", "empleo", "EE. UU.", "porcentaje", "pct", "no aplica", "desestacionalizada",
                    "tasa de desempleo mensual", "fred_bls", ""),
    "FRED.ICSA": ("U.S. Employment and Training Administration (Department of Labor)", "empleo", "EE. UU.", "número de solicitudes",
                  "personas", "no aplica", "desestacionalizada", "semana terminada el sábado", "fred_dol", ""),
    "FRED.BAA10Y": ("Moody's (rendimiento Baa) y Board of Governors (Tesoro 10 años); diferencia calculada por FRED", "credito", "EE. UU.",
                    "puntos porcentuales", "pp", "USD", "no aplica", "rendimiento Baa menos Tesoro a 10 años", "fred_moodys",
                    "Licencia a auditar (C3): componente con derechos de Moody's."),
    "FRED.NFCI": ("Federal Reserve Bank of Chicago", "condiciones_financieras", "EE. UU.", "índice (desviaciones estándar, 0 = promedio)",
                  "indice", "no aplica", "no aplica", "semana terminada el viernes", "fred_fed_chicago", ""),
    "FRED.ECBDFR": ("European Central Bank", "politica_monetaria", "Zona euro", "porcentaje anual", "pct", "EUR", "no aplica",
                    "tasa de la facilidad de depósito", "fred_bce", ""),
    "FRED.IUDSOIA": ("Bank of England", "tasas", "Reino Unido", "porcentaje anual", "pct", "GBP", "no aplica", "SONIA overnight", "fred_boe", ""),
    "FRED.IRSTCI01JPM156N": ("OCDE", "tasas", "Japón", "porcentaje anual", "pct", "JPY", "no ajustada", "tasa interbancaria de corto plazo, mensual",
                             "fred_ocde", "Llega con ~1 mes de rezago."),
    "FRED.IRSTCI01MXM156N": ("OCDE", "tasas", "México", "porcentaje anual", "pct", "MXN", "no ajustada", "tasa interbancaria de corto plazo, mensual",
                             "fred_ocde", ""),
    "FRED.IRSTCI01BRM156N": ("OCDE", "tasas", "Brasil", "porcentaje anual", "pct", "BRL", "no ajustada", "tasa interbancaria de corto plazo, mensual",
                             "fred_ocde", ""),
    "FRED.GDPC1": ("U.S. Bureau of Economic Analysis", "actividad", "EE. UU.", "miles de millones de USD encadenados de 2017, tasa anual",
                   "mmm_usd_encadenados", "USD", "desestacionalizada, anualizada", "trimestral", "fred_bea", ""),
    "FRED.INDPRO": ("Board of Governors of the Federal Reserve System", "actividad", "EE. UU.", "índice 2017=100", "indice", "no aplica",
                    "desestacionalizada", "mensual", "fred_fed_junta", ""),
    "FRED.CPIAUCSL": ("U.S. Bureau of Labor Statistics", "inflacion", "EE. UU.", "índice 1982-84=100", "indice", "USD", "desestacionalizada",
                      "mensual", "fred_bls", ""),
    "FRED.PCEPILFE": ("U.S. Bureau of Economic Analysis", "inflacion", "EE. UU.", "índice 2017=100", "indice", "USD", "desestacionalizada",
                      "mensual", "fred_bea", ""),
    "FRED.PAYEMS": ("U.S. Bureau of Labor Statistics", "empleo", "EE. UU.", "miles de personas", "miles_personas", "no aplica",
                    "desestacionalizada", "mensual", "fred_bls", ""),
    "FRED.SOFR": ("Federal Reserve Bank of New York", "tasas", "EE. UU.", "porcentaje anual", "pct", "USD", "no aplica", "diaria", "fred_fed_ny", ""),
    "FRED.DFII10": ("Board of Governors of the Federal Reserve System (H.15)", "tasas", "EE. UU.", "porcentaje anual (real)", "pct", "USD",
                    "no aplica", "TIPS a 10 años", "fred_fed_junta", ""),
    "FRED.T10YIE": ("Calculada por FRED a partir de series del Board of Governors", "inflacion", "EE. UU.", "porcentaje", "pct", "USD",
                    "no aplica", "Tesoro nominal 10 años menos TIPS 10 años", "fred_derivada", ""),
    "FRED.DTWEXBGS": ("Board of Governors of the Federal Reserve System (H.10)", "tipo_de_cambio", "EE. UU.", "índice ene-2006=100",
                      "indice", "USD", "no ajustada", "índice nominal amplio del dólar", "fred_fed_junta", ""),
    "FRED.CP0000EZ19M086NEST": ("Eurostat", "inflacion", "Zona euro", "índice 2025=100", "indice", "EUR", "no ajustada", "HICP mensual",
                                "fred_eurostat", ""),
    "FRED.CLVMNACSCAB1GQEA19": ("Eurostat", "actividad", "Zona euro", "millones de euros encadenados de 2010", "mm_eur_encadenados", "EUR",
                                "ajustada por estacionalidad y calendario", "trimestral", "fred_eurostat", ""),
    "FRED.IRLTLT01EZM156N": ("OCDE", "tasas", "Zona euro", "porcentaje anual", "pct", "EUR", "no ajustada", "bono soberano a 10 años, mensual",
                             "fred_ocde", ""),
    "FRED.IRLTLT01JPM156N": ("OCDE", "tasas", "Japón", "porcentaje anual", "pct", "JPY", "no ajustada", "bono soberano a 10 años, mensual",
                             "fred_ocde", ""),
    "FRED.LRUNTTTTJPM156S": ("OCDE", "empleo", "Japón", "porcentaje", "pct", "no aplica", "desestacionalizada", "mensual", "fred_ocde", ""),
    "FRED.IRSTCI01CNM156N": ("OCDE", "tasas", "China", "porcentaje anual", "pct", "CNY", "no ajustada", "tasa interbancaria de corto plazo, mensual",
                             "fred_ocde", "Sin datos desde jun-2025. La tasa a 3 meses (FRED.IR3TIB01CNM156N) es OTRA serie: no la continúa."),
    "FRED.IR3TIB01CNM156N": ("OCDE", "tasas", "China", "porcentaje anual", "pct", "CNY", "no ajustada", "tasa interbancaria a 3 meses, mensual",
                             "fred_ocde", "Serie distinta de la interbancaria inmediata (IRSTCI01CNM156N): no se empalman."),
    "FRED.BAMLC0A0CM": ("ICE Data Indices (ICE BofA US Corporate Index)", "credito", "EE. UU.", "puntos porcentuales", "pp", "USD", "no aplica",
                        "spread ajustado por opciones sobre la curva del Tesoro, grado de inversión", "fred_ice",
                        "OAS: no es el spread Baa − Tesoro 10 años (BAA10Y) y no se empalma con él. Historia en FRED desde dic-2023."),
    "FRED.BAMLH0A0HYM2": ("ICE Data Indices (ICE BofA US High Yield Index)", "credito", "EE. UU.", "puntos porcentuales", "pp", "USD", "no aplica",
                          "spread ajustado por opciones sobre la curva del Tesoro, alto rendimiento", "fred_ice",
                          "OAS: no es el spread Baa − Tesoro 10 años (BAA10Y) y no se empalma con él. Historia en FRED desde dic-2023."),
}
for _p in ("1MO", "3MO", "6MO", "2", "3", "5", "7", "10", "20", "30"):
    _M[f"FRED.DGS{_p}"] = ("Board of Governors of the Federal Reserve System (H.15)", "tasas", "EE. UU.", "porcentaje anual", "pct", "USD",
                          "no aplica", "Treasury constant maturity", "fred_fed_junta", "")

# Expectativas EEE/EOF del BCCh (fuente única: expectativas.py)
import expectativas as _expectativas  # noqa: E402
_M.update(_expectativas.para_catalogo())

# Transformaciones que FRI aplica a series concretas (para C6/C7; las que no figuran se muestran tal cual)
_TRANSFORMACIONES = {
    "F022.BCLP.TIS.AN10.NO.Z.D": ("BCP − BCU al mismo plazo, en puntos porcentuales (diferencial_bcp_bcu.py)",),
    "F022.BUF.TIS.AN10.UF.Z.D": ("BCP − BCU al mismo plazo, en puntos porcentuales (diferencial_bcp_bcu.py)",),
    "F022.BCLP.TIS.AN05.NO.Z.D": ("BCP − BCU al mismo plazo, en puntos porcentuales",),
    "F022.BUF.TIS.AN05.UF.Z.D": ("BCP − BCU al mismo plazo, en puntos porcentuales",),
    "FRED.CPIAUCSL": ("variación a 12 meses (calculada por FRI)",),
    "FRED.PCEPILFE": ("variación a 12 meses (calculada por FRI)",),
    "FRED.CP0000EZ19M086NEST": ("variación a 12 meses (calculada por FRI)",),
    "FRED.GDPC1": ("variación anual (calculada por FRI)",),
    "FRED.CLVMNACSCAB1GQEA19": ("variación anual (calculada por FRI)",),
    "FRED.INDPRO": ("variación a 12 meses (calculada por FRI)",),
}


def _jobs() -> list[dict]:
    """Registro del cron, sin depender de la autorización de Yahoo para listar (el catálogo describe, no descarga)."""
    for p in (str(RAIZ), str(RAIZ / "scripts")):
        if p not in sys.path:
            sys.path.append(p)
    import actualizar_bcch as a
    jobs = a._construir_jobs()
    # Las dos series de Yahoo solo entran a la lista cuando Yahoo está autorizado; el catálogo las describe igual
    # (con las mismas constantes del cron), marcadas con su licencia «yahoo».
    presentes = {j["codigo"] for j in jobs}
    for codigo, nombre, ident in ((a.CODIGO_UST10, a.NOMBRE_UST10, "^TNX"), (a.CODIGO_UST2, a.NOMBRE_UST2, "2YY=F")):
        if codigo not in presentes:
            jobs.append({"codigo": codigo, "nombre": nombre, "frecuencia": "diaria", "kind": "yf", "ident": ident,
                         "first_date_completo": NO_REGISTRADO})
    return jobs


_PROVEEDOR = {"bcch": ("API del BCCh", "actualizar_bcch.descargar_serie"), "fred": ("FRED (API oficial con FRED_API_KEY; sin clave, CSV público)", "actualizar_bcch.descargar_serie_fred"),
              "yf": ("Yahoo Finance", "actualizar_bcch.descargar_serie_yfinance")}


def _desde_job(j: dict) -> Serie:
    import fuente_bde as bde
    proveedor, conector = _PROVEEDOR[j["kind"]]
    der = bde.POR_CODIGO.get(j["codigo"])
    if der:
        unidad = {"millones de USD": "mm_usd", "miles de millones de CLP": "mmm_clp", "miles de UF": "miles_uf", "CLP por UF": "clp_por_uf"}[der["unidad"]]
        return Serie(j["codigo"], j["nombre"], j["ident"], "series_macro", proveedor, conector,
                     "Banco Central de Chile (SIID-TR, información reportada por bancos y otros sectores)", der["frecuencia"], "derivados",
                     "Chile", der["unidad"], unidad, {"mm_usd": "USD", "mmm_clp": "CLP", "miles_uf": "UF", "clp_por_uf": "CLP"}[unidad],
                     "no aplica", f"{der['grupo']}; valor a fin de período", "bcch_siid", bde.BASE + der["cuadro"],
                     metodologia="Cuadros CAP_DERYSPOT del BCCh (metodología del SIID-TR no revisada en C2)",
                     tipo_dato=der["tipo"], inicio_historia=j["first_date_completo"],
                     notas="Montos nocionales: tamaño y composición del mercado, no precios." if der["tipo"] == "nocional" else
                           "Precio observado promedio de operaciones interbancarias; no es una curva de valorización.")
    if j["codigo"] not in _M:
        raise KeyError(f"serie sin describir en catalogo_series: {j['codigo']} ({j['nombre']})")
    prop, cat, geo, u0, u, mon, aj, conv, lic, notas = _M[j["codigo"]]
    url = _fred_url(j["ident"]) if j["kind"] == "fred" else (f"https://finance.yahoo.com/quote/{j['ident']}" if j["kind"] == "yf" else _BCCH_API)
    return Serie(j["codigo"], j["nombre"], j["ident"], "series_macro", proveedor, conector, prop, j["frecuencia"], cat, geo, u0, u, mon, aj,
                 conv, lic, url, transformaciones=_TRANSFORMACIONES.get(j["codigo"], ()), inicio_historia=j["first_date_completo"], notas=notas)


def _cmf() -> list[Serie]:
    """Un registro por INDICADOR. La institución es una dimensión dinámica (los bancos cambian): el código final es
    CMF.<indicador>.<slug de la institución> y la entidad se informa al leer la base."""
    import fuente_cmf as cmf
    salida = []
    for tipo, lista in cmf.INDICADORES.items():
        for clave, hoja, encabezado, rotulo, unidad in lista:
            salida.append(Serie(f"CMF.{clave}.*", f"CMF · {rotulo} · <institución>", f"hoja «{hoja}», columna «{' » o « '.join(encabezado) if isinstance(encabezado, tuple) else encabezado}»", "series_macro",
                                "CMF (reportes mensuales públicos, xlsx)", "actualizar_cmf.obtener", "Comisión para el Mercado Financiero",
                                "mensual", "banca", "Chile", unidad, "mm_clp" if unidad == "MM$" else "pct", "CLP" if unidad == "MM$" else "no aplica",
                                "no aplica", "fin de mes del reporte; flujos acumulados en el año" if "acumulad" in rotulo else "fin de mes del reporte",
                                "cmf", cmf.BASE + "w4-propertyname-733.html", metodologia=f"Reporte {'de Información Financiera' if tipo == 'financiero' else 'de Adecuación de Capital'} de la CMF",
                                entidad="por institución (dinámica) y «Sistema Bancario»", tipo_dato="estadística_regulatoria"))
    return salida


def _cochilco() -> list[Serie]:
    """Series mensuales de los históricos en Excel de Cochilco (fuente_cochilco.SERIES_EXCEL). Complementan al BCCh: el cobre
    diario de FRI sigue siendo F019.PPB.PRE.100.D; aquí se agrega la historia larga mensual (desde 1960), COMEX, oro, plata,
    inventarios y producción chilena."""
    import fuente_cochilco as fc
    salida = []
    for codigo, (pagina, titulo, columna, unidad, factor, nombre) in fc.SERIES_EXCEL.items():
        u0 = {"usd_por_lb": "centavos de dólar por libra", "usd_por_oz_troy": "dólares por onza troy", "toneladas": "toneladas métricas",
              "miles_toneladas": "miles de toneladas métricas de cobre fino"}[unidad]
        salida.append(Serie(codigo, nombre, f"Excel «{titulo}», columna «{columna}»", "series_macro", "Cochilco (Excel público)",
                            "actualizar_cochilco.actualizar", "Comisión Chilena del Cobre (Cochilco)", "mensual",
                            "produccion" if "PROD" in codigo or "INV" in codigo else "materias_primas", "Chile" if "PROD" in codigo else "Global",
                            u0, unidad, "USD" if "usd" in unidad else "no aplica", "no aplica",
                            "promedio mensual" if "usd" in unidad else "fin de mes" if "INV" in codigo else "total del mes", "cochilco",
                            fc.PAGINAS_EXCEL[pagina], transformaciones=("centavos → dólares (÷ 100)",) if factor != 1 else (),
                            notas="Archivo histórico; su continuidad depende de que Cochilco lo actualice (los de precios e inventarios llegan a dic-2024)."))
    return salida


def _moneda_ticker(t: str) -> tuple[str, str]:
    """Moneda de cotización por regla explícita sobre el ticker (no verificada instrumento por instrumento)."""
    if t.endswith(".SN"):
        return "CLP", "regla: sufijo .SN = Bolsa de Santiago"
    if t.endswith("=X"):
        return "cotización de un par de monedas", "regla: sufijo =X = par de divisas"
    if t.endswith("=F"):
        return "USD (contrato de futuro)", "regla: sufijo =F = futuro; unidad del contrato no registrada"
    if t.startswith("^"):
        return "puntos de índice", "regla: prefijo ^ = índice"
    return "USD", "regla: sin sufijo = bolsa de EE. UU."


def _precios() -> list[Serie]:
    for p in (str(RAIZ), str(RAIZ / "scripts")):
        if p not in sys.path:
            sys.path.append(p)
    import actualizar_acciones as aa
    salida = []
    for t in aa.TICKERS_A_DESCARGAR:
        moneda, regla = _moneda_ticker(t)
        salida.append(Serie(t, t, t, "precios_acciones", "Yahoo Finance", "actualizar_acciones.descargar_ticker",
                            "bolsa o administrador del instrumento; dato entregado por Yahoo Finance", "diaria", "precios", NO_REGISTRADO,
                            "precio de cierre", "nivel_indice_bursatil" if t.startswith("^") else "precio", moneda, "no aplica",
                            "cierre diario (ajuste por dividendos según Yahoo, no verificado)", "yahoo", f"https://finance.yahoo.com/quote/{t}",
                            entidad=t, tipo_dato="precio_de_mercado", notas=regla))
    return salida


def _cochilco() -> list[Serie]:
    """Producción chilena de cobre de mina de Cochilco (fuente_cochilco.SERIES_EXCEL), mensual desde 2014. No reemplaza al BCCh."""
    import fuente_cochilco as fc
    salida = []
    for codigo, (pagina, titulo, columna, unidad, factor, nombre) in fc.SERIES_EXCEL.items():
        salida.append(Serie(codigo, nombre, f"Excel «{titulo}», columna «{columna}»", "series_macro", "Cochilco (Excel público)",
                            "actualizar_cochilco.actualizar", fc.FUENTE, "mensual", "produccion", "Chile",
                            "miles de toneladas métricas de cobre fino", unidad, "no aplica", "no aplica", "total del mes", "cochilco",
                            fc.PAGINAS_EXCEL[pagina],
                            notas="Archivo histórico mensual; su continuidad depende de que Cochilco lo actualice (al 10-12-2026 llega a sep-2026)."))
    return salida


@lru_cache(maxsize=1)
def catalogo() -> tuple[Serie, ...]:
    return tuple([_desde_job(j) for j in _jobs()] + _cmf() + _precios() + _cochilco())


def por_id(i: str) -> Serie | None:
    return next((s for s in catalogo() if s.id == i), None)


def por_nombre(nombre: str) -> Serie | None:
    return next((s for s in catalogo() if s.nombre == nombre), None)


@lru_cache(maxsize=1)
def _fuentes_de_codigo() -> dict[str, str]:
    excluir = {"tests", "vendor", ".venv", "venv", "__pycache__", "docs"}
    textos = {}
    for p in RAIZ.rglob("*.py"):
        if excluir & set(p.relative_to(RAIZ).parts) or p.name == "catalogo_series.py":
            continue
        try:
            textos[p.relative_to(RAIZ).as_posix()] = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
    return textos


def consumidores(s: Serie) -> tuple[str, ...]:
    """Módulos que nombran la serie (por su nombre exacto, su id o su código externo). Se calcula, no se escribe a mano.
    Limitación: un consumidor que arma el nombre dinámicamente (p. ej. f-strings) no se detecta."""
    claves = {s.nombre, s.id} | ({s.codigo_externo} if len(s.codigo_externo) > 4 else set())
    claves = {c for c in claves if "*" not in c and "<" not in c}
    return tuple(sorted(m for m, t in _fuentes_de_codigo().items() if any(f'"{c}"' in t or f"'{c}'" in t for c in claves)))


def estado(s: Serie, observaciones, referencia=None):
    """Estado de actualización con frescura.py (fuente única). `observaciones`: Serie de pandas indexada por fecha."""
    import frescura
    perfil = frescura.PERFILES_DE_SERIE.get(s.nombre) or (frescura.perfil_de_instrumento(s.id) if s.tabla == "precios_acciones" else
                                                          frescura.Perfil(s.frecuencia if s.frecuencia in ("diaria", "semanal", "mensual", "trimestral") else "mensual",
                                                                          proveedor=s.proveedor, nota="perfil genérico del catálogo: publicación no verificada"))
    return frescura.evaluar(observaciones, perfil, referencia)
