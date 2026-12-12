import os
import pandas as pd
import openpyxl
import streamlit as st

from lector_comprobante import MODELOS_CANDIDATOS, extraer_datos_factura
from mapeador_excel import (
    consolidar_items,
    detectar_columnas_hoja,
    generar_excel_descargable,
    inyectar_en_plantilla_variable,
    listar_hojas_excel,
)

st.set_page_config(
    page_title="FOSSO | Digitalizador de Facturas",
    page_icon="🧾",
    layout="wide",
)

COLUMNAS_BASE = [
    "N° Comprobante",
    "Fecha",
    "Proveedor",
    "Producto / Descripción",
    "Unidad",
    "Cantidad",
    "P. Unit. Orig.",
    "Descuento",
    "Total Final",
    "Observación / Rubro",
    "Estado",
]

if "registros_df" not in st.session_state:
    st.session_state.registros_df = pd.DataFrame(columns=COLUMNAS_BASE)
if "resumen_comprobantes" not in st.session_state:
    st.session_state.resumen_comprobantes = []
if "archivos_procesados" not in st.session_state:
    st.session_state.archivos_procesados = set()


def obtener_api_key() -> str:
    try:
        if "GEMINI_API_KEY" in st.secrets:
            valor = str(st.secrets["GEMINI_API_KEY"]).strip()
            if valor:
                return valor
    except Exception:
        pass
    return os.environ.get("GEMINI_API_KEY", "").strip()


with st.sidebar:
    st.title("🧾 Facturas FOSSO")
    st.caption("Herramienta independiente de extracción y carga logística")

    api_key_config = obtener_api_key()
    if not api_key_config:
        api_key_input = st.text_input("API Key de Gemini", type="password")
        api_key_final = api_key_input.strip()
    else:
        st.success("Motor IA conectado")
        api_key_final = api_key_config

    modelo_sel = st.selectbox(
        "Modelo IA principal",
        options=MODELOS_CANDIDATOS,
        index=0,
        help="Si el modelo principal no está disponible, se prueban los respaldos automáticamente.",
    )

    st.divider()
    operacion = st.text_input("Operación / Unidad", value="OPERACIÓN GENERAL")
    semana = st.text_input("Semana / Periodo", value="SEM 50")
    agrupar_duplicados = st.checkbox(
        "Agrupar productos idénticos al consolidar",
        value=False,
        help="Suma cantidades y totales si un mismo producto aparece en varias facturas.",
    )

    st.divider()
    if st.button("🗑️ Limpiar toda la sesión", use_container_width=True):
        st.session_state.registros_df = pd.DataFrame(columns=COLUMNAS_BASE)
        st.session_state.resumen_comprobantes = []
        st.session_state.archivos_procesados = set()
        st.rerun()


st.header(f"Digitalización y Carga de Comprobantes — {operacion} ({semana})")

tab_fotos, tab_manual, tab_excel = st.tabs(
    [
        "1️⃣ Subir Fotos de Facturas",
        "2️⃣ Revisar / Llenado Manual",
        "3️⃣ Exportar o Cargar a Excel Variable",
    ]
)

