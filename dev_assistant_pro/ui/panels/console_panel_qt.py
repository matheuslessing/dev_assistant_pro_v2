# dev_assistant_pro/ui/panels/console_panel_qt.py
# from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from typing import Optional

from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from dev_assistant_pro.app_logic.app_state import AppState


class ConsolePanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("ConsolePanelQt")

        layout = QVBoxLayout(self)
        label = QLabel("Console Panel (WIP)")
        layout.addWidget(label)
        self.setLayout(layout)

    def add_message(self, text: str, tag: str):  # Adicionado tipo
        # Placeholder
        pass
