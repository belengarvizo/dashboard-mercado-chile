"""Red de conexiones de FRI: conceptos ↔ indicadores ↔ instrumentos ↔ sensibilidades ↔ riesgos ↔ normas ↔ documentos.

ESTRUCTURA. Dos tablas planas (NODOS y RELACIONES), compatibles con SQLite y con los identificadores del Knowledge Brain (doc_id + página).
No hay grafo externo ni inferencia: cada relación está escrita, tiene un significado definido y, si corresponde, sus fuentes.
Es la ÚNICA fuente de las definiciones cortas y de las referencias: Macroeconomía, Riesgo, Derivados e Investigación la reutilizan.

TIPOS DE RELACIÓN (no se mezclan):
    matematica    se deduce de una fórmula o identidad
    contractual   la fija el contrato del instrumento
    regulatoria   la establece una norma (con su jurisdicción)
    medicion      un dato, modelo o métrica que se usa para medir otra cosa
    transmision   mecanismo económico POSIBLE: ni automático ni demostrado por los datos de FRI

Las citas a documentos se leyeron en el paquete 1.2; tests/test_fri_entrega2.py comprueba que cada (documento, página) exista."""
from __future__ import annotations

import html
from dataclasses import dataclass

import streamlit as st

TIPOS = {
    "matematica": "Relación matemática",
    "contractual": "Relación contractual",
    "regulatoria": "Relación regulatoria",
    "medicion": "Medición o modelo",
    "transmision": "Posible transmisión económica (no es causalidad automática)",
}
CLASES = {"indicador": "Indicador", "concepto": "Concepto", "curva": "Curva o dato de mercado", "instrumento": "Instrumento",
          "modelo": "Modelo", "sensibilidad": "Sensibilidad", "riesgo": "Riesgo", "norma": "Norma o guía", "convencion": "Convención"}


@dataclass(frozen=True)
class Nodo:
    id: str
    nombre: str
    clase: str
    definicion: str
    lugar: tuple[str, str] = ("", "")            # (s, p) de la pantalla de FRI donde se ve
    serie: str = ""                              # nombre exacto en series_macro, si hay un dato observado
    unidad: str = ""
    motor: tuple[str, ...] = ()                  # instrumentos de fri_motor.api
    fuentes: tuple[tuple[str, int], ...] = ()    # (doc_id, página o sección) del Knowledge Brain


@dataclass(frozen=True)
class Relacion:
    origen: str
    destino: str
    tipo: str
    explicacion: str
    fuentes: tuple[tuple[str, int], ...] = ()


V1, V2, V3A, V3B, V4, V5 = ("fri-motor-v1-forwards-fra-curvas", "fri-motor-v2-irs-ois", "fri-motor-v3a-swap-uf-distribuible", "fri-motor-v3b-ccs",
                            "fri-motor-v4-opciones", "fri-motor-v5-futuros-distribuible")
CMF_CRED, CMF_MERC, CMF_PAT, CMF_OPE, CMF_CONT = ("cmf-ran-21-6-apr-credito", "cmf-ran-21-7-apr-mercado", "cmf-ran-21-1-patrimonio",
                                                  "cmf-ran-21-8-riesgo-operacional", "cmf-compendio-normas-contables-bancos")
FED_MAN, FED_MOD, FED_OBJ, SACCR = ("fed-manual-trading-capital-markets", "fed-sr-26-2-riesgo-de-modelo", "fed-fomc-objetivos-largo-plazo", "us-fr-sa-ccr-2020")

