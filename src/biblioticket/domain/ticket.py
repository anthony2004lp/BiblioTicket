"""Datos editables y reglas del ticket manual."""

import re
from datetime import date

STATES = (
    "Pendiente",
    "En proceso",
    "En espera",
    "Por corregir",
    "Por consultar",
    "Resuelto",
    "Cancelado",
)
PRIORITIES = ("Baja", "Media", "Alta", "Urgente")
LEVELS = ("principales", "tipo", "subtipo")
PERSON = ("nombre", "empresa", "user", "email")
TEXT = (
    "asunto",
    "solicitud",
    "diagnostico",
    "resolucion",
    "observaciones",
    "palabras_clave",
)
FIELDS = (
    *PERSON,
    *TEXT,
    "codigo",
    "principal",
    "tipo",
    "subtipo",
    "estado",
    "prioridad",
    "fecha_registro",
)


def manual_fields(data, *, historic=False):
    v = {f: data.get(f, "") for f in FIELDS}
    code = str(v["codigo"]).strip().removeprefix("#")
    if not re.fullmatch(r"[0-9]{1,120}", code):
        raise ValueError("Ingrese un código numérico válido.")
    v["codigo"] = "#" + code
    if not historic and (not v["nombre"].strip() or not v["solicitud"].strip()):
        raise ValueError("Complete nombre y solicitud.")
    if v["email"] and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", v["email"]):
        raise ValueError("Revise el correo.")
    v["estado"] = v["estado"] or STATES[0]
    v["prioridad"] = v["prioridad"] or "Media"
    if (
        v["estado"] not in ((*STATES, "Por confirmar") if historic else STATES)
        or v["prioridad"] not in PRIORITIES
    ):
        raise ValueError("Seleccione un estado y una prioridad válidos.")
    if historic and not v["fecha_registro"]:
        v["fecha_registro"] = None
        return v
    try:
        v["fecha_registro"] = date.fromisoformat(
            v["fecha_registro"] or date.today().isoformat()
        ).isoformat()
    except ValueError as exc:
        raise ValueError("Ingrese la fecha de registro como AAAA-MM-DD.") from exc
    return v
