"""Autocomprobación de la copia fijada (se ejecuta en FRI, sin datos restringidos ni pruebas del repo).

    python -m fri_motor.verificar

1. Integridad: el SHA-256 de cada archivo coincide con MANIFIESTO.json (si existe).
2. Exclusiones: no hay archivos restringidos ni carpetas excluidas junto al paquete.
3. Compatibilidad: ejemplos SINTÉTICOS del contrato 1.0 dan los valores de referencia fijados
   en el repositorio fuente (tolerancia relativa 1e-12) y errores estructurados donde corresponde.
Sale con código 1 ante cualquier falla.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]

EJEMPLO = {"instrumento": "forward_accion", "fecha_valor": "2025-01-15", "hipotetico": True,
           "contrato": {"subyacente": "ACC", "moneda": "CLP", "curva_descuento": "CLP", "fecha_vencimiento": "2026-01-15",
                        "precio_pactado": 102.0, "cantidad": 10, "posicion": "LARGA"},
           "mercado": {"insumos": [
               {"id": "spot.ACC", "tipo": "spot", "clave": "ACC", "valor": 100.0, "origen": "MANUAL", "fuente": "SINTÉTICO"},
               {"id": "curva.CLP", "tipo": "curva_plana", "clave": "CLP", "tasa_continua": 0.05, "origen": "MANUAL",
                "fuente": "SINTÉTICO"}]}}
# 10·(100·e^{0,05·365/365} − 102)·e^{−0,05}: valor fijado en el repositorio fuente
VALOR_REFERENCIA = 10 * (100.0 - 102.0 * 0.951229424500714)


def main() -> int:
    fallas = []
    m = BASE / "fri_motor" / "MANIFIESTO.json"
    if m.exists():
        man = json.loads(m.read_text(encoding="utf-8"))
        for rel, h in man["archivos"].items():
            f = BASE / rel
            if not f.exists() or hashlib.sha256(f.read_bytes()).hexdigest() != h:
                fallas.append(f"integridad: {rel}")
        extra = {p.relative_to(BASE).as_posix() for p in BASE.rglob("*.py") if "__pycache__" not in p.parts} - set(man["archivos"])
        if extra:
            fallas.append(f"archivos fuera del manifiesto: {sorted(extra)[:5]}")
    for prohibido in ("datos_restringidos", "validacion_externa"):
        if (BASE / prohibido).exists():
            fallas.append(f"exclusión: existe {prohibido}/ junto al paquete")
    sys.path.insert(0, str(BASE))
    from fri_motor import api

    r = api.valorizar(EJEMPLO)
    if not r.get("ok") or abs(r["resultado"]["valor"] - VALOR_REFERENCIA) > 1e-12 * abs(VALOR_REFERENCIA):
        fallas.append(f"compatibilidad: forward sintético {r}")
    if r.get("naturaleza") != "RESULTADO_HIPOTETICO":
        fallas.append("compatibilidad: naturaleza")
    if api.valorizar({**EJEMPLO, "instrumento": "no_existe"}).get("error", {}).get("codigo") != "NO_SOPORTADO":
        fallas.append("compatibilidad: error estructurado")
    fra = {"version_contrato": "1.1", "instrumento": "fra", "fecha_valor": "2025-01-15", "hipotetico": True,
           "contrato": {"moneda": "CLP", "curva_proyeccion": "CLP", "fecha_inicio": "2025-07-15", "fecha_fin": "2026-01-15",
                        "tasa_pactada": 0.05, "nocional": 1e9},
           "mercado": {"insumos": [{"tipo": "curva_plana", "clave": "CLP", "tasa_continua": 0.05, "origen": "MANUAL"}]}}
    if not api.valorizar(fra).get("ok"):
        fallas.append("compatibilidad 1.1: FRA sintético")
    if api.valorizar({**fra, "version_contrato": "1.0"}).get("error", {}).get("codigo") != "NO_SOPORTADO":
        fallas.append("compatibilidad 1.0: un instrumento 1.1 debe rechazarse en una solicitud 1.0")
    for f in fallas:
        print("FALLA", f)
    print("autocomprobación:", "OK" if not fallas else f"{len(fallas)} fallas", "| versión", api.version_motor())
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
