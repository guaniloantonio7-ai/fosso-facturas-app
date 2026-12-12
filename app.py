import json
import os
import pandas as pd
import requests
import streamlit as st

from lector_comprobante import (
    MODELOS_CANDIDATOS,
    asignar_centro_costo_y_rubro,
    extraer_datos_factura,
)
from mapeador_excel import (
    COLUMNAS_PRESUPUESTO,
    agrupar_por_semana,
    construir_tabla_copiar_pegar,
    dataframe_a_tsv_copiar,
)

st.set_page_config(page_title="FOSSO | Insumos Logística", page_icon="📋", layout="wide")

if "df_insumos" not in st.session_state:
    st.session_state.df_insumos = pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)
if "df_ultima_factura" not in st.session_state:
    st.session_state.df_ultima_factura = pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)
if "uploader_seq" not in st.session_state:
    st.session_state.uploader_seq = 1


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


def _extraer_json_de_respuesta(texto: str) -> dict:
    limpio = (texto or "").strip()
    if not limpio:
        raise RuntimeError("Google Apps Script respondió vacío.")
    inicio = limpio.find("{")
    fin = limpio.rfind("}")
    if inicio == -1 or fin == -1:
        raise RuntimeError(
            "Google Apps Script devolvió HTML en lugar de JSON. "
            "Revisa en Apps Script: Implementar -> Administrar implementaciones -> Editar -> "
            "Quién tiene acceso: 'Cualquier usuario' -> Nueva versión."
        )
    return json.loads(limpio[inicio : fin + 1])


def enviar_a_sheets(url: str, df_filas: pd.DataFrame) -> int:
    payload = {"items": df_filas.to_dict(orient="records")}
    resp = requests.post(url, json=payload, timeout=30, allow_redirects=True)
    resp.raise_for_status()
    data = _extraer_json_de_respuesta(resp.text)
    if not data.get("ok", False):
        raise RuntimeError(data.get("error", "Error desconocido al guardar en Google Sheets."))
    return int(data.get("insertados", len(df_filas)))


def leer_desde_sheets(url: str) -> pd.DataFrame:
    resp = requests.get(url, timeout=30, allow_redirects=True)
    resp.raise_for_status()
    data = _extraer_json_de_respuesta(resp.text)
    if not data.get("ok", False):
        raise RuntimeError(data.get("error", "Error desconocido al leer Google Sheets."))
    filas = data.get("filas", [])
    if not filas:
        return pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)
    return agrupar_por_semana(pd.DataFrame(filas))


with st.sidebar:
    st.title("📋 Insumos Logística")
    api_key = obtener_api_key() or st.text_input("API Key de Gemini", type="password").strip()
    webhook_url = obtener_webhook_url() or st.text_input("URL Web App Google Sheets", value="").strip()
    modelo_sel = st.selectbox("Modelo IA", options=MODELOS_CANDIDATOS, index=0)

    st.divider()
    def_fecha = st.text_input("Fecha por defecto (DD/MM/YYYY)", value="")
    def_pago = st.text_input("Método de Pago", value="CAJA CHICA")
    def_eerr = st.text_input("Clasificación para EERR", value="Costo de Ventas - Materia prima")
    def_igv = st.selectbox(
        "Tratamiento IGV por defecto",
        ["Gravado (con crédito fiscal)", "EXONERADO", "Sin crédito fiscal (boleta / ticket)"],
    )
    def_detr = st.selectbox("Afecto a Detracción", ["No", "Sí"])


st.header("CONTROL DE GASTOS MENSUALES — INSUMOS LOGÍSTICA")

tab_scan, tab_pc = st.tabs(["1️⃣ Escanear 1 Factura", "2️⃣ Ver en PC y Copiar para Excel"])

