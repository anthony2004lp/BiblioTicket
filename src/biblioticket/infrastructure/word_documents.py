from io import BytesIO
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def document_text(data):
    """Lee el texto del cuerpo de un DOCX sin abrir Word ni seguir vínculos."""
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > 4096 or sum(m.file_size for m in members) > 64 * 1024**2:
                raise ValueError("El DOCX excede el tamaño de lectura permitido.")
            if any(m.filename.casefold().endswith("vbaproject.bin") for m in members):
                raise ValueError("Seleccione un documento DOCX sin macros.")
            types = ElementTree.fromstring(archive.read("[Content_Types].xml"))
            if not any(
                entry.get("PartName") == "/word/document.xml"
                and entry.get("ContentType") == DOCX_MIME + ".main+xml"
                for entry in types
            ):
                raise ValueError("El archivo no es un documento DOCX.")
            if archive.testzip():
                raise ValueError("El documento DOCX está dañado.")
            document = ElementTree.fromstring(archive.read("word/document.xml"))
            body = document.find(WORD + "body")
            if document.tag != WORD + "document" or body is None:
                raise ValueError("No se encontró el cuerpo del documento DOCX.")
            return "\n".join(
                "".join(node.text or "" for node in paragraph.iter(WORD + "t"))
                for paragraph in body.iter(WORD + "p")
            )
    except (BadZipFile, KeyError, OSError, ElementTree.ParseError, RuntimeError) as exc:
        raise ValueError("No se pudo leer el documento DOCX.") from exc
