"""Paso del cron: producción chilena de cobre de Cochilco desde su Excel público (fuente_cochilco.SERIES_EXCEL). NO crítico y semanal.

- Corre los lunes (o siempre con FRI_COCHILCO=1): los archivos son mensuales y no conviene descargarlos todos los días.
- Los enlaces se ubican por TÍTULO en la página oficial (cambian de id al actualizarse). Un archivo se descarga una sola vez por
  corrida aunque alimente varias series.
- Guarda con la misma función idempotente que el BCCh (actualizar_bcch.guardar_observaciones).
- Si una serie falla (formato cambiado, página caída), se registra en errores_actualizacion y se sigue con las demás.
No reemplaza ninguna serie del BCCh."""
from __future__ import annotations

import os
import sys
from datetime import date, datetime

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import requests

import fuente_cochilco as fc
from models import ErrorActualizacion, MetadataActualizacion, get_session

FUENTE = "cochilco"
UA = {"User-Agent": "FRI-Financial-Research-Intelligence (actualización semanal de series públicas)"}


def toca(hoy: date | None = None) -> bool:
    hoy = hoy or date.today()
    return os.environ.get("FRI_COCHILCO") == "1" or hoy.weekday() == 0


def actualizar() -> None:
    if not toca():
        print("Cochilco: se actualiza los lunes (FRI_COCHILCO=1 para forzar).")
        return
    from scripts.actualizar_bcch import guardar_observaciones
    session = get_session()
    paginas, archivos, fallas = {}, {}, []
    try:
        for codigo, (pagina, titulo, columna, unidad, factor, nombre) in fc.SERIES_EXCEL.items():
            try:
                if pagina not in paginas:
                    # el sitio no declara el juego de caracteres: requests asumiría ISO-8859-1 («ProducciÃ³n»); la página es UTF-8
                    paginas[pagina] = requests.get(fc.PAGINAS_EXCEL[pagina], headers=UA, timeout=60).content.decode("utf-8", "replace")
                url = fc.enlace_por_titulo(paginas[pagina], titulo)
                if url is None:
                    raise ValueError(f"enlace «{titulo}» no encontrado en la página")
                if url not in archivos:
                    r = requests.get(url, headers=UA, timeout=90)
                    r.raise_for_status()
                    archivos[url] = r.content
                obs = fc.leer_serie_excel(archivos[url], columna, factor)
                guardar_observaciones(session, codigo, nombre, "mensual", obs)
                session.commit()
                print(f"  {codigo}: {len(obs)} observaciones (hasta {obs[-1]['fecha'] if obs else '—'})")
            except Exception as e:  # noqa: BLE001 -- no crítico por serie
                session.rollback()
                fallas.append(codigo)
                session.add(ErrorActualizacion(fuente=FUENTE, ocurrido_en=datetime.now(), categoria="otro",
                                               tipo_excepcion=type(e).__name__, mensaje=str(e)[:500]))
                session.commit()
        meta = session.query(MetadataActualizacion).filter_by(fuente=FUENTE).first()
        if meta:
            meta.ultima_actualizacion = datetime.now()
        else:
            session.add(MetadataActualizacion(fuente=FUENTE, ultima_actualizacion=datetime.now()))
        session.commit()
        print(f"Cochilco: {len(fc.SERIES_EXCEL) - len(fallas)} de {len(fc.SERIES_EXCEL)} series al día" + (f"; con error: {fallas}" if fallas else ""))
    finally:
        session.close()


if __name__ == "__main__":
    actualizar()
