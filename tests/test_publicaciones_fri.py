"""Publicaciones de FRI 2.0 (08-12-2026): FRI Daily Brief, Informe de Perspectivas Macrofinancieras, expectativas EEE/EOF,
registro institucional (IPoM, Cochilco) y correcciones editoriales comunes. Offline: sin red, sin base y sin Gemini (los
modelos se reemplazan por respuestas fijas para probar la VALIDACIÓN, que es lo que protege contra lo inventado)."""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import json
import os
import sys
from datetime import date, datetime

import pytest

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import daily_brief as db  # noqa: E402
import expectativas as ex  # noqa: E402
import referencias_institucionales as ri  # noqa: E402


def _titulares():
    base = [
        {"fuente": "Financial Times", "titulo": "Bank of Korea raises rates for third time", "link": "https://ft.example/a",
         "fecha_publicacion": datetime(2026, 12, 8, 6), "resumen": "Borrowing costs rose 0.25 points to 3.5% as chip exports boom.",
         "solo_titular": False, "categoria": "internacional"},
        {"fuente": "Reuters", "titulo": "Copper falls as dollar strengthens", "link": "https://reuters.example/b",
         "fecha_publicacion": datetime(2026, 12, 8, 5), "resumen": None, "solo_titular": True, "categoria": "internacional"},
        {"fuente": "Diario Financiero", "titulo": "Senado aprueba en general proyecto de ley de reconstrucción", "link": "https://df.example/c",
         "fecha_publicacion": datetime(2026, 12, 7, 20), "resumen": "El proyecto destina US$ 1.200 millones a inversión pública.",
         "solo_titular": False, "categoria": "nacional"},
    ]
    return db.numerar(base)


# ---------------------------------------------------------------------------- Daily Brief: validación
def test_brief_descarta_cifras_inventadas_titulares_inexistentes_y_duplicados():
    t = _titulares()
    datos = {"noticias": [
        {"seccion": "internacional", "ids": [1], "titular": "El Banco de Corea sube su tasa por tercera vez",
         "noticia": "La tasa subió 0,25 puntos a 3,5%.", "analisis": "Podría reforzar el sesgo restrictivo en Asia."},
        {"seccion": "internacional", "ids": [1], "titular": "Duplicado", "noticia": "Mismo hecho.", "analisis": "x"},
        {"seccion": "mercados", "ids": [2], "titular": "El cobre cae 4,8%", "noticia": "El cobre cayó 4,8%.", "analisis": "x"},
        {"seccion": "chile", "ids": [99], "titular": "Sin respaldo", "noticia": "x", "analisis": "x"},
        {"seccion": "chile", "ids": [3], "titular": "Senado aprueba proyecto de reconstrucción",
         "noticia": "Destina US$ 1.200 millones a inversión pública.", "analisis": "Podría apoyar la inversión desde 2027."},
    ]}
    validas, descartes = db.validar_es(datos, t, "")
    assert [n.ids for n in validas] == [[1], [3]]
    motivos = [d["motivo"] for d in descartes]
    assert any("repite" in m for m in motivos) and any("4.8" in m for m in motivos) and any("sin titulares" in m for m in motivos)
    assert all("noticia" in d for d in descartes)                              # el texto descartado queda para auditoría
    assert validas[1].fuentes[0]["enlace"] == "https://df.example/c"          # el enlace sale de la base, no del modelo


def test_brief_rotula_solo_titular_y_exige_mismas_cifras_en_ingles():
    t = _titulares()
    validas, _ = db.validar_es({"noticias": [
        {"seccion": "mercados", "ids": [2], "titular": "El cobre cae ante un dólar más fuerte", "noticia": "Según el titular, el cobre bajó.",
         "analisis": "Podría presionar al peso."},
        {"seccion": "internacional", "ids": [1], "titular": "Corea sube tasa", "noticia": "Subió 0,25 puntos a 3,5%.", "analisis": "x"}]}, t, "")
    assert validas[0].solo_titular and not validas[1].solo_titular
    obs = db.validar_en({"items": [{"i": 0, "titular": "Copper falls", "noticia": "Copper fell.", "analisis": "It could weigh on the peso."},
                                   {"i": 1, "titular": "Korea hikes", "noticia": "It rose 0.25 points to 4.5%.", "analisis": "x"}]}, validas)
    assert validas[0].en and validas[1].en is None and "did not match" in validas[1].nota_en and len(obs) == 1


