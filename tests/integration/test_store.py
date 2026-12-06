import hashlib
import json
import sqlite3
import zipfile

import pytest

from biblioticket.application.store import DB, Store
from biblioticket.infrastructure.backups import backup


def test_reopen_lock_wal_and_backup(tmp_path):
    root = tmp_path / "almacén"
    store = Store(root)
    try:
        with pytest.raises(ValueError):
            Store(root)
        with store.engine.begin() as c:
            assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            assert c.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000
            assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
            c.exec_driver_sql("INSERT INTO configuracion VALUES ('demo','sintético')")
        evidence = root / "tickets/demo.txt"
        evidence.write_bytes(b"ejemplo ficticio")
        with pytest.raises(ValueError):
            backup(store, root)
        with pytest.raises(InterruptedError):
            backup(store, tmp_path, lambda: True)
        assert not list(tmp_path.glob("*.zip"))
        with zipfile.ZipFile(backup(store, tmp_path)) as z:
            manifest = json.loads(z.read("manifest.json"))
            assert manifest["schema"] == "0006"
            for name, digest in manifest["sha256"].items():
                assert hashlib.sha256(z.read(name)).hexdigest() == digest
            assert z.read("tickets/demo.txt") == evidence.read_bytes()
            restored = z.extract(DB.as_posix(), tmp_path / "restaurado")
            conn = sqlite3.connect(restored)
            try:
                assert conn.execute(
                    "select valor from configuracion where clave='demo'"
                ).fetchone() == ("sintético",)
            finally:
                conn.close()
    finally:
        store.close()
    reopened = Store(root)
    try:
        with reopened.engine.connect() as c:
            assert (
                c.exec_driver_sql(
                    "select valor from configuracion where clave='demo'"
                ).scalar()
                == "sintético"
            )
    finally:
        reopened.close()


def test_unrelated_directory(tmp_path):
    (tmp_path / "personal.txt").touch()
    with pytest.raises(ValueError):
        Store(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["personal.txt"]


def test_upgrade_keeps_preferences(tmp_path):
    root = tmp_path / "legacy"
    (root / DB).parent.mkdir(parents=True)
    conn = sqlite3.connect(root / DB)
    conn.executescript("""
        CREATE TABLE alembic_version(version_num TEXT PRIMARY KEY);
        INSERT INTO alembic_version VALUES ('0001');
        CREATE TABLE configuracion(clave TEXT PRIMARY KEY, valor TEXT NOT NULL);
        INSERT INTO configuracion VALUES ('demo', 'original');
    """)
    conn.close()
    store = Store(root)
    try:
        with store.engine.connect() as c:
            assert (
                c.exec_driver_sql(
                    "select valor from configuracion where clave='demo'"
                ).scalar()
                == "original"
            )
            assert (
                c.exec_driver_sql("select version_num from alembic_version").scalar()
                == "0006"
            )
    finally:
        store.close()

