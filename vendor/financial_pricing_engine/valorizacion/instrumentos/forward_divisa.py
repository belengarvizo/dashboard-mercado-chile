"""Forward de divisas (paridad cubierta de tasas de interés).

Notación: par "BASE/COTIZADA"; S = unidades de moneda cotizada por 1 de base, para
liquidación en la fecha spot Ts. Ejemplo: USD/CLP = 950 → 950 CLP por 1 USD.

Fundamento (no arbitraje, paridad cubierta; Hull 2022 cap. 5)
-------------------------------------------------------------
Con DF_b la curva de la moneda base y DF_c la de la cotizada:

  F(T) = S · [DF_b(T)/DF_b(Ts)] / [DF_c(T)/DF_c(Ts)]
  Puntos forward = F − S (en moneda cotizada)

Valor de un contrato existente (larga = compra N unidades de base a K en T):
  V_c = N·(F − K)·DF_c(T)                    en moneda cotizada
  V_b = V_c / S0, con S0 = S·DF_c(Ts)/DF_b(Ts) el tipo de cambio "para hoy"
Delta analítica: ∂V_c/∂S = N·DF_b(T)·DF_c(Ts)/DF_b(Ts).

Supuestos: sin base de moneda cruzada (las dos curvas son coherentes con la
paridad; la base CCS llegará con los CCS), sin costos ni márgenes, sin riesgo de
contraparte, y el spot se liquida en ``fecha_spot`` (por defecto, la fecha valor).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .._validacion import validar_fecha, validar_positivo
from ..errores import ErrorConvencion
from ..mercado import Mercado
from .base import Instrumento, Posicion, Valoracion


@dataclass(frozen=True)
class ForwardDivisa(Instrumento):
    par: str
    curva_base: str
    curva_cotizada: str
    fecha_vencimiento: date
    tipo_cambio_pactado: float
    nocional_base: float
    posicion: Posicion = Posicion.LARGA
    fecha_spot: date | None = None

    def __post_init__(self) -> None:
        partes = self.par.split("/")
        if len(partes) != 2 or not all(partes) or partes[0] == partes[1]:
            raise ErrorConvencion(f"par mal formado: {self.par!r} (se espera 'BASE/COTIZADA')")
        validar_fecha("fecha_vencimiento", self.fecha_vencimiento)
        if self.fecha_spot is not None:
            validar_fecha("fecha_spot", self.fecha_spot)
            if self.fecha_spot > self.fecha_vencimiento:
                raise ErrorConvencion("fecha_spot posterior al vencimiento")
        object.__setattr__(self, "tipo_cambio_pactado", validar_positivo("tipo_cambio_pactado", self.tipo_cambio_pactado))
        object.__setattr__(self, "nocional_base", validar_positivo("nocional_base", self.nocional_base))

    @property
    def moneda_base(self) -> str:
        return self.par.split("/")[0]

    @property
    def moneda_cotizada(self) -> str:
        return self.par.split("/")[1]

    def descripcion(self) -> str:
        lado = "compra" if self.posicion is Posicion.LARGA else "venta"
        return (f"Forward {lado} {self.nocional_base:g} {self.moneda_base} a {self.tipo_cambio_pactado:g} "
                f"{self.par} vto {self.fecha_vencimiento}")

    def _factores(self, mercado: Mercado) -> tuple[float, float, float, float]:
        self._exigir_vigente(mercado, self.fecha_vencimiento, "el vencimiento")
        ts = mercado.fecha_valor if self.fecha_spot is None else self.fecha_spot
        if ts < mercado.fecha_valor:
            raise ErrorConvencion("fecha_spot anterior a la fecha valor")
        cb, cc = mercado.curva(self.curva_base), mercado.curva(self.curva_cotizada)
        return cb.df(self.fecha_vencimiento), cb.df(ts), cc.df(self.fecha_vencimiento), cc.df(ts)

    def precio_forward(self, mercado: Mercado) -> float:
        """Precio de contratación: tipo de cambio forward que hace V = 0 hoy."""
        db_t, db_s, dc_t, dc_s = self._factores(mercado)
        return mercado.spot(self.par) * (db_t / db_s) / (dc_t / dc_s)

    def puntos_forward(self, mercado: Mercado) -> float:
        return self.precio_forward(mercado) - mercado.spot(self.par)

    def valorizar(self, mercado: Mercado) -> Valoracion:
        db_t, db_s, dc_t, dc_s = self._factores(mercado)
        s = mercado.spot(self.par)
        f = s * (db_t / db_s) / (dc_t / dc_s)
        valor = self.posicion.signo * self.nocional_base * (f - self.tipo_cambio_pactado) * dc_t
        s_hoy = s * dc_s / db_s
        return Valoracion(
            instrumento=self.descripcion(),
            moneda=self.moneda_cotizada,
            valor=valor,
            precio_contratacion=f,
            unidad_precio=f"{self.moneda_cotizada} por {self.moneda_base}",
            componentes={
                "spot": s,
                "puntos_forward": f - s,
                "df_base_vencimiento": db_t,
                "df_cotizada_vencimiento": dc_t,
                f"valor_en_{self.moneda_base}": valor / s_hoy,
            },
        )

    def delta_analitica(self, mercado: Mercado) -> float:
        """∂V/∂S en moneda cotizada por unidad de tipo de cambio."""
        db_t, db_s, _dc_t, dc_s = self._factores(mercado)
        return self.posicion.signo * self.nocional_base * db_t * dc_s / db_s
