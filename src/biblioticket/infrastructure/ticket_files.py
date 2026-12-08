import hashlib
import os
import re
import tempfile
from pathlib import Path

from biblioticket.domain.dates import readable
from biblioticket.domain.ticket import PERSON

from .filesystem import checked


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write(path, data):
    checked(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        tmp = Path(fp.name)
    try:
        with tmp.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    if digest(path.read_bytes()) != digest(data):
        raise OSError("Escritura incompleta")


def markdown(t, categories, evidence):
    lines = [f"# TICKET {t['codigo']}", ""]
    for field in (*PERSON, "asunto"):
        lines.append(f"{field.upper()}: {t[field] or ''}")
    lines.append("")
    for label, value in zip(
        ("CATEGORIA PRINCIPAL", "CATEGORIA TIPO", "CATEGORIA SUBTIPO"),
        categories,
        strict=True,
    ):
        lines.append(f"{label}: {value or ''}")
    for label, field in (
        ("ESTADO", "estado"),
        ("PRIORIDAD", "prioridad"),
        ("FECHA DE REGISTRO", "fecha_registro"),
        ("FECHA DE RESOLUCION", "fecha_resolucion"),
    ):
        value = readable(t[field]) if field.startswith("fecha_") else t[field] or ""
        lines.append(f"{label}: {value}")
    for field in (
        "solicitud",
        "diagnostico",
        "resolucion",
        "observaciones",
        "palabras_clave",
    ):
        lines.extend(("", "## " + field.upper().replace("_", " "), t[field] or ""))
    lines.extend(("", "## EVIDENCIAS"))
    for e in evidence:
        label = re.sub(r"([\\\[\]])", r"\\\1", e["nombre_visible"]).replace("\n", " ")
        lines.append(f"- [{label}](evidencias/{e['archivo']})")
    return ("\n".join(lines) + "\n").encode()
