import io
import re
import unicodedata
import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side


def normalizar_texto(texto: str) -> str:
    if texto is None:
        return ""
    texto = str(texto).strip().upper()
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", texto)


def consolidar_items(df: pd.DataFrame, agrupar_repetidos: bool = True) -> pd.DataFrame:
    """Limpia cálculos y opcionalmente agrupa productos idénticos dentro de la misma carga."""
    if df.empty:
        return df

    df = df.copy()
    for col in ["Cantidad", "P. Unit. Orig.", "Descuento", "Total Final"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    # Recalcular Total Final si Cantidad o P. Unit. fueron editados manualmente
    calculado = (df["Cantidad"] * df["P. Unit. Orig."] - df["Descuento"]).round(2)
    df["Total Final"] = calculado

    if not agrupar_repetidos:
        return df

    df["_clave"] = df["Producto / Descripción"].apply(normalizar_texto)
    filas_consolidadas = []

    for clave, grupo in df.groupby("_clave", sort=False):
        if not clave:
            continue
        cant_total = round(grupo["Cantidad"].sum(), 3)
        desc_total = round(grupo["Descuento"].sum(), 2)
        total_final = round(grupo["Total Final"].sum(), 2)
        p_unit_prom = round((total_final + desc_total) / cant_total, 4) if cant_total > 0 else 0.0

        comprobantes = ", ".join(
            dict.fromkeys(str(x).strip() for x in grupo["N° Comprobante"] if str(x).strip())
        )
        proveedores = ", ".join(
            dict.fromkeys(str(x).strip() for x in grupo["Proveedor"] if str(x).strip())
        )
        obs = ", ".join(
            dict.fromkeys(str(x).strip() for x in grupo["Observación / Rubro"] if str(x).strip())
        )

        filas_consolidadas.append(
            {
                "N° Comprobante": comprobantes,
                "Fecha": grupo["Fecha"].iloc[0],
                "Proveedor": proveedores,
                "Producto / Descripción": grupo["Producto / Descripción"].iloc[0],
                "Unidad": grupo["Unidad"].iloc[0],
                "Cantidad": cant_total,
                "P. Unit. Orig.": p_unit_prom,
                "Descuento": desc_total,
                "Total Final": total_final,
                "Observación / Rubro": obs,
                "Estado": "REVISAR" if "REVISAR" in grupo["Estado"].values else "OK",
            }
        )

    return pd.DataFrame(filas_consolidadas)


def generar_excel_descargable(df: pd.DataFrame, operacion: str, semana: str) -> bytes:
    """Crea un archivo Excel profesional con formato corporativo y resumen por comprobante."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"{semana}"[:31]

    # Estilos
    fill_header = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
    font_header = Font(color="FFFFFF", bold=True, size=11)
    thin = Side(border_style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws["A1"] = f"REPORTE DE COMPROBANTES - {operacion.upper()} ({semana})"
    ws["A1"].font = Font(bold=True, size=13, color="1B365D")

    columnas = [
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
    ]

    fila_inicio = 3
    for col_idx, col_name in enumerate(columnas, start=1):
        cell = ws.cell(row=fila_inicio, column=col_idx, value=col_name)
        cell.fill = fill_header
        cell.font = font_header
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for r_idx, row in df.iterrows():
        excel_row = fila_inicio + 1 + r_idx
        for c_idx, col_name in enumerate(columnas, start=1):
            val = row.get(col_name, "")
            cell = ws.cell(row=excel_row, column=c_idx, value=val)
            cell.border = border
            if col_name in ["Cantidad", "P. Unit. Orig.", "Descuento", "Total Final"]:
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right")

    # Fila de Totales
    fila_total = fila_inicio + 1 + len(df)
    ws.cell(row=fila_total, column=4, value="TOTAL GENERAL").font = Font(bold=True)
    for col_idx, letter in [(6, "F"), (8, "H"), (9, "I")]:
        c = ws.cell(
            row=fila_total,
            column=col_idx,
            value=f"=SUM({letter}{fila_inicio+1}:{letter}{fila_total-1})",
        )
        c.font = Font(bold=True)
        c.number_format = "#,##0.00"

    # Ajuste de ancho de columnas
    anchos = [18, 13, 24, 38, 10, 12, 15, 14, 15, 25]
    for i, ancho in enumerate(anchos, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = ancho

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def listar_hojas_excel(file_bytes: bytes) -> list[str]:
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True)
    return wb.sheetnames


def detectar_columnas_hoja(file_bytes: bytes, nombre_hoja: str) -> tuple[int, dict]:
    """Busca automáticamente en las primeras 25 filas dónde están los encabezados de un Excel variable."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    ws = wb[nombre_hoja]

    sinonimos = {
        "descripcion": ["DESCRIPCION", "PRODUCTO", "ITEM", "INSUMO", "MATERIAL", "ARTICULO", "CONCEPTO"],
        "cantidad": ["CANT", "CANTIDAD", "UNIDADES", "QTY"],
        "precio_unit": ["P. UNIT", "PRECIO UNIT", "PU", "PRECIO", "VALOR UNIT", "COSTO UNIT"],
        "descuento": ["DESCUENTO", "DSCTO", "DCTO"],
        "total": ["TOTAL", "IMPORTE", "SUBTOTAL", "MONTO", "VALOR TOTAL"],
        "observacion": ["OBSERVACION", "OBS", "FACTURA", "COMPROBANTE", "DOCUMENTO", "REFERENCIA", "N° DOC"],
        "unidad": ["UNIDAD", "UND", "U.M", "UM", "MEDIDA"],
    }

    mejor_fila = 1
    mejor_mapeo = {}

    for r in range(1, min(26, ws.max_row + 1)):
        mapeo_actual = {}
        for c in range(1, min(30, ws.max_column + 1)):
            val = normalizar_texto(ws.cell(row=r, column=c).value)
            if not val:
                continue
            for campo, palabras in sinonimos.items():
                if campo not in mapeo_actual and any(p == val or p in val for p in palabras):
                    mapeo_actual[campo] = c
        if len(mapeo_actual) > len(mejor_mapeo):
            mejor_mapeo = mapeo_actual
            mejor_fila = r

    return mejor_fila, mejor_mapeo


def inyectar_en_plantilla_variable(
    plantilla_bytes: bytes,
    nombre_hoja: str,
    fila_encabezado: int,
    mapeo_columnas: dict,
    df: pd.DataFrame,
    modo: str = "anexar_al_final",
) -> bytes:
    """
    Escribe los registros en cualquier Excel respetando las columnas mapeadas.
    - modo='anexar_al_final': busca la última fila vacía debajo de la tabla y agrega los ítems.
    - modo='actualizar_por_nombre': busca el producto en la columna descripción y actualiza cantidad/precio/obs.
    """
    wb = openpyxl.load_workbook(io.BytesIO(plantilla_bytes))
    ws = wb[nombre_hoja]

    col_desc = mapeo_columnas.get("descripcion")
    col_cant = mapeo_columnas.get("cantidad")
    col_pu = mapeo_columnas.get("precio_unit")
    col_desc_monto = mapeo_columnas.get("descuento")
    col_tot = mapeo_columnas.get("total")
    col_obs = mapeo_columnas.get("observacion")
    col_und = mapeo_columnas.get("unidad")

    # Índice de productos existentes si se elige actualizar por coincidencia
    indice_existentes = {}
    if col_desc:
        for r in range(fila_encabezado + 1, ws.max_row + 1):
            nombre_celda = normalizar_texto(ws.cell(row=r, column=col_desc).value)
            if nombre_celda and "TOTAL" not in nombre_celda:
                indice_existentes[nombre_celda] = r

    # Determinar fila libre al final de los datos
    ultima_fila_con_datos = fila_encabezado
    col_ref = col_desc or col_tot or 1
    for r in range(fila_encabezado + 1, ws.max_row + 1):
        val = ws.cell(row=r, column=col_ref).value
        if val is not None and "TOTAL" not in normalizar_texto(val):
            ultima_fila_con_datos = r

    fila_escritura = ultima_fila_con_datos + 1

    for _, row in df.iterrows():
        clave_prod = normalizar_texto(row["Producto / Descripción"])
        target_row = None

        if modo == "actualizar_por_nombre" and clave_prod in indice_existentes:
            target_row = indice_existentes[clave_prod]
        else:
            target_row = fila_escritura
            fila_escritura += 1

        if col_desc:
            ws.cell(row=target_row, column=col_desc, value=row["Producto / Descripción"])
        if col_und:
            ws.cell(row=target_row, column=col_und, value=row["Unidad"])
        if col_cant:
            ws.cell(row=target_row, column=col_cant, value=float(row["Cantidad"]))
        if col_pu:
            ws.cell(row=target_row, column=col_pu, value=float(row["P. Unit. Orig."]))
        if col_desc_monto:
            ws.cell(row=target_row, column=col_desc_monto, value=float(row["Descuento"]))
        if col_tot:
            ws.cell(row=target_row, column=col_tot, value=float(row["Total Final"]))
        if col_obs:
            prev_obs = ws.cell(row=target_row, column=col_obs).value
            nueva_obs = f"{row['N° Comprobante']} {row['Observación / Rubro']}".strip()
            if prev_obs and str(prev_obs).strip() and modo == "actualizar_por_nombre":
                ws.cell(row=target_row, column=col_obs, value=f"{prev_obs} | {nueva_obs}")
            else:
                ws.cell(row=target_row, column=col_obs, value=nueva_obs)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
