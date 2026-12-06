from pathlib import Path
from shutil import disk_usage
from threading import RLock

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from PySide6.QtCore import QLockFile
from sqlalchemy import URL, create_engine, event, inspect

from biblioticket.infrastructure.filesystem import checked, resource_root

from .knowledge import Knowledge
from .reminders import Reminders
from .search import Search
from .tickets import Tickets

DB = Path("database/biblioticket.db")
FOLDERS = (
    "database",
    "tickets",
    "conocimiento",
    "importaciones",
    "reportes",
    "logs",
    "staging",
)


class Store:
    def __init__(self, root, *, require_existing=False):
        self.root = checked(Path(root))
        if require_existing and not checked(self.root / DB).is_file():
            raise ValueError(
                f"Falta la base de datos en {self.root / DB}. "
                "Reconecte el disco o elija otro almacén verificado."
            )
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = QLockFile(str(checked(self.root / ".biblioticket.lock")))
        self.lock.setStaleLockTime(0)
        if not self.lock.tryLock(0):
            raise ValueError("Almacén ocupado o sin permiso de escritura.")
        self.engine = None
        try:
            self.initialize()
            self.mutation_lock = RLock()
            self.tickets = Tickets(self)
            self.search = Search(self)
            self.knowledge = Knowledge(self)
            self.reminders = Reminders(self)
            self._assistant = None
            self.tickets.recover()
            self.knowledge.ensure_current()
            with self.engine.begin() as conn:
                conn.exec_driver_sql(
                    "UPDATE lotes_importacion SET estado='Interrumpido' WHERE estado='En curso'"
                )
                conn.exec_driver_sql(
                    "UPDATE items_importacion SET resultado='Error',detalle='Interrumpido antes del commit' WHERE resultado='Preparando'"
                )
        except Exception:
            self.close()
            raise

    def initialize(self):
        db = checked(self.root / DB)
        existing = db.exists()
        if not existing and any(
            p.name != ".biblioticket.lock" for p in self.root.iterdir()
        ):
            raise ValueError("Elija una carpeta vacía o un almacén BiblioTicket.")
        if disk_usage(self.root).free < 1024 * 1024:
            raise ValueError("Espacio insuficiente para inicializar.")
        for folder in FOLDERS:
            checked(self.root / folder)
        db.parent.mkdir(exist_ok=True)
        for suffix in ("-wal", "-shm", "-journal"):
            checked(Path(str(db) + suffix))
        self.engine = create_engine(URL.create("sqlite", database=str(db)))

        @event.listens_for(self.engine, "connect")
        def configure(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")

        config = Config(str(resource_root() / "alembic.ini"))
        scripts = ScriptDirectory.from_config(config)
        with self.engine.begin() as conn:
            if existing:
                if not {"alembic_version", "configuracion"}.issubset(
                    inspect(conn).get_table_names()
                ):
                    raise ValueError("Base de datos incompatible.")
                if conn.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one() not in {
                    rev.revision for rev in scripts.walk_revisions()
                }:
                    raise ValueError("Versión de almacén incompatible.")
            if conn.exec_driver_sql("PRAGMA journal_mode=WAL").scalar_one() != "wal":
                raise ValueError("No se pudo habilitar WAL en el disco seleccionado.")
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            if conn.exec_driver_sql("PRAGMA integrity_check").scalars().all() != ["ok"]:
                raise ValueError(
                    "SQLite detectó daños. Conserve el almacén y revise sus respaldos."
                )
            if conn.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise ValueError(
                    "Se detectaron referencias inválidas. Revise sus respaldos."
                )
            if not conn.exec_driver_sql(
                "SELECT valor FROM configuracion WHERE clave='almacen_uuid'"
            ).scalar_one_or_none():
                raise ValueError(
                    "Falta la identidad del almacén. Revise sus respaldos."
                )
        for folder in FOLDERS:
            (self.root / folder).mkdir(exist_ok=True)

    def close(self):
        if self.engine is not None:
            self.engine.dispose()
        self.lock.unlock()

    @property
    def assistant(self):
        if self._assistant is None:
            from .assistant import Assistant

            self._assistant = Assistant(self)
        return self._assistant

    def setting(self, key, default=""):
        with self.engine.connect() as c:
            value = c.exec_driver_sql(
                "SELECT valor FROM configuracion WHERE clave=?", (key,)
            ).scalar()
        return default if value is None else value

    def set_setting(self, key, value):
        with self.mutation_lock, self.engine.begin() as c:
            c.exec_driver_sql(
                "INSERT INTO configuracion(clave,valor) VALUES (?,?) "
                "ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor",
                (key, str(value)),
            )
