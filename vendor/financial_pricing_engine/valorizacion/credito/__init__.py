"""Riesgo de crédito: curvas de supervivencia y CDS single-name (V-6).

Modelo propio con la matemática estándar documentada (intensidad constante por tramos,
integración cerrada por subintervalos). No se incorporó código de ISDA. Con las convenciones
explícitas FIN_DE_DIA y MEDIO_DIA_ISDA reproduce los RFR Test Grids USD de jun-2022 (ver
INFORME_VALIDACION_ISDA.md); eso NO es una declaración de equivalencia general.
"""

from .calibracion import (
    CotizacionCDS, aproximacion_triangulo_credito, calibrar_curva_credito, cs01, hazard01,
    sensibilidad_recuperacion, upfront_desde_spread_cotizado,
)
from .cds import CDS, ConvencionTiempo, DevengoEnDefault, LadoProteccion
from .estandar import (
    ADVERTENCIA_RECUPERACION, CONVENCIONES, LATAM_CORPORATIVO_B, LATAM_CORPORATIVO_BL, LATAM_SOBERANO,
    NORTEAMERICA_CORPORATIVO, ConvencionCDS, ResultadoConversion, Subordinacion, convertir_spread_convencional,
    cronograma_cds_estandar, personalizada,
)
from .supervivencia import CurvaSupervivencia, MedidaProbabilidad

__all__ = [
    "ADVERTENCIA_RECUPERACION", "CONVENCIONES", "ConvencionCDS", "ConvencionTiempo", "DevengoEnDefault",
    "LATAM_CORPORATIVO_B", "LATAM_CORPORATIVO_BL", "LATAM_SOBERANO", "NORTEAMERICA_CORPORATIVO", "ResultadoConversion",
    "Subordinacion", "convertir_spread_convencional", "cronograma_cds_estandar", "personalizada",
    "CDS", "CotizacionCDS", "CurvaSupervivencia", "LadoProteccion", "MedidaProbabilidad",
    "aproximacion_triangulo_credito", "calibrar_curva_credito", "cs01", "hazard01", "sensibilidad_recuperacion",
    "upfront_desde_spread_cotizado",
]
