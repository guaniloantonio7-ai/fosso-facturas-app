import os
import pandas as pd
import streamlit as st

from lector_comprobante import MODELOS_CANDIDATOS, extraer_datos_factura
from mapeador_excel import (
    COLUMNAS_PRESUPUESTO,
    agrupar_por_semana,
    construir_tabla_copiar_pegar,
    detectar_fila_encabezado,
    generar_excel_presupuesto_descargable,
    inyectar_en_presupuesto_excel,
    listar_hojas_excel,
)

st.set_page_config(
    page_title="FOSSO | Presupuesto Logística",
    page_icon="📊",
    layout="wide",
)

if "df_presupuesto" not in st.session_state:
    st.session_state.df_presupuesto = pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)
if "resumen_comprobantes" not in st.session_state:
    st.session_state.resumen_comprobantes = []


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
    st.title("📊 Presupuesto FOSSO")
    st.caption("Agrupación por semana (SEM) para copiar y pegar en Excel")

    api_key_config = obtener_api_key()
    if not api_key_config:
        api_key_input = st.text_input("API Key de Gemini", type="password")
        api_key_final = api_key_input.strip()
    else:
        st.success("Motor IA conectado")
        api_key_final = api_key_config

    modelo_sel = st.selectbox("Modelo IA", options=MODELOS_CANDIDATOS, index=0)

    st.divider()
    st.subheader("Valores por defecto")
    def_fecha = st.text_input("Fecha (DD/MM/YYYY)", value="")
    def_pago = st.text_input("Método de Pago", value="CAJA CHICA")
    def_cc = st.text_input("Centro de Costo", value="Unifrutti")
    def_eerr = st.text_input("Clasificación para EERR", value="Costo de Ventas - Materia prima")
    def_rubro = st.text_input("Rubro", value="")
    def_igv = st.selectbox(
        "Tratamiento IGV",
        options=[
            "Gravado (con crédito fiscal)",
            "Sin crédito fiscal (boleta / ticket)",
            "Exonerado / Inafecto",
        ],
        index=0,
    )
    def_detr = st.selectbox("Afecto a Detracción", options=["No", "Sí"], index=0)

    st.divider()
    if st.button("🗑️ Limpiar sesión", use_container_width=True):
        st.session_state.df_presupuesto = pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)
        st.session_state.resumen_comprobantes = []
        st.rerun()


st.header("Escaneo y Agrupación por Semana para Excel")

tab1, tab2, tab3 = st.tabs(
    [
        "1️⃣ Escanear Factura (Elegir SEM)",
        "2️⃣ Tabla Editable / Manual",
        "3️⃣ Copiar y Pegar / Descargar Excel",
    ]
)