with tab_fotos:
    st.markdown(
        "Sube fotos nítidas de tus facturas, boletas o tickets. El sistema optimiza contraste y resolución automáticamente."
    )

    fotos = st.file_uploader(
        "Selecciona una o varias imágenes (JPG, PNG, WEBP)",
        type=["jpg", "jpeg", "png", "webp"],
        accept_multiple_files=True,
    )

    if fotos:
        col_btn, col_info = st.columns([1, 3])
        with col_btn:
            procesar = st.button("🔍 Extraer datos de fotos", type="primary", use_container_width=True)
        with col_info:
            st.info(
                f"{len(fotos)} imagen(es) lista(s). Si alguna factura está borrosa, podrás completarla en la pestaña 2."
            )

        if procesar:
            if not api_key_final:
                st.error("Falta configurar la API Key de Gemini en los secrets o en la barra lateral.")
            else:
                progreso = st.progress(0)
                nuevas_filas = []

                for idx, foto in enumerate(fotos):
                    id_unico = f"{foto.name}_{foto.size}"
                    if id_unico in st.session_state.archivos_procesados:
                        st.warning(f"Omitido (ya procesado en esta sesión): {foto.name}")
                        progreso.progress((idx + 1) / len(fotos))
                        continue

                    try:
                        with st.spinner(f"Leyendo en alta calidad: {foto.name}..."):
                            resultado = extraer_datos_factura(
                                api_key=api_key_final,
                                file_bytes=foto.getvalue(),
                                nombre_archivo=foto.name,
                                modelo_preferido=modelo_sel,
                            )

                        st.session_state.archivos_procesados.add(id_unico)
                        st.session_state.resumen_comprobantes.append(
                            {
                                "Archivo": foto.name,
                                "Tipo": resultado.get("tipo_comprobante", ""),
                                "N° Comprobante": resultado.get("numero_comprobante", ""),
                                "Proveedor": resultado.get("proveedor", ""),
                                "Total Documento": resultado.get("total_comprobante", 0.0),
                                "Suma Ítems": resultado.get("suma_calculada_items", 0.0),
                                "Diferencia": resultado.get("diferencia_total", 0.0),
                                "Cuadra": "✅ Sí" if resultado.get("cuadra_exacto") else "⚠️ Revisar",
                                "Modelo": resultado.get("modelo_usado", ""),
                            }
                        )

                        for item in resultado.get("items", []) or []:
                            nuevas_filas.append(
                                {
                                    "N° Comprobante": resultado.get("numero_comprobante", ""),
                                    "Fecha": resultado.get("fecha", ""),
                                    "Proveedor": resultado.get("proveedor", ""),
                                    "Producto / Descripción": item.get("descripcion", ""),
                                    "Unidad": item.get("unidad", "UND"),
                                    "Cantidad": float(item.get("cantidad", 0) or 0),
                                    "P. Unit. Orig.": float(item.get("precio_unitario_original", 0) or 0),
                                    "Descuento": float(item.get("descuento_total_linea", 0) or 0),
                                    "Total Final": float(item.get("subtotal_final_linea", 0) or 0),
                                    "Observación / Rubro": "",
                                    "Estado": item.get("confianza_lectura", "ALTA"),
                                }
                            )
                    except Exception as e:
                        st.error(
                            f"Error leyendo {foto.name}: {e}. Puedes ingresarla manualmente en la pestaña 2."
                        )

                    progreso.progress((idx + 1) / len(fotos))

                if nuevas_filas:
                    df_nuevo = pd.DataFrame(nuevas_filas)
                    st.session_state.registros_df = pd.concat(
                        [st.session_state.registros_df, df_nuevo], ignore_index=True
                    )
                    st.success(
                        f"Se agregaron {len(nuevas_filas)} ítems. Pasa a la pestaña 2 para revisar o completar."
                    )

    if st.session_state.resumen_comprobantes:
        st.subheader("Control de cuadre por comprobante")
        st.dataframe(
            pd.DataFrame(st.session_state.resumen_comprobantes),
            use_container_width=True,
            hide_index=True,
        )

