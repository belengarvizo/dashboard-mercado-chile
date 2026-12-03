"""F4-b: escala adaptable de la interfaz FRI (solo presentación; offline, sin base ni red).

QUÉ SE PRUEBA
    - El menú lateral se fuerza visible aunque el navegador recuerde que se cerró (localStorage «stSidebarCollapsed-»).
    - Cada tamaño fluido clamp(mín, X vw, máx) del bloque adaptable vale exactamente el tamaño aprobado en un ancho de 1672 px:
      a ese ancho (el de las maquetas) la interfaz queda idéntica; solo se reduce en pantallas más angostas.
    - Los títulos no se cortan en mitad de una palabra y la ilustración de las tarjetas no se posiciona sobre el texto.
    - La fila de indicadores reparte sus tarjetas en dos filas parejas (--mitad = ⌈n/2⌉) en pantallas angostas.
La verificación visual (5 resoluciones × 6 secciones, con el menú «recordado como cerrado») se hace fuera del repositorio con
Playwright; ver fri/LEEME.md.
"""
import _guardia_bd  # noqa: F401  (debe ir primero: protege la base de producción)

import os
import re
import sys

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.append(RAIZ)

import fri.panoramas as p  # noqa: E402
from fri.estilos import CSS  # noqa: E402

ANCHO_MAQUETA = 1672
ADAPTABLE = CSS.split("ESCALA ADAPTABLE", 1)[1]
GENERAL = ADAPTABLE.split("@media", 1)[0]          # reglas que rigen en todos los anchos (sin consultas de medios)


def test_el_menu_lateral_se_fuerza_visible_y_no_queda_un_espacio_vacio():
    regla = re.search(r'\[data-testid="stSidebar"\] \{\{?([^}]*)\}', ADAPTABLE).group(1)
    assert "transform: none !important" in regla and "visibility: visible !important" in regla
    assert "stExpandSidebarButton" in ADAPTABLE                  # sin botón de expandir: el menú ya está siempre abierto


def test_los_tamanos_fluidos_valen_lo_aprobado_en_el_ancho_de_las_maquetas():
    encontrados = 0
    for minimo, vw, maximo in re.findall(r"clamp\((-?[\d.]+)px,\s*(-?[\d.]+)vw,\s*(-?[\d.]+)px\)", GENERAL):
        minimo, vw, maximo = float(minimo), float(vw), float(maximo)
        if maximo < 0:
            minimo, maximo = maximo, minimo                      # margen negativo: el «máximo» aprobado es el más negativo
        assert abs(vw * ANCHO_MAQUETA / 100 - maximo) <= 1.0, (minimo, vw, maximo)
        encontrados += 1
    assert encontrados >= 20


def test_los_titulos_no_se_cortan_en_mitad_de_palabra():
    regla = re.search(r"\.fri-portada \.h1, [^{]*\.fri-tarjeta-nav \.h3[^{]*\{([^}]*)\}", ADAPTABLE)
    assert regla and "word-break: normal !important" in regla.group(1) and "overflow-wrap: normal !important" in regla.group(1)


def test_la_ilustracion_ocupa_su_propio_espacio_y_no_tapa_el_texto():
    regla = re.search(r"\.fri-tarjeta-nav \.decoracion \{([^}]*)\}", GENERAL).group(1)
    assert "position: relative" in regla and "margin: auto" in regla


def test_la_fila_de_indicadores_se_reparte_en_dos_filas_parejas(monkeypatch):
    salida = []
    monkeypatch.setattr(p.st, "markdown", lambda html, **_: salida.append(html))
    for n, mitad in ((6, 3), (4, 2), (5, 3), (1, 1)):
        p._fila("<div>grupo</div>", ["<div>k</div>"] * n)
        assert f"--mitad:{mitad}" in salida[-1] and 'class="fri-kpis fri-kpis-grupo"' in salida[-1]


def test_las_tablas_de_instrumentos_no_se_montan_sobre_el_recuadro_vecino():
    """F4-c: bajo 1600 px la fila de tablas de Mercados pasa a 2×2, y una tabla que no cabe se desplaza dentro de su recuadro."""
    texto = open(os.path.join(RAIZ, "fri", "panoramas.py"), encoding="utf-8").read()
    assert 'st.container(key="fri_fila_tablas")' in texto
    bloque = re.search(r"@media \(max-width: 1600px\) \{\s*\.st-key-fri_fila_tablas(.*?)\n\}", ADAPTABLE, re.S)
    assert bloque and "flex-wrap: wrap !important" in bloque.group(1) and "calc(50% - 1rem)" in bloque.group(1)
    assert '[data-testid="stMarkdownContainer"]:has(> .fri-tabla) { overflow-x: auto; }' in ADAPTABLE


def test_en_movil_el_menu_se_abre_y_se_cierra_sin_tapar_el_contenido():
    """Bajo 768 px: el botón de abrir (dentro de la barra de herramientas) se muestra solo, sin Deploy ni menú principal;
    la portada crece con su texto; el script que cierra el menú tras navegar no ocupa espacio y no actúa en escritorio."""
    import fri.interfaz as fi
    movil = re.search(r"@media \(max-width: 767\.98px\) \{\{?(.*?)\n\}", CSS, re.S).group(1)
    assert '[data-testid="stToolbar"] {{ display: flex !important; }}'.replace("{{", "{").replace("}}", "}") in movil
    assert "stToolbarActions" in movil and "stMainMenu" in movil and "stAppDeployButton" in movil
    assert ".fri-portada {" in movil and "height: auto" in movil
    escritorio = re.search(r"@media \(min-width: 768px\) \{\s*\[data-testid=\"stSidebar\"\](.*?)\n\}", ADAPTABLE, re.S).group(1)
    assert "stExpandSidebarButton" in escritorio                    # en escritorio el menú sigue siempre visible
    assert "window.innerWidth >= 768) return" in fi.MENU_MOVIL_JS and "{" not in fi.MENU_MOVIL_JS.split("<script>")[0]
    assert '[data-testid="stLayoutWrapper"]:has(> .st-key-fri_menu_movil_js)' in CSS
    texto = open(os.path.join(RAIZ, "fri", "interfaz.py"), encoding="utf-8").read()
    assert 'st.container(key="fri_menu_movil_js")' in texto
