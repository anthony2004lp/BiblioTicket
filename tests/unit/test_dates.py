from datetime import datetime

from biblioticket.domain.dates import canonical, parse_moment, readable


def test_solo_fecha():
    assert readable("2026-12-07") == "07/12/2026"


def test_marca_de_tiempo_en_hora_local():
    value = "2026-12-07T16:40:58.845564+00:00"
    esperado = datetime.fromisoformat(value).astimezone().strftime("%d/%m/%Y %H:%M")
    assert readable(value) == esperado


def test_sin_microsegundos_ni_zona():
    texto = readable("2026-12-07T16:40:58.845564+00:00")
    assert "." not in texto
    assert "+" not in texto
    assert len(texto) == 16


def test_vacio_y_texto_desconocido():
    assert readable(None) == ""
    assert readable("") == ""
    assert readable("desconocida") == "desconocida"


def test_formato_manual():
    assert readable("07/12/2026 11:40") == "07/12/2026 11:40"
    assert readable("07/12/2026") == "07/12/2026"


def test_canonical_conserva_hora_solo_si_existe():
    assert canonical("2026-12-07") == "2026-12-07"
    assert canonical("07/12/2026") == "2026-12-07"
    assert canonical("2026-12-07T16:40:58+00:00") == "2026-12-07T16:40:58+00:00"
    assert canonical("07/12/2026 11:40") == "2026-12-07T11:40:00"


def test_canonical_invalido():
    assert canonical("") is None
    assert canonical("mañana") is None


def test_parse_moment_con_z():
    moment = parse_moment("2026-12-07T16:40:58Z")
    assert moment.isoformat() == "2026-12-07T16:40:58+00:00"
