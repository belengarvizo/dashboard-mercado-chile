"""Credit Default Swap single-name (V-6). Modelo propio; NO se declara equivalente al ISDA CDS
Standard Model (ver docs/FUNDAMENTOS_V6.md y docs/FUENTES_V6.md).

Notación: N nocional; R recuperación (SUPUESTO declarado); c cupón contractual; DF(t)
descuento; Q(t) supervivencia neutral al riesgo; h intensidad; t₀ = inicio de la protección
(por defecto la fecha valor); períodos de prima i = [s_i, e_i) con pago en p_i y fracción τ_i.

Pata de protección (por unidad de nocional):
    Prot = (1 − R) · ∫_{t₀}^{T} DF(u)·h(u)·Q(u) du
Pata de primas por unidad de cupón (RPV01):
    RPV01_sucio = Σ_i τ_i·DF(p_i)·Q(e_i)                      (cupón completo si sobrevive a e_i)
                + Σ_i ∫_{max(s_i,t₀)}^{e_i} τ(s_i,u)·DF(u)·h(u)·Q(u) du   (prima devengada en default)
    RPV01_limpio = RPV01_sucio − τ(s_actual, fecha valor)     (se descuenta lo ya devengado)
Valores (posición compradora de protección; la vendedora es el negativo):
    V_sucio  = N·(Prot − c·RPV01_sucio)
    V_limpio = N·(Prot − c·RPV01_limpio) = V_sucio + Devengado,  Devengado = N·c·τ(s_actual, fv)
    Spread par (de equilibrio) s* = Prot / RPV01_limpio   →  V_limpio(c = s*) = 0
    Upfront (fracción del nocional, pagado por el comprador) = Prot − c·RPV01_limpio = V_limpio/N

Integración: grilla con cada ``paso_dias`` días más los nodos de la curva de crédito y de la
curva de descuento (si la curva los expone), y los extremos de cada período; en cada subintervalo h es constante y DF se toma log-lineal entre
extremos (tasa forward constante), y las integrales se evalúan en forma CERRADA. Es exacta
para curvas de descuento log-lineales en DF con nodos en fechas (CurvaPlana, CurvaInterpolada
LOG_LINEAL_DF); para otras interpolaciones el error es de discretización diaria.
La fracción de devengo dentro de un período se interpola linealmente en el tiempo ACT/365F
(exacto para conteos ACT/xxx; aproximado para 30/360).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Sequence

from .._validacion import validar_finito, validar_positivo
from ..curvas.curva import CurvaDescuento
from ..errores import ErrorConvencion, ErrorDatosMercado
from ..fechas.conteo_dias import ConteoDias, fraccion_anio
from ..flujos.cronograma import Periodo
from ..instrumentos.base import Instrumento, Valoracion
from ..mercado import Mercado
from .supervivencia import CurvaSupervivencia, MedidaProbabilidad


class ConvencionTiempo(Enum):
    """Origen de los tiempos de RIESGO (no cambia el descuento de los pagos en sus fechas).

    INICIO_DE_DIA (predeterminada, motor genérico): una fecha d es el inicio del día d.
    FIN_DE_DIA (convención de ISDA): una fecha d es el FIN del día d. El riesgo empieza al fin
    de la fecha valor ("credit risk begins at the end of the trade date", Standard CDS
    Examples), la protección cubre hasta el fin de su último día y cada cupón se condiciona a
    sobrevivir al fin de su último día de devengo. En el motor equivale a medir las fechas de
    riesgo un día antes; el devengado de la fecha valor incluye ese día.
    """

    INICIO_DE_DIA = "inicio del día"
    FIN_DE_DIA = "fin del día (ISDA)"


class DevengoEnDefault(Enum):
    """Devengo pagado en default.

    CONTINUO (predeterminado): devengo hasta el instante del default.
    MEDIO_DIA_ISDA: medio día adicional (ω = 1/730 año), la fórmula "original ISDA" (v1.8.1 y
    anteriores; la corrección de Markit v1.8.2 usa ω = 0). Fuente: OpenGamma Strata,
    ``AccrualOnDefaultFormula`` (fuente secundaria). Identificada además porque reproduce los
    RFR Test Grids USD de jun-2022 a precisión de máquina (INFORME_VALIDACION_ISDA.md).
    """

    CONTINUO = 0.0
    MEDIO_DIA_ISDA = 1.0 / 730.0


class LadoProteccion(Enum):
    COMPRADOR = 1   # paga primas, recibe protección: gana si el crédito empeora
    VENDEDOR = -1


def _integral_cerrada(lam: float, delta: float, c: float = 0.0) -> tuple[float, float]:
    """(∫₀^Δ e^{−λx}dx, ∫₀^Δ (c + x)·e^{−λx}dx) en forma cerrada, estable para λΔ → 0."""
    z = lam * delta
    if abs(z) < 1e-8:
        i0 = delta * (1 - z / 2 + z * z / 6)
        i1 = delta * delta * (0.5 - z / 3 + z * z / 8)
    else:
        e = math.exp(-z)
        i0 = (1 - e) / lam
        i1 = (1 - e * (1 + z)) / (lam * lam)
    return i0, c * i0 + i1


def _grilla(fv: date, a: date, b: date, extra: Sequence[date], paso: int) -> list[date]:
    puntos = {a, b} | {d for d in extra if a < d < b}
    d = a
    while d < b:
        puntos.add(d)
        d += timedelta(days=paso)
    return sorted(puntos)


@dataclass(frozen=True)
class CDS(Instrumento):
    curva_descuento: str
    curva_credito: str
    periodos: tuple[Periodo, ...]
    nocional: float
    cupon: float
    recuperacion: float
    lado: LadoProteccion = LadoProteccion.COMPRADOR
    inicio_proteccion: date | None = None
    conteo: ConteoDias = ConteoDias.ACT_360
    prima_devengada_en_default: bool = True
    moneda: str = "USD"
    paso_dias: int = 1
    convencion_tiempo: ConvencionTiempo = ConvencionTiempo.INICIO_DE_DIA
    devengo_en_default: DevengoEnDefault = DevengoEnDefault.CONTINUO

    def __post_init__(self) -> None:
        object.__setattr__(self, "periodos", tuple(self.periodos))
        if not self.periodos:
            raise ErrorConvencion("el CDS requiere al menos un período de prima")
        object.__setattr__(self, "nocional", validar_positivo("nocional", self.nocional))
        object.__setattr__(self, "cupon", validar_finito("cupon", self.cupon))
        r = validar_finito("recuperacion", self.recuperacion)
        if not 0.0 <= r < 1.0:
            raise ErrorConvencion("la recuperación debe estar en [0, 1)")

    def descripcion(self) -> str:
        lado = "compra" if self.lado is LadoProteccion.COMPRADOR else "venta"
        return (f"CDS {lado} de protección {self.curva_credito} N={self.nocional:,.0f} cupón {self.cupon * 1e4:.0f} pb "
                f"vto {self.periodos[-1].fin_devengo} (R={self.recuperacion:.0%})")

    def con_cupon(self, cupon: float) -> "CDS":
        import dataclasses
        return dataclasses.replace(self, cupon=cupon)

    @property
    def vencimiento(self) -> date:
        return self.periodos[-1].fin_devengo

    # ------------------------------------------------------------------ insumos
    def _curvas(self, mercado: Mercado) -> tuple[CurvaDescuento, CurvaSupervivencia]:
        cd = mercado.curva(self.curva_descuento)
        cc = mercado.curva_credito(self.curva_credito)
        if not isinstance(cc, CurvaSupervivencia):
            raise ErrorDatosMercado("la curva de crédito no es una CurvaSupervivencia")
        if cc.medida is not MedidaProbabilidad.NEUTRAL_AL_RIESGO:
            raise ErrorDatosMercado("para valorizar se requieren probabilidades NEUTRALES AL RIESGO, no físicas")
        return cd, cc

    def _t0(self, mercado: Mercado) -> date:
        t0 = self.inicio_proteccion or mercado.fecha_valor
        return max(t0, mercado.fecha_valor)

    def _r(self, d: date, fv: date, limitar: bool = True) -> date:
        """Fecha de riesgo: con FIN_DE_DIA, el inicio del día d es el fin del día d − 1.
        ``limitar=False`` solo para el origen del devengo, que puede ser anterior a la fecha valor."""
        if self.convencion_tiempo is ConvencionTiempo.FIN_DE_DIA:
            d = d - timedelta(days=1)
            return max(d, fv) if limitar else d
        return d

    def _corte_devengado(self, fv: date) -> date:
        """Fecha (exclusiva) hasta la que se cuenta el devengado: con FIN_DE_DIA incluye la fecha valor."""
        return fv + timedelta(days=1) if self.convencion_tiempo is ConvencionTiempo.FIN_DE_DIA else fv

    def _puntos(self, cd: CurvaDescuento, cc: CurvaSupervivencia, a: date, b: date):
        """Grilla con tiempos ACT/365F (días/365, idéntico a la curva), DF y Q precalculados."""
        fv = cd.fecha_valor
        # puntos de cambio: nodos de crédito (cambio de h) y nodos de descuento (cambio de forward)
        nodos = tuple(cc.fechas) + tuple(getattr(cd, "fechas", ()))
        ts = [(d - fv).days / 365.0 for d in _grilla(fv, a, b, nodos, self.paso_dias)]
        return ts, [cd.df_t(t) for t in ts], [cc.supervivencia_t(t) for t in ts]

    def _integrar(self, cd: CurvaDescuento, cc: CurvaSupervivencia, a: date, b: date) -> float:
        """∫_a^b DF(u)·h(u)·Q(u) du (densidad descontada de default)."""
        if b <= a:
            return 0.0
        ts, dfs, qs = self._puntos(cd, cc, a, b)
        total = 0.0
        for k in range(len(ts) - 1):
            delta = ts[k + 1] - ts[k]
            f = math.log(dfs[k] / dfs[k + 1]) / delta
            h = cc.intensidad_t(0.5 * (ts[k] + ts[k + 1]))
            i0, _ = _integral_cerrada(h + f, delta)
            total += h * dfs[k] * qs[k] * i0
        return total

    # ------------------------------------------------------------------ patas
    def pata_proteccion(self, mercado: Mercado) -> float:
        """Por unidad de nocional."""
        cd, cc = self._curvas(mercado)
        fv = mercado.fecha_valor
        return (1.0 - self.recuperacion) * self._integrar(cd, cc, self._r(self._t0(mercado), fv),
                                                          self._r(self.vencimiento, fv))

    def _tau(self, a: date, b: date) -> float:
        return fraccion_anio(a, b, self.conteo, vencimiento=self.vencimiento)

    def rpv01_sucio(self, mercado: Mercado) -> float:
        cd, cc = self._curvas(mercado)
        fv, t0 = mercado.fecha_valor, self._t0(mercado)
        total = 0.0
        for p in self.periodos:
            if p.fecha_pago <= fv or p.fin_devengo <= t0:
                continue
            tau = self._tau(p.inicio_devengo, p.fin_devengo)
            total += tau * cd.df(p.fecha_pago) * cc.supervivencia(self._r(p.fin_devengo, fv))
            if self.prima_devengada_en_default:
                k = tau / (fraccion_anio(p.inicio_devengo, p.fin_devengo, ConteoDias.ACT_365F))
                desde = self._r(max(p.inicio_devengo, t0), fv)
                # el devengo se mide desde el inicio del período (aunque sea anterior a fv)
                total += self._integrar_devengo(cd, cc, desde, self._r(p.fin_devengo, fv),
                                                self._r(p.inicio_devengo, fv, limitar=False), k)
        return total

    def _integrar_devengo(self, cd, cc, a: date, b: date, s: date, k: float) -> float:
        if b <= a:
            return 0.0
        tiempos, dfs, qs = self._puntos(cd, cc, a, b)
        t_s = (s - cd.fecha_valor).days / 365.0  # puede ser negativo si el período empezó antes de fv
        total = 0.0
        for j in range(len(tiempos) - 1):
            delta = tiempos[j + 1] - tiempos[j]
            f = math.log(dfs[j] / dfs[j + 1]) / delta
            h = cc.intensidad_t(0.5 * (tiempos[j] + tiempos[j + 1]))
            _, i1 = _integral_cerrada(h + f, delta, tiempos[j] - t_s + self.devengo_en_default.value)
            total += h * dfs[j] * qs[j] * k * i1
        return total

    def fraccion_devengada(self, mercado: Mercado) -> float:
        """τ(s_actual, corte) del período en curso; corte = fv (INICIO_DE_DIA) o fv + 1 día
        (FIN_DE_DIA: el devengado incluye la fecha valor). 0 si el corte coincide con un inicio."""
        corte = self._corte_devengado(mercado.fecha_valor)
        for p in self.periodos:
            if p.inicio_devengo < corte < p.fin_devengo:
                return self._tau(p.inicio_devengo, corte)
        return 0.0

    def rpv01_limpio(self, mercado: Mercado) -> float:
        return self.rpv01_sucio(mercado) - self.fraccion_devengada(mercado)

    def spread_par(self, mercado: Mercado) -> float:
        a = self.rpv01_limpio(mercado)
        if a <= 0:
            raise ErrorDatosMercado("RPV01 no positivo: no hay spread par")
        return self.pata_proteccion(mercado) / a

    def upfront(self, mercado: Mercado) -> float:
        """Upfront limpio por unidad de nocional, pagado por el comprador (negativo: lo recibe)."""
        return self.pata_proteccion(mercado) - self.cupon * self.rpv01_limpio(mercado)

    def upfront_en_fecha(self, mercado: Mercado, fecha_pago: date) -> float:
        """Importe del upfront limpio (fracción del nocional, comprador) pagadero en ``fecha_pago``
        (p. ej. la fecha de liquidación): valor presente en la fecha valor dividido por
        DF(fecha_pago). Es el importe que se paga, no su valor presente; con tasas
        deterministas ambos difieren solo por el descuento entre la fecha valor y el pago."""
        if fecha_pago < mercado.fecha_valor:
            raise ErrorConvencion("la fecha de pago del upfront no puede ser anterior a la fecha valor")
        cd, _ = self._curvas(mercado)
        return self.upfront(mercado) / cd.df(fecha_pago)

    def upfront_limpio_en_liquidacion(self, mercado: Mercado, fecha_liquidacion: date) -> float:
        """Upfront limpio por unidad (comprador) según la convención de cotización de ISDA:
        valor SUCIO llevado a la fecha de liquidación, más el devengado SIN descontar ("riskless
        accrued in settlement date dollars", Standard CDS Examples, supuesto 4). Difiere de
        ``upfront_en_fecha`` solo en que el devengado no se capitaliza."""
        if fecha_liquidacion < mercado.fecha_valor:
            raise ErrorConvencion("la fecha de liquidación no puede ser anterior a la fecha valor")
        cd, _ = self._curvas(mercado)
        sucio = self.pata_proteccion(mercado) - self.cupon * self.rpv01_sucio(mercado)
        return sucio / cd.df(fecha_liquidacion) + self.cupon * self.fraccion_devengada(mercado)

    def importe_liquidacion(self, mercado: Mercado, fecha_liquidacion: date) -> float:
        """Importe efectivo en la liquidación (moneda), con signo de la POSICIÓN: lo que recibe
        (+) o paga (−) el titular. Comprador: paga N·(upfront limpio − devengado) = N·sucio/DF(S)
        ("Cash Settlement Amount" = N·CU − devengado, visto desde quien paga)."""
        u = self.upfront_limpio_en_liquidacion(mercado, fecha_liquidacion)
        return -self.lado.value * self.nocional * (u - self.cupon * self.fraccion_devengada(mercado))

    def devengado(self, mercado: Mercado) -> float:
        return self.nocional * self.cupon * self.fraccion_devengada(mercado)

    def valor_sucio_comprador(self, mercado: Mercado) -> float:
        return self.nocional * (self.pata_proteccion(mercado) - self.cupon * self.rpv01_sucio(mercado))

    def salto_a_default(self, mercado: Mercado) -> float:
        """Cambio de valor si el default ocurre ahora (posición del instrumento).

        El comprador recibe N·(1 − R) y paga la prima devengada (si aplica); pierde el valor actual.
        """
        dev = self.devengado(mercado) if self.prima_devengada_en_default else 0.0
        valor_post = self.nocional * (1.0 - self.recuperacion) - dev
        return self.lado.value * (valor_post - self.valor_sucio_comprador(mercado))

    def valorizar(self, mercado: Mercado) -> Valoracion:
        prot, rs, rl = self.pata_proteccion(mercado), self.rpv01_sucio(mercado), self.rpv01_limpio(mercado)
        sucio = self.nocional * (prot - self.cupon * rs)
        limpio = self.nocional * (prot - self.cupon * rl)
        s = self.lado.value
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=self.moneda,
            valor=s * sucio,
            precio_contratacion=prot / rl if rl > 0 else float("nan"),
            unidad_precio="spread par (de equilibrio), decimal anual",
            componentes={
                "pata_proteccion_por_unidad": prot,
                "rpv01_sucio": rs,
                "rpv01_limpio": rl,
                "cupon_contractual": self.cupon,
                "valor_sucio": s * sucio,
                "valor_limpio": s * limpio,
                "devengado": s * (-self.devengado(mercado)),
                "upfront_limpio_por_unidad_comprador": prot - self.cupon * rl,
                "puntos_upfront_comprador": 100.0 * (prot - self.cupon * rl),
            },
        )
