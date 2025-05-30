# dev_assistant_pro/ui/panels/settings_panel_qt.py
import logging
from typing import Optional, Tuple

from PyQt6.QtWidgets import QTabWidget, QWidget

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import (
    ApplicationConfig,
    LLMProviderConfig,
)

from .llm_config_panel_qt import LLMConfigPanelQt

logger = logging.getLogger("DevAssistantApp.UI.Panel")


class SettingsPanelQt(QTabWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("SettingsPanelQt")

        self.llm_config_panel = LLMConfigPanelQt(app_state=self._app_state, parent=self)
        self.addTab(self.llm_config_panel, "⚙️ Config. LLM")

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
