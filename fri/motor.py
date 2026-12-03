"""Punto ÚNICO de acceso de FRI al Financial Pricing Engine (copia fijada en vendor/financial_pricing_engine/).

FRI no importa ``valorizacion`` ni edita la copia: solo usa ``api`` (contrato 1.1, compatible con 1.0; docs del motor en su repositorio
de origen: docs/CONTRATO_API_FRI.md). La copia se actualiza regenerándola con el empaquetador del motor
(procedimiento en vendor/financial_pricing_engine/LEEME_FRI.md).

Instrumentos que FRI publica en esta etapa (I-1): solo los ESTABLES. El CDS existe en el contrato como
EXPERIMENTAL y queda fuera de la interfaz.
"""
from __future__ import annotations

import sys
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "vendor" / "financial_pricing_engine"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

from fri_motor import api  # noqa: E402

# I-2 (contrato 1.1): todas las familias ESTABLES. El CDS (EXPERIMENTAL) sigue fuera de la publicación inicial.
INSTRUMENTOS_PUBLICADOS = ("forward_accion", "forward_divisa", "opcion_accion", "swap_ois", "fra", "swap_uf", "ccs",
                           "opcion_divisa", "futuro")
VERSION_CONTRATO = "1.1"


def verificar_paquete() -> tuple[bool, str]:
    """Autocomprobación del paquete EN ESTE PROCESO (sin procesos hijos): integridad con el manifiesto, exclusiones
    y compatibilidad del contrato."""
    import contextlib
    import io

    from fri_motor import verificar

    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        codigo = verificar.main()
    return codigo == 0, salida.getvalue().strip()


def version() -> dict:
    return api.version_motor()
