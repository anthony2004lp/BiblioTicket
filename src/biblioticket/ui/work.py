from functools import partial

from PySide6.QtCore import QEventLoop, QObject, Qt, QThread, Signal, Slot
from PySide6.QtWidgets import QProgressDialog


class FileWork(QThread):
    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.error = None
        self.result = None

    def run(self):
        try:
            self.result = self.operation()
        except Exception as exc:  # noqa: BLE001 - propagate the original error to the caller
            self.error = exc


class LatestRead(QObject):
    """Conserva como máximo una lectura en curso y la última solicitada."""

    ready = Signal(object)
    failed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.worker = None
        self.pending = None
        self.closed = False

    def request(self, operation):
        if self.closed:
            return
        if self.worker is not None:
            self.pending = operation
        else:
            self.start(operation)

    def start(self, operation):
        self.worker = FileWork(operation, self)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    @Slot()
    def finished(self):
        worker = self.worker
        self.worker = None
        worker.deleteLater()
        if self.closed:
            return
        if self.pending is not None:
            operation, self.pending = self.pending, None
            self.start(operation)
        elif worker.error is not None:
            self.failed.emit()
        else:
            self.ready.emit(worker.result)

    def stop(self):
        self.closed = True
        self.pending = None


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
