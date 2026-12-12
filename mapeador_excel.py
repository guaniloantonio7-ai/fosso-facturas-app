import io
import re
import unicodedata
import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

COLUMNAS_PRESUPUESTO = [
    "SEM",
    "Fecha",
    "Ítem / Descripción",
    "Unidad de Medida",
    "Cantidad",
    "Precio Unitario (S/)",
    "Total (S/)",
    "Método de Pago",
    "N° Factura / Comprobante",
    "Proveedor",
    "Centro de Costo",
    "Clasificación para EERR",
    "Rubro",
    "Tratamiento IGV",
    "Monto EERR sin IGV (S/)",
    "Afecto a Detracción",
    "Concepto Detracción",
    "% Detracción",
    "Importe Detracción (S/)",
    "Neto a Pagar Proveedor (S/)",
    "Observaciones",
    "Estado del registro",
]


def normalizar_texto(texto: str) -> str:
    if texto is None:
        return ""
    texto = str(texto).strip().upper()
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", texto)


def _formula_total(fila: int) -> str:
    return f"=E{fila}*F{fila}"


def _formula_sin_igv(fila: int, tratamiento_igv: str) -> str:
    trat = normalizar_texto(tratamiento_igv)
    if "SIN CREDITO" in trat or "INAFECT" in trat or "EXONER" in trat:
        return f"=G{fila}"
    return f"=G{fila}/1.18"


def _formula_neto_pagar(fila: int) -> str:
    return f"=G{fila}-S{fila}"


def _clave_orden_semana(valor_sem) -> tuple:
    txt = str(valor_sem or "").strip()
    m = re.search(r"\d+", txt)
    if m:
        return (0, int(m.group(0)), txt)
    return (1, 999999, txt)


def agrupar_por_semana(df: pd.DataFrame) -> pd.DataFrame:
    """
    Agrupa y ordena las filas por SEM manteniendo el orden de llegada (debajo de lo anterior)
    dentro de cada semana.
    """
    if df.empty:
        return pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)

    out = df.copy()
    for col in COLUMNAS_PRESUPUESTO:
        if col not in out.columns:
            out[col] = ""

    out["Cantidad"] = pd.to_numeric(out["Cantidad"], errors="coerce").fillna(0.0)
    out["Precio Unitario (S/)"] = pd.to_numeric(out["Precio Unitario (S/)"], errors="coerce").fillna(0.0)
    out["Importe Detracción (S/)"] = pd.to_numeric(
        out["Importe Detracción (S/)"], errors="coerce"
    ).fillna(0.0)

    out["_sem_key"] = out["SEM"].apply(_clave_orden_semana)
    out["_orden_llegada"] = range(len(out))
    out = out.sort_values(by=["_sem_key", "_orden_llegada"], kind="mergesort").drop(
        columns=["_sem_key", "_orden_llegada"]
    )
    return out[COLUMNAS_PRESUPUESTO].reset_index(drop=True)


