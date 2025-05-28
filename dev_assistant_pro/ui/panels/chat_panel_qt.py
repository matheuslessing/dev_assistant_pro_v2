# dev_assistant_pro/ui/panels/chat_panel_qt.py
# from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from typing import List, Optional  # Adicionado List, Dict

from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ChatMessage


class ChatPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("ChatPanelQt")

        layout = QVBoxLayout(self)
        label = QLabel("Chat Panel (WIP)")
        layout.addWidget(label)
        self.setLayout(layout)

    def set_input_enabled(self, enabled: bool):
        # Placeholder
        pass

    def repopulate_messages(self, messages: List[ChatMessage]):  # Adicionado tipo
        # Placeholder
        pass
