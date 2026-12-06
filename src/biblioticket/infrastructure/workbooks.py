from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def open_evidence_workbook(data):
    """Abre un XLSX de evidencia para lectura local, sin evaluar sus fórmulas."""
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > 4096 or sum(m.file_size for m in members) > 64 * 1024**2:
                raise ValueError("El libro supera el límite de lectura de 64 MB descomprimidos o 4096 archivos.")
            if any(m.filename.lower().endswith("vbaproject.bin") for m in members):
                raise ValueError("Seleccione un archivo XLSX sin macros.")
            if archive.testzip():
                raise ValueError("El archivo XLSX está dañado.")
        book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        if not book.worksheets:
            book.close()
            raise ValueError("El libro debe contener al menos una hoja de cálculo.")
        return book
    except (BadZipFile, KeyError, OSError, InvalidFileException, ParseError, RuntimeError) as exc:
        raise ValueError("No se pudo leer el libro XLSX.") from exc
