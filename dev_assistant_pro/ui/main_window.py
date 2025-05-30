# dev_assistant_pro/ui/main_window.py
import logging
from pathlib import Path
from typing import Any, Optional  # Adicionado Any

from PyQt6.QtCore import QTimer
from PyQt6.QtCore import pyqtSignal as QtSignal
from PyQt6.QtCore import pyqtSlot as QtSlot
from PyQt6.QtGui import QIcon  # Adicionar import
from PyQt6.QtWidgets import QMainWindow, QStatusBar, QWidget

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ApplicationConfig, ChatSession, ConsoleMessage, DevelopmentPlan

# Importar UIManagerQt
from .ui_manager_qt import UIManagerQt

logger = logging.getLogger("DevAssistantApp.UI")


class MainWindow(QMainWindow):
    signal_update_status_bar = QtSignal(str, object)  # message, clear_after (object para Optional[int])
    signal_update_agent_busy_status = QtSignal(bool)
    signal_add_console_message = QtSignal(object)  # ConsoleMessage DTO
    signal_refresh_chat_display = QtSignal(object)  # List[ChatMessage] DTO
    signal_refresh_plan_display = QtSignal(object)  # DevelopmentPlan DTO
    signal_refresh_context_balloons = QtSignal(object)  # List[Path]
    signal_update_llm_config_display = QtSignal(object)  # ApplicationConfig DTO
    signal_update_window_title = QtSignal()

    def set_window_icon_custom(self):  # NOVO MÉTODO
        """Define o ícone da janela principal."""
        try:
            # Ajuste este caminho conforme a localização real do seu ícone
            # e a localização do arquivo main_window.py.
            # Se main_window.py está em dev_assistant_pro/ui/ e o ícone em dev_assistant_pro/resources/icons/
            icon_path = Path(__file__).parent.parent / "resources" / "icons" / "robo.png"
            if icon_path.exists():
                self.setWindowIcon(QIcon(str(icon_path)))
                logger.info(f"Ícone da MainWindow definido a partir de: {icon_path}")
            else:
                logger.warning(f"Arquivo de ícone não encontrado para MainWindow em: {icon_path}")
        except Exception as e_icon:
            logger.error(f"Erro ao tentar definir o ícone da MainWindow: {e_icon}", exc_info=True)

    def __init__(self, app_state: AppState, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.ui_manager: Optional[UIManagerQt] = None  # Agora é UIManagerQt
        self._status_bar_timer: Optional[QTimer] = None
        self._connect_internal_qt_signals()
        self._init_ui()
        self.update_title()
        self.set_window_icon_custom()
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

    def on_active_session_changed(self, payload: Any):  # Chamado pelo AppState listener
        active_session: Optional[ChatSession] = payload if isinstance(payload, ChatSession) else None
        logger.debug(f"MainWindow: Sessão ativa mudou (listener): ID {active_session.id if active_session else 'None'}")
        self.signal_update_window_title.emit()
        if self.ui_manager:
            if self.ui_manager.file_explorer_panel:
                # Este método do painel deve ser seguro para threads ou também usar sinais Qt internos
                self.ui_manager.file_explorer_panel.on_active_session_changed_from_appstate(active_session)

            # Emitir sinais para atualizar chat e plano
            self.signal_refresh_chat_display.emit(active_session.messages if active_session else [])
            self.signal_refresh_context_balloons.emit(active_session.context_file_paths if active_session else [])
            self.signal_refresh_plan_display.emit(active_session.development_plan if active_session else None)

    def on_application_config_changed(self, payload: Any):
        app_config: Optional[ApplicationConfig] = payload if isinstance(payload, ApplicationConfig) else None
        logger.debug("MainWindow: Configuração da aplicação mudou (listener).")
        self.signal_update_llm_config_display.emit(app_config)

    def on_agent_busy_status_changed(self, is_busy: bool):  # Chamado pelo AppState listener
        logger.debug(f"MainWindow: Status 'agent_is_busy' mudou para {is_busy} (listener).")
        self.signal_update_agent_busy_status.emit(is_busy)

    def on_status_bar_message_update(self, payload: Any):  # Chamado pelo AppState listener
        if not isinstance(payload, tuple) or len(payload) < 2:
            return
        message_str: Optional[str] = payload[0]
        clear_after_ms: Optional[int] = payload[1]
        self.signal_update_status_bar.emit(message_str or "Pronto", clear_after_ms if clear_after_ms is not None else 0)

    def on_console_message_added(self, payload: Any):  # Chamado pelo AppState listener
        if not isinstance(payload, ConsoleMessage):
            return
        self.signal_add_console_message.emit(payload)

    def closeEvent(self, event: Any):  # QCloseEvent
        logger.info("MainWindow: Evento de fechamento recebido.")
        # O MainController.on_application_quit (conectado a QApplication.aboutToQuit)
        # cuidará do salvamento. Apenas aceitamos o evento aqui.
        event.accept()

    def _connect_internal_qt_signals(self):
        """Conecta os sinais Qt internos aos slots que realmente atualizam a UI."""
        self.signal_update_status_bar.connect(self._slot_update_status_bar)
        self.signal_update_agent_busy_status.connect(self._slot_update_agent_busy_status)
        self.signal_add_console_message.connect(self._slot_add_console_message)
        self.signal_refresh_chat_display.connect(self._slot_refresh_chat_display)
        self.signal_refresh_plan_display.connect(self._slot_refresh_plan_display)
        self.signal_refresh_context_balloons.connect(self._slot_refresh_context_balloons)
        self.signal_update_llm_config_display.connect(self._slot_update_llm_config_display)
        self.signal_update_window_title.connect(self.update_title)

    @QtSlot(str, object)  # message, clear_after
    def _slot_update_status_bar(self, message: str, clear_after_obj: object):
        clear_after_ms = int(clear_after_obj) if isinstance(clear_after_obj, (int, float)) else 0
        logger.debug(f"MainWindow (Slot): Atualizando barra de status: '{message}', clear_after: {clear_after_ms}ms")
        self.status_bar.showMessage(message)
        # ... (lógica do QTimer como antes) ...
        if self._status_bar_timer:
            self._status_bar_timer.stop()
            self._status_bar_timer.deleteLater()
            self._status_bar_timer = None
        if clear_after_ms > 0:
            self._status_bar_timer = QTimer(self)
            self._status_bar_timer.setSingleShot(True)
            self._status_bar_timer.timeout.connect(lambda: self.status_bar.showMessage("Pronto."))
            self._status_bar_timer.start(clear_after_ms)
        elif clear_after_ms == 0:
            self.status_bar.showMessage("Pronto.")

    @QtSlot(bool)
    def _slot_update_agent_busy_status(self, is_busy: bool):
        logger.debug(f"MainWindow (Slot): UI atualizando para agent_is_busy = {is_busy}.")
        if self.ui_manager and self.ui_manager.chat_panel:
            self.ui_manager.chat_panel.set_input_enabled(not is_busy)
        # Adicionar outras atualizações de UI (ex: cursor, botões globais)

    @QtSlot(object)  # ConsoleMessage DTO
    def _slot_add_console_message(self, console_msg_dto_obj: object):
        if not isinstance(console_msg_dto_obj, ConsoleMessage):
            return
        console_msg_dto: ConsoleMessage = console_msg_dto_obj
        logger.debug(
            f"MainWindow (Slot): Adicionando ao console [{console_msg_dto.tag}]: {console_msg_dto.text[:70]}..."
        )
        if self.ui_manager and self.ui_manager.console_panel:
            self.ui_manager.console_panel.add_message(console_msg_dto.text, console_msg_dto.tag)

    @QtSlot(object)  # List[ChatMessage]
    def _slot_refresh_chat_display(self, messages_payload: object):
        if self.ui_manager and self.ui_manager.chat_panel:
            self.ui_manager.chat_panel.repopulate_messages(
                messages_payload if isinstance(messages_payload, list) else []
            )

    @QtSlot(object)  # DevelopmentPlan DTO ou None
    def _slot_refresh_plan_display(self, plan_payload: object):
        plan_dto: Optional[DevelopmentPlan] = plan_payload if isinstance(plan_payload, DevelopmentPlan) else None
        if self.ui_manager and self.ui_manager.plan_display_tab_panel:
            self.ui_manager.plan_display_tab_panel.display_plan(plan_dto)

    @QtSlot(object)  # List[Path]
    def _slot_refresh_context_balloons(self, context_paths_payload: object):
        if self.ui_manager and self.ui_manager.chat_panel:
            self.ui_manager.chat_panel.update_context_from_appstate(
                context_paths_payload if isinstance(context_paths_payload, list) else []
            )

    @QtSlot(object)  # ApplicationConfig DTO ou None
    def _slot_update_llm_config_display(self, app_config_payload: object):
        app_config: Optional[ApplicationConfig] = (
            app_config_payload if isinstance(app_config_payload, ApplicationConfig) else None
        )
        if (
            self.ui_manager
            and self.ui_manager.settings_tab_panel
            and hasattr(self.ui_manager.settings_tab_panel, "llm_config_panel")
            and self.ui_manager.settings_tab_panel.llm_config_panel
            and hasattr(self.ui_manager.settings_tab_panel.llm_config_panel, "load_config_from_dto")
            and app_config
        ):
            self.ui_manager.settings_tab_panel.llm_config_panel.load_config_from_dto(app_config)
