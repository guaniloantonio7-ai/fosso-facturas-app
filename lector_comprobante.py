RUBROS_OFICIALES = [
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
