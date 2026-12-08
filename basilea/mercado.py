"""Riesgo de mercado: Modelo Estándar simplificado de la CMF (RAN 21-7, Circular N° 2.378, 11-09-2026; texto en el Knowledge
Brain, hojas 3–8). Etapa 2b del módulo cuantitativo.

IMPLEMENTA (exigido en Chile)
    - Riesgo general de tasa de interés, MÉTODO DE VENCIMIENTO: 13 bandas por moneda (CLP, UR = reajustable, MX = extranjera),
      PRM por banda; cargo = posición neta ponderada + ajuste vertical (β = 10 %) + ajustes horizontales (λ1 = 40 %, λ2 = λ3 =
      30 %, λ12 = λ23 = 40 %, λ13 = 100 %), por moneda. APRM = 12,5 × cargo.
    - Riesgo específico de tasa: PRM por categoría, calificación y plazo × |posición neta por serie|. APRM = 12,5 × suma.
    - Riesgo de moneda extranjera: máx(Σ posiciones netas activas × PRM; |Σ pasivas × PRM|) + |oro × PRM|, canasta 1 = 8 %,
      canasta 2 = 12 %. APRM = 12,5 × cargo.
    - Materias primas: 15 % × Σ|neta| + 3 % × Σ bruta.
NO IMPLEMENTA (todavía): método de duración, opciones (numeral 3.5), acciones (3.4), ni el FRTB del BIS (enfoque basado en
    sensibilidades, DRC y RRAO), que Chile no ha adoptado; la comparación conceptual va en la documentación de la etapa.
NATURALEZA: cálculo educativo con resultados intermedios; no es una evaluación de cumplimiento de un banco."""
from __future__ import annotations

from dataclasses import dataclass

REF = "CMF, RAN Capítulo 21-7 (Circular N° 2.378, 11-09-2026), numerales 3.1–3.3, hojas 3–8"
ESCALAR = 12.5
BANDAS = ("< 1 mes", "1 – 3 meses", "3 – 6 meses", "6 – 12 meses", "1 – 2 años", "2 – 3 años", "3 – 4 años", "4 – 5 años",
          "5 – 7 años", "7 – 10 años", "10 – 15 años", "15 – 20 años", "> 20 años")
LIMITES_ANIOS = (1 / 12, 3 / 12, 6 / 12, 1, 2, 3, 4, 5, 7, 10, 15, 20, float("inf"))
ZONA = (1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3)
PRM = {  # % por banda (tabla del numeral 3.1.2)
    "CLP": (0.00, 0.21, 0.51, 0.86, 1.25, 1.69, 2.18, 2.71, 3.29, 3.92, 4.59, 5.31, 6.07),
    "UR": (0.38, 0.80, 1.14, 1.42, 1.67, 1.89, 2.12, 2.38, 2.67, 3.04, 3.49, 4.06, 4.75),
    "MX": (0.00, 0.21, 1.17, 2.09, 2.95, 3.77, 4.54, 5.26, 5.92, 6.54, 7.11, 7.63, 8.10),
}
DELTA_Y_PB = {  # cambio de tasa (pb) por banda, para el método de duración (no implementado)
    "CLP": (115, 110, 105, 100, 90, 85, 80, 75, 70, 65, 60, 60, 60),
    "UR": (500, 400, 300, 250, 180, 135, 100, 80, 60, 45, 35, 30, 30),
    "MX": (210, 190, 175, 160, 145, 130, 120, 110, 100, 90, 80, 75, 70),
}
BETA, LAMBDA_ZONA, LAMBDA_12, LAMBDA_23, LAMBDA_13 = 0.10, {1: 0.40, 2: 0.30, 3: 0.30}, 0.40, 0.40, 1.00
CANASTA_1 = {"USD", "EUR", "AED", "AUD", "CAD", "CHF", "CNY", "CNH", "CZK", "DKK", "GBP", "HKD", "ILS", "JPY", "KRW", "NOK", "NZD",
             "SAR", "SGD", "SKK", "SEK", "TWD", "XAU"}


def banda(anios: float) -> int:
    """Índice 0–12 de la banda temporal según el vencimiento residual (o el próximo recálculo de la tasa, si es flotante)."""
    return next(i for i, lim in enumerate(LIMITES_ANIOS) if anios <= lim)


@dataclass
class PosicionTasa:
    moneda: str          # CLP | UR | MX
    anios: float         # vencimiento residual (o próximo recálculo)
    valor: float         # valor de mercado; positivo = activo, negativo = pasivo