def construir_tabla_copiar_pegar(
    df: pd.DataFrame,
    fila_inicial_excel: int = 9,
    incluir_formulas: bool = True,
) -> pd.DataFrame:
    """
    Genera la tabla lista para copiar y pegar en Excel, con numeración de fila exacta
    para que las fórmulas (=E9*F9, =G9/1.18, =G9-S9) apunten a cada fila.
    """
    df_sem = agrupar_por_semana(df)
    if df_sem.empty:
        return pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)

    filas = []
    for idx, (_, row) in enumerate(df_sem.iterrows()):
        r = fila_inicial_excel + idx
        trat_igv = str(row["Tratamiento IGV"] or "Gravado (con crédito fiscal)")
        cant = round(float(row["Cantidad"] or 0.0), 2)
        pu = round(float(row["Precio Unitario (S/)"] or 0.0), 4)
        detr = round(float(row["Importe Detracción (S/)"] or 0.0), 2)

        if incluir_formulas:
            val_total = _formula_total(r)
            val_sin_igv = _formula_sin_igv(r, trat_igv)
            val_neto = _formula_neto_pagar(r)
        else:
            neto_linea = round(cant * pu, 2)
            val_total = neto_linea
            val_sin_igv = (
                neto_linea
                if any(k in normalizar_texto(trat_igv) for k in ("SIN CREDITO", "INAFECT", "EXONER"))
                else round(neto_linea / 1.18, 2)
            )
            val_neto = round(neto_linea - detr, 2)

        filas.append(
            {
                "SEM": str(row["SEM"]),
                "Fecha": row["Fecha"],
                "Ítem / Descripción": row["Ítem / Descripción"],
                "Unidad de Medida": row["Unidad de Medida"],
                "Cantidad": cant,
                "Precio Unitario (S/)": pu,
                "Total (S/)": val_total,
                "Método de Pago": row["Método de Pago"],
                "N° Factura / Comprobante": row["N° Factura / Comprobante"],
                "Proveedor": row["Proveedor"],
                "Centro de Costo": row["Centro de Costo"],
                "Clasificación para EERR": row["Clasificación para EERR"],
                "Rubro": row["Rubro"],
                "Tratamiento IGV": trat_igv,
                "Monto EERR sin IGV (S/)": val_sin_igv,
                "Afecto a Detracción": row["Afecto a Detracción"] or "No",
                "Concepto Detracción": row["Concepto Detracción"],
                "% Detracción": row["% Detracción"],
                "Importe Detracción (S/)": detr,
                "Neto a Pagar Proveedor (S/)": val_neto,
                "Observaciones": row["Observaciones"],
                "Estado del registro": row["Estado del registro"] or "OK",
            }
        )

    return pd.DataFrame(filas, columns=COLUMNAS_PRESUPUESTO)


def generar_excel_presupuesto_descargable(
    df: pd.DataFrame,
    fila_inicial_excel: int = 9,
) -> bytes:
    """Genera un .xlsx agrupado por semana con la estructura de PRESUPUESTO_LOGISTICA y sus fórmulas."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "GASTOS"

    fill_header = PatternFill(start_color="145A32", end_color="145A32", fill_type="solid")
    font_header = Font(color="FFFFFF", bold=True, size=10)
    thin = Side(border_style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws["A1"] = "CONTROL DE GASTOS MENSUALES — INSUMOS"
    ws["A1"].font = Font(bold=True, size=13, color="145A32")

    fila_enc = fila_inicial_excel - 1
    for c_idx, col_name in enumerate(COLUMNAS_PRESUPUESTO, start=1):
        cell = ws.cell(row=fila_enc, column=c_idx, value=col_name)
        cell.fill = fill_header
        cell.font = font_header
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border

    df_clean = agrupar_por_semana(df)

    for idx, (_, row) in enumerate(df_clean.iterrows()):
        r = fila_inicial_excel + idx
        cant = float(row["Cantidad"] or 0.0)
        pu = float(row["Precio Unitario (S/)"] or 0.0)
        detr = float(row["Importe Detracción (S/)"] or 0.0)
        trat_igv = str(row["Tratamiento IGV"] or "Gravado (con crédito fiscal)")

        valores = {
            1: row["SEM"],
            2: row["Fecha"],
            3: row["Ítem / Descripción"],
            4: row["Unidad de Medida"],
            5: cant,
            6: pu,
            7: _formula_total(r),
            8: row["Método de Pago"],
            9: row["N° Factura / Comprobante"],
            10: row["Proveedor"],
            11: row["Centro de Costo"],
            12: row["Clasificación para EERR"],
            13: row["Rubro"],
            14: trat_igv,
            15: _formula_sin_igv(r, trat_igv),
            16: row["Afecto a Detracción"] or "No",
            17: row["Concepto Detracción"],
            18: row["% Detracción"],
            19: detr,
            20: _formula_neto_pagar(r),
            21: row["Observaciones"],
            22: row["Estado del registro"] or "OK",
        }

        for c_idx, val in valores.items():
            cell = ws.cell(row=r, column=c_idx, value=val)
            cell.border = border
            if c_idx in (5, 6, 7, 15, 19, 20):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right")

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def listar_hojas_excel(file_bytes: bytes) -> list[str]:
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True)
    return wb.sheetnames


def detectar_fila_encabezado(file_bytes: bytes, nombre_hoja: str) -> int:
    """Detecta automáticamente la fila de encabezados (por defecto fila 8 en PRESUPUESTO_LOGISTICA)."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb[nombre_hoja]

    claves = {"ITEM / DESCRIPCION", "PRECIO UNITARIO (S/)", "METODO DE PAGO", "N° FACTURA / COMPROBANTE"}
    mejor_fila = 8
    mejor_puntaje = -1

    for r in range(1, min(20, ws.max_row + 1)):
        puntaje = 0
        for c in range(1, min(25, ws.max_column + 1)):
            val = normalizar_texto(ws.cell(row=r, column=c).value)
            if any(k in val for k in claves) or val in {"SEM", "FECHA", "CANTIDAD", "PROVEEDOR", "RUBRO"}:
                puntaje += 1
        if puntaje > mejor_puntaje:
            mejor_puntaje = puntaje
            mejor_fila = r

    return mejor_fila


