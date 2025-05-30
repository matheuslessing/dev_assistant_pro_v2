# dev_assistant_pro/ui/ui_manager_qt.py
import logging
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QSplitter,  # Adicionado QPushButton
    QTabWidget,
    QVBoxLayout,
    QWidget,  # Adicionado QHBoxLayout
)

from dev_assistant_pro.app_logic import signals as app_signals  # Para o botão de salvar
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.ui.theme import material_symbols  # Adicionar import

from .panels.chat_panel_qt import ChatPanelQt
from .panels.console_panel_qt import ConsolePanelQt
from .panels.file_explorer_panel_qt import FileExplorerPanelQt
from .panels.plan_display_panel_qt import PlanDisplayPanelQt
from .panels.settings_panel_qt import SettingsPanelQt

logger = logging.getLogger("DevAssistantApp.UI")


class UIManagerQt(QWidget):
    def __init__(self, parent: Optional[QWidget] = None, app_state: Optional[AppState] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("UIManagerQt")

        self.file_explorer_panel: Optional[FileExplorerPanelQt] = None
        self.chat_panel: Optional[ChatPanelQt] = None
        self.console_panel: Optional[ConsolePanelQt] = None
        self.actions_config_tabs: Optional[QTabWidget] = None
        self.settings_tab_panel: Optional[SettingsPanelQt] = None
        self.plan_display_tab_panel: Optional[PlanDisplayPanelQt] = None
        self.save_all_button: Optional[QPushButton] = None  # Referência para o botão

        self._setup_main_layout()
        logger.debug("UIManagerQt inicializado com layout principal.")

    def _setup_main_layout(self):
        main_h_layout = QHBoxLayout(self)
        self.setLayout(main_h_layout)
        main_h_layout.setContentsMargins(0, 0, 0, 0)
        main_h_layout.setSpacing(5)

        h_splitter_main = QSplitter(Qt.Orientation.Horizontal)
        main_h_layout.addWidget(h_splitter_main)

        # --- Painel Esquerdo (File Explorer) ---
        self.file_explorer_panel = FileExplorerPanelQt(app_state=self._app_state)
        h_splitter_main.addWidget(self.file_explorer_panel)

        # --- Painel Centro (Vertical Splitter: Chat | Console) ---
        center_v_splitter = QSplitter(Qt.Orientation.Vertical)
        self.chat_panel = ChatPanelQt(app_state=self._app_state)
        center_v_splitter.addWidget(self.chat_panel)
        self.console_panel = ConsolePanelQt(app_state=self._app_state)
        center_v_splitter.addWidget(self.console_panel)
        center_v_splitter.setSizes([600, 200])
        h_splitter_main.addWidget(center_v_splitter)

        # --- Painel Direito (Ações & Configurações - Layout Vertical com Abas e Botão) ---
        right_panel_container = QWidget()  # Container para o QTabWidget e o botão
        right_panel_layout = QVBoxLayout(right_panel_container)
        right_panel_layout.setContentsMargins(0, 0, 0, 0)
        right_panel_layout.setSpacing(5)

        self.actions_config_tabs = QTabWidget()
        self.settings_tab_panel = SettingsPanelQt(app_state=self._app_state)
        self.actions_config_tabs.addTab(self.settings_tab_panel, "⚙️ Config/Cmd")
        self.plan_display_tab_panel = PlanDisplayPanelQt(app_state=self._app_state)
        self.actions_config_tabs.addTab(self.plan_display_tab_panel, "📋 Plano Projeto")

        right_panel_layout.addWidget(self.actions_config_tabs, 1)  # O 1 faz as abas expandirem

        # Botão Salvar Estado e Configs
        self.save_all_button = QPushButton(f"{material_symbols.ICON_SAVE}  Salvar Estado e Configs")  # Nova linha
        self.save_all_button.setObjectName("SaveAllButton")
        # Conectar o clique a um sinal Blinker que o MainController tratará
        self.save_all_button.clicked.connect(self._emit_save_all_requested_signal)
        right_panel_layout.addWidget(self.save_all_button)  # Adicionar abaixo das abas

        h_splitter_main.addWidget(right_panel_container)  # Adicionar o container do painel direito ao splitter

        h_splitter_main.setStretchFactor(0, 2)
        h_splitter_main.setStretchFactor(1, 5)
        h_splitter_main.setStretchFactor(2, 3)  # O painel direito (container)

        logger.info("Layout principal do UIManagerQt configurado com painéis e botão Salvar.")

    def _emit_save_all_requested_signal(self):
        """Emite o sinal para salvar todas as configurações e estado."""
        logger.debug("UIManagerQt: Botão Salvar Tudo clicado, emitindo sinal.")
        # O MainController precisará obter as configs da UI (LLMConfigPanel)
        # antes de chamar o serviço de salvamento.
        # Este sinal apenas indica a intenção.
        app_signals.save_application_config_requested.send(
            self
        )  # Usar o sinal existente ou criar um novo mais específico

    # ... (Getters como antes) ...
    def get_file_explorer(self) -> Optional[FileExplorerPanelQt]:
        return self.file_explorer_panel

    def get_chat_panel(self) -> Optional[ChatPanelQt]:
        return self.chat_panel

    def get_console_panel(self) -> Optional[ConsolePanelQt]:
        return self.console_panel

    def get_actions_config_tabs(self) -> Optional[QTabWidget]:
        return self.actions_config_tabs

    # Getter para o SettingsPanelQt (que é uma aba, mas também um QTabWidget)
    def get_settings_tab_panel(self) -> Optional[SettingsPanelQt]:
        return self.settings_tab_panel

    def get_plan_display_tab_panel(self) -> Optional[PlanDisplayPanelQt]:
        return self.plan_display_tab_panel

    def get_save_all_button(self) -> Optional[QPushButton]:
        return self.save_all_button
