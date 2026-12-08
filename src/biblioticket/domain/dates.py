"""Lectura y formato de fechas para pantalla, reportes y Markdown.

El almacén conserva los valores en ISO; estas funciones solo los interpretan y
los presentan en la hora local del equipo sin alterar el dato guardado.
"""

from datetime import datetime

DATE_ONLY = "%d/%m/%Y"
DATE_TIME = "%d/%m/%Y %H:%M"
MANUAL_SHAPES = ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y")


def parse_moment(value):
    """Devuelve un datetime, o None si el texto no contiene una fecha válida."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    for shape in MANUAL_SHAPES:
        try:
            return datetime.strptime(text, shape)
        except ValueError:
            continue
    return None


def has_time(text):
    """Indica si el texto original incluye una hora."""
    return "T" in text or ":" in text


def canonical(value):
    """Valor ISO que se guarda: conserva la hora solo si el texto la trae."""
    text = str(value or "").strip()
    moment = parse_moment(text)
    if moment is None:
        return None
    return moment.isoformat() if has_time(text) else moment.date().isoformat()


def readable(value):
    """Fecha legible en hora local: DD/MM/AAAA o DD/MM/AAAA HH:MM."""
    text = str(value or "").strip()
    moment = parse_moment(text)
    if moment is None:
        return text
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return moment.strftime(DATE_TIME if has_time(text) else DATE_ONLY)