_N = [
    # --- Macroeconomía
    Nodo("inflacion", "Inflación (IPC)", "indicador", "Variación de los precios al consumidor; la meta del Banco Central es 3 % anual a dos años.",
         ("macro", "inflacion"), "IPC variación 12 meses (inflación anual, empalme base 2023=100)", "%"),
    Nodo("uf", "Unidad de Fomento (UF)", "indicador", "Unidad de cuenta que se reajusta cada día según la variación del IPC del mes anterior.",
         ("macro", "inflacion"), "Unidad de fomento (UF)", "CLP"),
    Nodo("tpm", "Tasa de política monetaria (TPM)", "indicador", "Tasa con que el Banco Central conduce la política monetaria; guía la tasa interbancaria a un día.",
         ("macro", "politica"), "Tasa de política monetaria (TPM)", "%"),
    Nodo("fed-funds", "Fondos federales de EE. UU.", "indicador", "Tasa efectiva a un día entre bancos de EE. UU.; la Fed fija un rango objetivo, no esta tasa exacta.",
         ("macro", "politica"), "Tasa de política monetaria de EEUU (Effective Federal Funds Rate)", "%", fuentes=((FED_OBJ, 1),)),
    Nodo("actividad", "Actividad (Imacec)", "indicador", "Estimación mensual de la actividad económica de Chile.",
         ("macro", "actividad"), "IMACEC variación 12 meses", "%"),
    Nodo("desempleo", "Desocupación", "indicador", "Personas desocupadas como porcentaje de la fuerza de trabajo.",
         ("macro", "mercado"), "Tasa de desocupación nacional (INE, desestacionalizada)", "%"),
    Nodo("cobre", "Precio del cobre", "indicador", "Principal exportación de Chile; referencia del ingreso externo.", ("macro", "sector"), "Precio del cobre (USD/lb)", "USD/lb"),
    Nodo("tipo-cambio", "Tipo de cambio USD/CLP", "indicador", "Pesos por dólar. El observado resume las operaciones del día hábil anterior.",
         ("macro", "sector"), "Tipo de cambio observado", "CLP"),
    Nodo("spread-credito", "Spread de crédito", "indicador", "Rendimiento adicional que se exige por riesgo de crédito y liquidez.",
         ("macro", "condiciones"), "Spread bonos corporativos Baa vs Treasury 10 años (BAA10Y)", "pp"),
    # --- Curvas y conceptos
    Nodo("expectativas-tasa", "Expectativas de tasas", "concepto", "Trayectoria de tasas cortas que el mercado descuenta, más primas por plazo; no se observa directamente.", ("macro", "politica")),
    Nodo("tasa-real", "Tasa real", "concepto", "Tasa descontada la inflación. La de un bono en UF es observable (BCU); la ex post se calcula con la inflación pasada.",
         ("macro", "inflacion"), "Bono BCCh en UF (BCU) a 10 años - tasa mercado secundario", "%", fuentes=((V3A, 2),)),
    Nodo("curva-soberana", "Curva soberana", "curva", "Tasas de bonos del emisor soberano o del banco central por plazo. Refleja su crédito y liquidez.",
         ("macro", "condiciones"), "Bono BCCh en pesos (BCP) a 10 años - tasa mercado secundario", "%", fuentes=((V2, 11),)),
    Nodo("curva-derivados", "Curva de derivados (ICP, SOFR)", "curva", "Curva construida con swaps para proyectar y descontar. FRI no tiene sus cotizaciones: se ingresan o se declaran como supuesto.",
         ("riesgo", "derivados"), fuentes=((V2, 10), (V2, 11))),
    Nodo("factor-descuento", "Factor de descuento", "concepto", "Valor hoy de una unidad que se paga en una fecha futura, según una curva.", ("riesgo", "derivados"), fuentes=((V1, 4),)),
    Nodo("conteo-dias", "Conteo de días", "convencion", "Regla que convierte fechas en fracción de año (ACT/360, 30/360…); cambia el monto de cada cupón.", ("riesgo", "derivados"), fuentes=((V1, 2),)),
    Nodo("colateral", "Colateral y su moneda", "convencion", "Garantía que respalda un derivado. Su moneda determina con qué curva se descuentan los flujos.", ("riesgo", "derivados"), fuentes=((V3B, 3),)),
    Nodo("basis", "Basis de monedas", "concepto", "Diferencial que equilibra un swap de monedas; aparece como spread en una de las patas.", ("riesgo", "derivados"), fuentes=((V3B, 4),)),
    Nodo("vol-realizada", "Volatilidad realizada", "concepto", "Desviación de los retornos ya ocurridos, anualizada. Mira hacia atrás.", ("riesgo", "panorama")),
    Nodo("vol-implicita", "Volatilidad implícita", "concepto", "La que iguala el precio de un modelo con el de mercado de una opción. Mira hacia adelante e incluye primas.", ("riesgo", "derivados"), fuentes=((V4, 8),)),
    # --- Instrumentos
    Nodo("forward-fx", "Forward de divisas", "instrumento", "Compra o venta de una moneda en una fecha futura a un tipo de cambio pactado hoy.", ("riesgo", "derivados"), motor=("forward_divisa",), fuentes=((V1, 6),)),
    Nodo("forward-accion", "Forward sobre acción o ETF", "instrumento", "Compra o venta futura de una acción a un precio pactado hoy.", ("riesgo", "derivados"), motor=("forward_accion",), fuentes=((V1, 5),)),
    Nodo("fra", "FRA", "instrumento", "Acuerdo que fija hoy la tasa de un período futuro; se liquida por diferencias.", ("riesgo", "derivados"), motor=("fra",), fuentes=((V1, 7), (FED_MAN, 587))),
    Nodo("irs", "Swap de tasas (IRS, OIS, TAB)", "instrumento", "Intercambio de pagos a tasa fija por pagos a tasa flotante sobre un mismo nocional.",
         ("riesgo", "derivados"), motor=("swap_ois",), fuentes=((V2, 6), (FED_MAN, 598))),
    Nodo("swap-uf", "Swap en UF", "instrumento", "Swap Promedio Cámara en UF: tasa real fija contra el índice real, con flujos en UF convertidos a pesos.",
         ("riesgo", "derivados"), motor=("swap_uf",), fuentes=((V3A, 1), (V3A, 6))),
    Nodo("ccs", "Cross Currency Swap", "instrumento", "Intercambio de intereses y principales en dos monedas.", ("riesgo", "derivados"), motor=("ccs",), fuentes=((V3B, 2), (FED_MAN, 619))),
    Nodo("opcion", "Opción", "instrumento", "Derecho, no obligación, a comprar o vender a un precio fijo; se paga una prima.", ("riesgo", "derivados"), motor=("opcion_accion", "opcion_divisa"), fuentes=((V4, 2), (FED_MAN, 613))),
    Nodo("futuro", "Futuro", "instrumento", "Contrato de bolsa estandarizado que se liquida a diario mediante márgenes.", ("riesgo", "derivados"), motor=("futuro",), fuentes=((V5, 2), (V5, 4), (FED_MAN, 591))),
    # --- Modelos y sensibilidades
    Nodo("paridad-cubierta", "Paridad cubierta de tasas", "modelo", "El forward se deduce del spot y de las dos curvas; no es un pronóstico del tipo de cambio.", ("riesgo", "derivados"), fuentes=((V1, 6),)),
    Nodo("black-scholes", "Black-Scholes, Garman-Kohlhagen y árbol CRR", "modelo", "Modelos de opciones: cerrado para europeas, árbol binomial para americanas.", ("riesgo", "derivados"), fuentes=((V4, 2), (V4, 5))),
    Nodo("pv01", "PV01 (y DV01)", "sensibilidad", "Cambio de valor si la curva sube un punto básico (diferencia central, revaluación completa). "
         "En el motor, el DV01 es la ganancia si la curva BAJA un punto básico: DV01 = −PV01.", ("riesgo", "derivados"), fuentes=((V2, 8),)),
    Nodo("delta", "Delta", "sensibilidad", "Cambio de valor por cada unidad que sube el subyacente; también es la razón de cobertura instantánea.", ("riesgo", "derivados"), fuentes=((V4, 9),)),
    Nodo("gamma", "Gamma", "sensibilidad", "Cuánto cambia la delta cuando se mueve el subyacente: mide cuán rápido se desajusta una cobertura.", ("riesgo", "derivados"), fuentes=((V4, 9),)),
    Nodo("vega", "Vega", "sensibilidad", "Cambio de valor por cada punto que sube la volatilidad implícita.", ("riesgo", "derivados"), fuentes=((V4, 9),)),
    Nodo("theta", "Theta", "sensibilidad", "Cambio de valor por el paso del tiempo, con todo lo demás constante.", ("riesgo", "derivados"), fuentes=((V4, 9),)),
    # --- Riesgos
    Nodo("riesgo-tasa", "Riesgo de tasa de interés", "riesgo", "Pérdida por movimientos de las curvas de tasas.", ("riesgo", "analisis")),
    Nodo("riesgo-cambiario", "Riesgo cambiario", "riesgo", "Pérdida por movimientos del tipo de cambio en posiciones en otra moneda.", ("riesgo", "analisis")),
    Nodo("riesgo-contraparte", "Riesgo de contraparte", "riesgo", "Que la otra parte incumpla cuando el contrato tiene valor a favor.", ("investigacion", "regulacion")),
    Nodo("riesgo-modelo", "Riesgo de modelo", "riesgo", "Decisiones equivocadas por errores del modelo o por usarlo fuera de su propósito.", ("investigacion", "regulacion"), fuentes=((FED_MOD, 9),)),
    Nodo("var", "Valor en riesgo (VaR)", "riesgo", "Pérdida que no se superaría con cierta confianza en un horizonte; no dice cuánto se pierde más allá.", ("riesgo", "panorama")),
    Nodo("correlacion", "Correlación y diversificación", "concepto", "Grado en que dos activos se mueven juntos; cambia en el tiempo y suele subir en las crisis.", ("riesgo", "correlaciones")),
    # --- Normas y guías
    Nodo("ran-21-6", "RAN 21-6: equivalente de crédito", "norma", "CMF (Chile). Exposición de un banco en derivados: valor razonable positivo más un monto adicional sobre el nocional.", ("investigacion", "regulacion"), fuentes=((CMF_CRED, 2), (CMF_CRED, 3))),
    Nodo("ran-21-7", "RAN 21-7: riesgo de mercado", "norma", "CMF (Chile). Modelo estándar simplificado por tasa, moneda, materias primas y acciones, y tratamiento de opciones.", ("investigacion", "regulacion"), fuentes=((CMF_MERC, 1), (CMF_MERC, 3), (CMF_MERC, 10))),
    Nodo("ran-21-1", "RAN 21-1: patrimonio efectivo", "norma", "CMF (Chile). Qué cuenta como capital regulatorio de un banco.", ("investigacion", "regulacion"), fuentes=((CMF_PAT, 1),)),
    Nodo("ran-21-8", "RAN 21-8: riesgo operacional", "norma", "CMF (Chile). Método estandarizado para activos ponderados por riesgo operacional.", ("investigacion", "regulacion"), fuentes=((CMF_OPE, 1),)),
    Nodo("cnc", "Compendio de Normas Contables (CMF)", "norma", "Criterios contables para bancos; remite a la NIIF 9 y a la NIC 39 en coberturas, sin reproducirlas.", ("investigacion", "regulacion"), fuentes=((CMF_CONT, 6), (CMF_CONT, 11))),
    Nodo("sa-ccr", "SA-CCR (estándar de Basilea; documento: regla de EE. UU.)", "norma", "Estándar del Comité de Basilea (BCBS, 2014) para la exposición en derivados. El documento citado es su implementación en EE. UU. (regla final de 2020). En Chile, la RAN 21-6 usa el equivalente de crédito (valor razonable más variación potencial futura); no se encontró adopción de SA-CCR (verificado el 08-12-2026 en el informe normativo de la CMF de octubre de 2025).", ("investigacion", "regulacion"), fuentes=((SACCR, 14), (SACCR, 24))),
    Nodo("sr-26-2", "SR 26-2: riesgo de modelo (EE. UU.)", "norma", "Guía supervisora de EE. UU. de abril de 2026 sobre gestión del riesgo de modelo; reemplaza a la SR 11-7.", ("investigacion", "regulacion"), fuentes=((FED_MOD, 1), (FED_MOD, 9))),
]
NODOS: dict[str, Nodo] = {n.id: n for n in _N}

