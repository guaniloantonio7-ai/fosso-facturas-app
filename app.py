import json
import os
import urllib.request
import pandas as pd
import streamlit as st

from lector_comprobante import MODELOS_CANDIDATOS, extraer_datos_factura
from mapeador_excel import COLUMNAS_PRESUPUESTO, agrupar_por_semana, construir_tabla_copiar_pegar, dataframe_a_tsv_copiar

st.set_page_config(page_title="FOSSO | Insumos por Semana", page_icon="📋", layout="wide")

if "df_insumos" not in st.session_state:
    st.session_state.df_insumos = pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)


def obtener_api_key() -> str:
    try:
        if "GEMINI_API_KEY" in st.secrets and str(st.secrets["GEMINI_API_KEY"]).strip():
            return str(st.secrets["GEMINI_API_KEY"]).strip()
    except Exception:
        pass
    return os.environ.get("GEMINI_API_KEY", "").strip()


def obtener_webhook_url() -> str:
    try:
        if "WEBHOOK_SHEETS_URL" in st.secrets and str(st.secrets["WEBHOOK_SHEETS_URL"]).strip():
            return str(st.secrets["WEBHOOK_SHEETS_URL"]).strip()
    except Exception:
        pass
    return os.environ.get("WEBHOOK_SHEETS_URL", "").strip()


