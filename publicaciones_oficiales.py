"""Fuente ÚNICA y versionada de fechas oficiales de publicación de datos (H3-D4, calendario semanal).

La comparten el calendario económico (calendario_economico.py: eventos de la agenda) y los perfiles de frescura
(frescura.py: cuándo se espera el dato siguiente). Antes cada módulo tenía su propia copia de las fechas del IPC, la
desocupación y el desempleo de EE. UU.

REGLAS
    - Solo fechas y horas PUBLICADAS por la institución, copiadas de su fuente oficial, con la fecha en que se leyó.
      Nada se deriva ni se estima aquí.
    - La hora se guarda como la publica la fuente, en SU zona horaria (zona). La conversión a America/Santiago se hace
      al mostrar, con zoneinfo y para la fecha de cada evento (horario de verano incluido). Sin hora publicada: None.
    - `periodo` es el período de referencia del dato («AAAA-MM»); para la desocupación de Chile (trimestre móvil) es el
      ÚLTIMO mes del trimestre, igual que el BCCh fecha la serie.
    - `publicacion_confirmada`: fecha en que alguien comprobó en la fuente que el dato YA se publicó. Se registra a mano;
      que haya pasado la hora programada no basta. Hoy no hay ninguna registrada.

VERSIÓN: 2026-11-27.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time

VERSION = date(2026, 11, 27)

ZONA_SANTIAGO = "America/Santiago"
ZONA_NUEVA_YORK = "America/New_York"


@dataclass(frozen=True)
class Publicacion:
    clave: str                      # IPC | EMPLEO_INE | EMPLEO_BLS
    periodo: str                    # «AAAA-MM» del dato
    fecha: date
    hora: time | None               # en `zona`; None si la fuente no la publica
    zona: str
    institucion: str
    fuente: str
    url: str
    verificado_al: date
    publicacion_confirmada: date | None = None


_INE = "INE Chile"
_URL_INE_2026 = "https://www.ine.gob.cl/inicio/agendaestadistica"
_BLS = "Bureau of Labor Statistics (EE. UU.)"
_URL_BLS_2026 = "https://www.bls.gov/schedule/2026/"
_URL_BLS_EMPSIT = "https://www.bls.gov/schedule/news_release/empsit.htm"

# IPC: «Calendario 2026 — Indicadores de Coyuntura INE», actualización del 10-04-2026 (leído el 01-10-2026; la fila de
# noviembre se volvió a leer en la Agenda Estadística el 27-11-2026: «07 08:00 Índice de Precios al Consumidor (IPC),
# período noviembre 2026»). Hora de Chile.
_IPC_2026 = [
    ("2025-12", date(2026, 1, 8)), ("2026-01", date(2026, 2, 6)), ("2026-02", date(2026, 3, 6)),
    ("2026-03", date(2026, 4, 8)), ("2026-04", date(2026, 5, 8)), ("2026-05", date(2026, 6, 8)),
    ("2026-06", date(2026, 7, 8)), ("2026-07", date(2026, 8, 7)), ("2026-08", date(2026, 9, 8)),
    ("2026-09", date(2026, 10, 8)), ("2026-10", date(2026, 11, 6)), ("2026-11", date(2026, 12, 7)),
]

# Empleo BLS («Employment Situation»): https://www.bls.gov/schedule/news_release/empsit.htm, leído el 27-11-2026, y
# https://www.bls.gov/schedule/2026/ («NOTE: All times on calendar are Eastern Time»). 08:30 hora del Este.
_EMPLEO_BLS = [
    ("2026-10", date(2026, 11, 6)), ("2026-11", date(2026, 12, 4)), ("2026-12", date(2027, 1, 8)),
    ("2027-01", date(2027, 2, 5)), ("2027-02", date(2027, 3, 5)), ("2027-03", date(2027, 4, 2)),
    ("2027-04", date(2027, 5, 7)), ("2027-05", date(2027, 6, 4)), ("2027-06", date(2027, 7, 2)),
    ("2027-07", date(2027, 8, 6)), ("2027-08", date(2027, 9, 3)), ("2027-09", date(2027, 10, 8)),
    ("2027-10", date(2027, 11, 5)), ("2027-11", date(2027, 12, 3)),
]

PUBLICACIONES: tuple[Publicacion, ...] = tuple(
    [Publicacion("IPC", p, f, time(8, 0), ZONA_SANTIAGO, _INE, "INE, Agenda Estadística 2026", _URL_INE_2026,
                 date(2026, 10, 1) if f < date(2026, 12, 7) else date(2026, 11, 27)) for p, f in _IPC_2026]
    # Empleo INE: «30 09:00 Empleo Nacional, período septiembre – noviembre 2026» (Agenda Estadística, leída el
    # 27-11-2026). El trimestre sep-nov se fecha con su último mes (2026-11).
    + [Publicacion("EMPLEO_INE", "2026-11", date(2026, 12, 30), time(9, 0), ZONA_SANTIAGO, _INE,
                   "INE, Agenda Estadística 2026", _URL_INE_2026, date(2026, 11, 27))]
    + [Publicacion("EMPLEO_BLS", p, f, time(8, 30), ZONA_NUEVA_YORK, _BLS,
                   "BLS, Employment Situation schedule (Eastern Time)", _URL_BLS_EMPSIT, date(2026, 11, 27))
       for p, f in _EMPLEO_BLS]
)


def de(clave: str) -> tuple[Publicacion, ...]:
    return tuple(p for p in PUBLICACIONES if p.clave == clave)


def como_pares(clave: str) -> tuple[tuple[str, str], ...]:
    """((período, fecha ISO), ...) para frescura.Perfil.publicaciones."""
    return tuple((p.periodo, p.fecha.isoformat()) for p in de(clave))


def cobertura(clave: str) -> tuple[date, date] | None:
    """Primera y última fecha de publicación cargadas para esa clave."""
    fechas = [p.fecha for p in de(clave)]
    return (min(fechas), max(fechas)) if fechas else None
