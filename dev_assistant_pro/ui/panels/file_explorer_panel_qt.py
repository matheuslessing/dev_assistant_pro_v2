# dev_assistant_pro/ui/panels/file_explorer_panel_qt.py
# from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from typing import Optional

from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from dev_assistant_pro.app_logic.app_state import AppState


class FileExplorerPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("FileExplorerPanelQt")  # Para QSS e identificação

        layout = QVBoxLayout(self)
        label = QLabel("File Explorer Panel (WIP)")
        layout.addWidget(label)
        self.setLayout(layout)
