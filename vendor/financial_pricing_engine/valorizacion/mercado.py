"""Contenedor inmutable de datos de mercado en una fecha valor.

El ``Mercado`` es la única entrada variable de una valorización: el mismo
instrumento valorizado con el mismo ``Mercado`` da siempre el mismo resultado.
No hay reloj del sistema, red ni aleatoriedad en ninguna parte de la biblioteca.

Claves:
  curvas                  nombre libre → CurvaDescuento ("CLP", "USD", …)
  spots                   acción → precio; par "BASE/COTIZADA" → tipo de cambio
  dividendos              acción → dividendos discretos en efectivo
  rendimientos_dividendo  acción → rendimiento continuo q (ACT/365F)
  fijaciones              índice → {fecha: valor publicado} (V-2). Solo fechas ≤ fecha
                          valor: una fijación es un hecho histórico. Los escenarios no
                          las modifican.
  anticipados             índice → {fecha > fv: valor oficial publicado por adelantado}
                          (V-3A: la UF se publica hasta el día 9 del mes siguiente).
                          No son proyecciones: son datos oficiales ya conocidos.
  volatilidades           subyacente o par → volatilidad implícita plana (decimal, anual)
                          (V-4). Una sola cifra por subyacente: la superficie por strike
                          y plazo queda para una etapa posterior.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType
from typing import Mapping, Sequence

from ._validacion import validar_fecha, validar_finito, validar_positivo
from .curvas.curva import CurvaDescuento
from .errores import ErrorConvencion, ErrorDatosMercado, ErrorFijacionFaltante


@dataclass(frozen=True)
class Dividendo:
    """Dividendo en efectivo por acción.

    Lo recibe quien tiene la acción antes de ``fecha_ex``; se paga en
    ``fecha_pago`` (por defecto igual a ``fecha_ex``) y se descuenta desde esa fecha.
    """

    fecha_ex: date
    monto: float
    fecha_pago: date | None = None

    def __post_init__(self) -> None:
        validar_fecha("fecha_ex", self.fecha_ex)
        monto = validar_finito("monto", self.monto)
        if monto < 0.0:
            raise ErrorConvencion("el monto del dividendo no puede ser negativo")
        object.__setattr__(self, "monto", monto)
        pago = self.fecha_ex if self.fecha_pago is None else validar_fecha("fecha_pago", self.fecha_pago)
        if pago < self.fecha_ex:
            raise ErrorConvencion("fecha_pago anterior a fecha_ex")
        object.__setattr__(self, "fecha_pago", pago)


@dataclass(frozen=True, eq=False)
class Mercado:
    fecha_valor: date
    curvas: Mapping[str, CurvaDescuento] = field(default_factory=dict)
    spots: Mapping[str, float] = field(default_factory=dict)
    dividendos: Mapping[str, Sequence[Dividendo]] = field(default_factory=dict)
    rendimientos_dividendo: Mapping[str, float] = field(default_factory=dict)
    fijaciones: Mapping[str, Mapping[date, float]] = field(default_factory=dict)
    anticipados: Mapping[str, Mapping[date, float]] = field(default_factory=dict)
    volatilidades: Mapping[str, float] = field(default_factory=dict)
    curvas_credito: Mapping[str, object] = field(default_factory=dict)  # nombre → CurvaSupervivencia (V-6)

    def __post_init__(self) -> None:
        validar_fecha("fecha_valor", self.fecha_valor)
        for nombre, curva in self.curvas.items():
            if not isinstance(curva, CurvaDescuento):
                raise ErrorDatosMercado(f"la curva {nombre!r} no es una CurvaDescuento")
            if curva.fecha_valor != self.fecha_valor:
                raise ErrorDatosMercado(
                    f"la curva {nombre!r} tiene fecha valor {curva.fecha_valor}, el mercado {self.fecha_valor}"
                )
        spots = {k: validar_positivo(f"spot {k}", v) for k, v in self.spots.items()}
        divs = {}
        for k, lista in self.dividendos.items():
            lista = tuple(lista)
            if not all(isinstance(d, Dividendo) for d in lista):
                raise ErrorDatosMercado(f"dividendos de {k!r} mal formados")
            divs[k] = tuple(sorted(lista, key=lambda d: (d.fecha_ex, d.fecha_pago)))
        rends = {k: validar_finito(f"rendimiento {k}", v) for k, v in self.rendimientos_dividendo.items()}
        object.__setattr__(self, "curvas", MappingProxyType(dict(self.curvas)))
        object.__setattr__(self, "spots", MappingProxyType(spots))
        object.__setattr__(self, "dividendos", MappingProxyType(divs))
        object.__setattr__(self, "rendimientos_dividendo", MappingProxyType(rends))
        fij = {}
        for indice, serie in self.fijaciones.items():
            limpia = {}
            for f, v in serie.items():
                validar_fecha(f"fecha de fijación de {indice}", f)
                if f > self.fecha_valor:
                    raise ErrorDatosMercado(f"fijación de {indice} con fecha futura {f}: no puede ser un dato histórico")
                limpia[f] = validar_finito(f"fijación {indice} {f}", float(v))
            fij[indice] = MappingProxyType(limpia)
        object.__setattr__(self, "fijaciones", MappingProxyType(fij))
        ant = {}
        for indice, serie in self.anticipados.items():
            limpia = {}
            for f, v in serie.items():
                validar_fecha(f"fecha anticipada de {indice}", f)
                if f <= self.fecha_valor:
                    raise ErrorDatosMercado(f"{indice} {f}: un valor ≤ fecha valor va en 'fijaciones', no en 'anticipados'")
                limpia[f] = validar_positivo(f"anticipado {indice} {f}", float(v))
            ant[indice] = MappingProxyType(limpia)
        object.__setattr__(self, "anticipados", MappingProxyType(ant))
        vols = {}
        for k, v in self.volatilidades.items():
            v = validar_finito(f"volatilidad {k}", v)
            if v < 0.0:
                raise ErrorDatosMercado(f"volatilidad negativa para {k!r}")
            vols[k] = v
        object.__setattr__(self, "volatilidades", MappingProxyType(vols))
        for nombre, c in self.curvas_credito.items():
            if getattr(c, "fecha_valor", None) != self.fecha_valor:
                raise ErrorDatosMercado(f"la curva de crédito {nombre!r} no tiene la fecha valor del mercado")
        object.__setattr__(self, "curvas_credito", MappingProxyType(dict(self.curvas_credito)))

    def curva(self, nombre: str) -> CurvaDescuento:
        try:
            return self.curvas[nombre]
        except KeyError:
            raise ErrorDatosMercado(f"falta la curva {nombre!r}") from None

    def spot(self, clave: str) -> float:
        try:
            return self.spots[clave]
        except KeyError:
            raise ErrorDatosMercado(f"falta el spot {clave!r}") from None

    def dividendos_de(self, clave: str) -> tuple[Dividendo, ...]:
        return self.dividendos.get(clave, ())

    def rendimiento_dividendo_de(self, clave: str) -> float | None:
        return self.rendimientos_dividendo.get(clave)

    def fijacion(self, indice: str, fecha: date) -> float:
        """Valor histórico publicado de ``indice`` en ``fecha``. Si falta, error (sin sustituir)."""
        try:
            return self.fijaciones[indice][fecha]
        except KeyError:
            raise ErrorFijacionFaltante(
                f"falta la fijación histórica de {indice!r} del {fecha}; no se reemplaza por una proyección"
            ) from None

    def tiene_fijacion(self, indice: str, fecha: date) -> bool:
        return fecha in self.fijaciones.get(indice, {})

    def valor_publicado(self, indice: str, fecha: date) -> float | None:
        """Valor oficial ya publicado: fijación (≤ fv) o anticipado (> fv). None si no existe."""
        if fecha <= self.fecha_valor:
            return self.fijaciones.get(indice, {}).get(fecha)
        return self.anticipados.get(indice, {}).get(fecha)

    def con_curva(self, nombre: str, curva: CurvaDescuento) -> "Mercado":
        return dataclasses.replace(self, curvas={**self.curvas, nombre: curva})

    def volatilidad(self, clave: str) -> float:
        try:
            return self.volatilidades[clave]
        except KeyError:
            raise ErrorDatosMercado(f"falta la volatilidad de {clave!r}") from None

    def curva_credito(self, nombre: str):
        try:
            return self.curvas_credito[nombre]
        except KeyError:
            raise ErrorDatosMercado(f"falta la curva de crédito {nombre!r}") from None

    def con_curva_credito(self, nombre: str, curva) -> "Mercado":
        return dataclasses.replace(self, curvas_credito={**self.curvas_credito, nombre: curva})

    def con_volatilidad(self, clave: str, valor: float) -> "Mercado":
        return dataclasses.replace(self, volatilidades={**self.volatilidades, clave: valor})

    def con_spot(self, clave: str, valor: float) -> "Mercado":
        return dataclasses.replace(self, spots={**self.spots, clave: valor})
