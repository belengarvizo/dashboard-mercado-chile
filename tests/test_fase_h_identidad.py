"""Fase H: identidad visual definitiva. Offline (sin base ni red).

QUÉ SE PRUEBA
    - Formato chileno único (coma decimal, punto de miles) en cifras, textos con formato propio, plantillas de tabla y gráficos;
      solo presentación: el valor no cambia y `leer` vuelve al número.
    - Variaciones con flecha vertical negra (↑ ↓ —) y magnitud sin signo; sin rojo ni verde.
    - Cifras con degradado mandarina → naranja SOLO dentro de @supports, con respaldo sólido #FD5108.
    - Los degradados no se vuelven negros: contraportada del PDF medida en píxeles; máscaras del navegador de Plotly claras.
    - Paleta: los colores de series son de la paleta aprobada (sin Red ni Rose).
    - PDF: capítulos numerados en naranja, portada, índice y contraportada en las publicaciones extensas; ejes con coma decimal.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import re
import sys

import pytest

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

import formato_numerico as fn  # noqa: E402
import informe_base as ib  # noqa: E402
from fri2 import estilos as es  # noqa: E402


# ---------------------------------------------------------------------------- formato
@pytest.mark.parametrize("valor,dec,signo,texto", [(1031.93, 2, False, "1.031,93"), (-1.74, 2, False, "-1,74"), (0.25, 2, True, "+0,25"),
                                                   (-0.0004, 2, True, "0,00"), (1234567.891, 1, False, "1.234.567,9"), (12, 0, False, "12")])
def test_cifra_en_formato_chileno_y_vuelta_al_numero(valor, dec, signo, texto):
    assert fn.cifra(valor, dec, signo) == texto
    assert fn.leer(texto + " pp") == pytest.approx(round(valor, dec), abs=10 ** -dec)


def test_fmt_cl_es_el_formato_de_python_con_otros_separadores():
    for v, spec in ((0.1234, ".1%"), (-1234.5, "+,.2f"), (3.0, ".0f"), (98765.4321, ",.3f")):
        assert fn.fmt_cl(v, spec) == format(v, spec).replace(",", "#").replace(".", ",").replace("#", ".")
    assert fn.a_chileno("12,345.68") == "12.345,68"


@pytest.mark.parametrize("d,flecha", [(0.3, "↑"), (-0.3, "↓"), (0.004, "—"), (None, "—")])
def test_direccion_es_una_flecha_vertical(d, flecha):
    assert fn.direccion(d) == flecha


def test_la_variacion_web_es_flecha_negra_con_la_cifra_con_signo():
    """Referencia aprobada: «↑ +0,2 pp», «↓ -0,3 pp», «— 0,00 pp»."""
    from fri2 import componentes as c
    sube, baja, cero = c.variacion(0.25, 2, "pp", "12 meses"), c.variacion(-1.68, 2, "pp", "12 meses"), c.variacion(0.0, 2, "pp", "12 meses")
    assert "↑</span> +0,25 pp en 12 meses" in sube and "↓</span> -1,68 pp" in baja and "—</span> 0,00 pp" in cero
    assert ' neg"' not in c.cifra("x", "1", var=baja, negativa=True)          # ya no colorea la caída


# ---------------------------------------------------------------------------- CSS y paleta
def test_las_cifras_usan_degradado_con_respaldo_solido_y_sin_rojo_para_variaciones():
    css = es.css()
    assert "@supports ((-webkit-background-clip: text) or (background-clip: text))" in css
    antes_del_supports = css.split("@supports")[0]
    assert re.search(r"\.fri2-cifra \.valor \{[^}]*color: #FD5108", antes_del_supports)   # respaldo sólido fuera del @supports
    assert es.DEGRADADO_CIFRA.startswith("linear-gradient(") and es.TANGERINE in es.DEGRADADO_CIFRA and es.ORANGE in es.DEGRADADO_CIFRA
    assert ".var.neg" not in css and f"color: {es.RED}" not in css
    assert "font-weight: 300" in css and "tabular-nums" in css


def test_las_mascaras_del_navegador_de_plotly_no_son_negras():
    css = es.css()
    assert re.search(r"rangeslider-mask-min[^{]*\{[^}]*fill: #CBD1D6 !important", css)
    assert re.search(r"rangeslider-mask-min-opp-axis[^{]*\{[^}]*fill-opacity: 0 !important", css)


def test_colores_de_series_solo_de_la_paleta_y_comparaciones_en_naranja_y_gris():
    permitidos = {es.ORANGE, es.BLACK, es.O400, es.O300, es.O200, es.G500, es.G400, es.G300}
    assert set(es.COLORES_SERIES) <= permitidos and es.COLORES_SERIES[:2] == [es.ORANGE, es.G500]
    assert es.TOKENS["negativo"] == es.BLACK


def test_plotly_y_tablas_con_separadores_chilenos():
    """aplicar() cambia estado global (plantillas de Plotly, Styler, tokens de FRI 1.0): se guarda y se restaura todo, para
    no contaminar las demás pruebas de la suite."""
    import copy

    import pandas as pd
    import plotly.io as pio
    from pandas.io.formats.style import Styler

    from fri import estilos as e1
    from fri import riesgo
    respaldo = (dict(e1.T), e1.SERIF, e1.SANS, list(riesgo.ESCALA), Styler.format, pd.get_option("styler.format.decimal"),
                pio.templates.default, {t: copy.deepcopy(pio.templates[t]) for t in list(pio.templates)})
    try:
        es.aplicar()
        assert all(pio.templates[t].layout.separators == ",." for t in ("plotly_white", "plotly", "fri2"))
        html = pd.DataFrame({"x": [1234.5], "anio": [2026]}).style.format({"x": "{:,.2f}"}).to_html()
        assert "1.234,50" in html and ">2026<" in html, html                 # los años no se agrupan
    finally:
        e1.T.clear(); e1.T.update(respaldo[0])
        e1.SERIF, e1.SANS = respaldo[1], respaldo[2]
        riesgo.ESCALA[:] = respaldo[3]
        Styler.format = respaldo[4]
        pd.set_option("styler.format.decimal", respaldo[5])
        for t, plantilla in respaldo[7].items():
            pio.templates[t] = plantilla
        for t in [t for t in list(pio.templates) if t not in respaldo[7]]:
            del pio.templates[t]
        pio.templates.default = respaldo[6]


# ---------------------------------------------------------------------------- PDF
def _renderizar(datos: bytes, pagina: int):
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open(stream=datos, filetype="pdf") as d:
        pix = d[pagina].get_pixmap(dpi=40)
        return pix.samples, pix.width, pix.height, pix.n, len(d)


def test_portada_y_contraportada_blancas_con_geometria_naranja_nunca_oscura():
    """Maquetas editoriales: portada y contraportada sobre blanco, con la malla geométrica naranja. Medido en píxeles: no hay
    zonas oscuras fuera del texto y la malla se ve en tonos naranjas (no se vuelve negra)."""
    piezas = ib.titulo_seccion("1. Prueba") + [ib.parrafo("Texto.")]
    datos = ib.construir_pdf(piezas, "Prueba", "Prueba", portada=ib.portada_editorial("Título", "Sub", ["Dato"]), indice=True,
                             contraportada=ib.contraportada(["Fin."]))
    for pagina, franja in ((0, (0.80, 0.97)), (-1, (0.18, 0.42))):           # portada: malla abajo; contraportada: malla arriba
        muestras, ancho, alto, canales, paginas = _renderizar(datos, pagina)
        assert paginas == 4                                                   # portada, índice, cuerpo, contraportada
        naranjas = 0
        for y in range(int(alto * franja[0]), int(alto * franja[1]), 3):
            for x in range(2, ancho - 2, 3):
                r, g, b = muestras[(y * ancho + x) * canales:(y * ancho + x) * canales + 3]
                assert max(r, g, b) > 150, (pagina, x, y, (r, g, b))        # nada oscuro en la zona de la geometría
                naranjas += r - b > 60
        assert naranjas > 20, pagina                                          # la malla está y es naranja


def test_cifra_destacada_con_degradado_visible_y_texto_una_sola_vez():
    pymupdf = pytest.importorskip("pymupdf")
    datos = ib.construir_pdf([ib.cifras_destacadas([("TPM", "4,50", "%", "02-12-2026")], columnas=1)], "Prueba", "Prueba")
    with pymupdf.open(stream=datos, filetype="pdf") as d:
        texto = d[0].get_text()
        pix = d[0].get_pixmap(dpi=72)
    assert texto.count("4,50") == 1                                           # seleccionable y sin duplicar
    tonos = [pix.pixel(x, y) for y in range(60, 100) for x in range(52, 102)]   # solo la cifra (la unidad y el rótulo van en negro)
    naranjas = [t for t in tonos if t[0] > 200 and t[2] < 120]
    assert len(naranjas) > 30 and not any(max(t) < 60 for t in tonos)         # degradado naranja, nunca negro


def test_capitulos_numerados_en_naranja_y_sin_titulos_huerfanos():
    _, t, regla = ib.titulo_seccion("3. Riesgo de mercado")
    assert f'<font size="30" color="{ib.NARANJA}">3.</font><br/>Riesgo de mercado' in t.text and t.keepWithNext and regla.keepWithNext


def test_los_ejes_de_los_graficos_pdf_usan_coma_decimal():
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ax.plot([0, 1, 2], [1.5, 2.25, 3.75])
    ib._ejes_chilenos(ax)
    fig.canvas.draw()
    rotulos = [t.get_text() for t in ax.get_yticklabels() if t.get_text()]
    plt.close(fig)
    assert rotulos and any("," in r for r in rotulos) and not any(re.search(r"\d\.\d", r) for r in rotulos), rotulos


def test_las_flechas_del_pdf_usan_una_fuente_integrada():
    assert ib.SIMBOLOS and 'name="FRI-Simbolos">↑' in ib.flecha(0.5) and ib.flecha(0) == "—"


# ---------------------------------------------------------------------------- referencias aprobadas (8-12-2026)
def test_tarjeta_de_cifra_como_la_referencia():
    import pandas as pd
    from fri2 import componentes as c
    s = pd.Series([8.3, 8.1, 8.4, 8.5], index=pd.to_datetime(["2025-10-01", "2026-04-01", "2026-08-01", "2026-10-01"]))
    t = c.cifra_serie("Desempleo", s, "%", 1, var_unidad="pp", mensual=True)
    assert '<span class="num">8,5%</span>' in t                               # «%» pegado y del mismo tamaño que la cifra
    assert "↑</span> +0,2 pp en 12 meses" in t and "<span>Hace 12 meses</span><span>8,3%</span>" in t
    assert 'gradientUnits="userSpaceOnUse"' in c.micro(pd.Series([1.0, 1.0, 1.0, 1.0]))   # una serie plana no desaparece


def test_degradados_de_linea_y_barra_con_respaldo_solido():
    css = es.css()
    assert 'id="fri-linea" gradientUnits="userSpaceOnUse"' in css and 'id="fri-barra"' in css
    assert "stroke: url(#fri-linea) rgb(253, 81, 8) !important" in css and "fill: url(#fri-barra) rgb(253, 81, 8) !important" in css
    assert es.COLORES_SERIES[:3] == [es.ORANGE, es.G500, es.O300]
