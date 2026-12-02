"""Opciones sobre acciones y sobre divisas: europeas y americanas (V-4).

Precio de contratación y valor de mercado
-----------------------------------------
* Precio de contratación: la prima justa hoy por unidad de subyacente (lo que se
  pagaría hoy por una opción nueva con iguales condiciones).
* Valor de mercado de una opción existente: signo·cantidad·prima de hoy. La prima
  pagada al contratar es un costo pasado y no entra en el valor.

Opción sobre acción: régimen de dividendos (explícito, nunca mezclado)
---------------------------------------------------------------------
SIN_DIVIDENDOS  ni q ni dividendos discretos en el Mercado.
CONTINUO        rendimiento q (Mercado.rendimientos_dividendo): BSM con q; árbol con q.
DISCRETO        dividendos en efectivo (Mercado.dividendos, fecha ex en (fv, T]):
                modelo "en custodia" (escrowed): S* = S − VP(D) con DF de la curva en la
                fecha de pago; europea = Black sobre F = S*/DF(T); americana = árbol CRR
                con el precio cayendo en cada fecha ex (ver modelos.binomial).
Si el mercado trae ambos (q y dividendos discretos) se lanza error. CONTINUO y
DISCRETO no son equivalentes exactos.

Modelo, griegas y volatilidad implícita (coherencia)
----------------------------------------------------
``modelo()`` dice con qué modelo se valoriza el instrumento. Las griegas y la
volatilidad implícita se obtienen SIEMPRE con ese mismo modelo:
* ``griegas()`` analíticas: solo si el precio sale de la fórmula cerrada BSM/GK sin
  dividendos discretos. Si el precio sale del árbol (americana o europea forzada al
  árbol) o del modelo en custodia, se lanza error y se deben usar
  ``griegas_numericas()``, que revalorizan con el mismo ``valorizar``.
* ``volatilidad_implicita(mercado, prima)``: Black sobre el forward (BSM, GK o en
  custodia) para la fórmula cerrada; volatilidad del árbol CRR (con sus pasos) para
  el árbol. Se devuelve junto con el nombre del modelo, porque una misma prima da
  volatilidades distintas en modelos distintos.

Tasas: r = tasa cero continua de la curva de descuento al vencimiento
(r = −ln DF(T)/T). El árbol usa esa tasa constante (supuesto declarado).
Volatilidad: Mercado.volatilidades[subyacente] (plana por subyacente).

Opción sobre divisa (Garman-Kohlhagen): par BASE/COTIZADA, volatilidad
Mercado.volatilidades[par], F = S·DF_base(T)/DF_cotizada(T), prima en moneda
cotizada por unidad de base. Americana: árbol CRR con q = r_base.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from enum import Enum

from .._validacion import validar_fecha, validar_positivo
from ..curvas.desplazamientos import DesplazamientoParalelo
from ..errores import ErrorConvencion, ErrorDatosMercado
from ..mercado import Mercado
from ..modelos.binomial import crr, volatilidad_implicita_crr
from ..modelos.black import Griegas, TipoOpcion, black_forward, bsm, garman_kohlhagen, volatilidad_implicita
from .base import Instrumento, Posicion, Valoracion


class Ejercicio(Enum):
    EUROPEO = "europeo"
    AMERICANO = "americano"


class RegimenDividendos(Enum):
    SIN_DIVIDENDOS = "sin dividendos"
    CONTINUO = "rendimiento continuo"
    DISCRETO = "dividendos discretos (en custodia)"


@dataclass(frozen=True)
class VolatilidadImplicita:
    sigma: float
    modelo: str


_NAN = float("nan")
_SALTO_SPOT, _SALTO_VOL, _SALTO_PB = 1e-4, 1e-4, 1.0


def _tiempo_y_tasa(curva, fecha_valor: date, vencimiento: date) -> tuple[float, float, float]:
    if vencimiento < fecha_valor:
        raise ErrorConvencion("la opción ya venció")
    t = curva.tiempo(vencimiento)
    df = curva.df(vencimiento)
    r = -math.log(df) / t if t > 0 else 0.0
    return t, df, r


def _escalar(g: Griegas, factor: float) -> Griegas:
    return Griegas(*(factor * x for x in (g.precio, g.delta, g.gamma, g.vega, g.theta, g.rho, g.rho_q)))


def _griegas_por_revaluacion(inst, mercado: Mercado, clave_spot: str, clave_vol: str,
                             curva_r: str, curva_q: str | None) -> Griegas:
    """Delta, gamma, vega, rho (y rho_q si hay curva) por diferencias centrales sobre ``valorizar``.

    Usa el mismo modelo que la valorización. theta queda en NaN (se obtiene del modelo
    con T desplazado; ver docs/FUNDAMENTOS_V4.md §8).
    """
    v = lambda m: inst.valorizar(m).valor  # noqa: E731
    s = mercado.spot(clave_spot)
    h = s * _SALTO_SPOT
    v0, v_up, v_dn = v(mercado), v(mercado.con_spot(clave_spot, s + h)), v(mercado.con_spot(clave_spot, s - h))
    sig = mercado.volatilidad(clave_vol)
    hv = min(_SALTO_VOL, sig / 2) if sig > 0 else _SALTO_VOL
    vega = (v(mercado.con_volatilidad(clave_vol, sig + hv)) - v(mercado.con_volatilidad(clave_vol, max(sig - hv, 0.0)))) \
        / (sig + hv - max(sig - hv, 0.0))

    def rho_de(curva: str) -> float:
        c = mercado.curva(curva)
        up = v(mercado.con_curva(curva, c.desplazada(DesplazamientoParalelo(_SALTO_PB))))
        dn = v(mercado.con_curva(curva, c.desplazada(DesplazamientoParalelo(-_SALTO_PB))))
        return (up - dn) / (2 * _SALTO_PB * 1e-4)

    return Griegas(v0, (v_up - v_dn) / (2 * h), (v_up - 2 * v0 + v_dn) / (h * h), vega, _NAN,
                   rho_de(curva_r), rho_de(curva_q) if curva_q else _NAN)


@dataclass(frozen=True)
class OpcionAccion(Instrumento):
    subyacente: str
    moneda: str
    curva_descuento: str
    fecha_vencimiento: date
    strike: float
    tipo: TipoOpcion
    ejercicio: Ejercicio = Ejercicio.EUROPEO
    cantidad: float = 1.0
    posicion: Posicion = Posicion.LARGA
    pasos_arbol: int = 500
    usar_arbol_en_europea: bool = False

    def __post_init__(self) -> None:
        validar_fecha("fecha_vencimiento", self.fecha_vencimiento)
        object.__setattr__(self, "strike", validar_positivo("strike", self.strike))
        object.__setattr__(self, "cantidad", validar_positivo("cantidad", self.cantidad))

    def descripcion(self) -> str:
        lado = "compra" if self.posicion is Posicion.LARGA else "venta"
        return (f"{lado} {self.cantidad:g} {self.tipo.name.lower()} {self.ejercicio.value} {self.subyacente} "
                f"K={self.strike:g} vto {self.fecha_vencimiento}")

    def regimen(self, mercado: Mercado) -> RegimenDividendos:
        q = mercado.rendimiento_dividendo_de(self.subyacente)
        divs = [d for d in mercado.dividendos_de(self.subyacente)
                if mercado.fecha_valor < d.fecha_ex <= self.fecha_vencimiento]
        if q is not None and mercado.dividendos_de(self.subyacente):
            raise ErrorDatosMercado(f"{self.subyacente}: dividendos discretos y rendimiento continuo a la vez; elija uno")
        if q is not None:
            return RegimenDividendos.CONTINUO
        return RegimenDividendos.DISCRETO if divs else RegimenDividendos.SIN_DIVIDENDOS

    def _usa_arbol(self) -> bool:
        return self.ejercicio is Ejercicio.AMERICANO or self.usar_arbol_en_europea

    def modelo(self, mercado: Mercado) -> str:
        reg = self.regimen(mercado)
        if self._usa_arbol():
            return f"árbol CRR {self.ejercicio.value} ({self.pasos_arbol} pasos; {reg.value})"
        if reg is RegimenDividendos.DISCRETO:
            return "Black sobre forward con dividendos en custodia"
        return "Black-Scholes-Merton" + (" con dividendo continuo" if reg is RegimenDividendos.CONTINUO else "")

    def _parametros(self, mercado: Mercado) -> dict:
        curva = mercado.curva(self.curva_descuento)
        t, df, r = _tiempo_y_tasa(curva, mercado.fecha_valor, self.fecha_vencimiento)
        regimen = self.regimen(mercado)
        q = mercado.rendimiento_dividendo_de(self.subyacente) if regimen is RegimenDividendos.CONTINUO else 0.0
        divs_arbol, vp_div = [], 0.0
        if regimen is RegimenDividendos.DISCRETO:
            for d in mercado.dividendos_de(self.subyacente):
                if mercado.fecha_valor < d.fecha_ex <= self.fecha_vencimiento:
                    vp = d.monto * curva.df(d.fecha_pago)
                    vp_div += vp
                    t_ex = curva.tiempo(d.fecha_ex)
                    divs_arbol.append((t_ex, vp * math.exp(r * t_ex)))  # monto equivalente en t_ex
        return dict(t=t, df=df, r=r, q=q, s=mercado.spot(self.subyacente), sigma=mercado.volatilidad(self.subyacente),
                    divs_arbol=divs_arbol, vp_div=vp_div)

    def prima(self, mercado: Mercado) -> float:
        p = self._parametros(mercado)
        s, t, q, vp_div, df = p["s"], p["t"], p["q"], p["vp_div"], p["df"]
        if t == 0.0:
            return max(self.tipo.value * (s - self.strike), 0.0)
        if self._usa_arbol():
            return crr(self.tipo, s, self.strike, t, p["r"], q, p["sigma"], self.pasos_arbol,
                       americana=self.ejercicio is Ejercicio.AMERICANO, dividendos=p["divs_arbol"]).precio
        s_neto = s - vp_div
        if s_neto <= 0.0:
            raise ErrorDatosMercado("el valor presente de los dividendos iguala o supera al spot")
        return black_forward(self.tipo, s_neto * math.exp(-q * t) / df, self.strike, t, p["sigma"], df)

    def griegas(self, mercado: Mercado) -> Griegas:
        """Griegas ANALÍTICAS de BSM, escaladas por signo·cantidad. Solo si el precio sale de BSM."""
        if self._usa_arbol():
            raise ErrorConvencion("el precio sale del árbol CRR: use griegas_numericas() para que correspondan al modelo")
        if self.regimen(mercado) is RegimenDividendos.DISCRETO:
            raise ErrorConvencion("con dividendos discretos use griegas_numericas() (la rho incluye el VP de los dividendos)")
        p = self._parametros(mercado)
        g = bsm(self.tipo, p["s"], self.strike, p["t"], p["r"], p["q"], p["sigma"])
        return _escalar(g, self.posicion.signo * self.cantidad)

    def griegas_numericas(self, mercado: Mercado) -> Griegas:
        """Delta, gamma, vega y rho por revaluación con el MISMO modelo de ``valorizar``."""
        return _griegas_por_revaluacion(self, mercado, self.subyacente, self.subyacente, self.curva_descuento, None)

    def volatilidad_implicita(self, mercado: Mercado, prima: float) -> VolatilidadImplicita:
        """σ que reproduce ``prima`` (por unidad) con el modelo con que se valoriza este instrumento."""
        p = self._parametros(mercado)
        if p["t"] == 0.0:
            raise ErrorConvencion("al vencimiento la volatilidad implícita no está definida")
        if self._usa_arbol():
            sigma = volatilidad_implicita_crr(self.tipo, prima, p["s"], self.strike, p["t"], p["r"], p["q"],
                                              self.pasos_arbol, americana=self.ejercicio is Ejercicio.AMERICANO,
                                              dividendos=p["divs_arbol"])
        else:
            f = (p["s"] - p["vp_div"]) * math.exp(-p["q"] * p["t"]) / p["df"]
            sigma = volatilidad_implicita(self.tipo, prima, f, self.strike, p["t"], p["df"])
        return VolatilidadImplicita(sigma, self.modelo(mercado))

    def valorizar(self, mercado: Mercado) -> Valoracion:
        pr = self.prima(mercado)
        p = self._parametros(mercado)
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=self.moneda,
            valor=self.posicion.signo * self.cantidad * pr,
            precio_contratacion=pr,
            unidad_precio=f"{self.moneda} por acción (prima; modelo: {self.modelo(mercado)})",
            componentes={"spot": p["s"], "volatilidad": p["sigma"], "tiempo_act365f": p["t"],
                         "tasa_cero_continua": p["r"], "df_vencimiento": p["df"]},
        )


@dataclass(frozen=True)
class OpcionDivisa(Instrumento):
    par: str
    curva_base: str
    curva_cotizada: str
    fecha_vencimiento: date
    strike: float
    tipo: TipoOpcion
    nocional_base: float
    ejercicio: Ejercicio = Ejercicio.EUROPEO
    posicion: Posicion = Posicion.LARGA
    pasos_arbol: int = 500

    def __post_init__(self) -> None:
        partes = self.par.split("/")
        if len(partes) != 2 or partes[0] == partes[1]:
            raise ErrorConvencion(f"par mal formado: {self.par!r}")
        validar_fecha("fecha_vencimiento", self.fecha_vencimiento)
        object.__setattr__(self, "strike", validar_positivo("strike", self.strike))
        object.__setattr__(self, "nocional_base", validar_positivo("nocional_base", self.nocional_base))

    @property
    def moneda_cotizada(self) -> str:
        return self.par.split("/")[1]

    def descripcion(self) -> str:
        lado = "compra" if self.posicion is Posicion.LARGA else "venta"
        return (f"{lado} {self.tipo.name.lower()} {self.ejercicio.value} {self.par} N={self.nocional_base:g} "
                f"K={self.strike:g} vto {self.fecha_vencimiento}")

    def modelo(self, mercado: Mercado | None = None) -> str:
        if self.ejercicio is Ejercicio.AMERICANO:
            return f"árbol CRR americano ({self.pasos_arbol} pasos; q = tasa de la moneda base)"
        return "Garman-Kohlhagen"

    def _datos(self, mercado: Mercado):
        cc, cb = mercado.curva(self.curva_cotizada), mercado.curva(self.curva_base)
        t, dfc, rc = _tiempo_y_tasa(cc, mercado.fecha_valor, self.fecha_vencimiento)
        dfb = cb.df(self.fecha_vencimiento)
        rb = -math.log(dfb) / t if t > 0 else 0.0
        return mercado.spot(self.par), t, dfc, dfb, rc, rb, mercado.volatilidad(self.par)

    def prima(self, mercado: Mercado) -> float:
        s, t, dfc, dfb, rc, rb, sigma = self._datos(mercado)
        if t == 0.0:
            return max(self.tipo.value * (s - self.strike), 0.0)
        if self.ejercicio is Ejercicio.AMERICANO:
            return crr(self.tipo, s, self.strike, t, rc, rb, sigma, self.pasos_arbol, americana=True).precio
        return black_forward(self.tipo, s * dfb / dfc, self.strike, t, sigma, dfc)

    def griegas(self, mercado: Mercado) -> Griegas:
        """Garman-Kohlhagen (europea): rho = ∂V/∂r_cotizada, rho_q = ∂V/∂r_base; escaladas por signo·N."""
        if self.ejercicio is not Ejercicio.EUROPEO:
            raise ErrorConvencion("el precio sale del árbol CRR: use griegas_numericas()")
        s, t, _dfc, _dfb, rc, rb, sigma = self._datos(mercado)
        return _escalar(garman_kohlhagen(self.tipo, s, self.strike, t, rc, rb, sigma), self.posicion.signo * self.nocional_base)

    def griegas_numericas(self, mercado: Mercado) -> Griegas:
        return _griegas_por_revaluacion(self, mercado, self.par, self.par, self.curva_cotizada, self.curva_base)

    def volatilidad_implicita(self, mercado: Mercado, prima: float) -> VolatilidadImplicita:
        s, t, dfc, dfb, rc, rb, _ = self._datos(mercado)
        if t == 0.0:
            raise ErrorConvencion("al vencimiento la volatilidad implícita no está definida")
        if self.ejercicio is Ejercicio.AMERICANO:
            sigma = volatilidad_implicita_crr(self.tipo, prima, s, self.strike, t, rc, rb, self.pasos_arbol, americana=True)
        else:
            sigma = volatilidad_implicita(self.tipo, prima, s * dfb / dfc, self.strike, t, dfc)
        return VolatilidadImplicita(sigma, self.modelo(mercado))

    def valorizar(self, mercado: Mercado) -> Valoracion:
        p = self.prima(mercado)
        s, t, dfc, dfb, rc, rb, sigma = self._datos(mercado)
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=self.moneda_cotizada,
            valor=self.posicion.signo * self.nocional_base * p,
            precio_contratacion=p,
            unidad_precio=f"{self.moneda_cotizada} por unidad de {self.par.split('/')[0]} (prima; modelo: {self.modelo()})",
            componentes={"spot": s, "forward": s * dfb / dfc, "volatilidad": sigma, "tiempo_act365f": t,
                         "tasa_cotizada": rc, "tasa_base": rb},
        )
