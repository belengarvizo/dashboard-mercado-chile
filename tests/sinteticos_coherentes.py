"""Datos SINTÉTICOS financieramente coherentes para la base PostgreSQL LOCAL de pruebas (FRI 2.0, Fase G). Nunca para la interfaz.

POR QUÉ. Las pruebas de integración verifican relaciones que el mercado real cumple (la triangulación de monedas, que un ETF
replique su índice, que la duración de un ETF de bonos sea la que su precio revela frente a las tasas…). Valores aleatorios
independientes no las cumplen, y las pruebas fallaban por los DATOS, no por el código. Aquí cada serie sale de un modelo
financiero explícito, con parámetros con sentido económico; las pruebas siguen calculando sus propios resultados esperados.
`tests/test_sinteticos_coherentes.py` comprueba de forma independiente que el generador cumple esas propiedades.

MODELO (diario hábil; semilla fija)
    Acciones:   r = β·m + ε (m: factor de mercado de EE. UU.; Chile con su factor propio en pesos, correlacionado con m).
                ECH (ETF de Chile, en USD) replica ese factor llevado a dólares (factor − Δlog USD/CLP), con un error de
                seguimiento pequeño: en pesos vuelve a ser el mercado chileno, que es como lo usa el CAPM local.
                SPY, DIA y QQQ replican ^GSPC, ^DJI e ^IXIC con un error de seguimiento pequeño.
    Tasas:      curva del Tesoro = curva base + nivel (OU) + pendiente (OU) × carga por plazo. Tasas de política por escalones en
                fechas de reunión (constantes entre reuniones); las cortas del Tesoro siguen a la de política.
    Bonos ETF:  r = −D·Δy(plazo de referencia) + y/252 (devengo) + crédito·m + ε. D = duración aproximada real de cada ETF.
    Monedas:    pares contra el dólar con correlaciones razonables; los cruces SE DERIVAN de ellos (triangulación exacta).
                El dólar observado del BCCh es el USD/CLP del día hábil anterior (su convención de fecha).
    Cobre:      BCCh en USD/lb; el futuro COMEX = BCCh × (1 + prima). La prima es chica y se dispara en julio de 2025 (el
                episodio del arancel de EE. UU. al cobre, un hecho real) y se normaliza a fin de ese mes.
NO es un pronóstico ni un dato real: toda fila se marca como sintética en su base (fri_test)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

SEMILLA = 20261207
INICIO = "2019-01-02"
DURACIONES = {"SHY": 1.9, "IEI": 4.4, "IEF": 7.2, "TLT": 16.5, "AGG": 6.1, "VCSH": 2.6, "LQD": 8.3, "HYG": 3.1, "EMB": 6.9, "TIP": 6.6}
CREDITO = {"AGG": (0.02, 0.0007), "VCSH": (0.05, 0.0012), "LQD": (0.10, 0.0018), "HYG": (0.30, 0.0030), "EMB": (0.25, 0.0040),
           "TIP": (0.00, 0.0020), "SHY": (0.0, 0.0002), "IEI": (0.0, 0.0003), "IEF": (0.0, 0.0004), "TLT": (0.0, 0.0008)}   # (β acciones, ε)
CURVA_BASE = {"1 mes": 4.20, "3 meses": 4.25, "6 meses": 4.20, "1 año": 4.10, "2 años": 3.90, "3 años": 3.85, "5 años": 3.90,
              "7 años": 4.00, "10 años": 4.15, "20 años": 4.50, "30 años": 4.60}
AÑOS = {"1 mes": 1 / 12, "3 meses": 0.25, "6 meses": 0.5, "1 año": 1, "2 años": 2, "3 años": 3, "5 años": 5, "7 años": 7, "10 años": 10,
        "20 años": 20, "30 años": 30}
REPLICAS = {"SPY": ("^GSPC", 10.0), "DIA": ("^DJI", 100.0), "QQQ": ("^IXIC", 40.0)}
JULIO_2025 = (pd.Timestamp("2025-07-08"), pd.Timestamp("2025-07-31"))


def fechas(fin=None) -> pd.DatetimeIndex:
    fin = pd.Timestamp(fin) if fin is not None else pd.Timestamp.today().normalize() - pd.offsets.BDay(1)
    return pd.bdate_range(INICIO, fin)


def _ou(rng, n, sd, kappa, x0=0.0):
    x = np.empty(n)
    x[0] = x0
    e = rng.normal(0, sd, n)
    for t in range(1, n):
        x[t] = x[t - 1] * (1 - kappa) + e[t]
    return x


def _escalones(rng, d: pd.DatetimeIndex, nivel0: float, guia: np.ndarray, reuniones_por_año=8, paso=0.25, piso=0.0):
    """Tasa de política constante entre reuniones; en cada reunión se mueve 25 pb hacia `guia` si la distancia es > 20 pb."""
    tasa, actual = np.empty(len(d)), nivel0
    cada = max(1, int(252 / reuniones_por_año))
    for i in range(len(d)):
        if i % cada == 0 and i:
            brecha = guia[i] - actual
            if abs(brecha) > 0.20:
                actual = max(piso, actual + math.copysign(paso, brecha))
        tasa[i] = actual
    return tasa


def generar(fin=None) -> tuple[pd.DataFrame, dict[str, pd.Series]]:
    """(precios: ticker, fecha, precio_cierre, volumen) y {serie macro: pd.Series}. Las claves macro son las del catálogo."""
    rng = np.random.default_rng(SEMILLA)
    d = fechas(fin)
    n = len(d)
    m = rng.normal(0.0004, 0.011, n)                                         # factor de mercado (EE. UU.)
    chile = 0.45 * m + rng.normal(0.0002, 0.009, n)
    # --- tasas -------------------------------------------------------------------------------------------------------------
    nivel, pendiente = _ou(rng, n, 0.055, 0.003), _ou(rng, n, 0.030, 0.004)
    curva = {p: CURVA_BASE[p] + nivel + pendiente * (math.exp(-AÑOS[p] / 2.0) - 0.4) for p in CURVA_BASE}
    curva = {p: np.maximum(v, 0.05) for p, v in curva.items()}
    fed = _escalones(rng, d, 2.375, curva["3 meses"] + 0.05)
    for p in ("1 mes", "3 meses"):                                            # las cortas siguen a la política (sin escalones)
        curva[p] = np.maximum(fed + rng.normal(0, 0.02, n) + (0.05 if p == "3 meses" else 0.0), 0.01)
    macro = {f"tesoro {p}": pd.Series(v, index=d) for p, v in curva.items()}
    macro["fed"] = pd.Series(fed, index=d)
    macro["tpm"] = pd.Series(_escalones(rng, d, 2.75, 4.5 + 2.0 * np.sin(np.linspace(0, 6, n)), 8), index=d)
    macro["ecb"] = pd.Series(_escalones(rng, d, -0.5, 1.5 + 2.0 * np.sin(np.linspace(-1, 4, n)), 8, piso=-0.5), index=d)
    macro["sonia"] = pd.Series(_escalones(rng, d, 0.70, 2.5 + 2.5 * np.sin(np.linspace(-1, 4, n)), 8) + 0.0, index=d)
    meses = pd.date_range(d[0], d[-1], freq="MS")
    macro["japon"] = pd.Series(np.where(meses < "2024-04-01", -0.03, 0.25), index=meses)
    macro["mexico"] = pd.Series(_escalones(rng, meses, 8.25, np.full(len(meses), 9.5), 12), index=meses)
    macro["brasil"] = pd.Series(_escalones(rng, meses, 6.5, 10 + 3 * np.sin(np.linspace(0, 5, len(meses))), 12), index=meses)
    macro["baa10y"] = pd.Series(np.maximum(1.7 + _ou(rng, n, 0.02, 0.01) - 40 * np.convolve(m, np.ones(20) / 20, "same"), 0.8), index=d)
    macro["tips10"] = pd.Series(curva["10 años"] - 2.3 + rng.normal(0, 0.01, n), index=d)
    # --- precios -------------------------------------------------------------------------------------------------------------
    precios: dict[str, np.ndarray] = {}

    def camino(r, p0):
        return p0 * np.exp(np.cumsum(r))
    precios["^GSPC"] = camino(m, 2500)
    precios["^DJI"] = camino(0.95 * m + rng.normal(0, 0.002, n), 23000)
    precios["^IXIC"] = camino(1.2 * m + rng.normal(0, 0.003, n), 7000)
    for etf, (indice, divisor) in REPLICAS.items():
        precios[etf] = precios[indice] / divisor * np.exp(np.cumsum(rng.normal(0, 0.0002, n)))
    vix = np.empty(n)
    vix[0] = 18.0
    for t in range(1, n):
        vix[t] = max(9.0, vix[t - 1] + 0.03 * (18 - vix[t - 1]) - 120 * m[t] + rng.normal(0, 0.3))
    precios["^VIX"] = vix
    for t, D in DURACIONES.items():
        beta, eps = CREDITO[t]
        plazo = {"SHY": "2 años", "IEI": "5 años", "IEF": "7 años", "TLT": "20 años", "AGG": "7 años", "VCSH": "3 años", "LQD": "10 años",
                 "HYG": "5 años", "EMB": "10 años", "TIP": "5 años"}[t]
        y = curva[plazo]
        dy = np.diff(y, prepend=y[0]) / 100
        precios[t] = camino(-D * dy + y / 100 / 252 + beta * m + rng.normal(0, eps, n), 100)
    # monedas (convención Yahoo: X/Y = unidades de Y por 1 X)
    e = rng.multivariate_normal(np.zeros(4), np.array([[1, .6, .3, .5], [.6, 1, .3, .4], [.3, .3, 1, .2], [.5, .4, .2, 1]]) * 0.005**2, n)
    eurusd, gbpusd, usdjpy_inv, audusd = (camino(e[:, i], p0) for i, p0 in enumerate((1.14, 1.27, 1 / 110.0, 0.70)))
    usdjpy = 1 / usdjpy_inv
    cobre_r = 0.6 * m + rng.normal(0, 0.012, n)
    precios.update({"EURUSD=X": eurusd, "GBPUSD=X": gbpusd, "USDJPY=X": usdjpy, "AUDUSD=X": audusd,
                    "NZDUSD=X": audusd * camino(rng.normal(0, 0.003, n), 0.94), "USDCAD=X": camino(-0.5 * e[:, 3] + rng.normal(0, 0.003, n), 1.33),
                    "USDCHF=X": camino(-0.8 * e[:, 0] + rng.normal(0, 0.003, n), 0.99),
                    "USDCLP=X": camino(-0.35 * cobre_r - 0.2 * chile + rng.normal(0, 0.006, n), 680.0),
                    "USDBRL=X": camino(rng.normal(0, 0.009, n), 3.8), "USDMXN=X": camino(rng.normal(0, 0.008, n), 19.5)})
    r_clp = np.diff(np.log(precios["USDCLP=X"]), prepend=np.log(precios["USDCLP=X"][0]))
    precios["^IPSA"] = camino(chile, 5000.0)                                       # factor de Chile en CLP (referencia)
    precios["ECH"] = camino(chile - r_clp + rng.normal(0, 0.002, n), 25.0)         # el mismo mercado, en USD
    precios["EURGBP=X"] = eurusd / gbpusd                                         # triangulación EXACTA
    precios["EURJPY=X"] = eurusd * usdjpy
    precios["GBPJPY=X"] = gbpusd * usdjpy
    precios["DX-Y.NYB"] = 50.14348112 * eurusd ** -0.576 * usdjpy ** 0.136 * gbpusd ** -0.119 * precios["USDCAD=X"] ** 0.091 * precios["USDCHF=X"] ** 0.036
    # materias primas
    # USD/lb: los mismos retornos diarios (correlacionados con el mercado y el dólar) alrededor de una tendencia realista
    # (≈ 2,7 en 2019 → ≈ 5 en 2026); sin ella, el paseo aleatorio podía terminar en niveles irreales (≈ 1 USD/lb).
    x = np.cumsum(cobre_r * 0.5)
    t = np.arange(n)
    x = x - np.polyval(np.polyfit(t, x, 1), t)
    cobre = np.exp(np.linspace(math.log(2.7), math.log(5.0), n) + x)
    prima = 0.012 + _ou(rng, n, 0.002, 0.05)
    episodio = (d >= JULIO_2025[0]) & (d <= JULIO_2025[1])
    prima[episodio] += 0.22
    precios["HG=F"] = cobre * (1 + prima)
    macro["cobre"] = pd.Series(cobre, index=d)
    macro["dolar"] = pd.Series(precios["USDCLP=X"], index=d).shift(1).dropna()          # el BCCh publica el del día anterior
    for t, p0, sd in (("CL=F", 55, 0.022), ("NG=F", 2.9, 0.035), ("GC=F", 1290, 0.009), ("SI=F", 15.5, 0.016), ("ZC=F", 375, 0.014),
                      ("ZW=F", 500, 0.017), ("ZS=F", 900, 0.012), ("KC=F", 100, 0.02)):
        precios[t] = camino(rng.normal(0, sd, n), p0)
    return pd.DataFrame({"fecha": d}), precios, macro


def acciones(tickers: list[str], d: pd.DatetimeIndex, m_us: np.ndarray, m_cl: np.ndarray, rng
             ) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    """(precios, betas verdaderas) del resto de los tickers con un factor: .SN con el factor de Chile (en pesos); el resto
    con el de EE. UU. La beta verdadera se devuelve para que una prueba independiente compruebe que se puede recuperar."""
    salida, betas = {}, {}
    for t in tickers:
        chileno = t.endswith(".SN")
        betas[t] = beta = rng.uniform(0.6, 1.4)
        r = beta * (m_cl if chileno else m_us) + rng.normal(0, 0.012, len(d))
        salida[t] = rng.uniform(20, 300) * np.exp(np.cumsum(r))
    return salida, betas


def tablas(tickers: list[str], nombres_macro: dict[str, tuple[str, str, str]], fin=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Filas listas para insertar: precios_acciones (todos los `tickers`) y series_macro (las de `nombres_macro`:
    clave del modelo → (codigo_serie, nombre, frecuencia))."""
    marco, precios, macro = generar(fin)
    d = pd.DatetimeIndex(marco["fecha"])
    rng = np.random.default_rng(SEMILLA + 1)
    m_us = np.diff(np.log(precios["^GSPC"]), prepend=np.log(precios["^GSPC"][0]))
    m_cl = np.diff(np.log(precios["^IPSA"]), prepend=np.log(precios["^IPSA"][0]))   # el MISMO factor de Chile que ECH y el dólar
    faltan = [t for t in tickers if t not in precios]
    precios.update(acciones(faltan, d, m_us, m_cl, rng)[0])
    vol = rng.integers(10_000, 5_000_000, len(d))
    filas_p = pd.concat([pd.DataFrame({"ticker": t, "fecha": d.date, "precio_cierre": np.round(precios[t], 6), "volumen": vol}) for t in tickers],
                        ignore_index=True)
    filas_m = []
    for clave, (codigo, nombre, frecuencia) in nombres_macro.items():
        s = macro[clave]
        filas_m.append(pd.DataFrame({"codigo_serie": codigo, "nombre": nombre, "fecha": s.index.date, "valor": np.round(s.values, 6), "frecuencia": frecuencia}))
    return filas_p, pd.concat(filas_m, ignore_index=True)
