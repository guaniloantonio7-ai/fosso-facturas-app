import io
import json
import re
import unicodedata
from PIL import Image, ImageEnhance, ImageOps
from google import genai
from google.genai import types

MODELOS_CANDIDATOS = [
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
]

PALABRAS_EXONERADO = [
    "PESCADO", "PEZ", "MERLUZA", "BONITO", "JUREL", "CABALLA", "TILAPIA", "TRUCHA", "ATUN FRESCO",
    "CAMARON", "LANGOSTINO", "CANGREJO", "CONCHA", "CHORO", "PULPO", "CALAMAR", "POTA", "MARISCO",
    "LECHE CRUDA",
    "PAPA", "PAPAS", "CAMOTE", "YUCA", "OLLUCO", "MASHUA", "OCA",
    "TOMATE", "CEBOLLA", "AJO", "AJOS", "PORO", "PUERRO", "COL", "COLIFLOR", "BROCOLI",
    "LECHUGA", "ESCAROLA", "ZANAHORIA", "NABO", "RABANO", "PEPINO", "ARVEJA", "FREJOL", "FRIJOL",
    "LENTEJA", "GARBANZO", "HABA", "HABAS", "ALCACHOFA", "ESPARRAGO", "BERENJENA", "APIO",
    "CHAMPIÑON", "SETA", "AJI", "PIMIENTO", "ESPINACA", "ACEITUNA",
    "PLATANO", "BANANA", "PINA", "PALTA", "MANGO", "NARANJA", "MANDARINA", "LIMON", "LIMA",
    "UVA", "MELON", "SANDIA", "PAPAYA", "MANZANA", "PERA", "MEMBRILLO", "DURAZNO", "CIRUELA",
    "FRESA", "FRAMBUESA", "ARANDANO", "KION", "JENGIBRE", "CURCUMA", "PALILLO", "OREGANO", "ACHIOTE",
]

PALABRAS_NO_EXONERADO = [
    "ARROZ", "MAIZ AMARILLO", "CONSERVA", "ENLATADO", "HARINA DE PESCADO", "ACEITE DE PESCADO",
]

RUBROS_REGLAS = [
    ("Aceite", ["ACEITE"]),
    ("Gas de cocina", ["GAS", "BALON DE GAS", "GLP"]),
    ("Cárnicos aves", ["POLLO", "GALLINA", "PAVO", "ALAS", "PECHUGA", "PIERNA", "MENUDENCIA", "CARNICO", "CARNICOS"]),
    ("Embutidos y quesos", ["EMBUTIDO", "JAMON", "JAMONADA", "HOT DOG", "SALCHICHA", "CHORIZO", "QUESO", "QUESILLO"]),
    ("Panadería", ["PAN", "PANETON", "BIZCOCHO", "TOSTADA", "KEKE", "QUEQUE", "CROISSANT", "MASA"]),
    ("Verduras y frutas", [
        "PAPA", "TOMATE", "CEBOLLA", "ZANAHORIA", "LIMON", "LIMA", "PLATANO", "BANANA",
        "NARANJA", "MANDARINA", "MANZANA", "PERA", "PAPAYA", "PIÑA", "PALTA", "MANGO",
        "UVA", "MELON", "SANDIA", "FRESA", "LECHUGA", "APIO", "AJO", "CAMOTE", "YUCA",
        "COL", "COLIFLOR", "BROCOLI", "PEPINO", "ESPINACA", "KION", "ALCACHOFA", "ESPARRAGO",
    ]),
    ("Productos de Limpieza", [
        "LEJIA", "DETERGENTE", "JABON", "DESINFECTANTE", "LIMPIADOR", "SUAVIZANTE",
        "ESPONJA", "ESCOBA", "TRAPEADOR", "RECOGEDOR", "BOLSAS BASURA", "PAPEL HIGIENICO",
        "TOALLA PAPEL", "AMBIENTADOR", "LAVAPLATOS", "LAVA VAJILLA",
    ]),
    ("Plásticos / Envases", [
        "TAPER", "CONTENEDOR", "ENVASE", "VASO", "PLATO DESCARTABLE", "CUBIERTO",
        "SERVILLETA", "FILM", "STRECH", "STRETCH", "ALUMINIO", "BOLSA PLASTICA", "BOLSAS",
    ]),
    ("EPPs y Uniformes", [
        "EPP", "UNIFORME", "MANDIL", "DELANTAL", "GUANTE", "GUANTES", "MASCARILLA",
        "GORRO", "COFIA", "BOTA", "BOTAS", "ZAPATO SEGURIDAD", "LENTES SEGURIDAD", "CHALECO",
    ]),
    ("Utensilios de cocina", [
        "OLLA", "SARTEN", "CUCHARON", "ESPATULA", "CUCHILLO", "TABLA PICAR",
        "COLADOR", "JARRA", "BANDEJA", "FUENTE", "PELADOR", "RALLADOR", "BATIDOR",
    ]),
    ("Kiosko", ["GALLETA", "CHOCOLATE", "CARAMELO", "GASEOSA", "BEBIDA", "AGUA", "JUGO", "SNACK", "KIOSKO", "GOLOSINA"]),
    ("Alimentos tercerizados", ["MENU", "ALMUERZO", "DESAYUNO", "CENA", "RACION", "CATERING", "TERCERIZADO"]),
    ("Delivery", ["DELIVERY", "MOVILIDAD", "FLETE", "ENVIO", "TRANSPORTE", "TAXI", "MOTORIZADO"]),
    ("Servicios por terceros", ["SERVICIO", "MANTENIMIENTO", "FUMIGACION", "REPARACION", "INSTALACION"]),
    ("Gastos para festividad", ["FESTIVIDAD", "NAVIDAD", "ANIVERSARIO", "CELEBRACION", "DECORACION", "REGALO"]),
]