def riesgo_general_tasa(posiciones: list[PosicionTasa]) -> dict:
    """Método de vencimiento con resultados intermedios por moneda."""
    por_moneda = {}
    for m in sorted({p.moneda for p in posiciones}):
        A, P = [0.0] * 13, [0.0] * 13
        for p in posiciones:
            if p.moneda == m:
                i = banda(p.anios)
                (A if p.valor >= 0 else P)[i] += abs(p.valor)
        wA = [PRM[m][i] / 100 * A[i] for i in range(13)]
        wP = [PRM[m][i] / 100 * P[i] for i in range(13)]
        neto_banda = [wA[i] - wP[i] for i in range(13)]
        vertical = BETA * sum(min(wA[i], wP[i]) for i in range(13))
        horizontal, neto_zona, detalle_h = 0.0, {}, {}
        for z in (1, 2, 3):
            largos = sum(v for v, zz in zip(neto_banda, ZONA) if zz == z and v > 0)
            cortos = -sum(v for v, zz in zip(neto_banda, ZONA) if zz == z and v < 0)
            calce = min(largos, cortos)
            horizontal += LAMBDA_ZONA[z] * calce
            detalle_h[f"dentro zona {z}"] = calce
            neto_zona[z] = largos - cortos
        for (a, b, lam) in ((1, 2, LAMBDA_12), (2, 3, LAMBDA_23), (1, 3, LAMBDA_13)):
            if neto_zona[a] * neto_zona[b] < 0:
                calce = min(abs(neto_zona[a]), abs(neto_zona[b]))
                horizontal += lam * calce
                detalle_h[f"entre zonas {a}-{b}"] = calce
                for z in (a, b):
                    neto_zona[z] -= calce if neto_zona[z] > 0 else -calce
        neta = abs(sum(neto_banda))
        cargo = neta + vertical + horizontal
        por_moneda[m] = {"activos_por_banda": A, "pasivos_por_banda": P, "neto_ponderado_por_banda": neto_banda,
                         "posicion_neta_ponderada": neta, "ajuste_vertical": vertical, "calces_horizontales": detalle_h,
                         "ajustes_horizontales": horizontal, "cargo": cargo}
    cargo = sum(x["cargo"] for x in por_moneda.values())
    return {"por_moneda": por_moneda, "cargo": cargo, "apr": ESCALAR * cargo, "referencia": REF,
            "naturaleza": "Metodología exigida por la CMF (método de vencimiento; cálculo educativo)"}


def prm_especifico(categoria: str, calificacion: str, plazo_anios: float = 0.0) -> float:
    """PRM del riesgo específico (%). categoria: soberano | grado_inversion | otro. calificacion: AAA-AA | A-BBB | BB | bajo_BB | sin."""
    tramo = 0.40 if plazo_anios <= 0.5 else 1.00 if plazo_anios <= 2 else 1.60
    if categoria == "soberano":
        return {"AAA-AA": 0.0, "A-BBB": tramo, "BB": 8.0, "bajo_BB": 12.0, "sin": 8.0}[calificacion]
    if categoria == "grado_inversion":
        return 0.35 if plazo_anios <= 0.5 else 1.00 if plazo_anios <= 2 else 1.60
    return {"BB": 8.0, "bajo_BB": 12.0, "sin": 8.0}[calificacion]


def riesgo_moneda(posiciones_netas: dict[str, float], oro: float = 0.0) -> dict:
    """Posición neta por moneda (positiva = activa), en moneda local. Oro aparte, con el PRM de la canasta 1."""
    prm = {m: (8.0 if m in CANASTA_1 else 12.0) for m in posiciones_netas}
    activa = sum(v * prm[m] / 100 for m, v in posiciones_netas.items() if v > 0)
    pasiva = abs(sum(v * prm[m] / 100 for m, v in posiciones_netas.items() if v < 0))
    cargo = max(activa, pasiva) + abs(oro * 0.08)
    return {"prm": prm, "ponderada_activa": activa, "ponderada_pasiva": pasiva, "oro": abs(oro * 0.08), "cargo": cargo,
            "apr": ESCALAR * cargo, "referencia": REF, "naturaleza": "Metodología exigida por la CMF (cálculo educativo)"}


def riesgo_materias_primas(posiciones: dict[str, tuple[float, float]]) -> dict:
    """{materia prima: (activos, pasivos)} en moneda local. Cargo = 15 % × Σ|A−P| + 3 % × Σ(A+P)."""
    neta = sum(abs(a - p) for a, p in posiciones.values())
    bruta = sum(abs(a) + abs(p) for a, p in posiciones.values())
    cargo = 0.15 * neta + 0.03 * bruta
    return {"neta": neta, "bruta": bruta, "cargo": cargo, "apr": ESCALAR * cargo, "referencia": REF}