RELACIONES: list[Relacion] = [
    # Inflación → UF → tasas reales → swaps en UF
    Relacion("inflacion", "uf", "contractual", "El reajuste diario de la UF se calcula con la variación del IPC del mes anterior."),
    Relacion("inflacion", "tasa-real", "matematica", "Aproximación de Fisher: tasa nominal ≈ tasa real + inflación esperada + primas."),
    Relacion("uf", "swap-uf", "contractual", "Los flujos del swap están en UF y se pagan en pesos con la UF de cada fecha.", ((V3A, 4), (V3A, 6))),
    Relacion("tasa-real", "swap-uf", "matematica", "La curva real proyecta el índice real y descuenta los montos en UF: fija la tasa justa del swap.", ((V3A, 5),)),
    Relacion("inflacion", "tpm", "transmision", "Inflación persistente sobre la meta puede llevar a una política más restrictiva; depende del escenario completo del Consejo."),
    Relacion("actividad", "inflacion", "transmision", "Una economía bajo su capacidad puede moderar los precios, con rezagos variables."),
    Relacion("desempleo", "inflacion", "transmision", "La holgura laboral puede moderar salarios e inflación de servicios."),
    # Política monetaria → curvas → IRS y FRA
    Relacion("tpm", "expectativas-tasa", "transmision", "Las decisiones y la comunicación del Banco Central mueven la trayectoria de tasas que el mercado espera."),
    Relacion("expectativas-tasa", "curva-derivados", "medicion", "Las tasas swap resumen la tasa a un día esperada más primas."),
    Relacion("curva-soberana", "curva-derivados", "medicion", "NO son equivalentes: el motor rechaza una curva soberana para descontar o proyectar un swap.", ((V2, 11),)),
    Relacion("curva-derivados", "irs", "matematica", "La tasa justa es el valor de la pata flotante dividido por la anualidad.", ((V2, 6),)),
    Relacion("curva-derivados", "fra", "matematica", "La tasa forward sale del cociente de dos factores de descuento.", ((V1, 7),)),
    Relacion("curva-derivados", "factor-descuento", "matematica", "Cada plazo de la curva define un factor de descuento.", ((V1, 4),)),
    Relacion("tpm", "irs", "contractual", "La pata flotante de un swap cámara compone el índice a un día (ICP), que sigue de cerca a la TPM.", ((V2, 4),)),
    Relacion("conteo-dias", "irs", "contractual", "El contrato fija ACT/360 u otra base: determina la fracción de año de cada pago.", ((V1, 2),)),
    Relacion("fed-funds", "curva-soberana", "transmision", "La política de la Fed influye en las tasas del Tesoro y, por arbitraje y riesgo global, en las chilenas."),
    # Tipo de cambio → forwards → CCS → riesgo cambiario
    Relacion("tipo-cambio", "forward-fx", "matematica", "El spot es un insumo directo del forward.", ((V1, 6),)),
    Relacion("paridad-cubierta", "forward-fx", "matematica", "F = S × factor de descuento de la moneda base / factor de descuento de la cotizada.", ((V1, 6),)),
    Relacion("tpm", "forward-fx", "matematica", "Un diferencial de tasas mayor en pesos encarece el dólar a plazo (puntos forward). No predice el spot.", ((V1, 6),)),
    Relacion("forward-fx", "ccs", "matematica", "Un CCS equivale a una serie de flujos a plazo en dos monedas; su curva en pesos con colateral en dólares sale de los forwards.", ((V3B, 3),)),
    Relacion("basis", "ccs", "contractual", "El basis se pacta como spread de una pata; contarlo también en la curva lo duplicaría.", ((V3B, 4),)),
    Relacion("colateral", "ccs", "contractual", "La moneda del colateral determina la curva de descuento de cada flujo.", ((V3B, 3),)),
    Relacion("ccs", "riesgo-cambiario", "medicion", "La delta cambiaria depende de la estructura: es casi nula solo si la pata en dólares es flotante, proyecta y descuenta con la misma curva, hay principal inicial y final y el contrato no ha comenzado.", ((V3B, 7),)),
    Relacion("forward-fx", "riesgo-cambiario", "medicion", "La delta al spot mide cuántos dólares equivalentes tiene la posición; comprarlos o venderlos la cubre.", ((V1, 6),)),
    Relacion("cobre", "tipo-cambio", "transmision", "Un cobre más alto puede aumentar la oferta de dólares; las tasas o el riesgo global pueden dominar."),
    Relacion("tipo-cambio", "inflacion", "transmision", "Una depreciación puede traspasarse a los bienes transables, con magnitud y rezago variables."),
    # Volatilidad → opciones → griegas → coberturas
    Relacion("vol-implicita", "opcion", "matematica", "Es el insumo no observable del modelo: a mayor volatilidad, mayor prima.", ((V4, 2), (V4, 8))),
    Relacion("tipo-cambio", "opcion", "matematica", "En una opción USD/CLP el spot es un insumo directo: su efecto lo mide la delta.", ((V4, 2), (V4, 9))),
    Relacion("tpm", "opcion", "matematica", "Las tasas entran por el forward y el descuento (rho); en USD/CLP cuenta el diferencial entre ambas monedas.", ((V4, 2), (V4, 9))),
    Relacion("tipo-cambio", "vol-realizada", "medicion", "La volatilidad realizada del dólar observado se calcula con sus cambios diarios."),
    Relacion("spread-credito", "vol-implicita", "transmision", "En episodios de tensión financiera suelen subir a la vez los spreads y la volatilidad implícita; no siempre ocurre."),
    Relacion("fed-funds", "forward-accion", "matematica", "El costo de financiamiento en dólares encarece el forward de una acción estadounidense.", ((V1, 5),)),
    Relacion("cobre", "futuro", "matematica", "El spot de la materia prima, más financiamiento y almacenamiento menos conveniencia, da el precio teórico.", ((V5, 2),)),
    Relacion("vol-realizada", "vol-implicita", "medicion", "La realizada es una referencia, no un sustituto: mira el pasado y no incluye primas.", ((V4, 8),)),
    Relacion("black-scholes", "opcion", "matematica", "Traduce spot, strike, tasas, plazo y volatilidad en una prima.", ((V4, 2), (FED_MAN, 613))),
    Relacion("opcion", "delta", "matematica", "La delta es la derivada del valor respecto del subyacente.", ((V4, 9),)),
    Relacion("delta", "gamma", "matematica", "Gamma es la derivada de la delta: con gamma alta hay que recalibrar la cobertura más seguido.", ((V4, 9),)),
    Relacion("opcion", "vega", "matematica", "La vega mide la exposición a la volatilidad implícita.", ((V4, 9),)),
    Relacion("opcion", "theta", "matematica", "Comprar opciones suele costar valor temporal cada día.", ((V4, 9),)),
    Relacion("forward-accion", "futuro", "matematica", "Con tasas deterministas coinciden sus precios; difieren en que el futuro liquida a diario.", ((V5, 3), (V5, 4))),
    # Riesgos, métricas
    Relacion("irs", "pv01", "matematica", "El PV01 mide cuánto cambia el swap por cada punto básico de la curva.", ((V2, 8),)),
    Relacion("pv01", "riesgo-tasa", "medicion", "Permite dimensionar la cobertura: posiciones con PV01 opuesto se compensan ante movimientos paralelos pequeños.", ((V2, 8),)),
    Relacion("fra", "riesgo-tasa", "medicion", "Fija el costo de un período futuro: cubre a quien tomará deuda a tasa flotante.", ((FED_MAN, 587),)),
    Relacion("vol-realizada", "var", "medicion", "El VaR paramétrico depende directamente de la volatilidad."),
    Relacion("correlacion", "var", "matematica", "El riesgo de una cartera depende de las covarianzas, no solo de cada volatilidad."),
    Relacion("spread-credito", "riesgo-contraparte", "medicion", "Spreads más altos indican mayor compensación exigida por riesgo de incumplimiento y liquidez."),
    # Regulación
    Relacion("irs", "ran-21-6", "regulatoria", "Para un banco en Chile genera un equivalente de crédito: valor razonable positivo más un factor por plazo sobre el nocional.", ((CMF_CRED, 2), (CMF_CRED, 3))),
    Relacion("swap-uf", "ran-21-6", "regulatoria", "Se trata como contrato sobre tasas de interés o inflación en la tabla de factores del numeral 2.3.", ((CMF_CRED, 2), (CMF_CRED, 3))),
    Relacion("fra", "ran-21-6", "regulatoria", "Los acuerdos de tasa forward figuran entre los contratos sobre tasas de interés.", ((CMF_CRED, 3),)),
    Relacion("ccs", "ran-21-6", "regulatoria", "Figura entre los contratos sobre monedas, con factores mayores; si hay varios intercambios de nocional, la norma ajusta el factor.", ((CMF_CRED, 2), (CMF_CRED, 3))),
    Relacion("forward-fx", "ran-21-6", "regulatoria", "Figura entre los contratos sobre monedas extranjeras; el factor depende de la canasta y del plazo.", ((CMF_CRED, 2), (CMF_CRED, 3))),
    Relacion("riesgo-contraparte", "ran-21-6", "regulatoria", "El numeral 5.1 reconoce la compensación bilateral bajo convenio marco reconocido por el Banco Central.", ((CMF_CRED, 21), (CMF_CRED, 22))),
    Relacion("riesgo-tasa", "ran-21-7", "regulatoria", "Cargo general y específico por tasa de interés del libro de negociación.", ((CMF_MERC, 3), (CMF_MERC, 7))),
    Relacion("riesgo-cambiario", "ran-21-7", "regulatoria", "Cargo sobre la posición neta por moneda, incluidos los derivados y la delta de las opciones.", ((CMF_MERC, 7), (CMF_MERC, 8))),
    Relacion("gamma", "ran-21-7", "regulatoria", "El método delta-plus agrega cargos por gamma (solo impactos netos negativos).", ((CMF_MERC, 10), (CMF_MERC, 11))),
    Relacion("vega", "ran-21-7", "regulatoria", "El cargo por vega aplica un ajuste de 25 % sobre la volatilidad del subyacente.", ((CMF_MERC, 11),)),
    Relacion("ran-21-6", "ran-21-1", "regulatoria", "Los activos ponderados por riesgo se comparan con el patrimonio efectivo.", ((CMF_CRED, 1), (CMF_PAT, 1))),
    Relacion("ran-21-7", "ran-21-1", "regulatoria", "Ídem para riesgo de mercado.", ((CMF_MERC, 1), (CMF_PAT, 1))),
    Relacion("ran-21-8", "ran-21-1", "regulatoria", "Ídem para riesgo operacional.", ((CMF_OPE, 1), (CMF_PAT, 1))),
    Relacion("ran-21-6", "sa-ccr", "regulatoria", "NO son equivalentes: el 21-6 usa valor razonable más un factor sobre el nocional (equivalente de crédito); SA-CCR es el estándar de Basilea (aquí, en su implementación de EE. UU.).", ((CMF_CRED, 2), (SACCR, 14))),
    Relacion("uf", "cnc", "regulatoria", "La reajustabilidad en UF de operaciones en moneda chilena autorizadas no se trata como derivado incorporado (bancos).", ((CMF_CONT, 6),)),
    Relacion("riesgo-tasa", "cnc", "regulatoria", "En coberturas, el Compendio describe la opción entre los requisitos de la NIIF 9 y los de la NIC 39, sin reproducirlos.", ((CMF_CONT, 11),)),
    Relacion("riesgo-modelo", "sr-26-2", "regulatoria", "Guía de EE. UU.: validar, vigilar y no usar un modelo fuera de su propósito. No rige en Chile.", ((FED_MOD, 1), (FED_MOD, 9))),
    Relacion("black-scholes", "riesgo-modelo", "medicion", "Sus supuestos (volatilidad constante, tasas deterministas) no se cumplen exactamente: hay que conocer sus límites.", ((V4, 11),)),
]


