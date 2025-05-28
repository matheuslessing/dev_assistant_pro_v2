# dev_assistant_pro/ui/ui_manager_qt.py
import logging
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QSplitter, QTabWidget, QWidget  # Adicionado QLabel

from dev_assistant_pro.app_logic.app_state import AppState

from .panels.chat_panel_qt import ChatPanelQt
from .panels.console_panel_qt import ConsolePanelQt
from .panels.file_explorer_panel_qt import FileExplorerPanelQt

# Importar os painéis que acabamos de criar (esqueletos)
from .panels.plan_display_panel_qt import PlanDisplayPanelQt
from .panels.settings_panel_qt import SettingsPanelQt  # Este é o QTabWidget

logger = logging.getLogger("DevAssistantApp.UI")


class UIManagerQt(QWidget):
    def __init__(self, parent: Optional[QWidget] = None, app_state: Optional[AppState] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("UIManagerQt")

        # Referências aos painéis
        self.file_explorer_panel: Optional[FileExplorerPanelQt] = None
        self.chat_panel: Optional[ChatPanelQt] = None
        self.console_panel: Optional[ConsolePanelQt] = None
        self.actions_config_tabs: Optional[QTabWidget] = None  # Para o painel direito
        self.settings_tab_panel: Optional[SettingsPanelQt] = None  # O conteúdo da aba "Config/Cmd"
        self.plan_display_tab_panel: Optional[PlanDisplayPanelQt] = None  # O conteúdo da aba "Plano Projeto"

        self._setup_main_layout()
        logger.debug("UIManagerQt inicializado com layout principal.")

    def _setup_main_layout(self):
        main_h_layout = QHBoxLayout(self)  # Layout horizontal principal para o UIManagerQt
        self.setLayout(main_h_layout)
        main_h_layout.setContentsMargins(0, 0, 0, 0)  # Sem margens externas para o UIManager
        main_h_layout.setSpacing(5)

        # Splitter principal (horizontal: Esquerda | Centro-Direita)
        h_splitter_main = QSplitter(Qt.Orientation.Horizontal)
        main_h_layout.addWidget(h_splitter_main)  # Adicionar ao layout do UIManagerQt

        # --- Painel Esquerdo (File Explorer) ---
        self.file_explorer_panel = FileExplorerPanelQt(app_state=self._app_state)  # Instanciar
        h_splitter_main.addWidget(self.file_explorer_panel)

        # --- Painel Centro (Vertical Splitter: Chat | Console) ---
        center_v_splitter = QSplitter(Qt.Orientation.Vertical)

        self.chat_panel = ChatPanelQt(app_state=self._app_state)  # Instanciar
        center_v_splitter.addWidget(self.chat_panel)

        self.console_panel = ConsolePanelQt(app_state=self._app_state)
        center_v_splitter.addWidget(self.console_panel)

        center_v_splitter.setSizes([600, 200])  # Tamanhos iniciais para chat e console
        h_splitter_main.addWidget(center_v_splitter)

        # --- Painel Direito (Ações & Configurações - QTabWidget) ---
        self.actions_config_tabs = QTabWidget()

        # Aba 1: Configurações e Comandos
        self.settings_tab_panel = SettingsPanelQt(app_state=self._app_state)  # SettingsPanelQt é um QTabWidget

        # O actions_config_tabs agora é o painel de abas principal do lado direito
        self.actions_config_tabs = QTabWidget()
        self.actions_config_tabs.addTab(
            self.settings_tab_panel, "⚙️ Config/Cmd"
        )  # Adiciona SettingsPanelQt como uma aba

        # A aba "Plano Projeto" será adicionada aqui também
        self.plan_display_tab_panel = PlanDisplayPanelQt(app_state=self._app_state)
        self.actions_config_tabs.addTab(self.plan_display_tab_panel, "📋 Plano Projeto")

        h_splitter_main.addWidget(self.actions_config_tabs)

        # Definir tamanhos iniciais para o splitter principal
        # (Ex: 20% para esquerda, 50% para centro, 30% para direita)
        # Estes são apenas valores iniciais, o usuário pode redimensionar.
        # Obter a largura do pai pode ser complicado aqui se o UIManagerQt ainda não tem um pai visível.
        # Vamos usar proporções relativas.
        h_splitter_main.setStretchFactor(0, 2)  # File Explorer - 20%
        h_splitter_main.setStretchFactor(1, 5)  # Chat/Console - 50%
        h_splitter_main.setStretchFactor(2, 3)  # Ações/Config - 30%
        # Ou definir tamanhos fixos iniciais se preferir:
        # h_splitter_main.setSizes([300, 750, 450])

        logger.info("Layout principal do UIManagerQt configurado com painéis reais (esqueletos).")

    # --- Getters para os painéis (serão usados pelo MainController/MainWindow) ---
    def get_file_explorer(self) -> Optional[FileExplorerPanelQt]:
        return self.file_explorer_panel

    def get_chat_panel(self) -> Optional[ChatPanelQt]:
        return self.chat_panel

    def get_console_panel(self) -> Optional[ConsolePanelQt]:
        return self.console_panel

    def get_actions_config_tabs(self) -> Optional[QTabWidget]:
        return self.actions_config_tabs

    def get_settings_tab_panel(self) -> Optional[SettingsPanelQt]:
        return self.settings_tab_panel

    def get_plan_display_tab_panel(self) -> Optional[PlanDisplayPanelQt]:
        return self.plan_display_tab_panel
