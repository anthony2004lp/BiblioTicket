import argparse
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from . import __version__
from .application.store import Store
from .infrastructure.filesystem import checked
from .ui.window import Window


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--seleccionar", action="store_true", help="Elegir almacén al iniciar"
    )
    parser.add_argument(
        "--version", action="version", version=f"BiblioTicket {__version__}"
    )
    args = parser.parse_args()
    app = QApplication([])
    prefs = QSettings(
        str(Path(os.environ["LOCALAPPDATA"]) / "BiblioTicket" / "preferencias.ini"),
        QSettings.Format.IniFormat,
    )
    return run(app, prefs, args.seleccionar)


def run(app, prefs, select=False):
    previous = prefs.value("almacen")
    root = None if select else previous
    while True:
        if not root:
            QMessageBox.information(
                None,
                "Bienvenido a BiblioTicket",
                "Seleccione o cree una carpeta local para guardar su información. "
                "BiblioTicket creará automáticamente la base SQLite y sus carpetas. "
                "Los datos permanecerán en este equipo y no necesita instalar un servidor. "
                "Puede elegir otro almacén al iniciar con --seleccionar.",
            )
            root = QFileDialog.getExistingDirectory(
                None, "Seleccione una carpeta local vacía o un almacén existente"
            )
            if not root:
                return 0
        try:
            store = Store(
                root, require_existing=bool(previous and Path(root) == Path(previous))
            )
            break
        except Exception as exc:  # noqa: BLE001 - allow choosing a different store
            message = (
                str(exc)
                if isinstance(exc, ValueError)
                else "No se pudo inicializar la base. Compruebe permisos, espacio y disco. Si la base está dañada, conserve el original y revise sus respaldos."
            )
            QMessageBox.warning(None, "No se pudo abrir el almacén", message)
            root = None
    handler = None
    try:
        handler = RotatingFileHandler(
            checked(store.root / "logs/biblioticket.log"),
            maxBytes=262144,
            backupCount=3,
        )
        logging.getLogger().addHandler(handler)
        prefs.setValue("almacen", str(store.root))
        prefs.sync()
        if prefs.status() != QSettings.Status.NoError:
            raise OSError("Preferencias inaccesibles")
        window = Window(store, prefs)
        window.show()
        return app.exec()
    except OSError:
        QMessageBox.critical(
            None,
            "Error de inicio",
            "Compruebe los permisos de los logs y de las preferencias locales.",
        )
        return 1
    finally:
        if handler:
            logging.getLogger().removeHandler(handler)
            handler.close()
        store.close()