# ---------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------
def relaciones_de(nodo_id: str) -> list[tuple[Relacion, Nodo, bool]]:
    """[(relación, el otro nodo, es de salida)] de un nodo."""
    return ([(r, NODOS[r.destino], True) for r in RELACIONES if r.origen == nodo_id]
            + [(r, NODOS[r.origen], False) for r in RELACIONES if r.destino == nodo_id])


def nodo_del_instrumento(instrumento: str) -> Nodo | None:
    return next((n for n in NODOS.values() if instrumento in n.motor), None)


def enlace(nodo: Nodo) -> str:
    return f"?s=investigacion&p=investigador&c={nodo.id}"


def texto_dato(nodo: Nodo, macro) -> str:
    """«4.52 % (oct 2026)» con el último dato observado de la base, o vacío si el nodo no tiene serie o no hay datos."""
    if not nodo.serie or macro is None:
        return ""
    from fri import panoramas as p
    s = p.serie_macro(macro, nodo.serie)
    if s.empty:
        return ""
    mensual = len(s) > 3 and s.index.to_series().diff().dt.days.median() > 20
    return f"{p.c.num(float(s.iloc[-1]), 2)} {nodo.unidad} ({p._fecha(s.index[-1], mensual)})"


def lineas(nodo: Nodo, macro=None, tipos: tuple[str, ...] | None = None) -> list[str]:
    """Una línea Markdown por relación, agrupable por tipo, con enlace al otro concepto y su dato actual."""
    salida = []
    for r, otro, hacia in relaciones_de(nodo.id):
        if tipos and r.tipo not in tipos:
            continue
        dato = texto_dato(otro, macro)
        par = f"{nodo.nombre} → **[{otro.nombre}]({enlace(otro)})**" if hacia else f"**[{otro.nombre}]({enlace(otro)})** → {nodo.nombre}"
        salida.append(f"- {par}{f' · hoy {dato}' if dato else ''}. {r.explicacion} _{TIPOS[r.tipo]}._")
    return salida


