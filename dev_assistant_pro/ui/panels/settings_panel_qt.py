# dev_assistant_pro/ui/panels/settings_panel_qt.py
# from PySide6.QtWidgets import QTabWidget, QWidget, QVBoxLayout, QLabel
import logging
from typing import Optional

from PyQt6.QtWidgets import QLabel, QTabWidget, QVBoxLayout, QWidget

from dev_assistant_pro.app_logic.app_state import AppState

logger = logging.getLogger("DevAssistantApp.UI.Dialog")


# Placeholder para os sub-painéis
class LLMConfigPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        logger.info(app_state)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("LLM Config (WIP)"))
        self.setLayout(layout)


class CommandRunnerPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        logger.info(app_state)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Command Runner (WIP)"))
        self.setLayout(layout)


class SettingsPanelQt(QTabWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("SettingsPanelQt")

        self.llm_config_panel = LLMConfigPanelQt(app_state, self)
        self.command_runner_panel = CommandRunnerPanelQt(app_state, self)

        self.addTab(self.llm_config_panel, "Config. LLM")
        self.addTab(self.command_runner_panel, "Executar Cmd")