with tab1:
    col_sem_top, col_fotos_top = st.columns([1.2, 2.8])
    with col_sem_top:
        sem_factura = st.text_input(
            "¿A qué semana (SEM) pertenece esta factura?",
            value="47",
            help="Escribe el número de semana (ej. 45, 46, 47, 50). La factura se colocará debajo de lo ya cargado en esa semana.",
        ).strip()

    with col_fotos_top:
        fotos = st.file_uploader(
            "Sube la foto o fotos de la factura (JPG, PNG, WEBP)",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
        )

    if fotos and st.button("🔍 Extraer y agrupar en su semana", type="primary"):
        if not api_key_final:
            st.error("Configura tu API Key de Gemini en Secrets o en la barra lateral.")
        elif not sem_factura:
            st.warning("Indica a qué semana (SEM) pertenece la factura.")
        else:
            nuevas_filas = []
            for foto in fotos:
                try:
                    with st.spinner(f"Leyendo {foto.name} para SEM {sem_factura}..."):
                        res = extraer_datos_factura(
                            api_key=api_key_final,
                            file_bytes=foto.getvalue(),
                            nombre_archivo=foto.name,
                            modelo_preferido=modelo_sel,
                        )

                    st.session_state.resumen_comprobantes.append(
                        {
                            "SEM": sem_factura,
                            "Archivo": foto.name,
                            "N° Comprobante": res.get("numero_comprobante", ""),
                            "Proveedor": res.get("proveedor", ""),
                            "Total Doc": res.get("total_comprobante", 0.0),
                            "Suma Ítems": res.get("suma_calculada_items", 0.0),
                            "Diferencia": res.get("diferencia_total", 0.0),
                            "Cuadra": "✅ Sí" if res.get("cuadra_exacto") else "⚠️ Revisar",
                        }
                    )

                    fecha_doc = res.get("fecha") or def_fecha
                    comp_num = res.get("numero_comprobante", "")
                    prov = res.get("proveedor", "")
                    ref_sede = res.get("referencia_cliente_o_sede", "")
                    cc_final = ref_sede if ref_sede and def_cc == "Unifrutti" else def_cc

                    for item in res.get("items", []) or []:
                        cant = float(item.get("cantidad", 0) or 0)
                        pu_orig = float(item.get("precio_unitario_original", 0) or 0)
                        desc = float(item.get("descuento_total_linea", 0) or 0)
                        neto = float(item.get("subtotal_final_linea", 0) or 0)
                        if neto <= 0 and cant > 0:
                            neto = round(cant * pu_orig - desc, 2)
                        pu_neto = round(neto / cant, 4) if cant > 0 else pu_orig
                        obs_txt = f"Dscto {desc:.2f}" if desc > 0 else ""
                        if ref_sede:
                            obs_txt = f"{obs_txt} | Ref. {ref_sede}".strip(" |")

                        nuevas_filas.append(
                            {
                                "SEM": sem_factura,
                                "Fecha": fecha_doc,
                                "Ítem / Descripción": item.get("descripcion", ""),
                                "Unidad de Medida": item.get("unidad", "und"),
                                "Cantidad": cant,
                                "Precio Unitario (S/)": pu_neto,
                                "Total (S/)": "",
                                "Método de Pago": def_pago,
                                "N° Factura / Comprobante": comp_num,
                                "Proveedor": prov,
                                "Centro de Costo": cc_final,
                                "Clasificación para EERR": def_eerr,
                                "Rubro": def_rubro,
                                "Tratamiento IGV": def_igv,
                                "Monto EERR sin IGV (S/)": "",
                                "Afecto a Detracción": def_detr,
                                "Concepto Detracción": "",
                                "% Detracción": "",
                                "Importe Detracción (S/)": 0.0,
                                "Neto a Pagar Proveedor (S/)": "",
                                "Observaciones": obs_txt,
                                "Estado del registro": item.get("confianza_lectura", "OK"),
                            }
                        )
                except Exception as exc:
                    st.error(f"Error en {foto.name}: {exc}")

            if nuevas_filas:
                combinado = pd.concat(
                    [st.session_state.df_presupuesto, pd.DataFrame(nuevas_filas)],
                    ignore_index=True,
                )
                st.session_state.df_presupuesto = agrupar_por_semana(combinado)
                st.success(
                    f"Se agregaron {len(nuevas_filas)} filas a la SEM {sem_factura}, ubicadas debajo de lo anterior de esa semana."
                )

    if st.session_state.resumen_comprobantes:
        st.subheader("Comprobantes escaneados en la sesión")
        st.dataframe(
            pd.DataFrame(st.session_state.resumen_comprobantes),
            use_container_width=True,
            hide_index=True,
        )

with tab2:
    st.subheader("Agregar fila manual o cambiar SEM de cualquier fila")
    with st.form("form_manual", clear_on_submit=True):
        c1, c2, c3, c4 = st.columns([0.9, 1.2, 2.6, 1])
        m_sem = c1.text_input("SEM *", value=sem_factura if "sem_factura" in locals() and sem_factura else "47")
        m_fec = c2.text_input("Fecha", value=def_fecha)
        m_item = c3.text_input("Ítem / Descripción *")
        m_und = c4.text_input("Unidad", value="und")

        c5, c6, c7, c8 = st.columns([1, 1.2, 1.5, 2])
        m_cant = c5.number_input("Cantidad *", min_value=0.0, value=1.0, step=0.5)
        m_pu = c6.number_input("Precio Unit. (S/) *", min_value=0.0, value=0.0, step=0.1)
        m_comp = c7.text_input("N° Factura / Comp.")
        m_prov = c8.text_input("Proveedor")

        if st.form_submit_button("➕ Agregar fila a su semana", type="primary"):
            if m_item.strip():
                fila_m = pd.DataFrame(
                    [
                        {
                            "SEM": m_sem.strip() or "47",
                            "Fecha": m_fec,
                            "Ítem / Descripción": m_item.strip(),
                            "Unidad de Medida": m_und.strip() or "und",
                            "Cantidad": m_cant,
                            "Precio Unitario (S/)": m_pu,
                            "Total (S/)": "",
                            "Método de Pago": def_pago,
                            "N° Factura / Comprobante": m_comp.strip(),
                            "Proveedor": m_prov.strip(),
                            "Centro de Costo": def_cc,
                            "Clasificación para EERR": def_eerr,
                            "Rubro": def_rubro,
                            "Tratamiento IGV": def_igv,
                            "Monto EERR sin IGV (S/)": "",
                            "Afecto a Detracción": def_detr,
                            "Concepto Detracción": "",
                            "% Detracción": "",
                            "Importe Detracción (S/)": 0.0,
                            "Neto a Pagar Proveedor (S/)": "",
                            "Observaciones": "",
                            "Estado del registro": "OK",
                        }
                    ]
                )
                comb = pd.concat([st.session_state.df_presupuesto, fila_m], ignore_index=True)
                st.session_state.df_presupuesto = agrupar_por_semana(comb)
                st.rerun()

    editado = st.data_editor(
        st.session_state.df_presupuesto,
        num_rows="dynamic",
        use_container_width=True,
        hide_index=True,
    )
    if st.button("💾 Reagrupar por semana y guardar"):
        st.session_state.df_presupuesto = agrupar_por_semana(editado)
        st.success("Filas reagrupadas por semana y guardadas.")
        st.rerun()

