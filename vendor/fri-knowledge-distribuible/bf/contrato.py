"""Contrato de recuperación de Financial Knowledge Brain para FRI (versión 1.2).

Una sola función pública, ``Biblioteca.recuperar``, devuelve un dict serializable a
JSON. Dos modalidades con el mismo contrato:

- ``personal_local``: biblioteca de este equipo. Métodos ``lexico`` (toda la
  biblioteca autorizada) y, si se carga el módulo semántico, ``semantico`` e
  ``hibrido`` (solo el subconjunto apto para embeddings).
- ``paquete_fri``: solo documentos cuyos términos permiten redistribuirlos con
  mención de la fuente. Solo ``lexico`` (FTS5): no necesita e5-small ni PyMuPDF.

Los permisos se comprueban al responder, no solo al construir el índice. Nada de lo
devuelto puede ir a un modelo externo salvo por ``contexto_para_modelo_externo``.
"""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

from . import motor
from .catalogo import Documento

VERSION_CONTRATO = "1.2"  # 1.2: jurisdiccion, normativa_extranjera y desempeño medido; 1.1: clase_fuente, unidad, motor y filtro por clases (compatible con 1.0)
OPCIONES_LEXICAS = frozenset("ABC")
LARGO_FRAGMENTO = 900
DESEMPENO = ("Desempeño medido (evaluación independiente, 2026-12-03, preguntas en español): la página correcta estuvo entre los 5 "
             "primeros resultados en menos de la mitad de las preguntas. La ausencia de un resultado no prueba que falte la evidencia.")
MODALIDADES = ("personal_local", "paquete_fri")
METODOS = ("lexico", "semantico", "hibrido")


def cita(titulo: str, pagina: int, etiqueta: str | None, version: str | None, atribucion: str | None = None) -> str:
    pag = f"p. {pagina}" + (f" (impresa {etiqueta})" if etiqueta and etiqueta != str(pagina) else "")
    ver = f" [{version}]" if version and version != "sin versión declarada" else ""
    fuente = f". Fuente: {atribucion}" if atribucion else ""
    return f"{titulo}{ver}, {pag}{fuente}"


CLASES = {"normativa_regulatoria": "normativa_oficial", "guia_supervisora": "guia_oficial_extranjera",
          "documentacion_interna_fri": "documentacion_interna_fri", "documento_banca_central": "publicacion_banca_central",
          "articulo_academico": "literatura_academica", "presentacion_articulo": "literatura_academica",
          "apunte_clase": "material_docente", "programa_curso": "material_docente", "documento_trabajo": "literatura_academica",
          "estandar_internacional": "publicacion_organismo", "norma_tecnica": "norma_tecnica"}


def clase_fuente(d: Documento) -> str:
    if d.datos.get("version_documento") == "borrador_consulta_publica":
        return "borrador_normativo"
    if d.datos.get("tipo_documental") == "normativa_regulatoria" and d.datos.get("jurisdiccion") != "Chile":
        return "normativa_extranjera"
    return CLASES.get(d.datos.get("tipo_documental"), "otra")


def cita_doc(d: Documento, pagina: int, etiqueta: str | None) -> str:
    c = cita(d.titulo, pagina, etiqueta, d.version, d.datos.get("atribucion"))
    return c.replace(f", p. {pagina}", f", sección {pagina}", 1) if d.datos.get("formato") == "markdown" else c


def permitido(d: Documento | None, modalidad: str) -> bool:
    if d is None or d.nivel_acceso == "solo_catalogo":
        return False
    if modalidad == "paquete_fri":
        return (d.datos.get("usos") or {}).get("redistribucion") == "permitido_con_mencion_de_fuente"
    return d.indexable_local or d.indexable_publico


