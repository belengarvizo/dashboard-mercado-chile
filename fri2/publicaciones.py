"""Informes → «Perspectivas Macrofinancieras»: ediciones del informe semanal (informe_perspectivas), desde su archivo inalterable.

Solo muestra lo archivado: no genera ni llama a modelos. Las ediciones BORRADOR se rotulan como tales; la versión vigente es la
última APROBADA. En producción el archivo requiere una tabla propia (propuesta pendiente de autorización): mientras no exista,
la pestaña lo dice en vez de mostrar algo vacío sin explicación."""
from __future__ import annotations

import streamlit as st


def mostrar(_cargadores=None):
    import informe_perspectivas as ip
    st.markdown("#### FRI — Informe de Perspectivas Macrofinancieras")
    st.caption("Publicación semanal: escenario internacional, nacional, sistema bancario y derivados, con su balance de riesgos. "
               "Cada edición se revisa antes de publicarse; los borradores se identifican como tales.")
    try:
        archivo = ip.Archivo()
        ediciones = [(e, ok) for e, ok in archivo.ediciones()]
    except Exception as e:  # noqa: BLE001
        st.info(f"El archivo de ediciones no está disponible en este entorno ({type(e).__name__}).")
        return None
    if not ediciones:
        st.info("Aún no hay ediciones archivadas en este entorno. Las ediciones se generan con scripts/generar_perspectivas.py "
                "y se publican tras su revisión.")
        return None
    aprobadas = [e for e, ok in ediciones if ok and e.estado == "aprobada"]
    vigente = aprobadas[-1] if aprobadas else next((e for e, ok in reversed(ediciones) if ok), None)
    if vigente is None:
        st.warning("Ninguna edición coincide con su huella: no se muestran.")
        return None
    rotulo = "Edición aprobada" if vigente.estado == "aprobada" else "BORRADOR (pendiente de revisión)"
    st.markdown(f"**{vigente.id}** · corte {vigente.corte} · {vigente.paginas} páginas · {rotulo}")
    st.download_button("Descargar PDF", (archivo.ruta / vigente.archivo).read_bytes(), file_name=vigente.archivo,
                       mime="application/pdf", key="fri2_perspectivas_pdf")
    with st.expander("Ediciones anteriores"):
        for e, ok in reversed(ediciones):
            st.write(f"{e.id} · {e.estado} · corte {e.corte} · {'íntegra' if ok else 'no coincide con su huella'}")
    return None
