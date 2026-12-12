import io
import re
import unicodedata
import pandas as pd

COLUMNAS_PRESUPUESTO = [
    "SEMANA",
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
    if "EXONER" in trat or "SIN CREDITO" in trat or "INAFECT" in trat:
        return f"=G{fila}"
    return f"=G{fila}/1,18"


def _formula_neto_pagar(fila: int) -> str:
    return f"=G{fila}-S{fila}"


def _clave_orden_semana(valor_sem) -> tuple:
    txt = str(valor_sem or "").strip()
    m = re.search(r"\d+", txt)
    if m:
        return (0, int(m.group(0)), txt)
    return (1, 999999, txt)


def agrupar_por_semana(df: pd.DataFrame) -> pd.DataFrame:
    """Agrupa por SEMANA (ej. 49 antes de 50) manteniendo el orden dentro de cada semana."""
    if df.empty:
        return pd.DataFrame(columns=COLUMNAS_PRESUPUESTO)

    out = df.copy()
    if "SEMANA" not in out.columns and "SEM" in out.columns:
        out["SEMANA"] = out["SEM"]

    for col in COLUMNAS_PRESUPUESTO:
        if col not in out.columns:
            out[col] = ""

    out["Cantidad"] = pd.to_numeric(out["Cantidad"], errors="coerce").fillna(0.0)
    out["Precio Unitario (S/)"] = pd.to_numeric(out["Precio Unitario (S/)"], errors="coerce").fillna(0.0)
    out["Importe Detracción (S/)"] = pd.to_numeric(
        out["Importe Detracción (S/)"], errors="coerce"
    ).fillna(0.0)

    out["_sem_key"] = out["SEMANA"].apply(_clave_orden_semana)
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
                if any(k in normalizar_texto(trat_igv) for k in ("EXONER", "SIN CREDITO", "INAFECT"))
                else round(neto_linea / 1.18, 2)
            )
            val_neto = round(neto_linea - detr, 2)

        filas.append(
            {
                "SEMANA": str(row["SEMANA"]),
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


def dataframe_a_tsv_copiar(df_tabla: pd.DataFrame, incluir_encabezados: bool = False) -> str:
    if df_tabla.empty:
        return ""
    buf = io.StringIO()
    df_tabla.to_csv(buf, sep="\t", index=False, header=incluir_encabezados)
    return buf.getvalue()
