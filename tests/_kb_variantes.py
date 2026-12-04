"""Variantes del paquete del Financial Knowledge Brain, reconocidas por la huella anclada de su manifiesto (no por su carpeta).

    completo      vendor/fri_knowledge: 19 documentos con texto. NO se guarda en git; existe solo en máquinas autorizadas.
    distribuible  vendor/fri-knowledge-distribuible: 15 documentos con texto + 4 referencias sin texto. Se versiona.
    ausente       no hay MANIFIESTO.json en la carpeta.
    desconocida   hay un manifiesto que no es ninguno de los dos aprobados (debe hacer fallar las pruebas, no omitirlas)."""
from pathlib import Path

import pytest

from fri import conocimiento as k

COMPLETO = k.REPO / "vendor" / "fri_knowledge"
REFERENCIAS = {"cmf-compendio-normas-contables-bancos", "fed-manual-trading-capital-markets", "us-fr-sa-ccr-2020", "us-fr-sa-ccr-correccion-2020"}


def variante(carpeta: Path) -> str:
    ruta = Path(carpeta) / "MANIFIESTO.json"
    if not ruta.exists():
        return "ausente"
    huella = k._sha(ruta)
    return {k.SHA256_MANIFIESTO: "completo", k.SHA256_MANIFIESTO_DISTRIBUIBLE: "distribuible"}.get(huella, "desconocida")


VARIANTE_ACTIVA = variante(k.raiz())

solo_completo = pytest.mark.skipif(
    VARIANTE_ACTIVA in ("distribuible", "ausente"),
    reason=f"CONTRATO DEL PAQUETE COMPLETO: requiere vendor/fri_knowledge (19 documentos con texto), que no se guarda en git. "
           f"Variante activa en este entorno: {VARIANTE_ACTIVA}. El contrato del distribuible se prueba en test_kb_contratos.py.")
