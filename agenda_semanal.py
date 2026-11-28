"""Agenda económica semanal de FRI (H3-D4): semanas de lunes a domingo, eventos agrupados por día, estados y cobertura.

Reutiliza el calendario económico existente (calendario_economico.EVENTOS, con las fechas de publicación de la fuente
única publicaciones_oficiales.py) y la infraestructura de H3-D (reloj para la fecha y hora de Santiago; las fechas de los
datos de la base para saber si un dato ya está en FRI). NO usa los calendarios de sesiones bursátiles
(calendarios_financieros): esos dicen cuándo opera un mercado, no cuándo se publica un dato.

ESTADOS DE UN EVENTO (no se confunden)
    - PENDIENTE: todavía no llega su hora (o su fecha, si no tiene hora) en Chile.
    - HORA PREVISTA TRANSCURRIDA: ya pasó la hora programada, pero nadie confirmó la publicación. Que pase la hora NO
      prueba que se publicó (puede postergarse).
    - PUBLICACIÓN CONFIRMADA: hay una confirmación registrada en publicaciones_oficiales.py (alguien la comprobó en la
      fuente). Hoy no hay ninguna.
    - DATO DISPONIBLE EN FRI: la base de FRI ya tiene el dato de ese período. Prueba que se publicó y se cargó.
    Sin hora publicada no se inventa una: se compara solo la fecha y se dice «fecha prevista transcurrida».

COBERTURA
    Una semana sin eventos NO prueba que no haya publicaciones: puede estar fuera de la cobertura cargada de algún tipo
    (por ejemplo, el IPC de 2027 mientras el INE no publique su agenda) o tratarse de tipos sin agenda oficial (Imacec,
    OPEP+). Cada semana lleva sus advertencias de cobertura y la antigüedad de las verificaciones.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import calendario_economico as cal
import publicaciones_oficiales as po

PENDIENTE = "Pendiente"
HORA_TRANSCURRIDA = "Hora prevista transcurrida"
FECHA_TRANSCURRIDA = "Fecha prevista transcurrida"
CONFIRMADA = "Publicación confirmada"
DATO_EN_FRI = "Dato disponible en FRI"

# Serie de la base que recibe el dato de cada tipo de publicación (para «dato disponible en FRI»).
SERIE_DEL_TIPO = {
    "IPC": "IPC variación 12 meses (inflación anual, empalme base 2023=100)",
    "EMPLEO": "Tasa de desocupación nacional (INE, sin ajuste estacional)",
    "EMPLEO EE.UU.": "Tasa de desempleo de EEUU (UNRATE)",
}
CLAVE_DEL_TIPO = {"IPC": "IPC", "EMPLEO": "EMPLEO_INE", "EMPLEO EE.UU.": "EMPLEO_BLS"}
SIN_AGENDA_OFICIAL = ("IMACEC", "OPEP+")
# Tipos con agenda periódica cargada: fuera de su rango, una semana tiene cobertura incompleta.
TIPOS_CON_COBERTURA = list(cal.TIPOS_MANTENIDOS) + ["EMPLEO", "EMPLEO EE.UU."]
NOMBRE_EN_AVISOS = {"EMPLEO": "Empleo INE", "EMPLEO EE.UU.": "Empleo EE. UU. (BLS)"}

# Origen de la FECHA de cada tipo. «oficial»: publicada por la institución. «derivada»: calculada por regla y contrastada
# con la fuente (el IPoM sale de la RPM ampliada y coincide con el calendario del BCCh 2026-2027). «secundaria»: tomada
# de un tercero porque la institución no publica una lista. Un evento con confirmado=False sería «estimada».
FECHA_OFICIAL, FECHA_DERIVADA, FECHA_SECUNDARIA, FECHA_ESTIMADA = "oficial", "derivada", "secundaria", "estimada"
ORIGEN_DE_FECHA = {"IPoM": FECHA_DERIVADA, "IMACEC": FECHA_SECUNDARIA, "OPEP+": FECHA_SECUNDARIA}
TEXTO_ORIGEN = {
    FECHA_OFICIAL: "Fecha confirmada por la institución",
    FECHA_DERIVADA: "Fecha derivada de la RPM, contrastada con el BCCh",
    FECHA_SECUNDARIA: "Fecha de fuente secundaria",
    FECHA_ESTIMADA: "Fecha estimada",
}


def origen_de_fecha(e) -> str:
    if not e.confirmado:
        return FECHA_ESTIMADA
    return ORIGEN_DE_FECHA.get(e.tipo, FECHA_OFICIAL)
DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def lunes_de(d: date) -> date:
    return d - timedelta(days=d.weekday())


def texto_semana(lunes: date) -> str:
    domingo = lunes + timedelta(days=6)
    if lunes.year != domingo.year:
        return f"Lunes {lunes.day} de {MESES[lunes.month]} de {lunes.year} al domingo {domingo.day} de {MESES[domingo.month]} de {domingo.year}"
    if lunes.month != domingo.month:
        return f"Lunes {lunes.day} de {MESES[lunes.month]} al domingo {domingo.day} de {MESES[domingo.month]} de {domingo.year}"
    return f"Lunes {lunes.day} al domingo {domingo.day} de {MESES[domingo.month]} de {domingo.year}"


def texto_dia(d: date) -> str:
    return f"{DIAS_SEMANA[d.weekday()].capitalize()} {d.day} de {MESES[d.month]}"


def limites_de_navegacion(eventos=None) -> tuple[date, date]:
    """Primera y última semana con datos cargados: no se navega más allá."""
    eventos = cal.EVENTOS if eventos is None else eventos
    return lunes_de(min(e.fecha_inicio for e in eventos)), lunes_de(max(e.fecha_fin for e in eventos))


def _pais(e) -> str:
    return cal.FUENTE_POR_TIPO.get(e.tipo, ("", "", "", "INT"))[3]


def eventos_de_semana(lunes: date, eventos=None) -> dict[date, list]:
    """{día: [eventos]} de lunes a domingo (solo días con eventos), Chile primero y luego por hora (sin hora al final).
    Un evento de varios días va en su primer día dentro de la semana."""
    eventos = cal.EVENTOS if eventos is None else eventos
    domingo = lunes + timedelta(days=6)
    por_dia: dict[date, list] = {}
    for e in eventos:
        if e.fecha_inicio <= domingo and e.fecha_fin >= lunes:
            por_dia.setdefault(max(e.fecha_inicio, lunes), []).append(e)
    for dia in por_dia:
        por_dia[dia].sort(key=lambda e: (_pais(e) != "CL", e.hora == "", e.hora, e.tipo))
    return dict(sorted(por_dia.items()))


def instante_previsto(e) -> datetime | None:
    """Fecha y hora previstas en Chile (sin zona), del último día del evento. None si no hay hora publicada."""
    if not e.hora:
        return None
    h, m = (int(x) for x in e.hora.split(":"))
    return datetime.combine(e.fecha_fin, time(h, m))


def _confirmacion(e) -> date | None:
    clave = CLAVE_DEL_TIPO.get(e.tipo)
    for p in po.de(clave) if clave else ():
        if p.periodo == e.periodo:
            return p.publicacion_confirmada
    return None


def estado(e, ahora_chile: datetime, fechas_por_serie: dict[str, set] | None = None) -> str:
    """Estado del evento con la hora de Chile (`ahora_chile` sin zona, ya en Santiago)."""
    serie = SERIE_DEL_TIPO.get(e.tipo)
    # Solo desde la fecha programada: un dato del período que ya estaba en la base ANTES no se atribuye a esta
    # publicación (indicaría otra fuente o un error de fechas).
    if serie and e.periodo and fechas_por_serie is not None and ahora_chile.date() >= e.fecha_inicio:
        anio, mes = (int(x) for x in e.periodo.split("-"))
        if date(anio, mes, 1) in fechas_por_serie.get(serie, set()):
            return DATO_EN_FRI
    if _confirmacion(e):
        return CONFIRMADA
    previsto = instante_previsto(e)
    if previsto is None:
        return FECHA_TRANSCURRIDA if ahora_chile.date() > e.fecha_fin else PENDIENTE
    return HORA_TRANSCURRIDA if ahora_chile >= previsto else PENDIENTE


def _hace(dias: int) -> str:
    return "hoy" if dias == 0 else f"hace {dias} día" + ("" if dias == 1 else "s")


def advertencias_de_cobertura(lunes: date, hoy: date) -> list[str]:
    """Qué no cubre el calendario en esa semana, y qué tan antiguas son las verificaciones."""
    domingo = lunes + timedelta(days=6)
    avisos = []
    ultimas = cal.cobertura_por_tipo()
    primeras: dict[str, date] = {}
    for e in cal.EVENTOS:
        primeras[e.tipo] = min(primeras.get(e.tipo, e.fecha_inicio), e.fecha_inicio)
    for tipo in TIPOS_CON_COBERTURA:
        if tipo not in ultimas:
            continue
        nombre = NOMBRE_EN_AVISOS.get(tipo, cal.INDICADOR_POR_TIPO[tipo]["etiqueta"])
        if lunes > ultimas[tipo]:
            avisos.append(f"{nombre}: sin fechas cargadas después del {ultimas[tipo]:%d-%m-%Y}.")
        elif domingo < primeras[tipo]:
            avisos.append(f"{nombre}: sin fechas cargadas antes del {primeras[tipo]:%d-%m-%Y}.")
    avisos.append("Imacec y OPEP+ no tienen una agenda oficial cargada (fechas sueltas de fuentes secundarias).")
    dias_reuniones = (hoy - cal.CALENDARIO_VERIFICADO_AL).days
    dias_publicaciones = (hoy - po.VERSION).days
    avisos.append(f"Reuniones (RPM, FOMC) verificadas al {cal.CALENDARIO_VERIFICADO_AL:%d-%m-%Y} ({_hace(dias_reuniones)}); "
                  f"fechas de publicación (IPC, empleo) verificadas al {po.VERSION:%d-%m-%Y} ({_hace(dias_publicaciones)}).")
    return avisos


def cobertura_incompleta(lunes: date) -> bool:
    """True si algún tipo mantenido o de empleo no cubre esa semana."""
    domingo = lunes + timedelta(days=6)
    ultimas = cal.cobertura_por_tipo()
    primeras: dict[str, date] = {}
    for e in cal.EVENTOS:
        primeras[e.tipo] = min(primeras.get(e.tipo, e.fecha_inicio), e.fecha_inicio)
    return any(lunes > ultimas[t] or domingo < primeras[t] for t in TIPOS_CON_COBERTURA if t in ultimas)


@dataclass(frozen=True)
class FilaAgenda:
    hora: str               # hora de Chile o «Hora no publicada»
    hora_origen: str        # «08:30 hora del Este» si la fuente la publica en otra zona
    etiqueta: str
    pais: str
    titulo: str
    institucion: str
    fuente: str
    url: str
    fecha_texto: str        # «8 y 9 de diciembre» para eventos de varios días
    origen_fecha: str       # oficial | derivada | secundaria | estimada
    estado: str


def filas_de_semana(lunes: date, ahora_chile: datetime, fechas_por_serie=None) -> dict[date, list[FilaAgenda]]:
    resultado = {}
    for dia, eventos in eventos_de_semana(lunes).items():
        filas = []
        for e in eventos:
            institucion, fuente, url, pais = cal.FUENTE_POR_TIPO.get(e.tipo, (cal.INDICADOR_POR_TIPO[e.tipo]["organismo"], "", "", "INT"))
            origen = ""
            if e.hora_origen and e.zona_origen == po.ZONA_NUEVA_YORK:
                origen = f"{e.hora_origen} hora del Este (EE. UU.)"
            varios = (f"{e.fecha_inicio.day} al {e.fecha_fin.day} de {MESES[e.fecha_fin.month]}"
                      if e.fecha_fin != e.fecha_inicio else "")
            filas.append(FilaAgenda(e.hora or "Hora no publicada", origen, cal.INDICADOR_POR_TIPO[e.tipo]["etiqueta"], pais,
                                    e.descripcion, institucion, fuente, url, varios, origen_de_fecha(e),
                                    estado(e, ahora_chile, fechas_por_serie)))
        resultado[dia] = filas
    return resultado