with tab_manual:
    st.subheader("Agregar comprobante o ítem de forma manual")
    st.caption("Úsalo cuando una factura esté borrosa, rota o quieras registrar un gasto directo sin foto.")

    with st.form("form_manual", clear_on_submit=True):
        c1, c2, c3, c4 = st.columns([1.2, 1, 1.8, 2.2])
        m_comp = c1.text_input("N° Comprobante *", placeholder="F001-000123")
        m_fecha = c2.text_input("Fecha", placeholder="2026-12-12")
        m_prov = c3.text_input("Proveedor", placeholder="MAKRO / DISTRIBUIDORA")
        m_prod = c4.text_input("Producto / Descripción *", placeholder="POLLO ENTERO X KG")

        c5, c6, c7, c8, c9 = st.columns([0.8, 1, 1.1, 1.1, 1.8])
        m_und = c5.text_input("Unidad", value="UND")
        m_cant = c6.number_input("Cantidad *", min_value=0.0, value=1.0, step=0.5)
        m_pu = c7.number_input("P. Unit. Orig. *", min_value=0.0, value=0.0, step=0.1)
        m_desc = c8.number_input("Descuento Total", min_value=0.0, value=0.0, step=0.1)
        m_obs = c9.text_input("Observación / Rubro", placeholder="Opcional")

        agregar_manual = st.form_submit_button("➕ Agregar ítem a la tabla", type="primary")
        if agregar_manual:
            if not m_prod.strip():
                st.warning("Ingresa al menos el nombre del producto o descripción.")
            else:
                total_calc = round(m_cant * m_pu - m_desc, 2)
                fila_m = pd.DataFrame(
                    [
                        {
                            "N° Comprobante": m_comp.strip() or "MANUAL",
                            "Fecha": m_fecha.strip(),
                            "Proveedor": m_prov.strip(),
                            "Producto / Descripción": m_prod.strip(),
                            "Unidad": m_und.strip() or "UND",
                            "Cantidad": m_cant,
                            "P. Unit. Orig.": m_pu,
                            "Descuento": m_desc,
                            "Total Final": total_calc,
                            "Observación / Rubro": m_obs.strip(),
                            "Estado": "MANUAL",
                        }
                    ]
                )
                st.session_state.registros_df = pd.concat(
                    [st.session_state.registros_df, fila_m], ignore_index=True
                )
                st.success(f"Agregado: {m_prod.strip()} (Total: S/ {total_calc:.2f})")

    st.divider()
    st.subheader("Tabla editable de ítems cargados")
    st.caption(
        "Haz doble clic en cualquier celda para corregir cantidades, precios o nombres. También puedes agregar o borrar filas."
    )

    df_editado = st.data_editor(
        st.session_state.registros_df,
        num_rows="dynamic",
        use_container_width=True,
        hide_index=True,
        column_config={
            "Cantidad": st.column_config.NumberColumn(format="%.2f"),
            "P. Unit. Orig.": st.column_config.NumberColumn(format="%.2f"),
            "Descuento": st.column_config.NumberColumn(format="%.2f"),
            "Total Final": st.column_config.NumberColumn(format="%.2f"),
        },
    )

    if st.button("💾 Confirmar cambios y recalcular totales"):
        st.session_state.registros_df = consolidar_items(df_editado, agrupar_repetidos=False)
        st.success("Tabla actualizada y totales recalculados.")
        st.rerun()

    if not st.session_state.registros_df.empty:
        total_acumulado = pd.to_numeric(
            st.session_state.registros_df["Total Final"], errors="coerce"
        ).sum()
        st.metric("Total Acumulado en Sesión", f"S/ {total_acumulado:,.2f}")

