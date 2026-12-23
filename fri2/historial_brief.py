"""Informes → Daily Brief: historial de todas las ediciones guardadas (23-12-2026). Solo lee brief_diario; no llama a Gemini.

Las ediciones del formato nuevo (daily_brief.MARCA, desde el 08-12-2026) se leen en español y se descargan en PDF; el PDF
usa los indicadores disponibles AL DÍA de la edición, no los de hoy. Las ediciones anteriores (en inglés) se leen y se descargan
como texto. El botón del Daily Brief del día está en Síntesis."""
from __future__ import annotations

from functools import partial

import pandas as pd
import streamlit as st

import daily_brief as db


def mostrar(cargadores: dict | None) -> None:
    import politica_fuentes as pf   # misma regla que la sección original: el Brief puede citar precios de Yahoo
    st.markdown("#### FRI Daily Brief: historial de ediciones")
    if not pf.seccion_disponible("Brief Premercado"):
        st.markdown(pf.html_no_disponible("Las ediciones guardadas pueden citar precios de Yahoo Finance."), unsafe_allow_html=True)
        return
    cargar = (cargadores or {}).get("briefs")
    if cargar is None:
        st.caption("No disponible: sin acceso a las ediciones guardadas.")
        return
    try:
        df = cargar()
    except Exception as e:  # noqa: BLE001
        st.caption(f"No se pudieron leer las ediciones del Brief: {e}")
        return
    if df.empty:
        st.caption("La base no tiene ediciones del Brief.")
        return
    if "contenido_bilingue" not in df:
        df = df.assign(contenido_bilingue=None)
    df = df.assign(fecha=pd.to_datetime(df["fecha"])).sort_values("fecha", ascending=False).reset_index(drop=True)
    st.caption(f"{len(df)} ediciones guardadas, del {df['fecha'].min():%d-%m-%Y} al {df['fecha'].max():%d-%m-%Y}. Cada una fue generada "
               "con IA en su fecha y no se revisa después: es un registro, no un análisis vigente.")
    i = st.selectbox("Edición", list(df.index), format_func=lambda k: f"{df.loc[k, 'fecha']:%d-%m-%Y}", key="fri2_historial_brief")
    fila = df.loc[i]
    nueva = db.es_documento(fila["contenido_bilingue"])
    pdf = (cargadores or {}).get("pdf_brief_fecha")
    if nueva and pdf is not None:
        st.download_button("Descargar esta edición en PDF", data=partial(pdf, f"{fila['fecha']:%Y-%m-%d}"),
                           file_name=f"FRI_Daily_Brief_{fila['fecha']:%Y-%m-%d}.pdf", mime="application/pdf", key="fri2_historial_brief_pdf")
    else:
        st.download_button("Descargar esta edición (texto)", str(fila["contenido"]).encode("utf-8"),
                           file_name=f"brief_premercado_{fila['fecha']:%Y-%m-%d}.txt", mime="text/plain", key="fri2_historial_brief_txt")
        if not nueva:
            st.caption("Edición del formato anterior (en inglés): sin PDF del diseño nuevo.")
    with st.expander("Leer la edición", expanded=True):
        texto = db.a_markdown(db.cargar(fila["contenido_bilingue"]), ingles=False) if nueva else str(fila["contenido"])
        st.markdown(texto.replace("$", "\\$"))
        if pd.notna(fila.get("generado_en")):
            st.caption(f"Generada el {pd.Timestamp(fila['generado_en']):%d-%m-%Y %H:%M}.")
