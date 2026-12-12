import io
import json
import re
from PIL import Image, ImageEnhance, ImageOps
from google import genai
from google.genai import types

MODELOS_CANDIDATOS = [
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
]

PROMPT_EXTRACCION = """
Eres un auditor contable y logístico experto en comprobantes de pago peruanos (Facturas Electrónicas, Boletas de Venta, Tickets de supermercado como Makro, Metro, Plaza Vea, distribuidoras y mercados).

Analiza la imagen con máxima precisión y extrae TODOS los datos en formato JSON válido, sin texto adicional ni bloques markdown.

REGLAS ESTRICTAS DE EXTRACCIÓN:
1. Datos del comprobante:
   - tipo_comprobante: "FACTURA", "BOLETA", "TICKET" u "OTRO".
   - numero_comprobante: Serie y correlativo exacto (ej. "F001-0012458", "B002-000451"). Si no es legible, pon "SIN_NUMERO".
   - fecha: Formato "YYYY-MM-DD" si es visible, sino "".
   - proveedor: Nombre comercial o razón social (ej. "MAKRO SUPERMAYORISTA S.A.").
   - total_comprobante: Monto total final pagado según el pie del documento (número decimal).

2. Ítems (productos/servicios):
   - Extrae cada línea de producto individualmente.
   - descripcion: Nombre claro y limpio del producto tal como figura en el comprobante.
   - cantidad: Cantidad numérica (si es peso en kg o unidades, pon el número exacto, ej. 2.5 o 10).
   - unidad: Unidad de medida si figura ("UND", "KG", "CJA", "BOL", "LT", etc., o "UND" por defecto).
   - precio_unitario_original: Precio unitario ANTES de descuentos.
   - descuento_total_linea: Monto total descontado en esa línea (en positivo, ej. si dice "- 5.00" o "DSCTO 5.00", pon 5.00; si no hay descuento, pon 0.0).
   - subtotal_final_linea: Importe neto final de esa línea DESPUÉS de aplicar el descuento (cantidad * precio_unitario_original - descuento_total_linea).
   - confianza_lectura: "ALTA" si los números son 100% nítidos, "REVISAR" si hay arrugas, reflejos, cortes o tinta tenue.

3. Regla especial para tickets con descuentos debajo del producto (como Makro):
   - Si debajo de un producto aparece una línea de descuento o promoción asociada a ese ítem, NO lo crees como un ítem separado; réstalo en `descuento_total_linea` de ese producto y ajusta `subtotal_final_linea`.

Devuelve EXACTAMENTE esta estructura JSON:
{
  "tipo_comprobante": "FACTURA",
  "numero_comprobante": "F001-000001",
  "fecha": "2026-12-12",
  "proveedor": "PROVEEDOR SAC",
  "total_comprobante": 100.00,
  "observaciones_ia": "",
  "items": [
    {
      "descripcion": "ACEITE VEGETAL X 5L",
      "cantidad": 2.0,
      "unidad": "UND",
      "precio_unitario_original": 52.00,
      "descuento_total_linea": 4.00,
      "subtotal_final_linea": 100.00,
      "confianza_lectura": "ALTA"
    }
  ]
}
"""


def optimizar_imagen(file_bytes: bytes) -> Image.Image:
    """Corrige orientación EXIF, escala a alta resolución sin perder detalle y mejora nitidez/contraste."""
    img = Image.open(io.BytesIO(file_bytes))
    img = ImageOps.exif_transpose(img)

    if img.mode != "RGB":
        img = img.convert("RGB")

    max_lado = 2400
    w, h = img.size
    if max(w, h) > max_lado:
        ratio = max_lado / float(max(w, h))
        img = img.resize((int(w * ratio), int(h * ratio)), Image.Resampling.LANCZOS)

    img = ImageEnhance.Contrast(img).enhance(1.18)
    img = ImageEnhance.Sharpness(img).enhance(1.25)
    return img


def _parsear_json_seguro(texto: str) -> dict:
    limpio = (texto or "").strip()
    if limpio.startswith("```"):
        limpio = re.sub(r"^```(?:json)?\s*", "", limpio, flags=re.IGNORECASE)
        limpio = re.sub(r"\s*```$", "", limpio)
    try:
        return json.loads(limpio)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", limpio, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def extraer_datos_factura(
    api_key: str,
    file_bytes: bytes,
    nombre_archivo: str,
    modelo_preferido: str = "gemini-3.5-flash-lite",
) -> dict:
    """Envía la imagen optimizada al modelo multimodal con respaldo automático y valida consistencia."""
    client = genai.Client(api_key=api_key)
    img = optimizar_imagen(file_bytes)

    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=95)
    img_bytes_opt = buffer.getvalue()

    orden_modelos = [modelo_preferido] + [m for m in MODELOS_CANDIDATOS if m != modelo_preferido]
    ultimo_error = None
    data = None
    modelo_usado = modelo_preferido

    for modelo_actual in orden_modelos:
        try:
            response = client.models.generate_content(
                model=modelo_actual,
                contents=[
                    types.Part.from_bytes(data=img_bytes_opt, mime_type="image/jpeg"),
                    PROMPT_EXTRACCION,
                ],
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    response_mime_type="application/json",
                ),
            )
            data = _parsear_json_seguro(response.text)
            modelo_usado = modelo_actual
            break
        except Exception as exc:
            ultimo_error = exc
            msg = str(exc)
            if any(code in msg for code in ("404", "429", "503", "UNAVAILABLE", "NOT_FOUND")):
                continue
            raise

    if data is None:
        raise RuntimeError(f"No se pudo completar la lectura tras probar modelos. Último error: {ultimo_error}")

    data["archivo_origen"] = nombre_archivo
    data["modelo_usado"] = modelo_usado

    items = data.get("items", []) or []
    suma_items = round(sum(float(i.get("subtotal_final_linea", 0) or 0) for i in items), 2)
    total_doc = round(float(data.get("total_comprobante", 0) or 0), 2)
    diferencia = round(total_doc - suma_items, 2)

    data["suma_calculada_items"] = suma_items
    data["diferencia_total"] = diferencia
    data["cuadra_exacto"] = abs(diferencia) <= 0.15

    return data
