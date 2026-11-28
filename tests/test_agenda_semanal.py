"""H3-D4: agenda económica semanal (agenda_semanal.py), fuente única de fechas (publicaciones_oficiales.py) y su uso en el
calendario económico y la frescura. Offline, con fechas fijas.

QUÉ SE PRUEBA
    - Navegación de lunes a domingo, límites de cobertura, cambios de mes y de año.
    - Conversión a America/Santiago con el horario de verano de Chile y de EE. UU.
    - Estados: pendiente, hora prevista transcurrida (sin confirmación), dato disponible en FRI; sin hora no se inventa.
    - Cobertura incompleta: una semana sin eventos fuera de cobertura no se presenta como «sin publicaciones».
    - Chile primero; fuente única compartida con la frescura; compatibilidad con la interfaz clásica y el PDF.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import sys
from datetime import date, datetime, time

import pytest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import agenda_semanal as ag  # noqa: E402
import calendario_economico as cal  # noqa: E402
import frescura  # noqa: E402
import publicaciones_oficiales as po  # noqa: E402


# ---------------------------------------------------------------------------
# Semanas y navegación
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", [date(2026, 11, 23), date(2026, 11, 25), date(2026, 11, 29)])
def test_la_semana_va_de_lunes_a_domingo(d):
    assert ag.lunes_de(d) == date(2026, 11, 23)


def test_textos_de_semana_con_cambio_de_mes_y_de_anio():
    assert ag.texto_semana(date(2026, 11, 23)) == "Lunes 23 al domingo 29 de noviembre de 2026"
    assert ag.texto_semana(date(2026, 11, 30)) == "Lunes 30 de noviembre al domingo 6 de diciembre de 2026"
    assert ag.texto_semana(date(2026, 12, 28)) == "Lunes 28 de diciembre de 2026 al domingo 3 de enero de 2027"
    assert ag.texto_dia(date(2026, 12, 30)) == "Miércoles 30 de diciembre"


def test_limites_de_navegacion_segun_la_cobertura_cargada():
    minimo, maximo = ag.limites_de_navegacion()
    assert minimo.weekday() == 0 and maximo.weekday() == 0
    assert minimo <= min(e.fecha_inicio for e in cal.EVENTOS) and maximo >= ag.lunes_de(max(e.fecha_fin for e in cal.EVENTOS))
    assert minimo == ag.lunes_de(date(2026, 1, 8)) and maximo == ag.lunes_de(date(2027, 12, 14))


def test_semana_con_cambio_de_mes():
    por_dia = ag.eventos_de_semana(date(2026, 11, 30))
    assert list(por_dia) == [date(2026, 12, 4)]
    (bls,) = por_dia[date(2026, 12, 4)]
    assert bls.tipo == "EMPLEO EE.UU." and bls.hora == "10:30" and bls.hora_origen == "08:30"


def test_semana_con_cambio_de_anio_y_aviso_de_cobertura_del_ipc():
    lunes = date(2026, 12, 28)
    por_dia = ag.eventos_de_semana(lunes)
    assert [e.tipo for e in por_dia[date(2026, 12, 30)]] == ["EMPLEO"]
    assert por_dia[date(2026, 12, 30)][0].hora == "09:00"
    avisos = " ".join(ag.advertencias_de_cobertura(lunes, date(2026, 12, 28)))
    assert "IPC: sin fechas cargadas después del 07-12-2026" in avisos
    assert ag.cobertura_incompleta(lunes)


# ---------------------------------------------------------------------------
# Horario de verano (Chile y EE. UU.)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("fecha, esperado", [
    (date(2026, 11, 6), "10:30"),    # EST (UTC−5) y verano de Chile (UTC−3)
    (date(2027, 3, 5), "10:30"),     # antes del cambio de EE. UU. (14-03-2027)
    (date(2027, 4, 2), "09:30"),     # EDT (UTC−4), Chile aún en verano hasta el 04-04-2027
    (date(2027, 5, 7), "08:30"),     # EDT y horario de invierno de Chile (UTC−4)
    (date(2027, 11, 5), "09:30"),    # EDT hasta el 07-11-2027, Chile ya en verano
    (date(2027, 12, 3), "10:30"),
])
def test_bls_convertido_a_hora_de_chile(fecha, esperado):
    assert cal.a_hora_de_chile(fecha, time(8, 30), po.ZONA_NUEVA_YORK).strftime("%H:%M") == esperado
    (e,) = [x for x in cal.EVENTOS if x.tipo == "EMPLEO EE.UU." and x.fecha_inicio == fecha]
    assert e.hora == esperado and e.zona_origen == po.ZONA_NUEVA_YORK


def test_hora_de_chile_no_cambia_en_eventos_chilenos():
    assert all(e.hora == "08:00" for e in cal.EVENTOS if e.tipo == "IPC")
    assert cal.a_hora_de_chile(date(2026, 4, 5), time(9, 0), po.ZONA_SANTIAGO).strftime("%H:%M") == "09:00"


# ---------------------------------------------------------------------------
# Estados
# ---------------------------------------------------------------------------
def _evento(tipo, fecha, periodo):
    return next(e for e in cal.EVENTOS if e.tipo == tipo and e.fecha_inicio == fecha and e.periodo == periodo)


def test_pendiente_y_hora_transcurrida_sin_confirmacion():
    bls = _evento("EMPLEO EE.UU.", date(2026, 12, 4), "2026-11")
    assert ag.estado(bls, datetime(2026, 12, 4, 10, 29), {}) == ag.PENDIENTE
    assert ag.estado(bls, datetime(2026, 12, 4, 10, 30), {}) == ag.HORA_TRANSCURRIDA     # NO «publicado»
    assert ag.estado(bls, datetime(2026, 12, 20, 12, 0), {}) == ag.HORA_TRANSCURRIDA


def test_dato_disponible_en_fri_solo_con_el_periodo_en_la_base():
    ipc = _evento("IPC", date(2026, 11, 6), "2026-10")
    serie = ag.SERIE_DEL_TIPO["IPC"]
    assert ag.estado(ipc, datetime(2026, 11, 27, 12), {serie: {date(2026, 9, 1)}}) == ag.HORA_TRANSCURRIDA
    assert ag.estado(ipc, datetime(2026, 11, 27, 12), {serie: {date(2026, 9, 1), date(2026, 10, 1)}}) == ag.DATO_EN_FRI
    des = _evento("EMPLEO", date(2026, 12, 30), "2026-11")                 # trimestre sep-nov fechado 01-11
    assert ag.estado(des, datetime(2027, 1, 2), {ag.SERIE_DEL_TIPO["EMPLEO"]: {date(2026, 11, 1)}}) == ag.DATO_EN_FRI


def test_sin_hora_no_se_inventa_una():
    fomc = next(e for e in cal.EVENTOS if e.tipo == "FOMC" and e.fecha_inicio == date(2026, 12, 8))
    assert fomc.hora == "" and ag.instante_previsto(fomc) is None
    assert ag.estado(fomc, datetime(2026, 12, 9, 23, 59)) == ag.PENDIENTE                   # su último día
    assert ag.estado(fomc, datetime(2026, 12, 10, 0, 1)) == ag.FECHA_TRANSCURRIDA
    filas = ag.filas_de_semana(date(2026, 12, 7), datetime(2026, 12, 1))
    fila = next(f for f in filas[date(2026, 12, 8)] if f.etiqueta == "FOMC")
    assert fila.hora == "Hora no publicada" and fila.fecha_texto == "8 al 9 de diciembre"
    assert fila.origen_fecha == ag.FECHA_OFICIAL


def test_confirmacion_registrada_se_respeta():
    import dataclasses
    original = po.PUBLICACIONES
    try:
        po.PUBLICACIONES = tuple(dataclasses.replace(p, publicacion_confirmada=date(2026, 12, 4))
                                 if p.clave == "EMPLEO_BLS" and p.periodo == "2026-11" else p for p in original)
        bls = _evento("EMPLEO EE.UU.", date(2026, 12, 4), "2026-11")
        assert ag.estado(bls, datetime(2026, 12, 4, 11), {}) == ag.CONFIRMADA
    finally:
        po.PUBLICACIONES = original


# ---------------------------------------------------------------------------
# Cobertura, orden y fuente única
# ---------------------------------------------------------------------------
def test_semana_fuera_de_cobertura_se_marca_incompleta():
    lunes = date(2027, 3, 1)                                            # IPC 2027 aún no cargado
    assert ag.cobertura_incompleta(lunes)
    assert any("IPC: sin fechas cargadas" in a for a in ag.advertencias_de_cobertura(lunes, date(2027, 3, 1)))
    avisos = " ".join(ag.advertencias_de_cobertura(date(2026, 11, 23), date(2026, 11, 27)))
    assert "hace 57 días" in avisos and "verificadas al 27-11-2026 (hoy)" in avisos and "Imacec y OPEP+" in avisos
    assert "(hace 1 día)" in " ".join(ag.advertencias_de_cobertura(date(2026, 11, 23), date(2026, 11, 28)))


def test_chile_primero_dentro_del_dia():
    d = date(2026, 11, 6)
    eventos = [cal.EventoCalendario(d, d, "FOMC", "intl temprano", True, hora="07:00"),
               cal.EventoCalendario(d, d, "IPC", "Chile tarde", True, hora="12:00"),
               cal.EventoCalendario(d, d, "OPEP+", "intl sin hora", True)]
    orden = [e.descripcion for e in ag.eventos_de_semana(date(2026, 11, 2), eventos)[d]]
    assert orden == ["Chile tarde", "intl temprano", "intl sin hora"]


def test_fuente_unica_compartida_con_la_frescura():
    ipc = frescura.PERFILES_DE_SERIE["IPC variación 12 meses (inflación anual, empalme base 2023=100)"]
    unrate = frescura.PERFILES_DE_SERIE["Tasa de desempleo de EEUU (UNRATE)"]
    des = frescura.PERFILES_DE_SERIE["Tasa de desocupación nacional (INE, sin ajuste estacional)"]
    assert ipc.publicaciones == po.como_pares("IPC") and unrate.publicaciones == po.como_pares("EMPLEO_BLS")
    assert des.publicaciones == po.como_pares("EMPLEO_INE")
    assert sorted(e.fecha_inicio for e in cal.EVENTOS if e.tipo == "IPC") == sorted(p.fecha for p in po.de("IPC"))
    assert all(p.publicacion_confirmada is None for p in po.PUBLICACIONES)          # hoy no hay confirmaciones


def test_compatibilidad_con_la_interfaz_clasica_y_el_pdf():
    import inspect
    assert list(inspect.signature(cal.proximos_eventos).parameters) == ["hoy", "dias"]
    fuente = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "dashboard.py"), encoding="utf-8").read()
    for tipo in ("EMPLEO", "EMPLEO EE.UU."):
        assert f'"{tipo}":' in fuente                                   # ORGANISMO_EN_POR_TIPO
    assert 'evento.tipo == "EMPLEO EE.UU."' in fuente                     # _evento_en_ingles
    semana = cal.proximos_eventos(date(2026, 11, 30), dias=7)
    assert [e.tipo for e in semana] == ["EMPLEO EE.UU.", "IPC"] and semana[0].hora == "10:30"   # 4-dic y 7-dic


def test_un_dato_en_la_base_antes_de_la_fecha_programada_no_se_atribuye_a_la_publicacion():
    bls = _evento("EMPLEO EE.UU.", date(2026, 12, 4), "2026-11")
    serie = {ag.SERIE_DEL_TIPO["EMPLEO EE.UU."]: {date(2026, 11, 1)}}
    assert ag.estado(bls, datetime(2026, 11, 27, 12), serie) == ag.PENDIENTE
    assert ag.estado(bls, datetime(2026, 12, 4, 11), serie) == ag.DATO_EN_FRI


def test_la_semana_actual_tiene_cobertura_incompleta_por_el_empleo_del_ine():
    lunes = date(2026, 11, 23)
    assert ag.eventos_de_semana(lunes) == {} and ag.cobertura_incompleta(lunes)
    assert any(a.startswith("Empleo INE: sin fechas cargadas antes del 30-12-2026")
               for a in ag.advertencias_de_cobertura(lunes, date(2026, 11, 27)))


def test_dato_disponible_exige_el_periodo_exacto_de_esa_publicacion():
    ipc_nov = _evento("IPC", date(2026, 12, 7), "2026-11")
    serie = ag.SERIE_DEL_TIPO["IPC"]
    otros_periodos = {date(2026, 10, 1), date(2026, 12, 1)}                 # octubre y diciembre, no noviembre
    assert ag.estado(ipc_nov, datetime(2026, 12, 20), {serie: otros_periodos}) == ag.HORA_TRANSCURRIDA
    assert ag.estado(ipc_nov, datetime(2026, 12, 20), {serie: otros_periodos | {date(2026, 11, 1)}}) == ag.DATO_EN_FRI
    otra_serie = {ag.SERIE_DEL_TIPO["EMPLEO EE.UU."]: {date(2026, 11, 1)}}  # mismo período, otra serie
    assert ag.estado(ipc_nov, datetime(2026, 12, 20), otra_serie) == ag.HORA_TRANSCURRIDA


def test_origen_de_las_fechas_distingue_oficial_derivada_secundaria_y_estimada():
    ipom = next(e for e in cal.EVENTOS if e.tipo == "IPoM")
    imacec = next(e for e in cal.EVENTOS if e.tipo == "IMACEC")
    ipc = next(e for e in cal.EVENTOS if e.tipo == "IPC")
    assert ag.origen_de_fecha(ipom) == ag.FECHA_DERIVADA and "contrastada con el BCCh" in ag.TEXTO_ORIGEN[ag.FECHA_DERIVADA]
    assert ag.origen_de_fecha(imacec) == ag.FECHA_SECUNDARIA and ag.origen_de_fecha(ipc) == ag.FECHA_OFICIAL
    estimado = cal.EventoCalendario(date(2026, 12, 1), date(2026, 12, 1), "IPC", "x", False)
    assert ag.origen_de_fecha(estimado) == ag.FECHA_ESTIMADA
