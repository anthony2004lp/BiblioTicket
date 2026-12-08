"""Exportación Excel con criterios explícitos y celdas seguras."""

from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from biblioticket.domain.dates import readable

from .search import STATE_ORDER

FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")
ORDER_LABELS = {
    "codigo": "Código", "nombre": "Solicitante", "asunto": "Asunto",
    "categoria": "Categoría", "estado": "Estado", "prioridad": "Prioridad",
    "fecha": "Fecha de registro", "evidencias": "Evidencias",
    "revision": "Revisión", "actualizado": "Última modificación",
}


def safe(value):
    """Evita que texto libre sea interpretado como fórmula por Excel."""
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIX):
        return "'" + value
    return value


def criteria_details(store, filters):
    details = []
    if filters.get("date_from") or filters.get("date_to"):
        details.append((
            "Rango de fechas",
            f"{filters.get('date_from') or '—'} a {filters.get('date_to') or '—'}",
        ))
    if filters.get("text_value"):
        details.append(("Texto buscado", filters["text_value"]))
    if filters.get("states"):
        details.append(("Estados", ", ".join(filters["states"])))
    if filters.get("priorities"):
        details.append(("Prioridades", ", ".join(filters["priorities"])))
    for key, label, table in (
        ("principal", "Categoría principal", "categorias_principales"),
        ("tipo", "Tipo", "categorias_tipo"),
        ("subtipo", "Subtipo", "categorias_subtipo"),
        ("solicitante", "Solicitante", "solicitantes"),
    ):
        value = filters.get(key)
        if value == -1:
            details.append((label, "Sin asignar"))
        elif value is not None:
            rows = store.tickets.rows(table, id=value)
            details.append((label, rows[0]["nombre"] if rows else str(value)))
    if filters.get("tag"):
        details.append(("Etiqueta", filters["tag"]))
    for key, label in (
        ("has_evidence", "Con evidencia"), ("pending_review", "Por revisar"),
        ("favorite", "Favoritos"),
    ):
        if filters.get(key) is not None:
            details.append((label, "Sí" if filters[key] else "No"))
    for key, label in (
        ("unknown_date", "Fecha desconocida"), ("valid_duration", "Duración válida"),
        ("restored_only", "Solo restaurados"),
    ):
        if filters.get(key):
            details.append((label, "Sí"))
    scope = "Solo papelera" if filters.get("trash_only") else (
        "Activos y papelera" if filters.get("include_trash") else "Activos"
    )
    details.append(("Ámbito", scope))
    order = ORDER_LABELS.get(filters.get("order", "actualizado"), "Última modificación")
    direction = "descendente" if filters.get("descending", True) else "ascendente"
    details.append(("Orden", f"{order} · {direction}"))
    return details