def inyectar_en_presupuesto_excel(
    plantilla_bytes: bytes,
    nombre_hoja: str,
    fila_encabezado: int,
    df: pd.DataFrame,
) -> bytes:
    """
    Inserta las filas agrupadas por semana a partir de la primera fila vacía debajo de los encabezados,
    respetando las 22 columnas y escribiendo fórmulas reales (=E*F, =G/1.18, =G-S).
    """
    wb = openpyxl.load_workbook(io.BytesIO(plantilla_bytes))
    ws = wb[nombre_hoja]

    ultima_fila = fila_encabezado
    for r in range(fila_encabezado + 1, ws.max_row + 1):
        tiene_dato = any(
            ws.cell(row=r, column=c).value is not None and str(ws.cell(row=r, column=c).value).strip() != ""
            for c in (2, 3, 9, 20)
        )
        if tiene_dato:
            ultima_fila = r

    fila_actual = ultima_fila + 1
    df_clean = agrupar_por_semana(df)

    for _, row in df_clean.iterrows():
        r = fila_actual
        fila_actual += 1

        cant = float(row["Cantidad"] or 0.0)
        pu = float(row["Precio Unitario (S/)"] or 0.0)
        detr = float(row["Importe Detracción (S/)"] or 0.0)
        trat_igv = str(row["Tratamiento IGV"] or "Gravado (con crédito fiscal)")

        ws.cell(row=r, column=1, value=row["SEM"])
        ws.cell(row=r, column=2, value=row["Fecha"])
        ws.cell(row=r, column=3, value=row["Ítem / Descripción"])
        ws.cell(row=r, column=4, value=row["Unidad de Medida"])
        ws.cell(row=r, column=5, value=cant)
        ws.cell(row=r, column=6, value=pu)
        ws.cell(row=r, column=7, value=_formula_total(r))
        ws.cell(row=r, column=8, value=row["Método de Pago"])
        ws.cell(row=r, column=9, value=row["N° Factura / Comprobante"])
        ws.cell(row=r, column=10, value=row["Proveedor"])
        ws.cell(row=r, column=11, value=row["Centro de Costo"])
        ws.cell(row=r, column=12, value=row["Clasificación para EERR"])
        ws.cell(row=r, column=13, value=row["Rubro"])
        ws.cell(row=r, column=14, value=trat_igv)
        ws.cell(row=r, column=15, value=_formula_sin_igv(r, trat_igv))
        ws.cell(row=r, column=16, value=row["Afecto a Detracción"] or "No")
        ws.cell(row=r, column=17, value=row["Concepto Detracción"])
        ws.cell(row=r, column=18, value=row["% Detracción"])
        ws.cell(row=r, column=19, value=detr)
        ws.cell(row=r, column=20, value=_formula_neto_pagar(r))
        ws.cell(row=r, column=21, value=row["Observaciones"])
        ws.cell(row=r, column=22, value=row["Estado del registro"] or "OK")

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
