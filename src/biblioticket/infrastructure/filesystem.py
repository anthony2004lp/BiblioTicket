import ctypes
import os
import sys
from pathlib import Path


def resource_root() -> Path:
    """Raíz de recursos, también dentro de un ejecutable PyInstaller."""
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled)
    return Path(__file__).resolve().parents[3]


def checked(path: Path) -> Path:
    path = path.absolute()
    if ".." in path.parts or path.drive.startswith("\\\\"):
        raise ValueError("Seleccione una carpeta local.")
    for part in (*path.parents, path):
        if part.is_symlink() or part.is_junction():
            raise ValueError("Seleccione una ruta sin enlaces ni uniones.")
    if os.name == "nt" and ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (
        2,
        3,
    ):
        raise ValueError("Seleccione un disco local.")
    return path
