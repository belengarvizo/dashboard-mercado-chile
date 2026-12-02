"""Interfaz única del Financial Pricing Engine para FRI. Contrato 1.0 (docs/CONTRATO_API_FRI.md).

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

VERSION_CONTRATO = "1.0"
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


def _mercado(fv: date, insumos: list[dict]) -> tuple[Mercado, dict[str, Calendario], dict[str, Any]]:
    curvas, spots, vols, rq, credito, cals, otros = {}, {}, {}, {}, {}, {}, {}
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
        if tipo == "spot":
            spots[clave] = float(_req(ins, "valor", ruta))
        elif tipo == "volatilidad":
            vols[clave] = float(_req(ins, "valor", ruta))
        elif tipo == "rendimiento_dividendo":
            rq[clave] = float(_req(ins, "valor", ruta))
        elif tipo == "curva_plana":
            curvas[clave] = CurvaPlana(fv, float(_req(ins, "tasa_continua", ruta)))
        elif tipo == "curva_nodos":
            nodos = _req(ins, "nodos", ruta)
            interp = Interpolacion[ins.get("interpolacion", "LOG_LINEAL_DF")]
            curvas[clave] = CurvaInterpolada.desde_tasas_cero(fv, [_d(f, ruta) for f, _ in nodos], [float(z) for _, z in nodos], interp)
        elif tipo == "curva_swaps_isda_rfr":
            cal = cals.get(_req(ins, "calendario", ruta))
            if cal is None:
                raise ErrorSolicitud("DATO_FALTANTE", f"falta el calendario {ins['calendario']!r}", f"{ruta}.calendario")
            curvas[clave] = curva_ois_isda_rfr(fv, [(p, float(k)) for p, k in _req(ins, "tasas", ruta)], cal,
                                               dias_spot=int(ins.get("dias_spot", 2)))
        elif tipo == "curva_credito_plana":
            credito[clave] = CurvaSupervivencia.constante(fv, float(_req(ins, "intensidad", ruta)), _d(_req(ins, "hasta", ruta), ruta),
                                                          medida=MedidaProbabilidad.NEUTRAL_AL_RIESGO)
        elif tipo == "calendario":
            pass
        else:
            otros[clave] = ins
            raise ErrorSolicitud("NO_SOPORTADO", f"tipo de insumo {tipo!r} no soportado en el contrato {VERSION_CONTRATO}", f"{ruta}.tipo")
    m = Mercado(fv, curvas=curvas, spots=spots, volatilidades=vols, rendimientos_dividendo=rq, curvas_credito=credito)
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
    per = generar_cronograma(_d(_req(c, "inicio", "contrato"), "contrato.inicio"), _d(_req(c, "vencimiento", "contrato"), "contrato.vencimiento"),
                             ReglasCronograma(int(c.get("frecuencia_meses", 12)), cal, AjusteDiaHabil.SIGUIENTE_MODIFICADO))
    n, curva = float(_req(c, "nocional", "contrato")), _req(c, "curva", "contrato")
    pos = PosicionSwap[_req(c, "posicion", "contrato")]
    return Swap(_req(c, "moneda", "contrato"), PataFija(per, n, float(_req(c, "tasa_fija", "contrato"))),
                PataOvernightCompuesta(per, n, c.get("indice", "OVERNIGHT"), curva), curva, pos)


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


_LIM_COMUN = ["Tasas deterministas; sin CVA, CSA ni convexidad salvo la declarada.",
              "Calendarios y curvas son insumos del usuario: el motor no incorpora feriados ni datos de mercado."]

CATALOGO: dict[str, dict] = {
    "forward_accion": dict(familia="V-1 Forwards", estado="ESTABLE", construir=_forward_accion,
                           campos={"subyacente": "str", "moneda": "ISO 4217", "curva_descuento": "clave de curva",
                                   "fecha_vencimiento": "AAAA-MM-DD", "precio_pactado": "moneda por acción",
                                   "cantidad": "acciones (> 0)", "posicion": "LARGA|CORTA"},
                           insumos=["spot", "curva_*", "rendimiento_dividendo (opcional)"], curva_dv01="curva_descuento",
                           modelo="Costo de financiamiento: F = S·e^{(r−q)T} (o dividendos discretos); V = signo·n·(F − K)·DF(T)",
                           limitaciones=_LIM_COMUN, documentos=["INFORME_V1.md"]),
    "forward_divisa": dict(familia="V-1 Forwards", estado="ESTABLE", construir=_forward_divisa,
                           campos={"par": "BASE/COTIZADA, p. ej. USD/CLP", "curva_base": "clave", "curva_cotizada": "clave",
                                   "fecha_vencimiento": "AAAA-MM-DD", "tipo_cambio_pactado": "cotizada por base",
                                   "nocional_base": "monto en moneda base", "posicion": "LARGA|CORTA"},
                           insumos=["spot (par)", "curva_* (base y cotizada)"], curva_dv01="curva_cotizada",
                           modelo="Paridad cubierta: F = S·DF_base/DF_cotizada; V = signo·N·(F − K)·DF_cotizada",
                           limitaciones=_LIM_COMUN, documentos=["INFORME_V1.md"]),
    "opcion_accion": dict(familia="V-4 Opciones", estado="ESTABLE", construir=_opcion_accion,
                          campos={"subyacente": "str", "moneda": "ISO 4217", "curva_descuento": "clave", "fecha_vencimiento": "AAAA-MM-DD",
                                  "strike": "moneda por acción", "tipo": "CALL|PUT", "ejercicio": "EUROPEO|AMERICANO",
                                  "cantidad": "> 0", "posicion": "LARGA|CORTA", "pasos_arbol": "entero (americanas)"},
                          insumos=["spot", "volatilidad", "curva_*", "rendimiento_dividendo (opcional)"], curva_dv01="curva_descuento",
                          modelo="Europea: Black-Scholes-Merton con dividendo continuo; americana: árbol CRR",
                          limitaciones=_LIM_COMUN + ["Volatilidad constante (sin superficie).",
                                                     "Opciones sobre ETF de EE. UU.: americanas y con dividendos discretos."],
                          documentos=["INFORME_V4.md", "docs/FUNDAMENTOS_V4.md"]),
    "swap_ois": dict(familia="V-2 Swaps", estado="ESTABLE", construir=_swap_ois,
                     campos={"moneda": "ISO 4217", "nocional": "> 0", "tasa_fija": "decimal anual simple ACT/360",
                             "inicio": "AAAA-MM-DD", "vencimiento": "AAAA-MM-DD", "frecuencia_meses": "entero",
                             "calendario": "clave de un insumo calendario", "curva": "clave (proyecta y descuenta)",
                             "posicion": "PAGADOR_FIJA|RECEPTOR_FIJA", "indice": "clave de fijaciones (opcional)"},
                     insumos=["curva_*", "calendario"], curva_dv01="curva",
                     modelo="Curva única: pata flotante compuesta = N·(DF(s)/DF(e) − 1); tasa par por anulación",
                     limitaciones=_LIM_COMUN + ["Contrato 1.0: swaps que empiezan en o después de la fecha valor (sin fijaciones)."],
                     documentos=["INFORME_V2.md"]),
    "cds": dict(familia="V-6 CDS", estado="EXPERIMENTAL", construir=_cds,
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

PENDIENTES_API = {
    "fra": "V-1, motor disponible; adaptador de API pendiente (contrato 1.1)",
    "swap_uf": "V-3A, motor disponible (B y C cerradas); adaptador pendiente: requiere ICP Real o ICP y UF observados",
    "ccs": "V-3B, motor disponible; adaptador pendiente",
    "opcion_divisa": "V-4, motor disponible; adaptador pendiente",
    "futuros": "V-5, motor disponible (SR3 verificado con el rulebook CME); adaptador pendiente",
}


# ----------------------------------------------------------------------------- funciones públicas
def catalogo() -> dict:
    return {"version_contrato": VERSION_CONTRATO, "version_motor": version_motor(), "origenes": list(ORIGENES),
            "naturalezas": list(NATURALEZAS),
            "instrumentos": {k: {c: v for c, v in d.items() if c != "construir"} for k, d in CATALOGO.items()},
            "motor_sin_adaptador": PENDIENTES_API}


def _envolver(f: Callable[[], dict]) -> dict:
    try:
        return {"ok": True, **f()}
    except ErrorSolicitud as e:
        return {"ok": False, "version_contrato": VERSION_CONTRATO, "error": {"codigo": e.codigo, "mensaje": e.mensaje, "campo": e.campo}}
    except ErrorFijacionFaltante as e:
        return {"ok": False, "version_contrato": VERSION_CONTRATO, "error": {"codigo": "FIJACION_FALTANTE", "mensaje": str(e), "campo": None}}
    except (ErrorDatosMercado, ErrorExtrapolacion) as e:
        return {"ok": False, "version_contrato": VERSION_CONTRATO, "error": {"codigo": "DATO_MERCADO", "mensaje": str(e), "campo": None}}
    except ErrorConvencion as e:
        return {"ok": False, "version_contrato": VERSION_CONTRATO, "error": {"codigo": "CONVENCION", "mensaje": str(e), "campo": None}}
    except (KeyError, ValueError, TypeError) as e:
        return {"ok": False, "version_contrato": VERSION_CONTRATO, "error": {"codigo": "ESQUEMA", "mensaje": repr(e), "campo": None}}


def _preparar(sol: dict):
    if sol.get("version_contrato", VERSION_CONTRATO) != VERSION_CONTRATO:
        raise ErrorSolicitud("VERSION", f"contrato {sol.get('version_contrato')} no soportado; este es {VERSION_CONTRATO}", "version_contrato")
    nombre = _req(sol, "instrumento", "solicitud")
    if nombre not in CATALOGO:
        raise ErrorSolicitud("NO_SOPORTADO", f"instrumento {nombre!r} no expuesto en el contrato {VERSION_CONTRATO}"
                             + (f" ({PENDIENTES_API[nombre]})" if nombre in PENDIENTES_API else ""), "instrumento")
    fv = _d(_req(sol, "fecha_valor", "solicitud"), "fecha_valor")
    insumos = list(_req(_req(sol, "mercado", "solicitud"), "insumos", "mercado"))
    m, cals, _ = _mercado(fv, insumos)
    inst = CATALOGO[nombre]["construir"](dict(_req(sol, "contrato", "solicitud")), cals)
    return nombre, inst, m, insumos


def _cabecera(sol: dict, nombre: str, insumos: list[dict]) -> dict:
    nat, condic = _naturaleza(sol, insumos)
    return {"version_contrato": VERSION_CONTRATO, "version_motor": version_motor(), "instrumento": nombre,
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
    return _envolver(f)


def sensibilidades(solicitud: dict) -> dict:
    def f():
        nombre, inst, m, insumos = _preparar(solicitud)
        curva = solicitud["contrato"][CATALOGO[nombre]["curva_dv01"]] if nombre != "forward_divisa" else solicitud["contrato"]["curva_cotizada"]
        med = {"pv01_paralelo": {"valor": pv01_paralelo(inst, m, curva), "unidad": f"moneda por +1 pb en {curva}",
                                 "metodo": "diferencia central, revaluación completa"}}
        if nombre == "opcion_accion":
            g = inst.griegas(m) if inst.ejercicio is Ejercicio.EUROPEO else inst.griegas_numericas(m)
            med["griegas"] = {"valor": {k: _num(x) for k, x in dataclasses.asdict(g).items()},
                              "metodo": "analíticas BSM" if inst.ejercicio is Ejercicio.EUROPEO else "revaluación con el árbol"}
        if nombre == "cds":
            med["hazard01"] = {"valor": hazard01(inst, m), "unidad": "moneda por +1 pb de intensidad", "metodo": "sin recalibrar"}
            med["recuperacion"] = {"valor": sensibilidad_recuperacion(inst, m), "unidad": "moneda por +1 pp de recuperación",
                                   "metodo": "curva de intensidad fija"}
            med["salto_a_default"] = {"valor": inst.salto_a_default(m), "unidad": "moneda"}
        return {**_cabecera(solicitud, nombre, insumos), "medidas": med}
    return _envolver(f)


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
    return _envolver(f)


def explicar(instrumento: str) -> dict:
    if instrumento not in CATALOGO:
        return {"ok": False, "version_contrato": VERSION_CONTRATO,
                "error": {"codigo": "NO_SOPORTADO", "mensaje": PENDIENTES_API.get(instrumento, "desconocido"), "campo": "instrumento"}}
    d = CATALOGO[instrumento]
    return {"ok": True, "version_contrato": VERSION_CONTRATO, "version_motor": version_motor(), "instrumento": instrumento,
            "familia": d["familia"], "estado": d["estado"], "modelo": d["modelo"], "campos": d["campos"],
            "insumos": d["insumos"], "limitaciones": d["limitaciones"], "documentos": d["documentos"],
            "calcula": False, "nota": "Información estática del contrato; no se generó con un LLM ni calcula valores."}
