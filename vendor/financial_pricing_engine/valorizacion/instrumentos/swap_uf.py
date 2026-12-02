"""Swap Promedio Cámara en UF: tasa fija REAL contra ICP Real (V-3A).

Estructura
----------
* Nocional en UF; pata fija a tasa real (ACT/360 por defecto, parámetro); pata
  flotante overnight compuesta sobre el **ICP Real** (serie propia, publicada por
  CBF). Los montos de ambas patas están en UF.
* Valor en UF: el swap de V-2 con la curva real (moneda "CLF") que proyecta el
  ICP Real y descuenta montos en UF.
* Valor en CLP: V_CLP = UF(fv) · V_UF. Es el δ2 = "valor de la UF de la fecha de
  valoración" de ComDer (Anexo 3, §646) y de la forma φ·(VF − VV) del Compendio
  de la Superintendencia de Pensiones (II.3.4 c).

Por qué basta UF(fv): un monto X en UF pagado en T vale X·UF(T) pesos en T; su
valor hoy es X·UF_fwd(T)·DF_nom(T) = X·UF(fv)·DF_real(T). La conversión de cada
flujo a pesos con la UF proyectada (``flujos_clp``) debe dar el mismo total; se
informa la diferencia como control de coherencia de las curvas.

Resguardos
----------
* El índice de la pata flotante no puede ser el ICP nominal (no se usa como
  sustituto del ICP Real), y su fijación faltante produce error.
* Las curvas de proyección y descuento deben declarar moneda "CLF"; la curva
  nominal, "CLP". Una curva nominal en el lugar de la real es rechazada.
"""

from __future__ import annotations

import math
import dataclasses
from dataclasses import dataclass
from datetime import date
from enum import Enum

from ..errores import ErrorConvencion, ErrorDatosMercado, ErrorFijacionFaltante
from ..flujos.patas import PataOvernightCompuesta
from ..indices.uf import uf_proyectada
from ..mercado import Mercado
from .base import Instrumento, Valoracion
from .swap import Swap

MONEDA_UF = "CLF"


class FuenteTasaReal(Enum):
    """Fuente de la tasa real de la pata flotante para la parte YA OBSERVADA del período.

    ICP_REAL_PUBLICADO  (predeterminada) serie del ICP Real publicada por CBF.
    ICP_NOMINAL_Y_UF    reconstrucción contractual con fijaciones observadas del ICP nominal y de
                        la UF: factor = (ICP₁/ICP₀)·(UF₀/UF₁), ecuación (2) del EEE N° 133 (BCCh,
                        2020), atribuida al Valorizador SPC de la Bolsa de Santiago. Es una
                        alternativa que debe pactarse; NO es una convención vigente universal.
    En ambos casos la parte FUTURA del período se proyecta con la curva real (no se reconstruye).
    Si falta un dato de la fuente elegida, se lanza error: nunca se usa la otra fuente en su lugar.
    """

    ICP_REAL_PUBLICADO = "ICP Real publicado (CBF)"
    ICP_NOMINAL_Y_UF = "reconstrucción con ICP nominal y UF observados (EEE 133, ec. 2)"


@dataclass(frozen=True)
class FlujoClp:
    fecha_pago: date
    pata: str
    monto_uf: float
    uf: float
    origen_uf: str
    monto_clp: float
    vp_clp: float


