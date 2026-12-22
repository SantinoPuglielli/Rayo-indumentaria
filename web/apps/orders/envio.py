"""
Datos de envío que el cliente tiene que completar antes de pagar.

Se guardan en su perfil (así la próxima compra ya aparecen cargados) y se
copian al pedido, para que el pedido conserve a dónde se mandó aunque el
cliente cambie su dirección después.
"""

import re

PROVINCIAS = [
    "Buenos Aires",
    "Ciudad Autónoma de Buenos Aires",
    "Catamarca",
    "Chaco",
    "Chubut",
    "Córdoba",
    "Corrientes",
    "Entre Ríos",
    "Formosa",
    "Jujuy",
    "La Pampa",
    "La Rioja",
    "Mendoza",
    "Misiones",
    "Neuquén",
    "Río Negro",
    "Salta",
    "San Juan",
    "San Luis",
    "Santa Cruz",
    "Santa Fe",
    "Santiago del Estero",
    "Tierra del Fuego",
    "Tucumán",
]

# campo: (largo máximo, obligatorio)
CAMPOS = {
    "nombre": (150, True),
    "apellido": (150, True),
    "dni": (12, True),
    "telefono": (30, True),
    "direccion": (255, True),
    "ciudad": (100, True),
    "provincia": (100, True),
    "codigo_postal": (12, True),
    "indicaciones": (200, False),
}

ETIQUETAS = {
    "nombre": "el nombre",
    "apellido": "el apellido",
    "dni": "el DNI",
    "telefono": "un teléfono",
    "direccion": "la calle y el número",
    "ciudad": "la ciudad o localidad",
    "provincia": "la provincia",
    "codigo_postal": "el código postal",
}


def datos_actuales(user, perfil):
    """Lo que ya tenemos guardado del cliente, para precargar el formulario."""
    return {
        "nombre": user.first_name,
        "apellido": user.last_name,
        "dni": perfil.dni if perfil else "",
        "telefono": perfil.telefono if perfil else "",
        "direccion": perfil.direccion if perfil else "",
        "ciudad": perfil.ciudad if perfil else "",
        "provincia": perfil.provincia if perfil else "",
        "codigo_postal": perfil.codigo_postal if perfil else "",
        "indicaciones": perfil.indicaciones if perfil else "",
    }


def validar(datos):
    """Devuelve (datos_limpios, errores). `errores` es {campo: mensaje}."""
    limpios, errores = {}, {}
    for campo, (largo, obligatorio) in CAMPOS.items():
        valor = " ".join(str(datos.get(campo) or "").split())[:largo]
        limpios[campo] = valor
        if obligatorio and not valor:
            errores[campo] = f"Completá {ETIQUETAS[campo]}."

    dni = re.sub(r"\D", "", limpios["dni"])
    if limpios["dni"] and not 7 <= len(dni) <= 8:
        errores["dni"] = "El DNI tiene que tener 7 u 8 números."
    limpios["dni"] = dni if dni else limpios["dni"]

    digitos_tel = re.sub(r"\D", "", limpios["telefono"])
    if limpios["telefono"] and not 8 <= len(digitos_tel) <= 15:
        errores["telefono"] = "Poné un teléfono con código de área (ej: 11 2345 6789)."

    cp = limpios["codigo_postal"].upper().replace(" ", "")
    if cp and not re.fullmatch(r"[A-Z]?\d{4}[A-Z]{0,3}", cp):
        errores["codigo_postal"] = "El código postal no parece válido (ej: 1406 o C1406ABC)."
    limpios["codigo_postal"] = cp

    if limpios["provincia"] and limpios["provincia"] not in PROVINCIAS:
        errores["provincia"] = "Elegí una provincia de la lista."
    return limpios, errores


def completos(user, perfil):
    """True si el cliente ya tiene todos los datos de envío cargados y válidos."""
    _, errores = validar(datos_actuales(user, perfil))
    return not errores


def guardar(user, perfil, limpios):
    """Guarda los datos en el usuario y en su perfil."""
    user.first_name, user.last_name = limpios["nombre"], limpios["apellido"]
    user.save(update_fields=["first_name", "last_name"])
    for campo in ("dni", "telefono", "direccion", "ciudad", "provincia", "codigo_postal", "indicaciones"):
        setattr(perfil, campo, limpios[campo])
    perfil.save()


def para_pedido(user, perfil):
    """Campos del Pedido con los datos de envío del cliente."""
    return {
        "direccion": perfil.direccion_completa[:255],
        "envio_nombre": f"{user.first_name} {user.last_name}".strip()[:150],
        "envio_dni": perfil.dni,
        "envio_telefono": perfil.telefono,
    }
