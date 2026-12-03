"""Capa común de PRESENTACIÓN de sensibilidades (I-2). No cambia el motor: conserva su valor y su unidad original y agrega
la conversión a las unidades que FRI muestra en todas las pantallas.

    Delta : por unidad de movimiento del subyacente (sin conversión).
    Gamma : segunda derivada respecto del subyacente (sin conversión).
    Vega  : por punto porcentual de volatilidad  = vega del motor (por 1,00) / 100.
    Theta : por día calendario transcurrido       = theta del motor (por año) / 365.
    Rho   : por punto porcentual de tasa          = rho del motor (por 1,00) / 100.
    PV01  : por punto básico (el motor ya lo entrega por +1 pb). Se distingue el PV01 PARALELO (todas las curvas a la vez)
            del PV01 POR CURVA (cada curva por separado): su suma no tiene por qué ser igual al paralelo.

La convención de theta «por día calendario» divide por 365; el motor declara theta «por año». Si el motor no entrega una
griega (por ejemplo, theta en el árbol americano), se muestra «no disponible»: no se aproxima.
"""
from __future__ import annotations

UNIDADES_MOTOR_GRIEGAS = "vega y rho por 1,00 (100 puntos); theta por año"

CONVERSION = {
    # griega: (divisor, unidad de presentación)
    "delta": (1.0, "por unidad de movimiento del subyacente"),
    "gamma": (1.0, "segunda derivada respecto del subyacente"),
    "vega": (100.0, "por punto porcentual de volatilidad"),
    "theta": (365.0, "por día calendario"),
    "rho": (100.0, "por punto porcentual de tasa"),
    "rho_q": (100.0, "por punto porcentual de la tasa de la moneda base o del rendimiento por dividendo"),
}
UNIDAD_MOTOR = {"delta": "por unidad", "gamma": "por unidad²", "vega": "por 1,00 de volatilidad", "theta": "por año",
                "rho": "por 1,00 de tasa", "rho_q": "por 1,00 de tasa"}


def griegas(medida: dict, moneda: str) -> list[dict]:
    """Filas de presentación de las griegas del motor: valor convertido, unidad, valor y unidad del motor."""
    if medida.get("unidad") and medida["unidad"] != UNIDADES_MOTOR_GRIEGAS:
        raise ValueError(f"unidad de griegas no reconocida: {medida['unidad']!r}; no se convierte a ciegas")
    filas = []
    for nombre, (divisor, unidad) in CONVERSION.items():
        if nombre not in medida.get("valor", {}):
            continue
        bruto = medida["valor"][nombre]
        filas.append({
            "Medida": nombre.capitalize() if nombre != "rho_q" else "Rho (moneda base / dividendo)",
            "Valor": None if bruto is None else bruto / divisor,
            "Unidad": f"{moneda} {unidad}" if nombre not in ("delta", "gamma") else unidad,
            "Valor del motor": bruto,
            "Unidad del motor": UNIDAD_MOTOR[nombre],
            "Método": medida.get("metodo", ""),
        })
    return filas


def pv01(medidas: dict, moneda: str) -> tuple[list[dict], dict | None]:
    """(filas, comparación) del PV01 paralelo y por curva, ambos por +1 pb, en la moneda del resultado."""
    filas = []
    paralelo = medidas.get("pv01_paralelo")
    if paralelo:
        filas.append({"Medida": "PV01 paralelo (todas las curvas a la vez)", "Valor": paralelo["valor"],
                      "Unidad": f"{moneda} por +1 pb", "Método": paralelo.get("metodo", "")})
    por_curva = medidas.get("pv01_por_curva")
    comparacion = None
    if por_curva:
        for curva, v in por_curva["valor"].items():
            filas.append({"Medida": f"PV01 curva {curva} (sola)", "Valor": v, "Unidad": f"{moneda} por +1 pb",
                          "Método": por_curva.get("metodo", "")})
        if paralelo:
            suma = sum(por_curva["valor"].values())
            comparacion = {"suma_por_curva": suma, "paralelo": paralelo["valor"], "diferencia": paralelo["valor"] - suma}
    return filas, comparacion