def export(store, path, filters=None, *, today=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    filters = filters or {}
    rows = store.search.tickets(limit=-1, **filters)
    stats = store.search.summarize(rows)
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        path = path.with_suffix(".xlsx")
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Tickets"
    headers = [
        "Código",
        "Solicitante",
        "Asunto",
        "Principal",
        "Tipo",
        "Subtipo",
        "Estado",
        "Prioridad",
        "Fecha registro",
        "Fecha resolución",
        "Evidencias",
        "Revisión pendiente",
        "Eliminado",
    ]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DCE6F1")
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        sheet.append(
            [
                safe(row["codigo"]),
                safe(row["nombre"]),
                safe(row["asunto"]),
                safe(row["principal_nombre"]),
                safe(row["tipo_nombre"]),
                safe(row["subtipo_nombre"]),
                safe(row["estado"]),
                safe(row["prioridad"]),
                safe(readable(row["fecha_registro"])),
                safe(readable(row["fecha_resolucion"])),
                row["evidencias"],
                "Sí" if row["revision_pendiente"] else "No",
                safe(readable(row["eliminado_en"])),
            ]
        )
    sheet.freeze_panes = "A2"
    for column, width in zip(
        "ABCDEFGHIJKLM", (12, 28, 42, 20, 20, 20, 14, 12, 14, 16, 12, 16, 18)
    ):
        sheet.column_dimensions[column].width = width

    summary = workbook.create_sheet("Resumen")
    summary.append(["Indicador", "Valor"])
    for cell in summary[1]:
        cell.font = Font(bold=True)
    for state in STATE_ORDER:
        summary.append([state, stats["counts"].get(state, 0)])
    summary.append(["Total activo", stats["total"]])
    summary.append(["Por clasificar / revisar", stats["review"]])
    summary.append(["Urgentes sin resolver", stats["urgent"]])
    summary.append(
        [
            "Tasa de resolución",
            "N/D"
            if stats["resolution_rate"] is None
            else round(stats["resolution_rate"] * 100, 1),
        ]
    )
    summary.append(
        [
            "Días medios de resolución",
            "N/D" if stats["average_days"] is None else round(stats["average_days"], 1),
        ]
    )
    for name, count in sorted(stats["principals"].items()):
        summary.append([f"Principal: {name}", count])
    for (_, principal, _, tipo), count in stats["breakdown"].items():
        summary.append([safe(f"{principal} / {tipo}"), count])
    summary.append(["Registros sin fecha", stats["undated"]])
    summary.column_dimensions["A"].width = 38
    summary.column_dimensions["B"].width = 16

    criteria = workbook.create_sheet("Criterios")
    criteria.append(["Criterio", "Detalle"])
    for cell in criteria[1]:
        cell.font = Font(bold=True)
    criteria.append(["Generado", datetime.now().isoformat(timespec="seconds")])
    criteria.append(["Filas exportadas", len(rows)])
    for label, value in criteria_details(store, filters):
        criteria.append([label, safe(value)])
    criteria.append(
        [
            "Tasa de resolución",
            (
                "resueltos / (resueltos + abiertos clasificados); excluye cancelados "
                "y clasificación pendiente. N/D si el denominador es cero."
            ),
        ]
    )
    criteria.append(
        [
            "Tiempo de resolución",
            (
                "solo tickets con fecha de registro y fecha de resolución válidas; "
                "la fecha de archivo nunca se usa como fecha real."
            ),
        ]
    )
    criteria.append(
        ["Seguridad", "El texto que inicia con = + - @ se exporta como texto."]
    )
    criteria.column_dimensions["A"].width = 26
    criteria.column_dimensions["B"].width = 90
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".biblioticket-", suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        workbook.save(temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def export_tickets(store, ticket_ids, destination):
    """ZIP de tickets seleccionados con manifiesto y verificación de rutas."""
    import json
    import os
    import zipfile
    from datetime import datetime

    from biblioticket.infrastructure.filesystem import checked
    from biblioticket.infrastructure.ticket_files import digest

    destination = Path(destination)
    if destination.suffix.lower() != ".zip":
        destination = destination.with_suffix(".zip")
    destination = checked(destination)
    if destination.is_relative_to(store.root / "tickets") or destination.is_relative_to(store.root / "database"):
        raise ValueError("Elija una ubicación fuera de las carpetas de tickets y base de datos.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    manifest = {}
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for ticket_id in ticket_ids:
            rows = store.tickets.rows("tickets", id=ticket_id)
            if not rows:
                raise ValueError("Ticket inexistente.")
            code = rows[0]["codigo"]
            folder = checked(store.tickets.folder(code))
            if not folder.is_dir():
                raise ValueError(f"Falta la carpeta de {code}.")
            for parent, dirs, files in os.walk(folder):
                for name in dirs:
                    checked(Path(parent) / name)
                for name in files:
                    path = checked(Path(parent) / name)
                    relative = path.relative_to(store.root).as_posix()
                    data = path.read_bytes()
                    archive.writestr(relative, data)
                    manifest[relative] = digest(data)
        archive.writestr(
            "LEAME.txt",
            "Exportación de BiblioTicket. Contiene datos personales y evidencias.\n"
            "Guarde este archivo únicamente en ubicaciones autorizadas.\n",
        )
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "generado": datetime.now().isoformat(timespec="seconds"),
                    "sha256": manifest,
                },
                ensure_ascii=False,
            ),
        )
    return destination
