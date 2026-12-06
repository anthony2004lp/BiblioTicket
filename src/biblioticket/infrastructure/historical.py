"""Lectura de carpetas de casos sin modificar sus fuentes."""

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .filesystem import checked

TEXT_EXT = {".md", ".txt"}
IMAGES = {".jpeg", ".jpg", ".png", ".webp"}
ALIASES = {
    "nombre": "nombre",
    "empresa": "empresa",
    "usuario": "user",
    "user": "user",
    "email": "email",
    "correo": "email",
    "asunto": "asunto",
    "solicitante": "solicitud",
    "solicitud": "solicitud",
    "requerimiento": "solicitud",
    "diagnostico": "diagnostico",
    "resolucion": "resolucion",
    "solucion": "resolucion",
    "observaciones": "observaciones",
    "palabras clave": "palabras_clave",
    "categoria principal": "principal",
    "categoria tipo": "tipo",
    "categoria subtipo": "subtipo",
    "estado": "estado",
    "prioridad": "prioridad",
    "fecha de registro": "fecha_registro",
    "fecha de resolucion": "fecha_resolucion",
    "evidencias": "evidencias",
}


def norm(value):
    return " ".join(
        "".join(
            c
            for c in unicodedata.normalize("NFD", value.casefold())
            if not unicodedata.combining(c)
        ).split()
    )


@dataclass
class Preview:
    folder: Path
    fields: dict = field(default_factory=dict)
    files: dict = field(default_factory=dict)
    candidates: list = field(default_factory=list)
    source: str = ""
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    update: bool = False
    expected_history: int | None = None
    confirmed: bool = False
    labels: dict = field(default_factory=dict)
    distinct: bool = False
    clear_resolution: bool = False
    person: int | None = None

    @property
    def fingerprint(self):
        manifest = "\n".join(sorted(self.files.values()))
        return hashlib.sha256(manifest.encode()).hexdigest()


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "UTF-16"
    try:
        return data.decode("utf-8-sig"), ""
    except UnicodeDecodeError:
        return data.decode("cp1252"), "Windows-1252"


def parse(data):
    text, codec = decode(data)
    if "\x00" in text:
        raise ValueError("Texto binario o codificación desconocida.")
    notes = [f"Codificación {codec}"] if codec else []
    fields = {}
    current = None
    lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    for i, line in enumerate(lines):
        stripped = line.strip()
        title = re.fullmatch(r"#\s*TICKET\s+#?([0-9]+)", stripped, re.IGNORECASE)
        if title and i == 0:
            fields["codigo"] = "#" + title[1]
            continue
        match = re.match(r"^\s*(?:#{1,6}\s+)?([^:]{1,45}):[ \t]*(.*)$", line)
        heading = re.fullmatch(r"\s*#{1,6}\s+(.+?)\s*", line)
        label = norm(match[1] if match else heading[1] if heading else "")
        if label in ALIASES:
            current = ALIASES[label]
            if current in fields:
                notes.append("Encabezado repetido: " + label)
            value = match[2] if match else ""
            fields[current] = (fields.get(current, "") + "\n" + value).strip("\n")
        elif i == 0 and not match and not heading:
            parts = line.strip().split(" - ")
            if len(parts) == 2 and all(parts) and parts[1].isupper():
                fields["nombre"], fields["empresa"] = parts
            else:
                fields["nombre"] = stripped
                if len(parts) > 1:
                    notes.append("Revisar separación de nombre y empresa")
        elif match or heading:
            notes.append("Posible encabezado no reconocido: " + line[:60])
            if current:
                fields[current] += "\n" + line
        elif current:
            fields[current] += ("\n" if fields[current] else "") + line
        elif stripped:
            notes.append("Texto sin encabezado; revisar el original")
    for k, v in fields.items():
        fields[k] = v.strip("\n")
    return fields, notes


def safe_source(folder, store):
    path = checked(Path(folder))
    if path.is_relative_to(store) or store.is_relative_to(path):
        raise ValueError("Seleccione una fuente independiente del almacén.")
    return path


def preview(folder, store, selected=None):
    row = Preview(Path(folder))
    try:
        root = safe_source(folder, store)
        codes = re.findall(r"(?<!\d)#?([0-9]+)(?!\d)", root.name)
        code = "#" + codes[0] if len(codes) == 1 else ""
        row.fields["codigo"] = code
        dirs = [root]
        while dirs:
            for entry in sorted(dirs.pop().iterdir()):
                path = checked(entry)
                if path.is_dir():
                    dirs.append(path)
                    continue
                name = path.relative_to(root).as_posix()
                ext = path.suffix.lower()
                if ext not in TEXT_EXT | IMAGES:
                    row.warnings.append("Archivo fuera de alcance: " + name)
                    continue
                if ext in TEXT_EXT:
                    row.candidates.append(name)
                with path.open("rb") as f:
                    row.files[name] = hashlib.file_digest(f, "sha256").hexdigest()
        options = row.candidates
        if len(options) > 1 and selected is None:
            row.errors.append("Seleccione uno de los textos candidatos.")
        elif options:
            row.source = selected or options[0]
            if row.source not in options:
                raise ValueError("Texto seleccionado no pertenece al caso.")
            with checked(root / row.source).open("rb") as stream:
                data = stream.read(8 * 1024**2 + 1)
            if len(data) > 8 * 1024**2:
                raise ValueError("Texto superior a 8 MiB.")
            if hashlib.sha256(data).hexdigest() != row.files[row.source]:
                raise ValueError("Fuente modificada durante la lectura.")
            values, notes = parse(data)
            row.fields.update(values)
            if code and row.fields.get("codigo") != code:
                row.warnings.append("Código del texto distinto al de la carpeta.")
            row.fields["codigo"] = code or values.get("codigo", "")
            row.warnings.extend(notes)
        else:
            row.warnings.append("Sin documento TXT/MD.")
        if not row.files:
            raise ValueError("Carpeta sin archivos compatibles.")
        if not row.fields.get("nombre") or not row.fields.get("solicitud"):
            row.warnings.append("Faltan datos del caso.")
    except (OSError, ValueError) as exc:
        row.errors.append(str(exc))
    return row
