import pytest

from biblioticket.application.store import Store


@pytest.fixture
def store(tmp_path):
    obj = Store(tmp_path / "datos")
    yield obj
    obj.close()


def sample(**fields):
    return {
        "codigo": "0043",
        "nombre": "Persona ficticia",
        "solicitud": "Texto sintético",
        "principal": 1,
        "tipo": 1,
        "subtipo": 1,
        **fields,
    }


def test_elimina_categorias_sin_uso(store):
    s = store.tickets
    temporal = s.category("subtipo", "Temporal", parent=1)
    s.delete_category("subtipo", temporal)
    assert not s.rows("categorias_subtipo", id=temporal)


def test_bloquea_categoria_con_subcategorias(store):
    s = store.tickets
    principal = s.category("principales", "Nueva")
    s.category("tipo", "Dependiente", parent=principal)
    with pytest.raises(ValueError, match="subcategoría"):
        s.delete_category("principales", principal)


def test_bloquea_categoria_usada_por_tickets(store):
    s = store.tickets
    s.save(sample())
    with pytest.raises(ValueError, match="Deshabilítela"):
        s.delete_category("subtipo", 1)
    assert s.rows("categorias_subtipo", id=1)


def test_renombra_y_elimina_etiquetas(store):
    s = store.tickets
    s.save(sample(palabras_clave="Red, Acceso"))
    etiquetas = {row["nombre"]: row for row in s.rows("etiquetas")}
    s.rename_tag(etiquetas["Red"]["id"], "Red corporativa")
    assert any(row["nombre"] == "Red corporativa" for row in s.rows("etiquetas"))
    with pytest.raises(ValueError, match="Ya existe"):
        s.rename_tag(etiquetas["Red"]["id"], "Acceso")
    with pytest.raises(ValueError, match="Quítela"):
        s.delete_tag(etiquetas["Acceso"]["id"])


def test_elimina_etiqueta_sin_tickets(store):
    s = store.tickets
    with store.engine.begin() as c:
        key = c.execute(
            s.tables["etiquetas"].insert().values(nombre="Suelta", normalizado="suelta")
        ).lastrowid
    s.delete_tag(key)
    assert not s.rows("etiquetas", id=key)


def test_habilita_y_elimina_solicitantes_sin_tickets(store):
    s = store.tickets
    s.save(sample())
    person = s.rows("solicitantes")[0]
    s.set_person_active(person["id"], False)
    assert not s.rows("solicitantes", id=person["id"])[0]["activo"]
    s.set_person_active(person["id"], True)
    assert s.rows("solicitantes", id=person["id"])[0]["activo"]
    with pytest.raises(ValueError, match="Deshabilítelo"):
        s.delete_person(person["id"])
    with store.engine.begin() as c:
        key = c.execute(s.people.insert().values(nombre="Sin tickets")).lastrowid
    s.delete_person(key)
    assert not s.rows("solicitantes", id=key)


def test_elimina_plantillas(store):
    knowledge = store.knowledge
    key = knowledge.save_template({"titulo": "Demo", "contenido": "Texto"})
    assert [row["id"] for row in knowledge.templates(active_only=False)] == [key]
    knowledge.delete_template(key)
    assert not knowledge.templates(active_only=False)
    with pytest.raises(ValueError, match="no disponible"):
        knowledge.delete_template(key)
