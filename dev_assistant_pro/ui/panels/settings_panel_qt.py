# dev_assistant_pro/ui/panels/settings_panel_qt.py
import logging
from typing import Any, Dict, Optional, Tuple

from PyQt6.QtWidgets import QTabWidget, QWidget

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import (
    ApplicationConfig,
    LLMProviderConfig,
)

from .command_runner_panel_qt import CommandRunnerPanelQt  # Adicionado import
from .llm_config_panel_qt import LLMConfigPanelQt

logger = logging.getLogger("DevAssistantApp.UI.Panel")


class SettingsPanelQt(QTabWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("SettingsPanelQt")

        self.llm_config_panel = LLMConfigPanelQt(app_state=self._app_state, parent=self)
        self.addTab(self.llm_config_panel, "⚙️ Config. LLM")

        # Descomentado e instanciado
        self.command_runner_panel = CommandRunnerPanelQt(app_state=self._app_state, parent=self)
        self.addTab(self.command_runner_panel, "▶️ Executar Cmd")

    def load_command_runner_config(self, commands_map: Dict[str, Dict[str, Any]]):
        # Este método é chamado pelo UIManagerQt que por sua vez é chamado pelo MainWindow.
        # Agora o CommandRunnerPanel é um atributo direto.
        if self.command_runner_panel:
            self.command_runner_panel.load_allowed_commands(commands_map)
        else:
            logger.warning("SettingsPanelQt: CommandRunnerPanel não encontrado para carregar comandos.")

    def get_llm_configurations_from_ui(self) -> Optional[Tuple[str, LLMProviderConfig]]:
        if self.llm_config_panel:
            return self.llm_config_panel.get_current_configurations()
        logger.warning("SettingsPanelQt: LLMConfigPanel não encontrado para obter configurações.")
        return None

    def update_llm_configs_from_appstate(self, app_config_dto: Optional[ApplicationConfig]):
        if self.llm_config_panel and app_config_dto:
            self.llm_config_panel.load_config_from_dto(app_config_dto)
        elif not app_config_dto:
            logger.debug("SettingsPanelQt: app_config_dto é None em update_llm_configs_from_appstate.")
        # else: # Não precisa de warning se o painel não existe, apenas não faz nada
        # logger.warning("SettingsPanelQt: LLMConfigPanel não encontrado para atualizar com AppState.")

    def set_command_execution_ui_state(self, is_executing: bool):
        # Este método agora é redundante aqui, pois o MainController deve
        # interagir diretamente com o command_runner_panel se necessário,
        # ou o command_runner_panel deve observar o AppState.agent_is_busy.
        # Por enquanto, o MainController irá buscar o command_runner_panel
        # através deste SettingsPanelQt.
        if self.command_runner_panel:
            self.command_runner_panel.set_execution_state(is_executing)
        else:
            logger.warning("SettingsPanelQt: CommandRunnerPanel não encontrado para definir estado de execução.")