PROMPT_EXTRACCION = """
Eres un auditor contable y logístico experto en comprobantes de pago peruanos (Facturas Electrónicas, Boletas de Venta, Tickets de supermercado como Makro, Metro, Plaza Vea, distribuidoras y mercados) y en el Apéndice I del TUO de la Ley del IGV (operaciones exoneradas).

Analiza la imagen con máxima precisión y extrae TODOS los datos en formato JSON válido, sin texto adicional ni bloques markdown.

REGLAS ESTRICTAS DE EXTRACCIÓN:
1. Datos del comprobante:
   - tipo_comprobante: "FACTURA", "BOLETA", "TICKET" u "OTRO".
   - numero_comprobante: Serie y correlativo exacto (ej. "FA16-01837396", "F001-0012458"). Si no es legible, pon "SIN_NUMERO".
   - fecha: Formato "DD/MM/YYYY" si es visible, sino "".
   - proveedor: Razón social o nombre comercial (ej. "MAKRO SUPERMAYORISTA S.A.").
   - total_comprobante: Monto total final pagado según el pie del documento (número decimal).

2. Ítems (productos/insumos):
   - Extrae cada línea de producto individualmente.
   - descripcion: Nombre claro y limpio del producto tal como figura en el comprobante.
   - cantidad: Cantidad numérica (ej. 3.0, 12.0, 2.5).
   - unidad: Unidad de medida ("und", "paq", "KG", "millar", "global", "servicio"; por defecto "und").
   - precio_unitario_original: Precio unitario ANTES de descuentos.
   - descuento_total_linea: Monto total descontado en esa línea (en positivo, ej. 1.20; si no hay descuento, pon 0.0).
   - subtotal_final_linea: Importe neto final de esa línea DESPUÉS de aplicar el descuento.
   - es_exonerado_igv: true si el insumo corresponde a bienes exonerados según el Apéndice I del TUO del IGV (como pescados, mariscos/crustáceos/moluscos frescos o refrigerados, papas/hortalizas/verduras/frutas frescas o secas listadas en Apéndice I, leche cruda entera, etc., excluyendo arroz o maíz amarillo duro); false en caso contrario.
   - confianza_lectura: "OK" si los números son claros y cuadran, "INCOMPLETO" si hay arrugas, reflejos, cortes o tinta tenue.

3. Regla especial para tickets con descuentos debajo del producto:
   - Si debajo de un producto aparece una línea de descuento o promoción, NO lo crees como ítem separado; réstalo en `descuento_total_linea` de ese producto y ajusta `subtotal_final_linea`.

Devuelve EXACTAMENTE esta estructura JSON:
{
  "tipo_comprobante": "FACTURA",
  "numero_comprobante": "FA16-01837396",
  "fecha": "",
  "proveedor": "MAKRO SUPERMAYORISTA S.A.",
  "total_comprobante": 1003.18,
  "observaciones_ia": "",
  "items": [
    {
      "descripcion": "PESCADO BONITO FRESCO",
      "cantidad": 5.0,
      "unidad": "KG",
      "precio_unitario_original": 12.00,
      "descuento_total_linea": 0.0,
      "subtotal_final_linea": 60.00,
      "es_exonerado_igv": true,
      "confianza_lectura": "OK"
    }
  ]
}
"""


def _norm(txt: str) -> str:
    txt = str(txt or "").upper()
    txt = "".join(c for c in unicodedata.normalize("NFD", txt) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", txt).strip()


def detectar_exonerado_apendice_i(descripcion: str, flag_ia: bool = False) -> bool:
    n = _norm(descripcion)
    if any(p in n for p in PALABRAS_NO_EXONERADO):
        return False
    if flag_ia:
        return True
    return any(p in n for p in PALABRAS_EXONERADO)


def asignar_centro_costo_y_rubro(fundo: str, descripcion: str) -> tuple[str, str]:
    fundo_limpio = re.sub(r"\s+", " ", str(fundo or "").strip().upper())
    desc_norm = _norm(descripcion)

    centro_costo = f"CC - {fundo_limpio}" if fundo_limpio else ""

    rubro_detectado = "Insumos menores"
    for nombre_rubro, palabras in RUBROS_REGLAS:
        if any(p.strip().upper() in desc_norm for p in palabras):
            rubro_detectado = nombre_rubro
            break

    return centro_costo, rubro_detectado


def optimizar_imagen(file_bytes: bytes) -> Image.Image:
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

    items = data.get("items", []) or []
    for it in items:
        it["es_exonerado_igv"] = detectar_exonerado_apendice_i(
            it.get("descripcion", ""), bool(it.get("es_exonerado_igv", False))
        )

    data["archivo_origen"] = nombre_archivo
    data["modelo_usado"] = modelo_usado

    suma_items = round(sum(float(i.get("subtotal_final_linea", 0) or 0) for i in items), 2)
    total_doc = round(float(data.get("total_comprobante", 0) or 0), 2)
    diferencia = round(total_doc - suma_items, 2)

    data["suma_calculada_items"] = suma_items
    data["diferencia_total"] = diferencia
    data["cuadra_exacto"] = abs(diferencia) <= 1.00

    return data
