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

RUBROS_PERMITIDOS = [
    "Aceite",
    "Alimentos tercerizados",
    "Cárnicos aves",
    "Delivery",
    "Embutidos y quesos",
    "EPPs y Uniformes",
    "Gas de cocina",
    "Gastos para festividad",
    "Insumos menores",
    "Kiosko",
    "Panadería",
    "Plásticos / Envases",
    "Productos de Limpieza",
    "Servicios por terceros",
    "Utensilios de cocina",
    "Verduras y frutas",
]

PALABRAS_NO_FRUTA_VERDURA = [
    "COCA COLA", "GASEOSA", "BEBIDA", "REFRESCO", "JUGO", "NECTAR", "AGUA", "CERVEZA",
    "DONA GUSTA", "DOÑA GUSTA", "SAZONADOR", "CALDO", "CUBITO", "CONCENTRADO", "SALSA",
    "MAYONESA", "MOSTAZA", "KETCHUP", "SILLAO", "VINAGRE", "ACEITE", "CONSERVA", "ATUN",
    "GALLETA", "CHOCOLATE", "CARAMELO", "DULCE", "GOLOSINA", "SNACK", "CAFE", "TE", "COCOA",
    "LECHE", "YOGURT", "QUESO", "MANTEQUILLA", "MARGARINA", "HUEVO", "HUEVOS",
    "POLLO", "GALLINA", "PAVO", "CERDO", "RES", "CARNE", "PESCADO",
    "LEJIA", "DETERGENTE", "JABON", "SHAMPOO", "PAPEL", "TOALLA", "BOLSA", "TAPER",
]

PALABRAS_FRUTAS_VERDURAS = [
    "PAPA", "PAPAS", "CAMOTE", "YUCA", "OLLUCO", "MASHUA", "OCA",
    "TOMATE", "CEBOLLA", "AJO", "AJOS", "PORO", "PUERRO", "COL", "COLIFLOR", "BROCOLI",
    "LECHUGA", "ESCAROLA", "ZANAHORIA", "NABO", "RABANO", "PEPINO", "ARVEJA", "FREJOL", "FRIJOL",
    "LENTEJA", "GARBANZO", "HABA", "HABAS", "ALCACHOFA", "ESPARRAGO", "BERENJENA", "APIO",
    "CHAMPIÑON", "SETA", "PIMIENTO", "ESPINACA", "ACEITUNA",
    "PLATANO", "BANANA", "PINA", "PIÑA", "PALTA", "MANGO", "NARANJA", "MANDARINA", "LIMON", "LIMA",
    "UVA", "MELON", "SANDIA", "PAPAYA", "MANZANA", "PERA", "MEMBRILLO", "DURAZNO", "CIRUELA",
    "FRESA", "FRAMBUESA", "ARANDANO", "KION", "JENGIBRE", "CURCUMA", "PALILLO", "OREGANO",
]

RUBROS_REGLAS = [
    ("Aceite", ["ACEITE"]),
    ("Gas de cocina", ["GAS", "BALON DE GAS", "GLP"]),
    ("Cárnicos aves", ["POLLO", "GALLINA", "PAVO", "ALAS", "PECHUGA", "PIERNA", "MENUDENCIA", "CARNICO", "CARNICOS"]),
    ("Embutidos y quesos", ["EMBUTIDO", "JAMON", "JAMONADA", "HOT DOG", "SALCHICHA", "CHORIZO", "QUESO", "QUESILLO"]),
    ("Panadería", ["PAN", "PANETON", "BIZCOCHO", "TOSTADA", "KEKE", "QUEQUE", "CROISSANT", "MASA"]),
    ("Verduras y frutas", PALABRAS_FRUTAS_VERDURAS),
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
Eres un auditor contable y logístico experto en comprobantes de pago peruanos (Facturas Electrónicas, Boletas de Venta, Tickets de supermercado como Makro, Metro, Plaza Vea, distribuidoras y mercados).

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
   - rubro_sugerido: Analiza el insumo y elige EXCLUSIVAMENTE uno de estos rubros exactos:
     "Aceite", "Alimentos tercerizados", "Cárnicos aves", "Delivery", "Embutidos y quesos", "EPPs y Uniformes", "Gas de cocina", "Gastos para festividad", "Insumos menores", "Kiosko", "Panadería", "Plásticos / Envases", "Productos de Limpieza", "Servicios por terceros", "Utensilios de cocina", "Verduras y frutas".
   - es_fruta_o_verdura: true ÚNICAMENTE si el insumo es una fruta o verdura/hortaliza (ningún otro insumo más: ni carnes, ni pescados, ni abarrotes, ni lácteos, ni limpieza, ni gaseosas, ni sazonadores). Si no es fruta ni verdura, pon false.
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
      "descripcion": "TOMATE ITALIANO",
      "cantidad": 10.0,
      "unidad": "KG",
      "precio_unitario_original": 3.50,
      "descuento_total_linea": 0.0,
      "subtotal_final_linea": 35.00,
      "rubro_sugerido": "Verduras y frutas",
      "es_fruta_o_verdura": true,
      "confianza_lectura": "OK"
    }
  ]
}
"""


def _norm(txt: str) -> str:
    txt = str(txt or "").upper()
    txt = "".join(c for c in unicodedata.normalize("NFD", txt) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", txt).strip()


def _es_palabra_o_frase(texto_norm: str, termino: str) -> bool:
    t = _norm(termino)
    if not t:
        return False
    return bool(re.search(rf"(?<![A-Z0-9]){re.escape(t)}(?![A-Z0-9])", texto_norm))


def _validar_rubro_permitido(rubro_ia: str) -> str:
    if not rubro_ia:
        return ""
    rubro_limpio = str(rubro_ia).strip()
    for oficial in RUBROS_PERMITIDOS:
        if _norm(oficial) == _norm(rubro_limpio):
            return oficial
    return ""


def detectar_exonerado_fruta_verdura(descripcion: str, rubro_ia: str = "", flag_ia: bool = False) -> bool:
    """Solo frutas y verduras se consideran exoneradas de IGV."""
    n = _norm(descripcion)
    if not n:
        return False

    if any(_es_palabra_o_frase(n, p) for p in PALABRAS_NO_FRUTA_VERDURA):
        return False

    if _es_palabra_o_frase(n, "AJI") and "DONA GUSTA" not in n and "DOÑA GUSTA" not in n:
        return True

    if any(_es_palabra_o_frase(n, p) for p in PALABRAS_FRUTAS_VERDURAS):
        return True

    return False


def asignar_centro_costo_y_rubro(fundo: str, descripcion: str, rubro_ia: str = "") -> tuple[str, str]:
    fundo_limpio = re.sub(r"\s+", " ", str(fundo or "").strip().upper())
    centro_costo = f"CC - {fundo_limpio}" if fundo_limpio else ""

    rubro_validado = _validar_rubro_permitido(rubro_ia)
    if rubro_validado:
        return centro_costo, rubro_validado

    desc_norm = _norm(descripcion)
    rubro_detectado = "Insumos menores"
    for nombre_rubro, palabras in RUBROS_REGLAS:
        if any(_es_palabra_o_frase(desc_norm, p) for p in palabras):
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
        desc_item = it.get("descripcion", "")
        rubro_ia = it.get("rubro_sugerido", "")
        _, rubro_final = asignar_centro_costo_y_rubro("", desc_item, rubro_ia)
        it["rubro_asignado"] = rubro_final
        it["es_exonerado_igv"] = detectar_exonerado_fruta_verdura(
            desc_item, rubro_final, bool(it.get("es_fruta_o_verdura", False))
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
