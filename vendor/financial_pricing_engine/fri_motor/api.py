"""Interfaz única del Financial Pricing Engine para FRI. Contrato 1.1, compatible con 1.0 (docs/CONTRATO_API_FRI.md).

Versionamiento: la solicitud declara ``version_contrato`` ("1.0" si se omite, por compatibilidad). Una solicitud
1.0 obtiene exactamente la respuesta del contrato 1.0 (mismos instrumentos, tipos de insumo y medidas). La 1.1
agrega instrumentos (FRA, swap en UF, CCS, opción sobre divisa, futuros), tipos de insumo (fijaciones, dividendos
discretos, metadatos de moneda y colateral en curvas) y medidas (PV01 por curva).

Cinco funciones, entradas y salidas en dict serializable a JSON:
    catalogo() · valorizar(solicitud) · sensibilidades(solicitud) · escenarios(solicitud, escenarios) · explicar(instrumento)

Reglas:
* Cada insumo declara su ``origen`` (OBSERVADO, CONTRACTUAL, MANUAL, CALIBRADO, SUPUESTO,
  ESCENARIO, NO_DISPONIBLE). Las categorías NO se ordenan como jerarquía de calidad: la
  ``naturaleza`` del resultado sale de reglas explícitas (``_naturaleza``).
* No hay datos de mercado por defecto. Lo que falta produce un error estructurado.
* Toda la matemática está en ``valorizacion``. Aquí solo se traducen esquemas: no hay otra
  implementación de ningún modelo.
* ``explicar`` es información estática y verificable: no usa un LLM ni calcula nada.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from datetime import date
from pathlib import Path
from typing import Any, Callable

import valorizacion
from valorizacion.credito import (
    CDS, ConvencionTiempo, CurvaSupervivencia, DevengoEnDefault, LadoProteccion, MedidaProbabilidad,
    cronograma_cds_estandar, hazard01, sensibilidad_recuperacion,
)
from valorizacion.calibracion import curva_ois_isda_rfr
from valorizacion.fechas.conteo_dias import ConteoDias
from valorizacion.flujos import PataFlotantePlazo, PoliticaFijacionHoy
from valorizacion.futuros import Cotizacion, EspecificacionContrato, sofr_tres_meses_cme
from valorizacion.instrumentos import (
    FRA, CrossCurrencySwap, FuenteTasaReal, LadoPata, OpcionDivisa, PataCCS, SwapUF,
)
from valorizacion.instrumentos.futuros import (
    CarryMateriaPrima, FuturoAccion, FuturoDivisa, FuturoMateriaPrima, FuturoTasaCompuesta, FuturoTasaPlazo,
    PosicionFuturo,
)
from valorizacion.mercado import Dividendo
from valorizacion.curvas import CurvaInterpolada, CurvaPlana, DesplazamientoParalelo, Interpolacion
from valorizacion.errores import ErrorConvencion, ErrorDatosMercado, ErrorExtrapolacion, ErrorFijacionFaltante
from valorizacion.fechas import Calendario
from valorizacion.flujos import PataFija, PataOvernightCompuesta, ReglasCronograma, generar_cronograma
from valorizacion.fechas.calendario import AjusteDiaHabil
from valorizacion.instrumentos import ForwardAccion, ForwardDivisa, OpcionAccion, Posicion, PosicionSwap, Swap
from valorizacion.instrumentos.opciones import Ejercicio
from valorizacion.mercado import Mercado
from valorizacion.modelos.black import TipoOpcion
from valorizacion.riesgo import Escenario, evaluar_escenarios, pv01_paralelo

VERSION_CONTRATO = "1.1"
VERSIONES_SOPORTADAS = ("1.0", "1.1")
TIPOS_INSUMO = {"1.0": {"spot", "volatilidad", "rendimiento_dividendo", "curva_plana", "curva_nodos", "curva_swaps_isda_rfr",
                        "curva_credito_plana", "calendario"}}
TIPOS_INSUMO["1.1"] = TIPOS_INSUMO["1.0"] | {"fijaciones", "dividendo_discreto"}
ORIGENES = ("OBSERVADO", "CONTRACTUAL", "MANUAL", "CALIBRADO", "SUPUESTO", "ESCENARIO", "NO_DISPONIBLE")
NATURALEZAS = ("VALORIZACION_CON_DATOS_OBSERVADOS", "ESTIMACION_CONDICIONADA", "SIMULACION", "RESULTADO_HIPOTETICO")


class ErrorSolicitud(Exception):
    def __init__(self, codigo: str, mensaje: str, campo: str | None = None):
        super().__init__(mensaje)
        self.codigo, self.mensaje, self.campo = codigo, mensaje, campo


# ----------------------------------------------------------------------------- versión y traza
def version_motor() -> dict:
    m = Path(__file__).with_name("MANIFIESTO.json")
    if m.exists():
        d = json.loads(m.read_text(encoding="utf-8"))
        return {"version": d["version_motor"], "commit": d["commit_origen"], "origen": "copia fijada (manifiesto)"}
    return {"version": valorizacion.__version__, "commit": None, "origen": "repositorio fuente (sin manifiesto)"}


def _hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _d(x: str, campo: str) -> date:
    try:
        return date.fromisoformat(x)
    except (TypeError, ValueError):
        raise ErrorSolicitud("ESQUEMA", f"fecha ISO AAAA-MM-DD esperada, se recibió {x!r}", campo) from None


def _req(d: dict, clave: str, ruta: str) -> Any:
    if clave not in d or d[clave] is None:
        raise ErrorSolicitud("DATO_FALTANTE", f"falta {ruta}.{clave}", f"{ruta}.{clave}")
    return d[clave]


# ----------------------------------------------------------------------------- mercado desde insumos
def _calendario(ins: dict) -> Calendario:
    return Calendario(ins.get("nombre", ins["clave"]), feriados=frozenset(_d(f, "feriados") for f in ins.get("feriados", [])))


def _meta(ins: dict, version: str) -> dict:
    """Metadatos opcionales de curva (contrato 1.1): moneda y moneda de colateral."""
    if version == "1.0":
        return {}
    return {k: ins[k] for k in ("moneda", "moneda_colateral") if ins.get(k)}


def _mercado(fv: date, insumos: list[dict], version: str = "1.0") -> tuple[Mercado, dict[str, Calendario], dict[str, Any]]:
    curvas, spots, vols, rq, credito, cals, otros = {}, {}, {}, {}, {}, {}, {}
    fijaciones: dict[str, dict] = {}
    dividendos: dict[str, list] = {}
    for i, ins in enumerate(insumos):
        ruta = f"mercado.insumos[{i}]"
        origen = _req(ins, "origen", ruta)
        if origen not in ORIGENES:
            raise ErrorSolicitud("ESQUEMA", f"origen {origen!r} no reconocido; use {ORIGENES}", f"{ruta}.origen")
        if origen == "NO_DISPONIBLE":
            continue
        tipo, clave = _req(ins, "tipo", ruta), _req(ins, "clave", ruta)
        if tipo == "calendario":
            cals[clave] = _calendario(ins)
    for i, ins in enumerate(insumos):
        ruta = f"mercado.insumos[{i}]"
        if ins["origen"] == "NO_DISPONIBLE":
            continue
        tipo, clave = ins["tipo"], ins["clave"]
        if tipo not in TIPOS_INSUMO[version]:
            raise ErrorSolicitud("NO_SOPORTADO", f"tipo de insumo {tipo!r} no soportado en el contrato {version}", f"{ruta}.tipo")
        if tipo == "spot":
            spots[clave] = float(_req(ins, "valor", ruta))
        elif tipo == "volatilidad":
            vols[clave] = float(_req(ins, "valor", ruta))
        elif tipo == "rendimiento_dividendo":
            rq[clave] = float(_req(ins, "valor", ruta))
        elif tipo == "curva_plana":
            curvas[clave] = CurvaPlana(fv, float(_req(ins, "tasa_continua", ruta)), **_meta(ins, version))
        elif tipo == "curva_nodos":
            nodos = _req(ins, "nodos", ruta)
            interp = Interpolacion[ins.get("interpolacion", "LOG_LINEAL_DF")]
            curvas[clave] = CurvaInterpolada.desde_tasas_cero(fv, [_d(f, ruta) for f, _ in nodos], [float(z) for _, z in nodos], interp,
                                                              **_meta(ins, version))
        elif tipo == "curva_swaps_isda_rfr":
            cal = cals.get(_req(ins, "calendario", ruta))
            if cal is None:
                raise ErrorSolicitud("DATO_FALTANTE", f"falta el calendario {ins['calendario']!r}", f"{ruta}.calendario")
            curvas[clave] = curva_ois_isda_rfr(fv, [(p, float(k)) for p, k in _req(ins, "tasas", ruta)], cal,
                                               dias_spot=int(ins.get("dias_spot", 2)), **_meta(ins, version))
        elif tipo == "curva_credito_plana":
            credito[clave] = CurvaSupervivencia.constante(fv, float(_req(ins, "intensidad", ruta)), _d(_req(ins, "hasta", ruta), ruta),
                                                          medida=MedidaProbabilidad.NEUTRAL_AL_RIESGO)
        elif tipo == "fijaciones":
            fijaciones.setdefault(clave, {}).update({_d(f, ruta): float(v) for f, v in _req(ins, "valores", ruta)})
        elif tipo == "dividendo_discreto":
            fp = ins.get("fecha_pago")
            dividendos.setdefault(clave, []).append(Dividendo(_d(_req(ins, "fecha_ex", ruta), ruta), float(_req(ins, "monto", ruta)),
                                                              _d(fp, ruta) if fp else None))
        elif tipo == "calendario":
            pass
    m = Mercado(fv, curvas=curvas, spots=spots, volatilidades=vols, rendimientos_dividendo=rq, curvas_credito=credito,
                fijaciones=fijaciones, dividendos=dividendos)
    return m, cals, otros


def _naturaleza(solicitud: dict, insumos: list[dict]) -> tuple[str, list[str]]:
    """Reglas explícitas (no una jerarquía de calidad):
    1. ``hipotetico: true`` en la solicitud → RESULTADO_HIPOTETICO (datos sintéticos o de ejemplo).
    2. Algún insumo ESCENARIO → SIMULACION.
    3. Algún insumo de mercado MANUAL o SUPUESTO, o CALIBRADO desde insumos no observados → ESTIMACION_CONDICIONADA.
    4. En otro caso (OBSERVADO, o CALIBRADO desde observados) → VALORIZACION_CON_DATOS_OBSERVADOS."""
    condic = [ins.get("id", ins.get("clave", "?")) for ins in insumos
              if ins["origen"] in ("MANUAL", "SUPUESTO")
              or (ins["origen"] == "CALIBRADO" and ins.get("calibrado_desde") != "OBSERVADO")]
    if solicitud.get("hipotetico"):
        return "RESULTADO_HIPOTETICO", condic
    if any(ins["origen"] == "ESCENARIO" for ins in insumos):
        return "SIMULACION", condic
    if condic:
        return "ESTIMACION_CONDICIONADA", condic
    return "VALORIZACION_CON_DATOS_OBSERVADOS", condic


# ----------------------------------------------------------------------------- adaptadores por instrumento
def _pos(x: str, ruta: str) -> Posicion:
    try:
        return Posicion[x]
    except KeyError:
        raise ErrorSolicitud("ESQUEMA", f"posición {x!r}: use LARGA o CORTA", ruta) from None


def _forward_accion(c: dict, cals) -> Any:
    return ForwardAccion(_req(c, "subyacente", "contrato"), _req(c, "moneda", "contrato"), _req(c, "curva_descuento", "contrato"),
                         _d(_req(c, "fecha_vencimiento", "contrato"), "contrato.fecha_vencimiento"),
                         float(_req(c, "precio_pactado", "contrato")), float(_req(c, "cantidad", "contrato")),
                         _pos(c.get("posicion", "LARGA"), "contrato.posicion"))


def _forward_divisa(c: dict, cals) -> Any:
    return ForwardDivisa(_req(c, "par", "contrato"), _req(c, "curva_base", "contrato"), _req(c, "curva_cotizada", "contrato"),
                         _d(_req(c, "fecha_vencimiento", "contrato"), "contrato.fecha_vencimiento"),
                         float(_req(c, "tipo_cambio_pactado", "contrato")), float(_req(c, "nocional_base", "contrato")),
                         _pos(c.get("posicion", "LARGA"), "contrato.posicion"))


def _opcion_accion(c: dict, cals) -> Any:
    return OpcionAccion(_req(c, "subyacente", "contrato"), _req(c, "moneda", "contrato"), _req(c, "curva_descuento", "contrato"),
                        _d(_req(c, "fecha_vencimiento", "contrato"), "contrato.fecha_vencimiento"),
                        float(_req(c, "strike", "contrato")), TipoOpcion[_req(c, "tipo", "contrato")],
                        Ejercicio[c.get("ejercicio", "EUROPEO")], float(c.get("cantidad", 1.0)),
                        _pos(c.get("posicion", "LARGA"), "contrato.posicion"), int(c.get("pasos_arbol", 500)))


def _swap_ois(c: dict, cals) -> Any:
    cal = cals.get(_req(c, "calendario", "contrato"))
    if cal is None:
        raise ErrorSolicitud("DATO_FALTANTE", f"falta el calendario {c['calendario']!r} en los insumos", "contrato.calendario")
    plazo = c.get("pata_flotante", "OVERNIGHT") == "PLAZO"
    per = generar_cronograma(_d(_req(c, "inicio", "contrato"), "contrato.inicio"), _d(_req(c, "vencimiento", "contrato"), "contrato.vencimiento"),
                             ReglasCronograma(int(c.get("frecuencia_meses", 12)), cal, AjusteDiaHabil.SIGUIENTE_MODIFICADO,
                                              desfase_fijacion=int(c.get("desfase_fijacion", 0)) if plazo else None))
    n, curva = float(_req(c, "nocional", "contrato")), _req(c, "curva", "contrato")
    pos = PosicionSwap[_req(c, "posicion", "contrato")]
    if c.get("pata_flotante", "OVERNIGHT") == "PLAZO":   # contrato 1.1: tasa a plazo (p. ej. TAB); fijación con desfase_fijacion
        flot = PataFlotantePlazo(per, n, _req(c, "indice", "contrato"), curva, _conteo(c), float(c.get("spread", 0.0)),
                                 _enum(PoliticaFijacionHoy, c.get("politica_fijacion_hoy", "EXIGIR"), "politica_fijacion_hoy"))
    else:
        flot = PataOvernightCompuesta(per, n, c.get("indice", "OVERNIGHT"), curva)
    return Swap(_req(c, "moneda", "contrato"), PataFija(per, n, float(_req(c, "tasa_fija", "contrato"))), flot, curva, pos)


def _cds(c: dict, cals) -> Any:
    cal = cals.get(_req(c, "calendario", "contrato"))
    if cal is None:
        raise ErrorSolicitud("DATO_FALTANTE", f"falta el calendario {c['calendario']!r} en los insumos", "contrato.calendario")
    t = _d(_req(c, "fecha_operacion", "contrato"), "contrato.fecha_operacion")
    per = cronograma_cds_estandar(t, _d(_req(c, "vencimiento", "contrato"), "contrato.vencimiento"), cal)
    rec = c.get("recuperacion_economica")
    if rec is None:
        raise ErrorSolicitud("DATO_FALTANTE", "falta contrato.recuperacion_economica (estimación del usuario; "
                             "la recuperación convencional de ISDA no se usa para valorizar)", "contrato.recuperacion_economica")
    isda = bool(c.get("convenciones_isda", True))
    return CDS(_req(c, "curva_descuento", "contrato"), _req(c, "curva_credito", "contrato"), per,
               float(_req(c, "nocional", "contrato")), float(_req(c, "cupon_pb", "contrato")) * 1e-4, float(rec),
               LadoProteccion[c.get("lado", "COMPRADOR")], t + date.resolution, paso_dias=int(c.get("paso_dias", 1)),
               convencion_tiempo=ConvencionTiempo.FIN_DE_DIA if isda else ConvencionTiempo.INICIO_DE_DIA,
               devengo_en_default=DevengoEnDefault.MEDIO_DIA_ISDA if isda else DevengoEnDefault.CONTINUO)


def _conteo(c: dict, campo: str = "conteo") -> ConteoDias:
    try:
        return ConteoDias[c.get(campo, "ACT_360")]
    except KeyError:
        raise ErrorSolicitud("ESQUEMA", f"conteo {c.get(campo)!r}: use {[x.name for x in ConteoDias]}", f"contrato.{campo}") from None


def _cal_de(c: dict, cals) -> Calendario:
    cal = cals.get(_req(c, "calendario", "contrato"))
    if cal is None:
        raise ErrorSolicitud("DATO_FALTANTE", f"falta el calendario {c['calendario']!r} en los insumos", "contrato.calendario")
    return cal


def _periodos(c: dict, cals):
    return generar_cronograma(_d(_req(c, "inicio", "contrato"), "contrato.inicio"),
                              _d(_req(c, "vencimiento", "contrato"), "contrato.vencimiento"),
                              ReglasCronograma(int(c.get("frecuencia_meses", 12)), _cal_de(c, cals), AjusteDiaHabil.SIGUIENTE_MODIFICADO,
                                               desfase_fijacion=c.get("desfase_fijacion")))


def _enum(tipo, valor, campo: str):
    try:
        return tipo[valor]
    except KeyError:
        raise ErrorSolicitud("ESQUEMA", f"{campo} {valor!r}: use {[x.name for x in tipo]}", f"contrato.{campo}") from None


def _fra(c: dict, cals) -> Any:
    return FRA(_req(c, "moneda", "contrato"), _req(c, "curva_proyeccion", "contrato"),
               _d(_req(c, "fecha_inicio", "contrato"), "contrato.fecha_inicio"), _d(_req(c, "fecha_fin", "contrato"), "contrato.fecha_fin"),
               float(_req(c, "tasa_pactada", "contrato")), float(_req(c, "nocional", "contrato")), _conteo(c),
               _pos(c.get("posicion", "LARGA"), "contrato.posicion"), c.get("curva_descuento"))


def _swap_uf(c: dict, cals) -> Any:
    per, n, real = _periodos(c, cals), float(_req(c, "nocional_uf", "contrato")), _req(c, "curva_real", "contrato")
    sw = Swap("CLF", PataFija(per, n, float(_req(c, "tasa_real_fija", "contrato")), _conteo(c)),
              PataOvernightCompuesta(per, n, c.get("indice_icp_real", "ICP_REAL"), real, _conteo(c)), real,
              _enum(PosicionSwap, _req(c, "posicion", "contrato"), "posicion"))
    return SwapUF(sw, _req(c, "curva_nominal", "contrato"), c.get("indice_uf", "UF"), c.get("indice_icp_nominal", "ICP"),
                  _enum(FuenteTasaReal, c.get("fuente_tasa_real", "ICP_REAL_PUBLICADO"), "fuente_tasa_real"))


def _pata_ccs(p: dict, per, ruta: str) -> PataCCS:
    n, tipo = float(_req(p, "nocional", ruta)), _req(p, "tipo", ruta)
    if tipo == "FIJA":
        pata = PataFija(per, n, float(_req(p, "tasa", ruta)), _conteo(p))
    elif tipo == "OVERNIGHT":
        pata = PataOvernightCompuesta(per, n, _req(p, "indice", ruta), _req(p, "curva_proyeccion", ruta), _conteo(p),
                                      float(p.get("spread", 0.0)))
    else:
        raise ErrorSolicitud("ESQUEMA", f"tipo de pata {tipo!r}: use FIJA u OVERNIGHT", f"{ruta}.tipo")
    return PataCCS(_req(p, "moneda", ruta), pata, _req(p, "curva_descuento", ruta), bool(p.get("intercambio_inicial", True)),
                   bool(p.get("intercambio_final", True)))


def _ccs(c: dict, cals) -> Any:
    per = _periodos(c, cals)
    fs = c.get("fecha_spot")
    return CrossCurrencySwap(_pata_ccs(_req(c, "recibe", "contrato"), per, "contrato.recibe"),
                             _pata_ccs(_req(c, "paga", "contrato"), per, "contrato.paga"), _req(c, "par", "contrato"),
                             _req(c, "moneda_colateral", "contrato"), _req(c, "moneda_reporte", "contrato"),
                             _d(fs, "contrato.fecha_spot") if fs else None, _enum(LadoPata, c.get("pata_cotizada", "RECIBE"), "pata_cotizada"))


def _opcion_divisa(c: dict, cals) -> Any:
    return OpcionDivisa(_req(c, "par", "contrato"), _req(c, "curva_base", "contrato"), _req(c, "curva_cotizada", "contrato"),
                        _d(_req(c, "fecha_vencimiento", "contrato"), "contrato.fecha_vencimiento"), float(_req(c, "strike", "contrato")),
                        _enum(TipoOpcion, _req(c, "tipo", "contrato"), "tipo"), float(_req(c, "nocional_base", "contrato")),
                        _enum(Ejercicio, c.get("ejercicio", "EUROPEO"), "ejercicio"), _pos(c.get("posicion", "LARGA"), "contrato.posicion"),
                        int(c.get("pasos_arbol", 500)))


def _especificacion(c: dict) -> EspecificacionContrato:
    e = _req(c, "especificacion", "contrato")
    if e == "SR3_CME":
        return sofr_tres_meses_cme()
    if not isinstance(e, dict):
        raise ErrorSolicitud("ESQUEMA", "especificacion: 'SR3_CME' o {nombre, moneda, multiplicador, cotizacion, fuente}",
                             "contrato.especificacion")
    return EspecificacionContrato(_req(e, "nombre", "contrato.especificacion"), _req(e, "moneda", "contrato.especificacion"),
                                  float(_req(e, "multiplicador", "contrato.especificacion")),
                                  _enum(Cotizacion, e.get("cotizacion", "PRECIO"), "especificacion.cotizacion"),
                                  _req(e, "fuente", "contrato.especificacion"))


def _futuro(c: dict, cals) -> Any:
    esp, tipo = _especificacion(c), _req(c, "tipo_futuro", "contrato")
    venc = lambda: _d(_req(c, "fecha_vencimiento", "contrato"), "contrato.fecha_vencimiento")  # noqa: E731
    if tipo == "ACCION":
        fut = FuturoAccion(_req(c, "subyacente", "contrato"), _req(c, "curva_financiamiento", "contrato"), venc(), esp)
    elif tipo == "DIVISA":
        fut = FuturoDivisa(_req(c, "par", "contrato"), _req(c, "curva_base", "contrato"), _req(c, "curva_cotizada", "contrato"),
                           venc(), esp, bool(c.get("cotizacion_inversa", False)))
    elif tipo == "MATERIA_PRIMA":
        k = c.get("carry", {})
        carry = CarryMateriaPrima(float(k.get("costo_almacenamiento_continuo", 0.0)),
                                  tuple((_d(f, "contrato.carry"), float(x)) for f, x in k.get("costos_almacenamiento", [])),
                                  float(k.get("rendimiento_conveniencia", 0.0)))
        fut = FuturoMateriaPrima(_req(c, "subyacente", "contrato"), _req(c, "curva_financiamiento", "contrato"), venc(), esp, carry)
    elif tipo in ("TASA_COMPUESTA", "TASA_PLAZO"):
        args = (_req(c, "indice", "contrato"), _req(c, "curva_proyeccion", "contrato"),
                _d(_req(c, "inicio_referencia", "contrato"), "contrato.inicio_referencia"),
                _d(_req(c, "fin_referencia", "contrato"), "contrato.fin_referencia"), esp, _conteo(c))
        fut = (FuturoTasaCompuesta(*args, float(c.get("ajuste_convexidad_pb", 0.0))) if tipo == "TASA_COMPUESTA"
               else FuturoTasaPlazo(*args, c.get("sigma_ho_lee")))
    else:
        raise ErrorSolicitud("ESQUEMA", f"tipo_futuro {tipo!r}: ACCION, DIVISA, MATERIA_PRIMA, TASA_COMPUESTA o TASA_PLAZO",
                             "contrato.tipo_futuro")
    pe = c.get("precio_entrada")
    return PosicionFuturo(fut, float(_req(c, "contratos", "contrato")), _pos(c.get("posicion", "LARGA"), "contrato.posicion"),
                          float(_req(c, "precio_ultima_liquidacion", "contrato")), float(pe) if pe is not None else None)


_LIM_COMUN = ["Tasas deterministas; sin CVA, CSA ni convexidad salvo la declarada.",
              "Calendarios y curvas son insumos del usuario: el motor no incorpora feriados ni datos de mercado."]

CATALOGO: dict[str, dict] = {
    "forward_accion": dict(desde="1.0", familia="V-1 Forwards", estado="ESTABLE", construir=_forward_accion,
                           campos={"subyacente": "str", "moneda": "ISO 4217", "curva_descuento": "clave de curva",
                                   "fecha_vencimiento": "AAAA-MM-DD", "precio_pactado": "moneda por acción",
                                   "cantidad": "acciones (> 0)", "posicion": "LARGA|CORTA"},
                           insumos=["spot", "curva_*", "rendimiento_dividendo (opcional)"], curva_dv01="curva_descuento",
                           modelo="Costo de financiamiento: F = S·e^{(r−q)T} (o dividendos discretos); V = signo·n·(F − K)·DF(T)",
                           limitaciones=_LIM_COMUN, documentos=["INFORME_V1.md"]),
    "forward_divisa": dict(desde="1.0", familia="V-1 Forwards", estado="ESTABLE", construir=_forward_divisa,
                           campos={"par": "BASE/COTIZADA, p. ej. USD/CLP", "curva_base": "clave", "curva_cotizada": "clave",
                                   "fecha_vencimiento": "AAAA-MM-DD", "tipo_cambio_pactado": "cotizada por base",
                                   "nocional_base": "monto en moneda base", "posicion": "LARGA|CORTA"},
                           insumos=["spot (par)", "curva_* (base y cotizada)"], curva_dv01="curva_cotizada",
                           modelo="Paridad cubierta: F = S·DF_base/DF_cotizada; V = signo·N·(F − K)·DF_cotizada",
                           limitaciones=_LIM_COMUN, documentos=["INFORME_V1.md"]),
    "opcion_accion": dict(desde="1.0", familia="V-4 Opciones", estado="ESTABLE", construir=_opcion_accion,
                          campos={"subyacente": "str", "moneda": "ISO 4217", "curva_descuento": "clave", "fecha_vencimiento": "AAAA-MM-DD",
                                  "strike": "moneda por acción", "tipo": "CALL|PUT", "ejercicio": "EUROPEO|AMERICANO",
                                  "cantidad": "> 0", "posicion": "LARGA|CORTA", "pasos_arbol": "entero (americanas)"},
                          insumos=["spot", "volatilidad", "curva_*", "rendimiento_dividendo (opcional)"], curva_dv01="curva_descuento",
                          modelo="Europea: Black-Scholes-Merton con dividendo continuo; americana: árbol CRR",
                          limitaciones=_LIM_COMUN + ["Volatilidad constante (sin superficie).",
                                                     "Opciones sobre ETF de EE. UU.: americanas y con dividendos discretos."],
                          documentos=["INFORME_V4.md", "docs/FUNDAMENTOS_V4.md"]),
    "swap_ois": dict(desde="1.0", familia="V-2 Swaps", estado="ESTABLE", construir=_swap_ois,
                     campos={"moneda": "ISO 4217", "nocional": "> 0", "tasa_fija": "decimal anual simple ACT/360",
                             "inicio": "AAAA-MM-DD", "vencimiento": "AAAA-MM-DD", "frecuencia_meses": "entero",
                             "calendario": "clave de un insumo calendario", "curva": "clave (proyecta y descuenta)",
                             "posicion": "PAGADOR_FIJA|RECEPTOR_FIJA", "indice": "clave de fijaciones (opcional)"},
                     insumos=["curva_*", "calendario"], curva_dv01="curva",
                     modelo="Curva única: pata flotante compuesta = N·(DF(s)/DF(e) − 1); tasa par por anulación",
                     limitaciones=_LIM_COMUN + ["Contrato 1.0: swaps que empiezan en o después de la fecha valor (sin fijaciones)."],
                     documentos=["INFORME_V2.md"]),
    "cds": dict(desde="1.0", familia="V-6 CDS", estado="EXPERIMENTAL", construir=_cds,
                campos={"fecha_operacion": "AAAA-MM-DD (= fecha valor)", "vencimiento": "20 mar/jun/sep/dic",
                        "nocional": "> 0", "cupon_pb": "pb", "recuperacion_economica": "[0, 1) estimación del usuario",
                        "lado": "COMPRADOR|VENDEDOR", "curva_descuento": "clave", "curva_credito": "clave",
                        "calendario": "clave", "convenciones_isda": "bool (fin de día + medio día de devengo)"},
                insumos=["curva_*", "curva_credito_plana", "calendario"], curva_dv01="curva_descuento",
                modelo="Intensidad de default; patas de protección y primas con integración cerrada; valor sucio y limpio",
                limitaciones=_LIM_COMUN + ["EXPERIMENTAL: sin cotizaciones de CDS en FRI; spreads, curvas y recuperación son manuales.",
                                           "Reproduce los RFR Test Grids USD de jun-2022; no se declara equivalencia general con ISDA.",
                                           "La recuperación convencional de ISDA no se usa para valorizar."],
                documentos=["INFORME_V6.md", "INFORME_VALIDACION_ISDA.md", "docs/FUNDAMENTOS_V6.md"]),
}

_LIM_FIJ = "Fijaciones pasadas: se entregan como insumo 'fijaciones' (OBSERVADO); nunca se rellenan si faltan."
CATALOGO.update({
    "fra": dict(desde="1.1", familia="V-1 Forwards y FRA", estado="ESTABLE", construir=_fra, curva_dv01=None,
                campos={"moneda": "ISO 4217", "curva_proyeccion": "clave", "curva_descuento": "clave (opcional; por defecto la de proyección)",
                        "fecha_inicio": "AAAA-MM-DD", "fecha_fin": "AAAA-MM-DD", "tasa_pactada": "decimal anual simple",
                        "nocional": "> 0", "conteo": "ACT_360 (defecto) u otro ConteoDias", "posicion": "LARGA (paga fija) | CORTA"},
                insumos=["curva_*"], modelo="Tasa forward simple de la curva de proyección; liquidación descontada al inicio",
                limitaciones=_LIM_COMUN, documentos=["INFORME_V1.md"]),
    "swap_uf": dict(desde="1.1", familia="V-3A Swap Promedio Cámara en UF", estado="ESTABLE", construir=_swap_uf, curva_dv01=None,
                    campos={"nocional_uf": "UF", "tasa_real_fija": "decimal anual simple ACT/360", "inicio": "AAAA-MM-DD",
                            "vencimiento": "AAAA-MM-DD", "frecuencia_meses": "entero", "calendario": "clave", "curva_real": "clave (CLF)",
                            "curva_nominal": "clave (CLP)", "posicion": "PAGADOR_FIJA|RECEPTOR_FIJA",
                            "fuente_tasa_real": "ICP_REAL_PUBLICADO (defecto) | ICP_NOMINAL_Y_UF (pactada)",
                            "indice_uf": "UF", "indice_icp_real": "ICP_REAL", "indice_icp_nominal": "ICP"},
                    insumos=["curva_* (real y nominal)", "fijaciones UF (al menos la de la fecha valor)", "fijaciones ICP Real o ICP",
                             "calendario"],
                    modelo="Pata fija real contra ICP Real compuesto; flujos en UF convertidos a CLP con UF publicada o proyectada",
                    limitaciones=_LIM_COMUN + [_LIM_FIJ, "Reconstrucción del ICP solo desde el 1-jul-2021 (CBF)."],
                    documentos=["INFORME_V3A.md", "INFORME_INTERVENCIONES_BC.md"]),
    "ccs": dict(desde="1.1", familia="V-3B Cross Currency Swaps", estado="ESTABLE", construir=_ccs, curva_dv01=None,
                campos={"par": "BASE/COTIZADA", "moneda_colateral": "ISO", "moneda_reporte": "ISO", "inicio": "AAAA-MM-DD",
                        "vencimiento": "AAAA-MM-DD", "frecuencia_meses": "entero", "calendario": "clave",
                        "recibe": "{moneda, tipo FIJA|OVERNIGHT, nocional, tasa | indice + curva_proyeccion + spread, curva_descuento, "
                                  "intercambio_inicial, intercambio_final}", "paga": "igual que recibe",
                        "fecha_spot": "AAAA-MM-DD (opcional)", "pata_cotizada": "RECIBE|PAGA"},
                insumos=["spot (par)", "curva_* con moneda y moneda_colateral", "calendario"],
                modelo="Valor presente de cada pata en su moneda y colateral, convertido a la moneda de reporte con el spot",
                limitaciones=_LIM_COMUN + ["Nocional constante; las curvas deben declarar moneda y colateral."],
                documentos=["INFORME_V3B.md"]),
    "opcion_divisa": dict(desde="1.1", familia="V-4 Opciones", estado="ESTABLE", construir=_opcion_divisa, curva_dv01=None,
                          campos={"par": "BASE/COTIZADA", "curva_base": "clave", "curva_cotizada": "clave", "fecha_vencimiento": "AAAA-MM-DD",
                                  "strike": "cotizada por base", "tipo": "CALL|PUT", "nocional_base": "> 0",
                                  "ejercicio": "EUROPEO|AMERICANO", "posicion": "LARGA|CORTA", "pasos_arbol": "entero (americanas)"},
                          insumos=["spot (par)", "volatilidad (clave = par)", "curva_* (base y cotizada)"],
                          modelo="Europea: Garman-Kohlhagen; americana: árbol CRR",
                          limitaciones=_LIM_COMUN + ["Volatilidad constante (sin superficie)."], documentos=["INFORME_V4.md"]),
    "futuro": dict(desde="1.1", familia="V-5 Futuros", estado="ESTABLE", construir=_futuro, curva_dv01=None,
                   campos={"tipo_futuro": "ACCION|DIVISA|MATERIA_PRIMA|TASA_COMPUESTA|TASA_PLAZO",
                           "especificacion": "'SR3_CME' o {nombre, moneda, multiplicador, cotizacion PRECIO|INDICE_100_MENOS_TASA, fuente}",
                           "contratos": "> 0", "posicion": "LARGA|CORTA", "precio_ultima_liquidacion": "precio",
                           "precio_entrada": "opcional (solo informativo)", "...": "campos del tipo (ver docs/CONTRATO_API_FRI.md)"},
                   insumos=["spot", "curva_*", "fijaciones (tasa compuesta en curso o terminada)", "dividendos (opcional)"],
                   modelo="Precio teórico por costo de carry o tasa implícita; valor = margen pendiente desde la última liquidación",
                   limitaciones=_LIM_COMUN + ["El valor es el margen pendiente, no el resultado acumulado.",
                                              "La especificación del contrato debe declarar su fuente (salvo SR3_CME)."],
                   documentos=["INFORME_V5.md"]),
})
PENDIENTES_API: dict[str, str] = {}
# Campos de contrato agregados en 1.1 a instrumentos que ya existían en 1.0 (una solicitud 1.0 no puede usarlos).
CAMPOS_SOLO_1_1 = {"swap_ois": {"pata_flotante", "desfase_fijacion", "spread", "politica_fijacion_hoy"}}


# ----------------------------------------------------------------------------- funciones públicas
def catalogo(version: str = VERSION_CONTRATO) -> dict:
    if version not in VERSIONES_SOPORTADAS:
        raise ValueError(f"versión {version!r} no soportada: {VERSIONES_SOPORTADAS}")
    return {"version_contrato": version, "versiones_soportadas": list(VERSIONES_SOPORTADAS), "version_motor": version_motor(),
            "origenes": list(ORIGENES), "naturalezas": list(NATURALEZAS), "tipos_insumo": sorted(TIPOS_INSUMO[version]),
            "instrumentos": {k: {c: v for c, v in d.items() if c not in ("construir", "curva_dv01")}
                             for k, d in CATALOGO.items() if d["desde"] <= version},
            "motor_sin_adaptador": PENDIENTES_API}


def _version_segura(sol: dict | None) -> str:
    v = (sol or {}).get("version_contrato", "1.0") if isinstance(sol, dict) else VERSION_CONTRATO
    return v if v in VERSIONES_SOPORTADAS else VERSION_CONTRATO


def _envolver(f: Callable[[], dict], sol: dict | None = None) -> dict:
    VERSION = _version_segura(sol)  # noqa: N806  (los errores informan la versión pedida)
    try:
        return {"ok": True, **f()}
    except ErrorSolicitud as e:
        return {"ok": False, "version_contrato": VERSION, "error": {"codigo": e.codigo, "mensaje": e.mensaje, "campo": e.campo}}
    except ErrorFijacionFaltante as e:
        return {"ok": False, "version_contrato": VERSION, "error": {"codigo": "FIJACION_FALTANTE", "mensaje": str(e), "campo": None}}
    except (ErrorDatosMercado, ErrorExtrapolacion) as e:
        return {"ok": False, "version_contrato": VERSION, "error": {"codigo": "DATO_MERCADO", "mensaje": str(e), "campo": None}}
    except ErrorConvencion as e:
        return {"ok": False, "version_contrato": VERSION, "error": {"codigo": "CONVENCION", "mensaje": str(e), "campo": None}}
    except (KeyError, ValueError, TypeError) as e:
        return {"ok": False, "version_contrato": VERSION, "error": {"codigo": "ESQUEMA", "mensaje": repr(e), "campo": None}}


def _version(sol: dict) -> str:
    v = sol.get("version_contrato", "1.0")      # omitida: 1.0, por compatibilidad
    if v not in VERSIONES_SOPORTADAS:
        raise ErrorSolicitud("VERSION", f"contrato {v} no soportado; versiones: {', '.join(VERSIONES_SOPORTADAS)}", "version_contrato")
    return v


def _preparar(sol: dict):
    version = _version(sol)
    nombre = _req(sol, "instrumento", "solicitud")
    if nombre not in CATALOGO or CATALOGO[nombre]["desde"] > version:
        extra = f" (disponible desde el contrato {CATALOGO[nombre]['desde']})" if nombre in CATALOGO else ""
        raise ErrorSolicitud("NO_SOPORTADO", f"instrumento {nombre!r} no expuesto en el contrato {version}{extra}", "instrumento")
    fv = _d(_req(sol, "fecha_valor", "solicitud"), "fecha_valor")
    insumos = list(_req(_req(sol, "mercado", "solicitud"), "insumos", "mercado"))
    m, cals, _ = _mercado(fv, insumos, version)
    contrato = dict(_req(sol, "contrato", "solicitud"))
    if version == "1.0" and set(contrato) & CAMPOS_SOLO_1_1.get(nombre, set()):
        raise ErrorSolicitud("NO_SOPORTADO", f"campos {sorted(set(contrato) & CAMPOS_SOLO_1_1[nombre])} disponibles desde el contrato 1.1",
                             "contrato")
    inst = CATALOGO[nombre]["construir"](contrato, cals)
    return nombre, inst, m, insumos


def _cabecera(sol: dict, nombre: str, insumos: list[dict]) -> dict:
    nat, condic = _naturaleza(sol, insumos)
    return {"version_contrato": _version(sol), "version_motor": version_motor(), "instrumento": nombre,
            "estado_instrumento": CATALOGO[nombre]["estado"], "naturaleza": nat, "condicionado_por": condic,
            "insumos": [{k: ins.get(k) for k in ("id", "tipo", "clave", "origen", "fuente", "fecha")} for ins in insumos],
            "limitaciones": CATALOGO[nombre]["limitaciones"],
            "traza": {"hash_solicitud": _hash(sol), "fecha_valor": sol["fecha_valor"]}}


def _num(x: float) -> float | None:
    return x if math.isfinite(x) else None


def _flujos(nombre: str, inst: Any, m: Mercado) -> list[dict]:
    """Flujos pendientes tal como los proyecta el motor (sin cálculos propios de la API)."""
    if nombre == "swap_ois":
        d = inst.detalle(m)
        cd = m.curva(inst.curva_descuento)
        out = []
        for pata, fl in (("fija", d.flujos_fijos), ("flotante", d.flujos_flotantes)):
            for f in fl:
                df = cd.df(f.periodo.fecha_pago)
                out.append({"pata": pata, "inicio": f.periodo.inicio_devengo.isoformat(), "fin": f.periodo.fin_devengo.isoformat(),
                            "pago": f.periodo.fecha_pago.isoformat(), "tasa": f.tasa, "monto": f.monto, "estado": f.estado.name,
                            "df": df, "valor_presente": f.monto * df})
        return out
    if nombre == "swap_uf":
        return [{"pata": f.pata, "pago": f.fecha_pago.isoformat(), "monto_uf": f.monto_uf, "uf": f.uf, "origen_uf": f.origen_uf,
                 "monto_clp": f.monto_clp, "valor_presente_clp": f.vp_clp} for f in inst.flujos_clp(m)]
    if nombre == "cds":
        cd, cc = inst._curvas(m)
        out = []
        for p in inst.periodos:
            if p.fecha_pago <= m.fecha_valor:
                continue
            tau = inst._tau(p.inicio_devengo, p.fin_devengo)
            q = cc.supervivencia(inst._r(p.fin_devengo, m.fecha_valor))
            df = cd.df(p.fecha_pago)
            out.append({"pata": "primas", "inicio": p.inicio_devengo.isoformat(), "fin": p.fin_devengo.isoformat(),
                        "pago": p.fecha_pago.isoformat(), "dias": (p.fin_devengo - p.inicio_devengo).days,
                        "monto": inst.nocional * inst.cupon * tau, "supervivencia": q, "df": df,
                        "valor_presente_esperado": inst.nocional * inst.cupon * tau * q * df})
        return out
    return []


def valorizar(solicitud: dict) -> dict:
    def f():
        nombre, inst, m, insumos = _preparar(solicitud)
        v = inst.valorizar(m)
        cab = _cabecera(solicitud, nombre, insumos)
        adv = []
        if nombre == "cds":
            adv.append("En el CDS, 'valor' es el valor SUCIO; el spread par anula el valor LIMPIO (ver componentes).")
        return {**cab, "advertencias": adv,
                "resultado": {"moneda": v.moneda, "valor": _num(v.valor), "precio_contratacion": _num(v.precio_contratacion),
                              "unidad_precio": v.unidad_precio, "descripcion": v.instrumento,
                              "componentes": {k: _num(x) for k, x in v.componentes.items()},
                              "signo": "valor para el titular de la posición declarada (positivo = a favor)"},
                "flujos": _flujos(nombre, inst, m)}
    return _envolver(f, solicitud)


def sensibilidades(solicitud: dict) -> dict:
    def f():
        nombre, inst, m, insumos = _preparar(solicitud)
        clave_dv01 = CATALOGO[nombre]["curva_dv01"]
        if clave_dv01 is None:              # instrumentos 1.1: todas las curvas del mercado a la vez
            curva = sorted(m.curvas)
            texto = "todas las curvas (" + ", ".join(curva) + ")"
        else:
            curva = solicitud["contrato"][clave_dv01] if nombre != "forward_divisa" else solicitud["contrato"]["curva_cotizada"]
            texto = curva
        med = {"pv01_paralelo": {"valor": pv01_paralelo(inst, m, curva), "unidad": f"moneda por +1 pb en {texto}",
                                 "metodo": "diferencia central, revaluación completa"}}
        if _version(solicitud) >= "1.1":
            med["pv01_por_curva"] = {"valor": {c: pv01_paralelo(inst, m, c) for c in sorted(m.curvas)},
                                     "unidad": "moneda por +1 pb en cada curva por separado",
                                     "metodo": "diferencia central, revaluación completa"}
        if nombre in ("opcion_accion", "opcion_divisa"):
            g = inst.griegas(m) if inst.ejercicio is Ejercicio.EUROPEO else inst.griegas_numericas(m)
            modelo = "BSM" if nombre == "opcion_accion" else "Garman-Kohlhagen"
            med["griegas"] = {"valor": {k: _num(x) for k, x in dataclasses.asdict(g).items()},
                              "metodo": f"analíticas {modelo}" if inst.ejercicio is Ejercicio.EUROPEO else "revaluación con el árbol"}
            if _version(solicitud) >= "1.1":
                med["griegas"]["unidad"] = "vega y rho por 1,00 (100 puntos); theta por año"
        if nombre == "cds":
            med["hazard01"] = {"valor": hazard01(inst, m), "unidad": "moneda por +1 pb de intensidad", "metodo": "sin recalibrar"}
            med["recuperacion"] = {"valor": sensibilidad_recuperacion(inst, m), "unidad": "moneda por +1 pp de recuperación",
                                   "metodo": "curva de intensidad fija"}
            med["salto_a_default"] = {"valor": inst.salto_a_default(m), "unidad": "moneda"}
        return {**_cabecera(solicitud, nombre, insumos), "medidas": med}
    return _envolver(f, solicitud)


def escenarios(solicitud: dict, lista: list[dict]) -> dict:
    """Cada escenario: {"nombre", "spot": {clave: relativo}, "curva": {clave: pb}, "volatilidad": {clave: puntos},
    "credito": {clave: pb de intensidad}, "recuperacion": absoluto}. Crédito y recuperación solo para el CDS."""
    def f():
        nombre, inst, m, insumos = _preparar(solicitud)
        base = inst.valorizar(m).valor
        out = []
        for e in lista:
            esc = Escenario(e["nombre"], dict(e.get("spot", {})),
                            {k: DesplazamientoParalelo(float(pb)) for k, pb in e.get("curva", {}).items()},
                            dict(e.get("volatilidad", {})))
            mm, ii = esc.aplicar(m), inst
            for k, pb in e.get("credito", {}).items():
                mm = mm.con_curva_credito(k, mm.curva_credito(k).desplazada(float(pb)))
            if "recuperacion" in e:
                if nombre != "cds":
                    raise ErrorSolicitud("ESQUEMA", "choque de recuperación solo para el CDS", "escenarios.recuperacion")
                ii = dataclasses.replace(inst, recuperacion=inst.recuperacion + float(e["recuperacion"]))
            v = ii.valorizar(mm).valor
            out.append({"nombre": e["nombre"], "valor": v, "pyg": v - base})
        cab = _cabecera(solicitud, nombre, insumos)
        cab["naturaleza"] = "SIMULACION" if cab["naturaleza"] != "RESULTADO_HIPOTETICO" else cab["naturaleza"]
        return {**cab, "valor_base": base, "escenarios": out}
    return _envolver(f, solicitud)


def explicar(instrumento: str) -> dict:
    if instrumento not in CATALOGO:
        return {"ok": False, "version_contrato": VERSION_CONTRATO,
                "error": {"codigo": "NO_SOPORTADO", "mensaje": PENDIENTES_API.get(instrumento, "desconocido"), "campo": "instrumento"}}
    d = CATALOGO[instrumento]
    return {"ok": True, "version_contrato": VERSION_CONTRATO, "version_motor": version_motor(), "instrumento": instrumento,
            "disponible_desde": d["desde"], "familia": d["familia"], "estado": d["estado"], "modelo": d["modelo"], "campos": d["campos"],
            "insumos": d["insumos"], "limitaciones": d["limitaciones"], "documentos": d["documentos"],
            "calcula": False, "nota": "Información estática del contrato; no se generó con un LLM ni calcula valores."}
