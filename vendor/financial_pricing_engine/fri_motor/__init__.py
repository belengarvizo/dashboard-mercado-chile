"""Fachada del Financial Pricing Engine para FRI (contrato 1.0)."""

from .api import VERSION_CONTRATO, catalogo, escenarios, explicar, sensibilidades, valorizar

__all__ = ["VERSION_CONTRATO", "catalogo", "escenarios", "explicar", "sensibilidades", "valorizar"]