with tab_excel:
    if st.session_state.registros_df.empty:
        st.info(
            "Aún no hay ítems cargados. Sube fotos en la pestaña 1 o agrégalos manualmente en la pestaña 2."
        )
    else:
        df_final = consolidar_items(
            st.session_state.registros_df, agrupar_repetidos=agrupar_duplicados
        )

        st.subheader("Opción A: Descargar Excel Consolidado o Copiar Columnas")
        excel_limpio = generar_excel_descargable(df_final, operacion=operacion, semana=semana)
        st.download_button(
            label="📥 Descargar Excel Consolidado (.xlsx)",
            data=excel_limpio,
            file_name=f"Facturas_{operacion.replace(' ', '_')}_{semana.replace(' ', '_')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )

        with st.expander("📋 Ver vista rápida para copiar y pegar directo en cualquier Excel"):
            st.dataframe(
                df_final[
                    [
                        "Producto / Descripción",
                        "Unidad",
                        "Cantidad",
                        "P. Unit. Orig.",
                        "Descuento",
                        "Total Final",
                        "N° Comprobante",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )

        st.divider()
        st.subheader("Opción B: Cargar dentro de un Excel existente (estructura variable)")
        st.caption(
            "Sube el Excel de tu operación aunque tenga columnas en distinto orden o filas diferentes. "
            "La app detecta los encabezados y te deja ajustarlos antes de guardar."
        )

        archivo_destino = st.file_uploader("Sube tu archivo Excel destino (.xlsx)", type=["xlsx"])

        if archivo_destino:
            bytes_destino = archivo_destino.getvalue()
            hojas = listar_hojas_excel(bytes_destino)
            hoja_sel = st.selectbox("Selecciona la hoja destino", options=hojas)

            fila_det, mapeo_det = detectar_columnas_hoja(bytes_destino, hoja_sel)

            st.markdown(
                "**Configuración de columnas para este archivo:** (Ajusta si alguna columna tiene otro nombre)"
            )
            c_f, c_m = st.columns([1, 2])
            fila_enc = c_f.number_input(
                "Fila donde están los encabezados", min_value=1, max_value=100, value=fila_det
            )
            modo_carga = c_m.radio(
                "¿Cómo quieres insertar los datos?",
                options=["anexar_al_final", "actualizar_por_nombre"],
                format_func=lambda x: (
                    "Agregar como filas nuevas al final de la tabla"
                    if x == "anexar_al_final"
                    else "Actualizar filas existentes si el producto coincide (y agregar nuevos al final)"
                ),
            )

            letras_disponibles = ["(No usar)"] + [
                openpyxl.utils.get_column_letter(i) for i in range(1, 27)
            ]

            def letra_inicial(campo: str) -> int:
                col_num = mapeo_det.get(campo)
                if col_num and 1 <= col_num <= 26:
                    return col_num
                return 0

            col1, col2, col3, col4 = st.columns(4)
            sel_desc = col1.selectbox(
                "Col. Producto / Descripción", letras_disponibles, index=letra_inicial("descripcion")
            )
            sel_cant = col2.selectbox(
                "Col. Cantidad", letras_disponibles, index=letra_inicial("cantidad")
            )
            sel_pu = col3.selectbox(
                "Col. Precio Unitario", letras_disponibles, index=letra_inicial("precio_unit")
            )
            sel_tot = col4.selectbox(
                "Col. Total Final", letras_disponibles, index=letra_inicial("total")
            )

            col5, col6, col7 = st.columns(3)
            sel_und = col5.selectbox(
                "Col. Unidad", letras_disponibles, index=letra_inicial("unidad")
            )
            sel_dcto = col6.selectbox(
                "Col. Descuento", letras_disponibles, index=letra_inicial("descuento")
            )
            sel_obs = col7.selectbox(
                "Col. Observación / N° Factura", letras_disponibles, index=letra_inicial("observacion")
            )

            def a_indice(letra: str):
                return None if letra == "(No usar)" else openpyxl.utils.column_index_from_string(letra)

            mapeo_final = {
                "descripcion": a_indice(sel_desc),
                "cantidad": a_indice(sel_cant),
                "precio_unit": a_indice(sel_pu),
                "total": a_indice(sel_tot),
                "unidad": a_indice(sel_und),
                "descuento": a_indice(sel_dcto),
                "observacion": a_indice(sel_obs),
            }

            if st.button("⚙️ Generar Excel actualizado", type="primary"):
                excel_actualizado = inyectar_en_plantilla_variable(
                    plantilla_bytes=bytes_destino,
                    nombre_hoja=hoja_sel,
                    fila_encabezado=int(fila_enc),
                    mapeo_columnas=mapeo_final,
                    df=df_final,
                    modo=modo_carga,
                )
                st.success("Archivo actualizado correctamente.")
                st.download_button(
                    label="📥 Descargar Excel Actualizado (.xlsx)",
                    data=excel_actualizado,
                    file_name=f"ACTUALIZADO_{archivo_destino.name}",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
