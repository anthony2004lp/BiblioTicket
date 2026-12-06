from functools import partial

from PySide6.QtCore import QEventLoop, Qt, QThread
from PySide6.QtWidgets import QProgressDialog


class FileWork(QThread):
    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.error = None
        self.result = None

    def run(self):
        try:
            self.result = self.operation()
        except Exception as exc:  # noqa: BLE001 - propagate the original error to the caller
            self.error = exc


def perform(parent, function, *args, **kwargs):
    worker = FileWork(partial(function, *args, **kwargs))
    progress = QProgressDialog("Actualizando el almacén…", "", 0, 0, parent)
    progress.setWindowTitle("BiblioTicket")
    progress.setMinimumWidth(360)
    progress.setWindowModality(Qt.ApplicationModal)
    progress.setCancelButton(None)
    progress.setWindowFlag(Qt.WindowCloseButtonHint, False)
    loop = QEventLoop()
    worker.finished.connect(loop.quit)
    progress.show()
    worker.start()
    loop.exec()
    worker.wait()
    progress.close()
    if worker.error:
        raise worker.error
    return worker.result
