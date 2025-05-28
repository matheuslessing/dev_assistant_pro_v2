# dev_assistant_pro/ui/ui_manager_qt.py
import logging
from typing import Optional

# from PySide6.QtWidgets import QWidget, QVBoxLayout, QSplitter, QTabWidget
from PyQt6.QtCore import Qt

# Qt Imports
from PyQt6.QtWidgets import QSplitter, QTabWidget, QVBoxLayout, QWidget

# from PySide6.QtCore import Qt
# AppState
from dev_assistant_pro.app_logic.app_state import AppState

# Importar painéis (serão criados nos próximos passos)
# from .panels.file_explorer_panel_qt import FileExplorerPanelQt
# from .panels.chat_panel_qt import ChatPanelQt
# from .panels.console_panel_qt import ConsolePanelQt
# from .panels.settings_panel_qt import SettingsPanelQt
# from .panels.plan_display_panel_qt import PlanDisplayPanelQt

logger = logging.getLogger("DevAssistantApp.UI")


class UIManagerQt(QWidget):  # UIManager agora é um QWidget que contém os painéis
    def __init__(self, parent: Optional[QWidget] = None, app_state: Optional[AppState] = None):
        super().__init__(parent)
        self._app_state = app_state

        # Referências aos painéis
        self.file_explorer_panel: Optional[QWidget] = None  # Substituir QWidget pelo tipo real do painel
        self.chat_panel: Optional[QWidget] = None
        self.console_panel: Optional[QWidget] = None
        self.settings_panel: Optional[QWidget] = None  # Este será um QTabWidget com Config/Cmd
        self.plan_display_panel: Optional[QWidget] = None  # Este será uma aba no painel de ações

        self._setup_main_layout()
        logger.debug("UIManagerQt inicializado (esqueleto).")

    def _setup_main_layout(self):
        """Configura o layout principal com QSplitters para painéis redimensionáveis."""
        main_layout = QVBoxLayout(self)  # Layout principal para este widget UIManager
        self.setLayout(main_layout)

        # Splitter principal (horizontal: Esquerda | Centro-Direita)
        h_splitter_main = QSplitter(Qt.Orientation.Horizontal, self)
        main_layout.addWidget(h_splitter_main)

        # --- Painel Esquerdo (File Explorer) ---
        # self.file_explorer_panel = FileExplorerPanelQt(app_state=self._app_state, parent=h_splitter_main)
        # h_splitter_main.addWidget(self.file_explorer_panel)
        # Placeholder:
        left_placeholder = QWidget(h_splitter_main)
        left_placeholder.setStyleSheet("background-color: #2a2a2a;")
        h_splitter_main.addWidget(left_placeholder)

        # --- Painel Centro-Direita (Vertical Splitter: Chat | Console) ---
        center_right_pane = QWidget(h_splitter_main)  # Widget para conter o splitter vertical
        center_right_layout = QVBoxLayout(center_right_pane)
        center_right_layout.setContentsMargins(0, 0, 0, 0)  # Remover margens internas
        v_splitter_chat_console = QSplitter(Qt.Orientation.Vertical, center_right_pane)
        center_right_layout.addWidget(v_splitter_chat_console)

        # Chat Panel (Topo do splitter vertical)
        # self.chat_panel = ChatPanelQt(app_state=self._app_state, parent=v_splitter_chat_console)
        # v_splitter_chat_console.addWidget(self.chat_panel)
        # Placeholder:
        chat_placeholder = QWidget(v_splitter_chat_console)
        chat_placeholder.setStyleSheet("background-color: #2e2e2e;")
        v_splitter_chat_console.addWidget(chat_placeholder)

        # Console Panel (Baixo do splitter vertical)
        # self.console_panel = ConsolePanelQt(app_state=self._app_state, parent=v_splitter_chat_console)
        # v_splitter_chat_console.addWidget(self.console_panel)
        # Placeholder:
        console_placeholder = QWidget(v_splitter_chat_console)
        console_placeholder.setStyleSheet("background-color: #252525;")
        v_splitter_chat_console.addWidget(console_placeholder)

        v_splitter_chat_console.setSizes([600, 200])  # Tamanhos iniciais para chat e console
        h_splitter_main.addWidget(center_right_pane)

        # --- Painel Direito (Ações & Configurações - QTabWidget) ---
        actions_config_tabs = QTabWidget(h_splitter_main)
        # self.settings_panel = SettingsPanelQt(app_state=self._app_state, parent=actions_config_tabs)
        # actions_config_tabs.addTab(self.settings_panel, "Config/Cmd")
        # self.plan_display_panel = PlanDisplayPanelQt(app_state=self._app_state, parent=actions_config_tabs)
        # actions_config_tabs.addTab(self.plan_display_panel, "Plano Projeto")
        # Placeholder:
        actions_placeholder = QWidget()
        actions_placeholder.setStyleSheet("background-color: #282828;")
        actions_config_tabs.addTab(actions_placeholder, "Ações/Config (WIP)")
        plan_placeholder = QWidget()
        plan_placeholder.setStyleSheet("background-color: #272727;")
        actions_config_tabs.addTab(plan_placeholder, "Plano (WIP)")

        h_splitter_main.addWidget(actions_config_tabs)

        # Definir tamanhos iniciais para o splitter principal
        # (Ex: 20% para esquerda, 50% para centro-direita, 30% para direita)
        total_width = self.parentWidget().width() if self.parentWidget() else 1500  # Aproximação
        h_splitter_main.setSizes([int(total_width * 0.20), int(total_width * 0.50), int(total_width * 0.30)])

        logger.info("Layout principal do UIManagerQt configurado (com placeholders).")

    # --- Getters para os painéis (serão usados pelo MainController/MainWindow) ---
    # def get_file_explorer(self) -> Optional[FileExplorerPanelQt]: return self.file_explorer_panel
    # def get_chat_panel(self) -> Optional[ChatPanelQt]: return self.chat_panel
    # def get_console_panel(self) -> Optional[ConsolePanelQt]: return self.console_panel
    # def get_settings_panel(self) -> Optional[SettingsPanelQt]: return self.settings_panel # O QTabWidget em si
    # def get_plan_display_panel(self) -> Optional[PlanDisplayPanelQt]: return self.plan_display_panel