with tab3:
    if st.session_state.df_presupuesto.empty:
        st.info("Primero escanea una factura en la pestaña 1 o agrega filas en la pestaña 2.")
    else:
        df_agrupado = agrupar_por_semana(st.session_state.df_presupuesto)
        semanas_disponibles = ["Todas las semanas (agrupadas)"] + list(
            dict.fromkeys(str(s) for s in df_agrupado["SEM"])
        )

        col_f1, col_f2, col_f3 = st.columns([1.5, 1.2, 1.3])
        filtro_sem = col_f1.selectbox("Filtrar bloque para copiar y pegar", options=semanas_disponibles)
        fila_ini_pegado = col_f2.number_input(
            "Fila donde pegarás en Excel", min_value=1, max_value=5000, value=9
        )
        tipo_valores = col_f3.radio(
            "Pegar en Excel como",
            options=["Fórmulas (=E*F, =G/1.18, =G-S)", "Valores calculados"],
            index=0,
        )

        df_filtrado = (
            df_agrupado
            if filtro_sem == "Todas las semanas (agrupadas)"
            else df_agrupado[df_agrupado["SEM"].astype(str) == str(filtro_sem)]
        )

        tabla_copiar = construir_tabla_copiar_pegar(
            df_filtrado,
            fila_inicial_excel=int(fila_ini_pegado),
            incluir_formulas=tipo_valores.startswith("Fórmulas"),
        )

        st.subheader("Tabla lista para seleccionar, copiar y pegar en tu Excel")
        st.caption(
            "Selecciona las celdas desde SEM (Col. A) hasta Estado del registro (Col. V), copia y pega directamente en tu Excel."
        )
        st.dataframe(tabla_copiar, use_container_width=True, hide_index=True)

        st.divider()
        col_dl1, col_dl2 = st.columns(2)
        with col_dl1:
            xlsx_nuevo = generar_excel_presupuesto_descargable(
                df_filtrado, fila_inicial_excel=int(fila_ini_pegado)
            )
            st.download_button(
                label="📥 Descargar Excel con Fórmulas (.xlsx)",
                data=xlsx_nuevo,
                file_name=f"PRESUPUESTO_SEM_{filtro_sem.replace(' ', '_')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )

        with col_dl2:
            archivo_base = st.file_uploader(
                "O inyectar directo en tu PRESUPUESTO_LOGISTICA.xlsx", type=["xlsx"]
            )
            if archivo_base:
                raw = archivo_base.getvalue()
                hojas = listar_hojas_excel(raw)
                hoja_dest = st.selectbox("Hoja destino", options=hojas)
                fila_enc_det = detectar_fila_encabezado(raw, hoja_dest)
                if st.button("⚙️ Insertar en mi Excel", type="primary"):
                    actualizado = inyectar_en_presupuesto_excel(
                        plantilla_bytes=raw,
                        nombre_hoja=hoja_dest,
                        fila_encabezado=fila_enc_det,
                        df=df_filtrado,
                    )
                    st.download_button(
                        label="📥 Descargar Excel Actualizado",
                        data=actualizado,
                        file_name=f"ACTUALIZADO_{archivo_base.name}",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
