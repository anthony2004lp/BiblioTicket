import re

from biblioticket.infrastructure.ticket_files import markdown


def sample(**extra):
    base = dict.fromkeys(("nombre", "empresa", "user", "email", "asunto"), "")
    base.update(
        codigo="#1",
        estado="Resuelto",
        prioridad="Media",
        fecha_registro="2026-12-07",
        fecha_resolucion="2026-12-07T16:40:58.845564+00:00",
        solicitud="Texto",
        diagnostico="",
        resolucion="Listo",
        observaciones="",
        palabras_clave="",
    )
    base.update(extra)
    return base


def test_markdown_fecha_resolucion_legible():
    texto = markdown(sample(), ("Mesa de Ayuda", "Acceso", "Cuenta"), []).decode()
    assert "FECHA DE REGISTRO: 07/12/2026\n" in texto
    assert re.search(r"FECHA DE RESOLUCION: \d{2}/\d{2}/\d{4} \d{2}:\d{2}\n", texto)
    assert "+00:00" not in texto and ".845564" not in texto


def test_markdown_resolucion_pendiente_vacia():
    texto = markdown(sample(fecha_resolucion=None), ("A", "B", "C"), []).decode()
    assert "FECHA DE RESOLUCION: \n" in texto