def fragmento(texto: str, analisis: motor.Analisis) -> str:
    """Ventana literal de la página (espacios compactados) con más conceptos de la pregunta."""
    t = re.sub(r"\s+", " ", texto).strip()
    if len(t) <= LARGO_FRAGMENTO:
        return t
    mejor, inicio = -1, 0
    for i in range(0, len(t) - LARGO_FRAGMENTO // 2, LARGO_FRAGMENTO // 3):
        n = sum(motor.coincide(c, motor.norm_texto(t[i:i + LARGO_FRAGMENTO])) for c in analisis.conceptos)
        if n > mejor:
            mejor, inicio = n, i
    ini = 0 if inicio == 0 else t.find(" ", inicio) + 1
    fin = len(t) if ini + LARGO_FRAGMENTO >= len(t) else t.rfind(" ", ini, ini + LARGO_FRAGMENTO)
    return t[ini:fin]


class Biblioteca:
    def __init__(self, indice: Path, docs: list[Documento], modalidad: str = "personal_local",
                 semantico=None, indice_semantico: Path | None = None):
        if modalidad not in MODALIDADES:
            raise ValueError(f"modalidad debe ser una de {MODALIDADES}")
        if modalidad == "paquete_fri" and semantico is not None:
            raise ValueError("el paquete de FRI funciona solo con FTS5")
        self.indice, self.modalidad = Path(indice), modalidad
        self.cat = {d.id: d for d in docs}
        self.semantico, self.indice_semantico = semantico, indice_semantico

    @staticmethod
    def _abrir(ruta: Path) -> sqlite3.Connection:
        if not Path(ruta).exists():
            raise FileNotFoundError(f"no existe el índice {ruta}")
        con = sqlite3.connect(f"file:{Path(ruta).as_posix()}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        return con

    def ordenar(self, pregunta: str, metodo: str = "lexico", n: int = 20,
                clases: set[str] | None = None) -> tuple[list[tuple[str, int]], dict]:
        """Páginas ordenadas por el método, ya filtradas por permisos, y señales léxicas."""
        if metodo not in METODOS:
            raise ValueError(f"metodo debe ser uno de {METODOS}")
        if metodo != "lexico" and self.semantico is None:
            raise ValueError(f"el método {metodo} requiere el módulo semántico")
        an = motor.analizar(pregunta, OPCIONES_LEXICAS)
        con = self._abrir(self.indice if metodo == "lexico" else self.indice_semantico)
        filas, sen = motor.buscar_paginas(con, an, OPCIONES_LEXICAS, 10, solo_docs=(
            None if clases is None else [i for i, d in self.cat.items() if clase_fuente(d) in clases]))
        con.close()
        lex = [(f["doc_id"], f["pagina"]) for f in filas if permitido(self.cat.get(f["doc_id"]), self.modalidad)]
        if metodo == "lexico":
            return lex[:n], sen
        if clases is not None:
            raise ValueError("el filtro por clases solo está disponible en el método léxico")
        from .semantico import fusionar
        sem = [(d, p) for d, p, _ in self.semantico.paginas(pregunta) if permitido(self.cat.get(d), self.modalidad)]
        return (sem if metodo == "semantico" else [c for c, _ in fusionar(lex, sem)])[:n], sen

    def _resultado(self, con, clave, rango, an, metodo) -> dict:
        doc, pag = clave
        d = self.cat[doc]
        r = con.execute("SELECT p.texto, p.etiqueta, p.calidad, m.encabezado FROM paginas_texto p JOIN paginas_meta m "
                        "USING (doc_id, pagina) WHERE doc_id=? AND pagina=?", (doc, pag)).fetchone()
        x = d.datos
        lim = [] if r["calidad"] == "ok" else [f"calidad del texto extraído: {r['calidad']}"]
        if clase_fuente(d) == "normativa_extranjera":
            lim.append(f"norma de {x.get('jurisdiccion')}: no es normativa chilena ni sustituye el marco de la CMF")
        if (d.vigencia or "").startswith("NO VIGENTE"):
            lim.append("norma aprobada que todavía no rige: revisar su fecha de vigencia")
        if x.get("tipo_documental") == "documentacion_interna_fri":
            lim.append("documentación interna de FRI: explica la metodología del motor, no es evidencia regulatoria")
        if x.get("version_documento") == "borrador_consulta_publica":
            lim.append("borrador sin fuerza normativa")
        if re.match(r"(metodologia|descripcion|guia_supervisora)_?\w*historica", d.vigencia or ""):
            lim.append("fuente histórica: no acredita convenciones vigentes")
        return {"documento": {"id": doc, "titulo": d.titulo, "tipo": x.get("tipo_documental"), "sha256": d.sha256,
                              "idioma": x.get("idioma"), "fecha": x.get("fecha_documento")},
                "autor_o_institucion": x.get("autores") or [x.get("institucion") or "no registrado"],
                "seccion": r["encabezado"] or None, "pagina": pag,
                "unidad": "sección" if x.get("formato") == "markdown" else "página", "etiqueta_pagina": r["etiqueta"],
                "fragmento": fragmento(r["texto"], an), "version": d.version, "vigencia": d.vigencia,
                "estado_normativo": x.get("version_documento"), "clase_fuente": clase_fuente(d),
                "jurisdiccion": x.get("jurisdiccion"),
                "es_evidencia_regulatoria": clase_fuente(d) == "normativa_oficial", "motor": x.get("motor"),
                "fuente_original": d.fuente.get("url_oficial"),
                "permisos": {**(x.get("usos") or {}), "licencia": (x.get("licencia") or {}).get("tipo"),
                             "licencia_verificada": (x.get("licencia") or {}).get("verificada") is True},
                "relevancia": {"rango": rango, "metodo": metodo},
                "limitaciones": lim, "cita": cita_doc(d, pag, r["etiqueta"])}

    def metodologia(self, instrumento: str) -> list[dict]:
        """Documentación de FRI para un instrumento de ``fri_motor.api`` (p. ej. ``ccs``), con sus secciones."""
        con = self._abrir(self.indice)
        sal = [{"documento": d.id, "titulo": d.titulo, "motor": d.datos["motor"], "es_evidencia_regulatoria": False,
                "secciones": [{"seccion": p, "titulo": e.lstrip("# ")} for p, e in con.execute(
                    "SELECT pagina, encabezado FROM paginas_meta WHERE doc_id=? ORDER BY pagina", (d.id,))]}
               for d in self.cat.values() if permitido(d, self.modalidad) and instrumento in ((d.datos.get("motor") or {}).get("instrumentos") or [])]
        con.close()
        return sal

    def recuperar(self, pregunta: str, metodo: str = "lexico", k: int = 5, clases: set[str] | None = None) -> dict:
        t0 = time.perf_counter()
        an = motor.analizar(pregunta, OPCIONES_LEXICAS)
        orden, sen = self.ordenar(pregunta, metodo, n=k + 15, clases=clases)
        con = self._abrir(self.indice)
        res = [self._resultado(con, c, i, an, metodo) for i, c in enumerate(orden[:k], 1)]
        vistos, compl = set(orden[:k]), []

        def agregar(c, motivo):
            if c not in vistos and len(compl) < 6:
                vistos.add(c)
                compl.append({"motivo": motivo, **self._resultado(con, c, None, an, metodo)})
        for d, p in orden[:2]:
            for q in (p + 1, p - 1):
                if con.execute("SELECT 1 FROM paginas_texto WHERE doc_id=? AND pagina=? AND busqueda<>''", (d, q)).fetchone():
                    agregar((d, q), "página contigua")
        docs_top = {d for d, _ in orden[:k]}
        for c in orden[k:]:
            if c[0] not in docs_top:
                docs_top.add(c[0])
                agregar(c, "otro documento")
        if metodo != "lexico":
            for c in [c for c in self.ordenar(pregunta, "lexico", 60)[0] if c[0] not in self.semantico.permitidos][:2]:
                agregar(c, "documento fuera del piloto semántico (solo búsqueda léxica)")
        con.close()
        lim = ["El orden no es una probabilidad de acierto: las señales de suficiencia no están calibradas para abstenerse.",
               "La biblioteca es estática: no contiene precios, tasas ni índices del día."]
        if sen.get("conceptos_sin_evidencia"):
            lim.append("Términos de la pregunta sin coincidencia literal en los primeros resultados léxicos: "
                       + ", ".join(sen["conceptos_sin_evidencia"]))
        lim.append(DESEMPENO)
        if self.modalidad == "paquete_fri":
            lim.append("Modalidad de paquete: solo documentos redistribuibles (CMF, organismos federales de EE. UU. y metodología propia de FRI).")
        elif metodo != "lexico":
            lim.append("El piloto semántico excluye los documentos sin permiso verificado para ese procesamiento.")
        return {"version_contrato": VERSION_CONTRATO, "modalidad": self.modalidad, "metodo": metodo, "pregunta": pregunta,
                "resultados": res, "evidencia_complementaria": compl,
                "cobertura": {"suficiencia_lexica_no_calibrada": sen.get("suficiencia"),
                              "intencion_normativa": an.intencion, "limitaciones": lim},
                "ms": round((time.perf_counter() - t0) * 1000, 1)}


def contexto_para_modelo_externo(respuesta: dict) -> list[dict]:
    """Única salida admitida hacia un modelo externo. Hoy devuelve siempre [].

    Solo pasa lo que tenga ``envio_ia_externa == "permitido"``; ningún documento lo tiene.
    """
    return [r for r in respuesta["resultados"] + respuesta["evidencia_complementaria"]
            if r["permisos"].get("envio_ia_externa") == "permitido"]