with tab_scan:
    c_sem, c_fundo, c_btn = st.columns([1.2, 2.0, 1.3])
    sem_manual = c_sem.text_input("SEMANA (manual) *", value="49").strip()
    fundo_manual = c_fundo.text_input("FUNDO (manual) *", value="").strip()
    with c_btn:
        st.write("")
        if st.button("🆕 Nueva factura (liberar espacio)", use_container_width=True):
            st.session_state.df_ultima_factura = pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)
            st.session_state.uploader_seq += 1
            st.rerun()

    foto = st.file_uploader(
        "Sube la foto de la factura (una factura a la vez)",
        type=["jpg", "jpeg", "png", "webp"],
        accept_multiple_files=False,
        key=f"uploader_{st.session_state.uploader_seq}",
    )

    if foto and st.button("🔍 Extraer factura", type="primary"):
        if not api_key:
            st.error("Falta la API Key de Gemini.")
        elif not sem_manual:
            st.warning("Coloca la SEMANA de manera manual.")
        elif not fundo_manual:
            st.warning("Coloca el FUNDO de manera manual.")
        else:
            res = extraer_datos_factura(
                api_key=api_key,
                file_bytes=foto.getvalue(),
                nombre_archivo=foto.name,
                modelo_preferido=modelo_sel,
            )
            fecha_doc = res.get("fecha") or def_fecha
            comp_num = res.get("numero_comprobante", "")
            prov = res.get("proveedor", "")

            filas_factura = []
            for it in res.get("items", []) or []:
                desc_item = it.get("descripcion", "")
                cant = float(it.get("cantidad", 0) or 0)
                pu_orig = float(it.get("precio_unitario_original", 0) or 0)
                desc = float(it.get("descuento_total_linea", 0) or 0)
                neto = float(it.get("subtotal_final_linea", 0) or 0)
                if neto <= 0 and cant > 0:
                    neto = round(cant * pu_orig - desc, 2)
                pu_neto = round(neto / cant, 4) if cant > 0 else pu_orig
                total_calc = round(cant * pu_neto, 2)

                es_exo = bool(it.get("es_exonerado_igv"))
                tratamiento_item = "EXONERADO" if es_exo else def_igv
                sin_igv_calc = (
                    total_calc
                    if tratamiento_item in ("EXONERADO", "Sin crédito fiscal (boleta / ticket)")
                    else round(total_calc / 1.18, 2)
                )
                obs_descuento = f"Dscto {desc:.2f}" if desc > 0 else ""
                cc_auto, rubro_auto = asignar_centro_costo_y_rubro(
                    fundo_manual, desc_item, it.get("rubro_asignado", "")
                )

                filas_factura.append(
                    {
                        "SEMANA": sem_manual,
                        "Fecha": fecha_doc,
                        "Ítem / Descripción": desc_item,
                        "Unidad de Medida": it.get("unidad", "und"),
                        "Cantidad": cant,
                        "Precio Unitario (S/)": pu_neto,
                        "Total (S/)": total_calc,
                        "Método de Pago": def_pago,
                        "N° Factura / Comprobante": comp_num,
                        "Proveedor": prov,
                        "Centro de Costo": cc_auto,
                        "Clasificación para EERR": def_eerr,
                        "Rubro": rubro_auto,
                        "Tratamiento IGV": tratamiento_item,
                        "Monto EERR sin IGV (S/)": sin_igv_calc,
                        "Afecto a Detracción": def_detr,
                        "Concepto Detracción": "",
                        "% Detracción": "",
                        "Importe Detracción (S/)": 0.0,
                        "Neto a Pagar Proveedor (S/)": total_calc,
                        "Observaciones": obs_descuento,
                        "Estado del registro": it.get("confianza_lectura", "OK"),
                    }
                )

            df_fac = pd.DataFrame(filas_factura, columns=COLUMNAS_PRESUPUESTO)
            st.session_state.df_ultima_factura = df_fac
            st.session_state.df_insumos = agrupar_por_semana(
                pd.concat([st.session_state.df_insumos, df_fac], ignore_index=True)
            )
            st.session_state.uploader_seq += 1
            st.rerun()

    if not st.session_state.df_ultima_factura.empty:
        st.subheader("Detalle de la factura escaneada (insumo por insumo)")
        edit_fac = st.data_editor(
            st.session_state.df_ultima_factura,
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
        )
        col_a, col_b = st.columns(2)
        if col_a.button("💾 Guardar cambios de esta factura", type="primary"):
            st.session_state.df_ultima_factura = edit_fac
            comps = set(edit_fac["N° Factura / Comprobante"].dropna().astype(str))
            base_sin_comp = st.session_state.df_insumos[
                ~st.session_state.df_insumos["N° Factura / Comprobante"].astype(str).isin(comps)
            ]
            st.session_state.df_insumos = agrupar_por_semana(
                pd.concat([base_sin_comp, edit_fac], ignore_index=True)
            )
            st.success("Factura actualizada y agrupada en su semana.")

        if webhook_url and col_b.button("📤 Enviar esta factura a la bandeja compartida"):
            try:
                n_ok = enviar_a_sheets(webhook_url, edit_fac)
                st.success(f"Se enviaron {n_ok} insumos a la bandeja compartida.")
            except Exception as exc:
                st.error(f"No se pudo enviar a Google Sheets: {exc}")

with tab_pc:
    if webhook_url and st.button("🔄 Actualizar desde bandeja compartida (ver lo subido desde el celular)", type="primary"):
        try:
            st.session_state.df_insumos = leer_desde_sheets(webhook_url)
            st.rerun()
        except Exception as exc:
            st.error(f"No se pudo leer desde Google Sheets: {exc}")

    if st.session_state.df_insumos.empty:
        st.info("Aún no hay insumos cargados. Escanea una factura o pulsa 'Actualizar desde bandeja compartida'.")
    else:
        df_ag = agrupar_por_semana(st.session_state.df_insumos)
        semanas = ["Todas las semanas (agrupadas)"] + list(
            dict.fromkeys(str(x) for x in df_ag["SEMANA"])
        )
        c1, c2 = st.columns([1.5, 1])
        sem_filtro = c1.selectbox("Filtrar por SEMANA", semanas)
        fila_excel = c2.number_input("Fila inicial donde pegarás en Excel", min_value=1, max_value=5000, value=9)

        df_vista = (
            df_ag
            if sem_filtro == "Todas las semanas (agrupadas)"
            else df_ag[df_ag["SEMANA"].astype(str) == str(sem_filtro)]
        )
        tabla_pegar = construir_tabla_copiar_pegar(
            df_vista, fila_inicial_excel=int(fila_excel), incluir_formulas=True
        )

        st.subheader("Tabla insumo por insumo (agrupada por semana)")
        st.dataframe(tabla_pegar, use_container_width=True, hide_index=True)

        st.subheader("Texto separado por columnas (copiar y pegar con Ctrl+V en Excel)")
        st.code(dataframe_a_tsv_copiar(tabla_pegar, incluir_encabezados=False), language="tsv")