def test_brief_documento_y_markdown_sin_glosario():
    t = _titulares()
    validas, _ = db.validar_es({"noticias": [{"seccion": "chile", "ids": [3], "titular": "Senado aprueba proyecto",
                                              "noticia": "Destina US$ 1.200 millones.", "analisis": "Podría apoyar la inversión."}]}, t, "")
    db.validar_en({"items": [{"i": 0, "titular": "Senate passes bill", "noticia": "It allocates US$1,200 million.",
                              "analisis": "It could support investment."}]}, validas)
    doc = json.loads(json.dumps(db.documento(validas, "2026-12-08", [], [], "prueba"), default=str))
    texto = json.dumps(doc, ensure_ascii=False)
    assert db.es_documento(texto) and "Glossary" not in texto and "Glosario" not in texto
    md = db.a_markdown(doc)
    assert md.index("Senado aprueba proyecto") < md.index("Senate passes bill") < md.index("Fuente / Source")


# ---------------------------------------------------------------------------- Daily Brief: PDF (brief_pdf, 21-12-2026)
def _doc_pdf(cuantas: int, con_en: bool = True, medios=("Reuters",)) -> dict:
    def noticia(i):
        n = {"seccion": db.CLAVES_SECCION[i * len(db.CLAVES_SECCION) // cuantas], "ids": [i], "titular": f"Titular número {i} & prueba <x>",
             "noticia": "Síntesis de la noticia. " * 8, "analisis": "Podría tener efectos en el mercado local. " * 6, "solo_titular": i % 2 == 0,
             "fuentes": [{"medio": m, "fecha": "2026-12-08", "enlace": f"https://ej.example/{i}?a=1&b=2", "titulo_original": "t"} for m in medios],
             "en": None, "nota_en": "", "notas": None}
        if con_en:
            n["en"] = {"titular": f"Headline number {i}", "noticia": "News summary. " * 8, "analisis": "It could affect the local market. " * 6}
        return n
    return {"marca": db.MARCA, "fecha": "2026-12-08", "modelo": "prueba", "corte_noticias": "2026-12-08T09:00-03:00",
            "noticias": [noticia(i) for i in range(cuantas)]}


def _indicadores(cuantos: int) -> list[dict]:
    import market_data as md
    return [{"etiqueta": e, "unidad": u, "cadencia": c, "badge_visible": True, "delta_sin_direccion": k == 1,
             "resultado": (1234.5, -1.25, "2026-12-07", -0.5) if k < cuantos else None}
            for k, (e, _t, _c, u, c, _m) in enumerate(md.INDICADORES_PREMERCADO)]


def _texto_pdf(datos: bytes) -> list[str]:
    import pymupdf
    with pymupdf.open(stream=datos, filetype="pdf") as d:
        return [" ".join(p.get_text().split()) for p in d]


def test_pdf_diario_ordena_indicadores_agenda_y_noticias_solo_en_espanol():
    import brief_pdf
    from calendario_economico import proximos_eventos
    pags = _texto_pdf(brief_pdf.generar(_doc_pdf(8), _indicadores(99), proximos_eventos(date(2026, 12, 8), dias=7)))
    todo = " ".join(pags)
    orden = [todo.index(x) for x in ("Lo más importante de hoy", "Indicadores", "Agenda de los próximos 7 días", "Noticias y análisis", "† Redactada")]
    assert orden == sorted(orden) and "Lo más importante de hoy" in pags[0] and "Agenda" in pags[0]
    assert all(f"Titular número {i} & prueba <x>" in todo for i in range(8))
    assert "Headline number" not in todo and "English version" not in todo and "Source" not in todo and " / " not in todo
    assert todo.count("Redactada solo a partir del titular") == 1 and "↓ 1,25 %" in todo and "sin cambio" in todo
    assert "Reunión de Política Monetaria" in todo and "Meeting" not in todo and "© 2026 Belén Muñoz Garvizo" in pags[-1]
    assert len(pags) <= 4


@pytest.mark.parametrize("cuantas", [0, 1, 3, 7, 8, 9, 10, 12, 16])
def test_pdf_diario_no_deja_paginas_vacias(cuantas):
    import brief_pdf
    pags = _texto_pdf(brief_pdf.generar(_doc_pdf(cuantas), _indicadores(5), []))
    assert all(len(p) > 350 for p in pags) and "Sin dato en esta edición" in pags[0]


def test_pdf_diario_destaca_por_numero_de_medios_y_declara_lo_que_falta():
    import brief_pdf
    doc = _doc_pdf(6, con_en=False)
    doc["noticias"][4]["fuentes"] += [{**doc["noticias"][4]["fuentes"][0], "medio": m} for m in ("CNBC", "Reuters", "Diario Financiero")]
    assert brief_pdf.destacadas(doc["noticias"])[0] is doc["noticias"][4] and len(brief_pdf._medios(doc["noticias"][4])) == 3
    assert "English version" not in " ".join(_texto_pdf(brief_pdf.generar(doc, [], [])))
    for n in doc["noticias"]:
        n["analisis"] = db.SIN_ANALISIS
    todo = " ".join(_texto_pdf(brief_pdf.generar(doc, [], [])))
    assert "Edición sin IA" in todo and "Gemini" not in todo and "Análisis." not in todo


def test_brief_respaldo_sin_ia_publica_solo_titulares_reales_y_lo_declara():
    t = _titulares() + db.numerar([{"fuente": "AP", "titulo": "Navy reports incident at sea", "link": "https://ap.example/d",
                                    "fecha_publicacion": datetime(2026, 12, 8, 4), "resumen": None, "solo_titular": True,
                                    "categoria": "internacional"}])
    noticias = db.sin_redaccion(t)
    titulos = [n.titular for n in noticias]
    assert "Navy reports incident at sea" not in titulos                       # sin señales económicas: fuera
    assert all(n.analisis == db.SIN_ANALISIS and n.en is None for n in noticias)
    assert {n.fuentes[0]["enlace"] for n in noticias} <= {x["link"] for x in t}


def test_cifras_lee_formato_chileno_e_ingles():
    assert db.cifras("1.109.602 t y 4,5%", "es") == [1109602.0, 4.5]
    assert db.cifras("1,109,602 t and 4.5%", "en") == [1109602.0, 4.5]


# ---------------------------------------------------------------------------- fuentes de noticias
def test_fuentes_ampliadas_no_criticas_y_con_categoria():
    import scripts.actualizar_noticias as an
    nombres = set(an.FUENTES_RSS_AMPLIADAS)
    for f in ("Reuters", "Associated Press", "Bloomberg", "Financial Times", "CNBC", "BBC", "The Wall Street Journal", "BioBioChile",
              "Cooperativa", "Banco Central de Chile", "CMF", "Ministerio de Hacienda", "INE", "DIPRES", "Congreso Nacional",
              "Reserva Federal", "Banco Central Europeo", "Banco de Inglaterra", "FMI", "BIS", "OCDE", "Banco Mundial"):
        assert f in nombres, f
    assert set(an.FUENTES_RSS) == {"Diario Financiero", "La Tercera Pulso", "Emol Economía", "Yahoo Finance"}   # se conservan
    assert an.limpiar_resumen("<p>Copper fell 2% on Monday as the dollar rose.</p>", "Copper falls") == "Copper fell 2% on Monday as the dollar rose."
    assert an.limpiar_resumen("Copper falls &nbsp;&nbsp; Reuters", "Copper falls") is None


# ---------------------------------------------------------------------------- expectativas y registro institucional
def test_expectativas_en_el_cron_y_en_el_catalogo():
    import catalogo_series as cs
    import scripts.actualizar_bcch as ab
    for s in ex.SERIES:
        assert ab.SERIES_A_DESCARGAR[s.codigo]["nombre"] == s.nombre
        assert cs.por_id(s.codigo).categoria == "expectativas"
    assert {s.encuesta for s in ex.SERIES} == {"EEE", "EOF"}


def test_expectativas_ultimas_respeta_el_corte():
    import pandas as pd
    s = ex.POR_CODIGO["F089.TPM.TAS.14.M"]
    macro = pd.DataFrame({"nombre": [s.nombre] * 3, "fecha": ["2026-10-01", "2026-11-01", "2026-12-01"], "valor": [4.5, 4.25, 4.0]})
    f = ex.ultimas(macro, "2026-11-15")[0]
    assert (f["valor"], f["anterior"], f["naturaleza"]) == (4.25, 4.5, "Expectativa de encuesta")


def test_registro_institucional_verificado_y_sin_sobrescritura(tmp_path):
    docs = ri.documentos()
    ipom, ant = ri.vigente("Banco Central de Chile", date(2026, 12, 8), "Informe de Política Monetaria")
    assert ipom.id == "bcch_ipom_2026-09" and ant.id == "bcch_ipom_2026-06"
    assert ri.cifra(ipom, "PIB", "2026").texto == "0,25–0,75" and ri.cifra(ant, "PIB", "2026").texto == "1,00–1,75"
    assert ri.cifra(ipom, "IPC diciembre", "2026").valor == 4.3
    coch, _ = ri.vigente("Cochilco", date(2026, 12, 8), "Informe de Tendencias")
    assert ri.cifra(coch, "Precio del cobre (promedio anual)", "2027").valor == 5.95
    assert len(docs) >= 4
    import shutil
    copia = tmp_path / "inst"
    shutil.copytree(ri.CARPETA, copia)
    with pytest.raises(FileExistsError):
        ri.agregar(json.loads((copia / "bcch_ipom_2026-09.json").read_text(encoding="utf-8")), copia)
    (copia / "bcch_ipom_2026-09.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ri.RegistroAlterado):
        ri.verificar(copia)


def test_lector_cochilco_semanal():
    import fuente_cochilco as fc
    texto = ("Reporte al viernes 04 de diciembre de 2026 Cotización LME al contado US$ 5,49/lb ▼ -1,67% respecto del viernes anterior "
             "Promedio anual 2026 6,12 US$/lb Inventarios globales 1.109.602 t COMEX de Nueva York registró 735.774 toneladas; "
             "Londres (LME), 343.825 toneladas; y Shanghái, 30.003 toneladas.")
    doc, faltan = fc.leer_semanal(texto, "u", "s", "T")
    vals = {c["variable"]: c["valor"] for c in doc["cifras"]}
    assert not faltan and vals["Cobre LME al contado"] == 5.49 and vals["Inventarios en bolsas (LME, COMEX, SHFE)"] == 1109602
    assert all(c["naturaleza"] == "Observado" for c in doc["cifras"])


# ---------------------------------------------------------------------------- Perspectivas: validación del borrador
def test_perspectivas_descarta_parrafos_sin_evidencia_o_con_cifras_ajenas():
    import informe_perspectivas as ip
    exp = ip.Expediente()
    e1 = exp.agregar("nacional", "Observado", "TPM 4,50 % al 02-12-2026")
    e2 = exp.agregar("nacional", "Expectativa de mercado", "EEE TPM dentro de 11 meses: mediana 4,25 %")
    datos = {"capitulos": {"nacional": [
        {"tesis": "La TPM se mantuvo en 4,50 %.", "texto": "La EEE espera 4,25 % en 11 meses.", "naturaleza": ["Observado"], "evidencia": [e1, e2]},
        {"tesis": "La TPM bajará a 3,75 %.", "texto": "x", "naturaleza": ["Interpretación"], "evidencia": [e1]},
        {"tesis": "Sin evidencia.", "texto": "x", "naturaleza": ["Interpretación"], "evidencia": ["E99"]}]},
        "recuadro": None}
    caps, rec, descartes = ip.validar(datos, exp)
    assert len(caps["nacional"]) == 1 and rec is None and len(descartes) == 2


# ---------------------------------------------------------------------------- correcciones editoriales comunes
def test_pdf_sin_viudas_ni_huerfanas_rotulo_de_muestra_y_version(monkeypatch):
    pymupdf = pytest.importorskip("pymupdf")
    import informe_base as ib
    assert all(e.allowWidows == 0 and e.allowOrphans == 0 for e in ib.ESTILOS.values())
    monkeypatch.setenv(ib.ROTULO_MUESTRA_VAR, "Muestra sintética de prueba")
    datos = ib.construir_pdf([ib.parrafo("Texto.")], "Prueba", "Prueba", version="FPM-2026-12-03-v1")
    with pymupdf.open(stream=datos, filetype="pdf") as d:
        t = d[0].get_text()
    assert "MUESTRA SINTÉTICA DE PRUEBA" in t and "FPM-2026-12-03-v1" in t


def test_tabla_no_trunca_identificadores_largos():
    import pandas as pd
    import informe_base as ib
    codigo = "F099.DER.STO.Z.40.R.Z.TOT.FWD.MMUSD.MLME.Z.Z.0.M"
    t = ib.tabla(pd.DataFrame({"Serie": ["Bancos: monto vigente, forwards y FX swaps"], "Identificador": [codigo]}))
    celda = t._cellvalues[1][1]
    assert celda.text == codigo and celda.style.wordWrap == "CJK"


def test_minuta_no_califica_la_politica_con_la_tasa_real_ex_post():
    import inspect
    import minuta_riesgo as mr
    fuente = inspect.getsource(mr._nacional)
    assert "cercana a neutral" not in fuente and "tasa real ex ante" in fuente


def test_validacion_acepta_cambios_de_escala_pero_no_cifras_inventadas():
    t = db.numerar([{"fuente": "La Tercera", "titulo": "Exportaciones llegan a US$ 116 mil millones", "link": "l",
                     "fecha_publicacion": datetime(2026, 12, 8), "resumen": None, "solo_titular": True},
                    {"fuente": "CNBC", "titulo": "Trade deficit widens 15% to $120.3 billion", "link": "l2",
                     "fecha_publicacion": datetime(2026, 12, 8), "resumen": None, "solo_titular": True},
                    {"fuente": "DF", "titulo": "La bolsa cierra al alza", "link": "l3",
                     "fecha_publicacion": datetime(2026, 12, 8), "resumen": None, "solo_titular": True}])
    datos = {"noticias": [
        {"seccion": "economia", "ids": [1], "titular": "Exportaciones suman US$ 116.000 millones", "noticia": "x", "analisis": "y"},
        {"seccion": "economia", "ids": [2], "titular": "Déficit sube 15% a US$ 120.300 millones", "noticia": "x", "analisis": "y"},
        {"seccion": "mercados", "ids": [3], "titular": "El índice cierra en 8.050 puntos", "noticia": "x", "analisis": "y"}]}
    validas, descartes = db.validar_es(datos, t, "", "Cochilco: cobre LME 5.49 usd_por_lb")
    assert len(validas) == 2 and any("8050" in d["motivo"] for d in descartes)
    db.validar_en({"items": [{"i": 0, "titular": "Exports total US$116 billion", "noticia": "x", "analisis": "y"},
                             {"i": 1, "titular": "Deficit rises 15% to US$120.3 billion", "noticia": "x", "analisis": "y"}]}, validas)
    assert all(n.en for n in validas)                                             # misma magnitud con otra escala: se acepta


def test_perspectivas_descarta_afirmaciones_prohibidas_y_avisa_repeticiones():
    import informe_perspectivas as ip
    assert ip.afirmaciones_prohibidas("con una convergencia garantizada al 3 %") == ["certeza no respaldada"]
    assert "calificación de neutralidad" in ip.afirmaciones_prohibidas("la tasa real se ubica próxima a niveles neutrales")
    assert ip.afirmaciones_prohibidas("la tasa real ex post no permite calificar la política como neutral") == []
    assert ip.afirmaciones_prohibidas("En respuesta a estas presiones, el banco mantuvo la tasa") == ["causalidad no respaldada"]
    assert ip.afirmaciones_prohibidas("no ha adoptado el estándar SA-CCR de EE. UU.") == ["SA-CCR descrito como norma de EE. UU."]
    caps = {"internacional": [{"tesis": "x", "texto": "EFFR en 3,89 % en 12 meses"}],
            "nacional": [{"tesis": "y", "texto": "frente a la EFFR de 3,89 % y 12 meses"}]}
    assert ip.cifras_repetidas(caps) == {3.89: ["internacional", "nacional"]}


def test_revision_determinista_tema_sensibles_y_agrupacion():
    t = db.numerar([{"fuente": "WSJ", "titulo": "Famous investor dies at 96", "link": "https://news.google.com/x", "fecha_publicacion": datetime(2026, 12, 8),
                     "resumen": None, "solo_titular": True},
                    {"fuente": "Cooperativa", "titulo": "IPC aumentó 0,6% en noviembre", "link": "https://a", "fecha_publicacion": datetime(2026, 12, 7),
                     "resumen": None, "solo_titular": True},
                    {"fuente": "INE", "titulo": "IPC de noviembre presentó una variación mensual de 0,6%", "link": "https://b",
                     "fecha_publicacion": datetime(2026, 12, 7), "resumen": None, "solo_titular": True}])
    validas, _ = db.validar_es({"noticias": [
        {"seccion": "mercados", "ids": [1], "titular": "Fallece reconocido inversionista", "noticia": "x", "analisis": "y"},
        {"seccion": "chile", "ids": [2, 3], "titular": "El IPC sube 0,6% en noviembre", "noticia": "x", "analisis": "y"}]}, t, "")
    revisadas, descartes = db.revisar(validas, t)
    assert [n.seccion for n in revisadas] == ["economia"] and "afirmación sensible" in descartes[0]["motivo"]
    assert any("Agrupación" in nota for nota in revisadas[0].notas)
    assert db.tipo_enlace("https://news.google.com/rss/x") != db.tipo_enlace("https://www.df.cl/x")
    doc = db.documento(revisadas, "2026-12-08", descartes, [], "prueba", "2026-12-08T13:54-03:00", "2026-12-08T12:00-03:00")
    assert doc["edicion"] == "posterior a la apertura bursátil"
    assert db.documento([], "2026-12-08", [], [], "p", "2026-12-08T08:10-03:00")["edicion"] == "preapertura"


def test_perspectivas_sin_etiquetas_literales_y_con_conexion_baa():
    import pandas as pd

    import informe_perspectivas as ip
    p = ip._parrafos_pdf([{"tesis": "Tesis", "texto": "Texto con <signos>", "naturaleza": ["Observado"], "evidencia": ["E1"]}])[0]._content[1]
    assert "E1" not in p.text and "[Observado]" in p.text                    # los códigos de evidencia van al anexo
    assert "&lt;signos&gt;" in p.text and '<font size="7"' in p.text and "&lt;font" not in p.text


# ---------------------------------------------------------------------------- Perspectivas: diseño (21-12-2026)
def test_perspectivas_parte_textos_largos_sin_cambiar_palabras():
    import informe_perspectivas as ip
    corto = "La tasa de EE. UU. subió a 4,93 %. El dólar bajó."
    assert ip._partir(corto) == [corto]
    largo = "La tasa de EE. UU. Subió a 4,93 %. El dólar bajó. El cobre subió 2,5 %. La TPM no cambió. El IPC se publica el lunes."
    partes = ip._partir(largo)
    assert len(partes) == 2 and " ".join(partes) == largo and not partes[0].endswith("UU.")


def test_perspectivas_ipom_por_anio_y_solo_muestra_lo_que_cambio():
    import informe_perspectivas as ip
    filas = [{"Variable": "IPC diciembre", "Año": "2026", "sep": "4,3", "jun": "4,2"}, {"Variable": "IPC diciembre", "Año": "2027", "sep": "3,0", "jun": "3,0"},
             {"Variable": "PIB", "Año": "2027", "sep": "2,00–3,00", "jun": "—"}]
    assert ip._por_anio(filas, "sep", "jun") == [{"Variable": "PIB", "2026": "—", "2027": "2,00–3,00"},
                                                 {"Variable": "IPC diciembre", "2026": "4,3 (4,2)", "2027": "3,0"}]


def test_perspectivas_que_cambio_esta_semana_no_muestra_series_sin_dato_nuevo():
    import pandas as pd

    import informe_perspectivas as ip
    import minuta_riesgo as mr
    fechas = pd.to_datetime(["2026-11-25", "2026-12-02", "2026-12-07"])
    filas = [{"nombre": mr.nombre("usd"), "fecha": f, "valor": v} for f, v in zip(fechas, (1000.0, 1010.0, 9999.0))]
    filas += [{"nombre": mr.nombre("tpm"), "fecha": f, "valor": 4.5} for f in fechas]
    filas += [{"nombre": mr.nombre("cobre"), "fecha": pd.Timestamp("2026-11-20"), "valor": 5.0}]            # sin dato en la semana
    corte = pd.Timestamp("2026-12-03")
    exp = ip.Expediente()
    texto = " ".join(ip._texto(ip._semana(mr._Lector(pd.DataFrame(filas), corte), corte, exp)))
    assert "Cambio: +1,0 %" in texto and "sin cambio" in texto and "9.999" not in texto and "Cobre" not in texto
    assert "07-12" in texto and "Publicación IPC" in texto and "Reunión de Política Monetaria" not in texto      # la RPM es el 15-12
    assert any("Cambio en la semana, Dólar observado" in x["texto"] for x in exp.lineas)


def test_la_regla_del_capitulo_no_cruza_el_titulo():
    pymupdf = pytest.importorskip("pymupdf")
    import informe_base as ib
    datos = ib.construir_pdf(ib.titulo_seccion("4. Sistema bancario y gestión") + [ib.parrafo("Texto.")], "Prueba", "Prueba")
    with pymupdf.open(stream=datos, filetype="pdf") as d:
        titulo = next(b for b in d[0].get_text("dict")["blocks"] for l in b.get("lines", []) for x in l["spans"] if "Sistema" in x["text"])
        base = max(x["origin"][1] for l in titulo["lines"] for x in l["spans"] if "Sistema" in x["text"])
        reglas = [g["rect"].y0 for g in d[0].get_drawings() if g["rect"].width > 400 and g["rect"].y0 > 60 and g["rect"].y0 < 700]
    assert reglas and min(reglas) > base + 4                                   # la regla queda bajo las descendentes (g, y)


def test_ipom_de_diciembre_rige_desde_su_publicacion_y_la_nota_del_cobre_no_queda_vencida():
    import informe_perspectivas as ip
    antes, _ = ri.vigente("Banco Central de Chile", date(2026, 12, 15), "Informe de Política Monetaria")
    ipom, ant = ri.vigente("Banco Central de Chile", date(2026, 12, 16), "Informe de Política Monetaria")
    assert antes.id == "bcch_ipom_2026-09" and (ipom.id, ant.id) == ("bcch_ipom_2026-12", "bcch_ipom_2026-09")
    assert ri.cifra(ipom, "PIB", "2026").valor == -0.5 and ri.cifra(ipom, "PIB", "2027").texto == "1,75–2,75"
    assert ri.cifra(ipom, "IPC diciembre", "2026").valor == 5.0 and ri.cifra(ipom, "IPC diciembre", "2027").valor == 3.6
    assert ri.cifra(ipom, "TPM vigente", "RPM 15-12-2026").valor == 4.75
    dic = " ".join(ip._texto(ip.cochilco_vs_ipom(date(2026, 12, 21), ip.Expediente())))
    sep = " ".join(ip._texto(ip.cochilco_vs_ipom(date(2026, 12, 3), ip.Expediente())))
    assert "09-12-2026" in dic and "02-09-2026" not in dic and "la del IPoM" in dic and "5,35" in dic
    assert "02-09-2026" in sep and "la de Cochilco" in sep


def test_perspectivas_declara_si_gemini_respondio_algo_ilegible_o_no_respondio():
    import pandas as pd

    import informe_perspectivas as ip
    macro = pd.DataFrame({"nombre": pd.Series(dtype=str), "fecha": pd.Series(dtype="datetime64[ns]"), "valor": pd.Series(dtype=float)})

    def falla(_):
        raise TimeoutError
    for redactor, esperado in ((lambda p: '{"capitulos": {"resumen": [', "respondió, pero su respuesta no se pudo leer"),
                               (falla, "la llamada a Gemini falló")):
        ed = ip.construir(macro, "2026-12-21", redactor=redactor)
        assert esperado in ed.registro["redaccion"] and "no disponible" not in ed.registro["redaccion"]


def test_redaccion_semanal_pide_json_y_guarda_la_respuesta(monkeypatch):
    import scripts.generar_brief as gb
    import scripts.generar_perspectivas as gp
    if gb._CONFIG_JSON is None:
        pytest.skip("SDK de Gemini no disponible")
    assert gb._CONFIG_JSON.response_mime_type == "application/json"
    usadas = []

    def falsa(cliente, prompt, config=None, info=None, con_respaldo=True, esperas=None):
        assert sum(esperas) == 600 and con_respaldo is False                      # el semanal no usa modelos de respaldo
        usadas.append(config); info.update(modelo="m", finish_reason="STOP")
        return '{"capitulos": {}}'
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr("google.genai.Client", lambda **_: object())
    monkeypatch.setattr(gb, "_generar_contenido_brief", falsa)
    respuestas = []
    assert gp._redactor(respuestas)("p") == '{"capitulos": {}}'
    assert usadas == [gb._CONFIG_JSON] and respuestas[0]["finish_reason"] == "STOP" and respuestas[0]["texto"]


def test_sin_respaldo_solo_se_intenta_el_modelo_principal(monkeypatch):
    import scripts.generar_brief as gb
    llamados = []

    class Modelos:
        def generate_content(self, model, contents, config):
            llamados.append(model)
            raise RuntimeError("503 UNAVAILABLE: high demand")
    monkeypatch.setattr(gb, "ESPERAS_REINTENTO_SEGUNDOS", ())
    monkeypatch.setattr(gb.time, "sleep", lambda *_: None)
    cliente = type("C", (), {"models": Modelos()})()
    with pytest.raises(Exception):
        gb._generar_contenido_brief(cliente, "p", con_respaldo=False)
    assert set(llamados) == {gb.MODELO_GEMINI}
    llamados.clear()
    with pytest.raises(Exception):
        gb._generar_contenido_brief(cliente, "p", con_respaldo=False, esperas=(1, 1, 1))
    assert llamados == [gb.MODELO_GEMINI] * 4
    llamados.clear()
    with pytest.raises(Exception):
        gb._generar_contenido_brief(cliente, "p")
    assert len(set(llamados)) == 1 + len(gb.MODELOS_GEMINI_FALLBACK)


def test_graficos_del_semanal_llevan_titulo_y_figura_juntos():
    import informe_perspectivas as ip
    k = ip._figura("Gráfico. X", ip.ib.parrafo("imagen"))
    assert isinstance(k, ip.KeepTogether) and len(k._content) == 2


def test_lectura_web_del_daily_solo_en_espanol():
    doc = _doc_pdf(3)
    es = db.a_markdown(doc, ingles=False)
    assert "Titular número 0" in es and "Headline number" not in es and "Source" not in es and "Fuente:" in es
    assert "Headline number 0" in db.a_markdown(doc)                     # la columna guardada por el cron no cambia
