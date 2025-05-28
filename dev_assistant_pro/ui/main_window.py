# dev_assistant_pro/ui/main_window.py
import logging
from typing import Any, Optional  # Adicionado Any

from PyQt6.QtCore import QTimer, pyqtSlot
from PyQt6.QtWidgets import QMainWindow, QStatusBar, QWidget  # Adicionado QLabel

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ApplicationConfig, ChatSession, ConsoleMessage

# Importar UIManagerQt
from .ui_manager_qt import UIManagerQt

logger = logging.getLogger("DevAssistantApp.UI")


class MainWindow(QMainWindow):
    def __init__(self, app_state: AppState, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.ui_manager: Optional[UIManagerQt] = None  # Agora é UIManagerQt

        self._status_bar_timer: Optional[QTimer] = None

        self._init_ui()
        self.update_title()
        logger.debug("MainWindow inicializada.")

    def _init_ui(self):
        self.setWindowTitle("Dev Assistant Pro")
        self.setGeometry(100, 100, 1500, 950)

        # UIManagerQt será o widget central
        self.ui_manager = UIManagerQt(app_state=self._app_state)
        self.setCentralWidget(self.ui_manager)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Pronto.")

        logger.info("UI da MainWindow inicializada com UIManagerQt.")

    def update_title(self):
        base_title = "Dev Assistant Pro"
        if self._app_state.active_chat_session:
            session_name = self._app_state.active_chat_session.name
            session_id = self._app_state.current_session_id
            self.setWindowTitle(f"{base_title} - {session_name} (Sessão ID: {session_id})")
        else:
            self.setWindowTitle(f"{base_title} - Nenhuma Sessão Ativa")

    @pyqtSlot(object)  # Usar 'object' para o payload do listener do AppState
    def on_active_session_changed(self, payload: Any):  # Payload é ChatSession ou None
        active_session: Optional[ChatSession] = payload
        logger.debug(f"MainWindow: Sessão ativa mudou para ID {active_session.id if active_session else 'None'}")
        self.update_title()
        if self.ui_manager and self.ui_manager.file_explorer_panel:  # Adicionar esta chamada
            self.ui_manager.file_explorer_panel.on_active_session_changed_from_appstate(active_session)
        if self.ui_manager and self.ui_manager.chat_panel:
            self.ui_manager.chat_panel.repopulate_messages(active_session.messages if active_session else [])
        if self.ui_manager and self.ui_manager.plan_display_tab_panel:  # Corrigido para _tab_panel
            self.ui_manager.plan_display_tab_panel.display_plan(
                active_session.development_plan if active_session else None
            )
        # TODO: Atualizar FileExplorer com o CWD da sessão e contexto de arquivos

    @pyqtSlot(object)
    def on_application_config_changed(self, payload: Any):  # Payload é ApplicationConfig ou None
        app_config: Optional[ApplicationConfig] = payload
        logger.debug("MainWindow: Configuração da aplicação mudou.")
        if (
            self.ui_manager
            and self.ui_manager.settings_tab_panel
            and hasattr(self.ui_manager.settings_tab_panel, "llm_config_panel")
            and self.ui_manager.settings_tab_panel.llm_config_panel
            and hasattr(self.ui_manager.settings_tab_panel.llm_config_panel, "load_config_from_dto")
            and app_config
        ):  # Supondo que LLMConfigPanelQt terá este método
            self.ui_manager.settings_tab_panel.llm_config_panel.load_config_from_dto(app_config)

    @pyqtSlot(bool)
    def on_agent_busy_status_changed(self, is_busy: bool):
        logger.debug(f"MainWindow: Status 'agent_is_busy' mudou para {is_busy}.")
        if self.ui_manager and self.ui_manager.chat_panel:
            self.ui_manager.chat_panel.set_input_enabled(not is_busy)
        # A barra de status é atualizada por on_status_bar_message_update

    @pyqtSlot(object)  # Payload é a tupla (message, clear_after, timestamp)
    def on_status_bar_message_update(self, payload: Any):
        if not isinstance(payload, tuple) or len(payload) < 2:
            return
        message_str: Optional[str] = payload[0]
        clear_after_ms: Optional[int] = payload[1]

        msg_to_show = message_str if message_str is not None else "Pronto"
        clear_duration = clear_after_ms if clear_after_ms is not None else 0

        logger.debug(f"MainWindow: Atualizando barra de status: '{msg_to_show}', clear_after: {clear_duration}ms")
        self.status_bar.showMessage(msg_to_show)

        if self._status_bar_timer:
            self._status_bar_timer.stop()
            self._status_bar_timer.deleteLater()
            self._status_bar_timer = None

        if clear_duration > 0:
            self._status_bar_timer = QTimer(self)
            self._status_bar_timer.setSingleShot(True)
            self._status_bar_timer.timeout.connect(lambda: self.status_bar.showMessage("Pronto."))
            self._status_bar_timer.start(clear_duration)
        elif clear_duration == 0:
            self.status_bar.showMessage("Pronto.")

    @pyqtSlot(object)  # Payload é ConsoleMessage DTO
    def on_console_message_added(self, payload: Any):
        if not isinstance(payload, ConsoleMessage):
            return
        console_msg_dto: ConsoleMessage = payload
        logger.debug(f"MainWindow: Nova mensagem para console [{console_msg_dto.tag}]: {console_msg_dto.text[:70]}...")
        if self.ui_manager and self.ui_manager.console_panel:
            self.ui_manager.console_panel.add_message(console_msg_dto.text, console_msg_dto.tag)

    def closeEvent(self, event: Any):  # QCloseEvent
        logger.info("MainWindow: Evento de fechamento recebido.")
        # O MainController.on_application_quit (conectado a QApplication.aboutToQuit)
        # cuidará do salvamento. Apenas aceitamos o evento aqui.
        event.accept()
