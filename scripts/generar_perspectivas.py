"""FRI — Informe de Perspectivas Macrofinancieras (semanal). Solo LEE datos; escribe en el archivo local de ediciones.

    python scripts/generar_perspectivas.py --corte 2026-12-04 [--sqlite RUTA] [--sin-ia]
    python scripts/generar_perspectivas.py --aprobar FPM-2026-12-04-v1 --revisora "Nombre"
    python scripts/generar_perspectivas.py --listar

Redacción: UNA llamada semanal a Gemini con la configuración existente (GEMINI_API_KEY, mismo modelo, reintentos y manejo de
cuota de scripts/generar_brief.py). Sin la variable, o con --sin-ia, el informe sale con la evidencia y lo declara. Toda
edición es BORRADOR hasta su revisión manual. Archivo: FRI_ARCHIVO_PERSPECTIVAS (por defecto FRI-local/perspectivas).
No hay paso del cron todavía: la publicación automática requiere una tabla propia en producción (propuesta pendiente).
Nunca imprime URLs ni credenciales."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

from generar_minuta_riesgo import _eventos, _macro  # noqa: E402  (misma lectura de solo SELECT)


def _conexion(sqlite_path):
    if sqlite_path:
        return sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    from models import get_engine
    return get_engine()


def _noticias_semana(sqlite_path, corte) -> list[dict]:
    """Noticias YA validadas de los Daily Brief de los 7 días previos al corte (formato nuevo); las antiguas no se usan."""
    import pandas as pd

    import daily_brief as db
    try:
        df = pd.read_sql("SELECT fecha, contenido_bilingue FROM brief_diario", _conexion(sqlite_path))
    except Exception as e:  # noqa: BLE001
        print(f"brief_diario no disponible ({type(e).__name__}); el informe sigue sin noticias.")
        return []
    df["fecha"] = pd.to_datetime(df["fecha"])
    corte = pd.Timestamp(corte)
    salida = []
    for _, fila in df[(df["fecha"] <= corte) & (df["fecha"] > corte - pd.Timedelta(days=7))].iterrows():
        if db.es_documento(fila["contenido_bilingue"]):
            for n in db.cargar(fila["contenido_bilingue"])["noticias"]:
                f = n["fuentes"][0]
                salida.append({"titular": n["titular"], "noticia": n["noticia"], "medio": f["medio"], "enlace": f["enlace"], "fecha": f["fecha"]})
    return salida


def _ultima_cmf(macro):
    x = macro[macro["nombre"].astype(str).str.startswith("CMF · ")]
    return None if x.empty else x["fecha"].max()


# Saturación del modelo (503): se espera hasta ~10 minutos en total antes de rendirse. Los rechazos no se cobran.
ESPERAS_SEMANAL = (30, 60, 90, 120, 150, 150)


def _redactor(respuestas: list):
    """Llamada a Gemini en modo JSON. Cada respuesta queda en `respuestas` (texto, modelo y finish_reason) para guardarla junto
    a la edición: si FRI no puede leerla, se ve por qué (incidente del 23-12-2026)."""
    if not os.environ.get("GEMINI_API_KEY"):
        print("GEMINI_API_KEY no está definida: el informe sale sin redacción analítica (lo declara).")
        return None
    from google import genai

    from scripts.generar_brief import _CONFIG_JSON, _generar_contenido_brief
    cliente = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    def redactar(prompt):
        info: dict = {}
        texto = _generar_contenido_brief(cliente, prompt, config=_CONFIG_JSON, info=info, con_respaldo=False,
                                         esperas=ESPERAS_SEMANAL)
        respuestas.append({**info, "caracteres": len(texto), "texto": texto})
        return texto
    return redactar


def main() -> None:
    import informe_perspectivas as ip
    a = argparse.ArgumentParser()
    a.add_argument("--corte")
    a.add_argument("--version", type=int, default=1)
    a.add_argument("--sqlite")
    a.add_argument("--sin-ia", action="store_true")
    a.add_argument("--aprobar")
    a.add_argument("--revisora", default="")
    a.add_argument("--listar", action="store_true")
    a.add_argument("--aviso", action="append", help="limitación de los datos que el informe debe declarar (repetible)")
    args = a.parse_args()
    archivo = ip.Archivo()
    if args.listar:
        for e, integra in archivo.ediciones():
            print(f"{e.id:22s} {e.estado:9s} corte {e.corte} · {e.paginas} p. · {'íntegra' if integra else 'NO COINCIDE CON SU HUELLA'}")
        return
    if args.aprobar:
        if not args.revisora.strip():
            raise SystemExit("La aprobación exige el nombre de quien revisó (--revisora).")
        e = archivo.aprobar(args.aprobar, args.revisora.strip())
        print(f"{e.id} aprobada por {e.aprobada_por} el {e.aprobada_en} (mismo PDF, huella {e.sha256[:12]}…)")
        return
    if not args.corte:
        raise SystemExit("Indica --corte AAAA-MM-DD.")
    macro = _macro(args.sqlite)
    respuestas: list = []
    ed = ip.construir(macro, args.corte, args.version, eventos=_eventos(args.sqlite), redactor=None if args.sin_ia else _redactor(respuestas),
                      noticias_semana=_noticias_semana(args.sqlite, args.corte), anterior=archivo.ultimo_registro(),
                      ultima_cmf=_ultima_cmf(macro), avisos=args.aviso)
    e = archivo.guardar_borrador(ed, ip.pdf(ed))
    if respuestas:
        destino = archivo.ruta / f"{e.id}-respuesta-gemini.json"
        destino.write_text(json.dumps(respuestas, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Respuesta de Gemini guardada: {destino.name} (fin: {respuestas[-1].get('finish_reason')}, {respuestas[-1]['caracteres']} caracteres)")
    print(f"Borrador {e.id}: {e.paginas} páginas · {archivo.ruta / e.archivo}")
    print(f"Redacción: {ed.registro['redaccion']}")
    for lim in ed.registro["limitaciones"]:
        print(f"  limitación: {lim}")
    print(json.dumps({"expediente_lineas": len(ed.registro["expediente"]), "descartes": len(ed.registro["descartes"])}))


if __name__ == "__main__":
    main()