def bloque(ids: list[str], macro=None, titulo: str = "Conexiones: con qué se relaciona", conservar_en_fri2: bool = False) -> None:
    """Desplegable con las conexiones de los conceptos de una pantalla financiera (texto y enlaces; nunca un diagrama)."""
    import os
    fri2 = os.environ.get("FRI_INTERFAZ", "").strip().lower() == "fri2"   # FRI 2.0: misma información, sin exponer la red
    if fri2 and not conservar_en_fri2:   # 10-12-2026: en FRI 2.0 no se muestra (salvo Banca, que se mantiene); los conceptos
        return                          # ya se explican en el cuadro al pasar el cursor
    if fri2 and titulo == "Conexiones: con qué se relaciona":
        titulo = "Conceptos relacionados"
    with st.expander(titulo):
        for i in ids:
            n = NODOS[i]
            dato = texto_dato(n, macro)
            st.markdown(f"**[{html.escape(n.nombre)}]({enlace(n)})**{f' · {dato}' if dato else ''}: {n.definicion}")
            st.markdown("\n".join(lineas(n, macro)))
        st.caption("Los mecanismos de transmisión económica son posibles, no automáticos. Abre un concepto para ver su definición, sus fuentes y su metodología."
                   if fri2 else
                   "Cada relación está escrita y tipificada en FRI. Los mecanismos de transmisión económica son posibles, no automáticos. Abre un concepto para ver sus fuentes.")


# Conceptos que encabezan cada pantalla (fri/macro.py y fri/riesgo.py)
POR_PANTALLA = {
    "Actividad": ["actividad"], "Inflación": ["inflacion", "uf", "tasa-real"], "Mercado laboral": ["desempleo"],
    "Política monetaria": ["tpm", "expectativas-tasa"], "Sector externo": ["tipo-cambio", "cobre"],
    "Condiciones financieras": ["curva-soberana", "curva-derivados", "spread-credito"],
    "riesgo": ["var", "vol-realizada"], "correlaciones": ["correlacion"],
}
