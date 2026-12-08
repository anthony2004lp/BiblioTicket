"""Datos editables y reglas del ticket manual."""

import re
from datetime import UTC, datetime

from .dates import canonical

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
    stamp = canonical(v["fecha_registro"])
    if stamp:
        v["fecha_registro"] = stamp
    elif v["fecha_registro"]:
        raise ValueError(
            "Ingrese la fecha de registro como AAAA-MM-DD o AAAA-MM-DD HH:MM."
        )
    else:
        v["fecha_registro"] = datetime.now(UTC).isoformat()
    return v


def needs_review(fields):
    """Indica si un registro importado aún requiere una decisión humana.

    Un ticket resuelto se considera completo con su solución: una fecha de
    registro desconocida no lo devuelve a revisión.
    """
    essential = ["nombre", "solicitud", "subtipo"]
    if fields.get("estado") == "Resuelto":
        essential.append("resolucion")
    else:
        essential.append("fecha_registro")
    email = fields.get("email") or ""
    return bool(
        not all(fields.get(f) for f in essential)
        or fields.get("estado") in (None, "", "Por confirmar")
        or (email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email))
    )