@dataclass(frozen=True)
class SwapUF(Instrumento):
    swap: Swap
    curva_nominal: str
    indice_uf: str = "UF"
    indice_icp_nominal: str = "ICP"
    fuente_tasa_real: FuenteTasaReal = FuenteTasaReal.ICP_REAL_PUBLICADO

    def __post_init__(self) -> None:
        if not isinstance(self.swap, Swap):
            raise ErrorConvencion("se esperaba un Swap")
        if not isinstance(self.fuente_tasa_real, FuenteTasaReal):
            raise ErrorConvencion("fuente_tasa_real inválida")
        flot = self.swap.pata_flotante
        if not isinstance(flot, PataOvernightCompuesta):
            raise ErrorConvencion("el SPC en UF requiere una pata overnight compuesta sobre el ICP Real")
        if flot.indice == self.indice_icp_nominal:
            raise ErrorConvencion(
                "la pata flotante usa el ICP nominal; el SPC en UF requiere el ICP Real (no se sustituye uno por otro)"
            )

    def descripcion(self) -> str:
        return f"SPC-UF {self.swap.descripcion()}"

    def _validar_curvas(self, mercado: Mercado) -> None:
        for nombre in (self.swap.curva_descuento, self.swap.pata_flotante.curva_proyeccion):
            if mercado.curva(nombre).moneda != MONEDA_UF:
                raise ErrorDatosMercado(f"la curva {nombre!r} no está declarada en UF ('CLF'); no es una curva real")
        if mercado.curva(self.curva_nominal).moneda != "CLP":
            raise ErrorDatosMercado(f"la curva nominal {self.curva_nominal!r} no está declarada en CLP")

    def _mercado_efectivo(self, mercado: Mercado) -> Mercado:
        """Mercado con la serie del índice real según ``fuente_tasa_real`` (solo fechas observadas)."""
        if self.fuente_tasa_real is FuenteTasaReal.ICP_REAL_PUBLICADO:
            return mercado
        fv = mercado.fecha_valor
        indice = self.swap.pata_flotante.indice
        icp = mercado.fijaciones.get(self.indice_icp_nominal, {})
        uf = mercado.fijaciones.get(self.indice_uf, {})
        for p in self.swap.pata_flotante.periodos:
            if p.fecha_pago <= fv or p.inicio_devengo >= fv:
                continue  # pagado, o totalmente futuro (se proyecta con la curva real)
            for d in (p.inicio_devengo, min(p.fin_devengo, fv)):
                faltan = [n for n, s in ((self.indice_icp_nominal, icp), (self.indice_uf, uf)) if d not in s]
                if faltan:
                    raise ErrorFijacionFaltante(
                        f"reconstrucción ICP nominal y UF: falta {', '.join(faltan)} del {d}; "
                        "no se usa el ICP Real publicado en su lugar")
        reconstruida = {d: icp[d] / uf[d] for d in icp.keys() & uf.keys()}  # escala irrelevante: se usan cocientes
        return dataclasses.replace(mercado, fijaciones={**mercado.fijaciones, indice: reconstruida})

    def flujos_clp(self, mercado: Mercado) -> list[FlujoClp]:
        """Cada flujo en UF convertido a pesos con la UF publicada o proyectada en su fecha de pago."""
        self._validar_curvas(mercado)
        real = mercado.curva(self.swap.curva_descuento)
        nominal = mercado.curva(self.curva_nominal)
        s = self.swap.posicion.signo
        d = self.swap.detalle(self._mercado_efectivo(mercado))
        salida = []
        for nombre, flujos, signo in (("fija", d.flujos_fijos, -s), ("flotante", d.flujos_flotantes, s)):
            for f in flujos:
                pago = f.periodo.fecha_pago
                uf, origen = uf_proyectada(mercado, pago, real, nominal, self.indice_uf)
                monto_clp = signo * f.monto * uf
                salida.append(FlujoClp(pago, nombre, signo * f.monto, uf, origen, monto_clp, monto_clp * nominal.df(pago)))
        return salida

    def valorizar(self, mercado: Mercado) -> Valoracion:
        self._validar_curvas(mercado)
        v = self.swap.valorizar(self._mercado_efectivo(mercado))
        uf0 = mercado.fijacion(self.indice_uf, mercado.fecha_valor)
        valor_clp = v.valor * uf0
        via_flujos = math.fsum(f.vp_clp for f in self.flujos_clp(mercado))
        c = v.componentes
        return Valoracion(
            instrumento=self.descripcion(),
            moneda="CLP",
            valor=valor_clp,
            precio_contratacion=v.precio_contratacion,
            unidad_precio=f"tasa fija REAL simple {self.swap.pata_fija.conteo.value} (fuente: {self.fuente_tasa_real.value})",
            componentes={
                "uf_valoracion": uf0,
                "valor_uf": v.valor,
                "vp_pata_fija_uf": c["vp_pata_fija"],
                "vp_pata_flotante_uf": c["vp_pata_flotante"],
                "devengado_neto_uf": c["devengado_neto"],
                "devengado_neto_clp": c["devengado_neto"] * uf0,
                "valor_limpio_clp": c["valor_limpio"] * uf0,
                "vp_clp_via_uf_proyectada": via_flujos,
                "diferencia_conversion_clp": via_flujos - valor_clp,
            },
        )