def enviar_a_sheets(url: str, df_filas: pd.DataFrame) -> int:
    payload = json.dumps({"items": df_filas.to_dict(orient="records")}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return int(data.get("insertados", len(df_filas)))


def leer_desde_sheets(url: str) -> pd.DataFrame:
    with urllib.request.urlopen(url, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        filas = data.get("filas", [])
        if not filas:
            return pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)
        return agrupar_por_semana(pd.DataFrame(filas))


with st.sidebar:
    st.title("📋 Insumos FOSSO")
    api_key = obtener_api_key() or st.text_input("API Key de Gemini", type="password").strip()
    webhook_url = obtener_webhook_url() or st.text_input("URL Web App Google Sheets", value="").strip()
    modelo_sel = st.selectbox("Modelo IA", options=MODELOS_CANDIDATOS, index=0)

    st.divider()
    def_fecha = st.text_input("Fecha (DD/MM/YYYY)", value="")
    def_pago = st.text_input("Método de Pago", value="CAJA CHICA")
    def_cc = st.text_input("Centro de Costo", value="Unifrutti")
    def_eerr = st.text_input("Clasificación para EERR", value="Costo de Ventas - Materia prima")
    def_rubro = st.text_input("Rubro", value="")
    def_igv = st.selectbox("Tratamiento IGV", ["Gravado (con crédito fiscal)", "Sin crédito fiscal (boleta / ticket)", "Exonerado / Inafecto"])
    def_detr = st.selectbox("Afecto a Detracción", ["No", "Sí"])


st.header("Extracción Insumo por Insumo + Sincronización Celular ↔ PC")

tab_scan, tab_pc = st.tabs(["1️⃣ Escanear Factura (Detalle Insumo por Insumo)", "2️⃣ Ver en PC y Copiar para Excel"])

with tab_scan:
    c_sem, c_img = st.columns([1, 3])
    sem_sel = c_sem.text_input("Semana (SEM) de la factura", value="49").strip()
    fotos = c_img.file_uploader("Sube fotos de la factura (toma 2 fotos si el ticket es largo)", type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True)

    if fotos and st.button("🔍 Extraer insumo por insumo", type="primary"):
        if not api_key:
            st.error("Falta la API Key de Gemini.")
        else:
            filas_nuevas = []
            for foto in fotos:
                res = extraer_datos_factura(api_key=api_key, file_bytes=foto.getvalue(), nombre_archivo=foto.name, modelo_preferido=modelo_sel)
                fecha_doc = res.get("fecha") or def_fecha
                comp_num = res.get("numero_comprobante", "")
                prov = res.get("proveedor", "")
                ref_sede = res.get("referencia_cliente_o_sede", "")
                cc_val = ref_sede if ref_sede and def_cc == "Unifrutti" else def_cc

                for it in res.get("items", []) or []:
                    cant = float(it.get("cantidad", 0) or 0)
                    pu_orig = float(it.get("precio_unitario_original", 0) or 0)
                    desc = float(it.get("descuento_total_linea", 0) or 0)
                    neto = float(it.get("subtotal_final_linea", 0) or 0)
                    if neto <= 0 and cant > 0:
                        neto = round(cant * pu_orig - desc, 2)
                    pu_neto = round(neto / cant, 4) if cant > 0 else pu_orig
                    obs = f"Dscto {desc:.2f}" if desc > 0 else ""
                    if ref_sede:
                        obs = f"{obs} | Ref. {ref_sede}".strip(" |")

                    filas_nuevas.append({
                        "SEM": sem_sel,
                        "Fecha": fecha_doc,
                        "Ítem / Descripción": it.get("descripcion", ""),
                        "Unidad de Medida": it.get("unidad", "und"),
                        "Cantidad": cant,
                        "Precio Unitario (S/)": pu_neto,
                        "Total (S/)": "",
                        "Método de Pago": def_pago,
                        "N° Factura / Comprobante": comp_num,
                        "Proveedor": prov,
                        "Centro de Costo": cc_val,
                        "Clasificación para EERR": def_eerr,
                        "Rubro": def_rubro,
                        "Tratamiento IGV": def_igv,
                        "Monto EERR sin IGV (S/)": "",
                        "Afecto a Detracción": def_detr,
                        "Concepto Detracción": "",
                        "% Detracción": "",
                        "Importe Detracción (S/)": 0.0,
                        "Neto a Pagar Proveedor (S/)": "",
                        "Observaciones": obs,
                        "Estado del registro": it.get("confianza_lectura", "OK"),
                    })

            if filas_nuevas:
                st.session_state.df_insumos = agrupar_por_semana(
                    pd.concat([st.session_state.df_insumos, pd.DataFrame(filas_nuevas)], ignore_index=True)
                )

    st.subheader("Detalle insumo por insumo (editable)")
    edit_df = st.data_editor(st.session_state.df_insumos, num_rows="dynamic", use_container_width=True, hide_index=True)
    if st.button("💾 Guardar cambios y reagrupar por SEM"):
        st.session_state.df_insumos = agrupar_por_semana(edit_df)
        st.rerun()

    if not st.session_state.df_insumos.empty and webhook_url:
        if st.button("📤 Enviar insumos a la bandeja compartida (para ver en la PC)", type="primary"):
            n_ok = enviar_a_sheets(webhook_url, st.session_state.df_insumos)
            st.success(f"Se enviaron {n_ok} insumos a la bandeja compartida.")

with tab_pc:
    if webhook_url and st.button("🔄 Actualizar desde bandeja compartida (ver lo subido desde el celular)", type="primary"):
        st.session_state.df_insumos = leer_desde_sheets(webhook_url)
        st.rerun()

    if st.session_state.df_insumos.empty:
        st.info("Aún no hay insumos cargados. Escanea una factura en la pestaña 1 o pulsa 'Actualizar desde bandeja compartida'.")
    else:
        df_ag = agrupar_por_semana(st.session_state.df_insumos)
        semanas = ["Todas las semanas"] + list(dict.fromkeys(str(x) for x in df_ag["SEM"]))
        c1, c2 = st.columns([1.5, 1])
        sem_filtro = c1.selectbox("Filtrar por SEM", semanas)
        fila_excel = c2.number_input("Fila inicial en tu Excel", min_value=1, max_value=5000, value=9)

        df_vista = df_ag if sem_filtro == "Todas las semanas" else df_ag[df_ag["SEM"].astype(str) == str(sem_filtro)]
        tabla_pegar = construir_tabla_copiar_pegar(df_vista, fila_inicial_excel=int(fila_excel), incluir_formulas=True)

        st.subheader("Tabla insumo por insumo lista para copiar y pegar")
        st.dataframe(tabla_pegar, use_container_width=True, hide_index=True)

        st.subheader("Texto separado por columnas (copiar y pegar con Ctrl+V en Excel)")
        st.code(dataframe_a_tsv_copiar(tabla_pegar, incluir_encabezados=False), language="tsv")
