# dev_assistant_pro/ui/panels/settings_panel_qt.py
import logging  # Adicionar import logging

# from PySide6.QtWidgets import QTabWidget, QWidget
from typing import Any, Dict, Optional, Tuple

from PyQt6.QtWidgets import QTabWidget, QWidget

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import (  # <--- ADICIONAR ApplicationConfig AQUI
    ApplicationConfig,
    LLMProviderConfig,
)

from .command_runner_panel_qt import CommandRunnerPanelQt

# Importar os sub-painéis
from .llm_config_panel_qt import LLMConfigPanelQt

logger = logging.getLogger("DevAssistantApp.UI.Panel")  # Adicionar logger


class SettingsPanelQt(QTabWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("SettingsPanelQt")

        self.llm_config_panel = LLMConfigPanelQt(app_state=self._app_state, parent=self)
        self.addTab(self.llm_config_panel, "⚙️ Config. LLM")

        self.command_runner_panel = CommandRunnerPanelQt(
            app_state=self._app_state, parent=self
        )  # app_state pode ser útil aqui também
        self.addTab(self.command_runner_panel, "▶️ Executar Cmd")

    def load_command_runner_config(self, commands_map: Dict[str, Dict[str, Any]]):
        if hasattr(self, "command_runner_panel") and self.command_runner_panel:
            self.command_runner_panel.load_allowed_commands(commands_map)
        else:
            logger.warning("SettingsPanelQt: CommandRunnerPanel não encontrado para carregar comandos.")

    def get_llm_configurations_from_ui(self) -> Optional[Tuple[str, LLMProviderConfig]]:
        if hasattr(self, "llm_config_panel") and self.llm_config_panel:
            return self.llm_config_panel.get_current_configurations()
        logger.warning("SettingsPanelQt: LLMConfigPanel não encontrado para obter configurações.")
        return None

    # Remover o type: ignore se o import resolver o problema
    def update_llm_configs_from_appstate(self, app_config_dto: Optional[ApplicationConfig]):
        if hasattr(self, "llm_config_panel") and self.llm_config_panel and app_config_dto:
            self.llm_config_panel.load_config_from_dto(app_config_dto)
        elif not app_config_dto:
            logger.debug("SettingsPanelQt: app_config_dto é None em update_llm_configs_from_appstate.")
        else:
            logger.warning("SettingsPanelQt: LLMConfigPanel não encontrado para atualizar com AppState.")

    def set_command_execution_ui_state(self, is_executing: bool):
        if hasattr(self, "command_runner_panel") and self.command_runner_panel:
            self.command_runner_panel.set_execution_state(is_executing)
        else:
            logger.warning("SettingsPanelQt: CommandRunnerPanel não encontrado para definir estado de execução.")
