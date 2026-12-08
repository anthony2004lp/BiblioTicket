from biblioticket.domain.ticket import needs_review


def complete(**extra):
    fields = {
        "estado": "Resuelto",
        "nombre": "Demo",
        "solicitud": "Texto",
        "subtipo": 3,
        "resolucion": "Solución",
        "fecha_registro": None,
        "email": "",
    }
    fields.update(extra)
    return fields


def test_resuelto_completo_sin_fecha_no_requiere_revision():
    assert not needs_review(complete())


def test_resuelto_sin_resolucion_requiere_revision():
    assert needs_review(complete(resolucion=""))


def test_resuelto_sin_subtipo_requiere_revision():
    assert needs_review(complete(subtipo=None))


def test_abierto_sin_fecha_requiere_revision():
    abierto = complete(estado="En proceso", resolucion="")
    assert needs_review(abierto)
    assert not needs_review({**abierto, "fecha_registro": "2026-12-07"})


def test_estado_por_confirmar_requiere_revision():
    assert needs_review(complete(estado="Por confirmar"))


def test_correo_invalido_requiere_revision():
    assert needs_review(complete(email="sin arroba"))
    assert not needs_review(complete(email="ok@example.test"))
