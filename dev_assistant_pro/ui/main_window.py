# dev_assistant_pro/ui/main_window.py
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PyQt6.QtCore import QTimer
from PyQt6.QtCore import pyqtSignal as QtSignal
from PyQt6.QtCore import pyqtSlot as QtSlot
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QMainWindow, QStatusBar, QWidget  # Adicionado QApplication

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import (
    ApplicationConfig,
    ChatSession,
    ConsoleMessage,
    DevelopmentPlan,
)

from .ui_manager_qt import UIManagerQt

if TYPE_CHECKING:
    pass

logger = logging.getLogger("DevAssistantApp.UI")


def load_qss_from_file(qss_file_path: Path) -> str:
    """Lê o conteúdo de um arquivo QSS."""
    try:
        with qss_file_path.open("r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        logger.warning(f"Arquivo QSS não encontrado: {qss_file_path}")
    except Exception as e:
        logger.error(f"Erro ao ler arquivo QSS {qss_file_path}: {e}", exc_info=True)
    return ""


class MainWindow(QMainWindow):
    signal_update_status_bar = QtSignal(str, object)
    signal_update_agent_busy_status = QtSignal(bool)
    signal_add_console_message = QtSignal(object)
    signal_refresh_chat_display = QtSignal(object)
    signal_refresh_plan_display = QtSignal(object)
    signal_refresh_context_balloons = QtSignal(object)
    signal_update_llm_config_display = QtSignal(object)
    signal_update_window_title = QtSignal()

    def __init__(self, app_state: AppState, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.ui_manager: Optional[UIManagerQt] = None
        self._status_bar_timer: Optional[QTimer] = None

        self._apply_main_window_styles()  # Aplicar QSS global aqui
        self._connect_internal_qt_signals()
        self._init_ui()
        self.update_title()
        self.set_window_icon_custom()
        logger.debug("MainWindow inicializada.")

    def _apply_main_window_styles(self):
        """Carrega e aplica o QSS principal da aplicação."""
        qss_path = Path(__file__).parent / "theme" / "main_window_style.qss"
        # A função load_qss_from_file agora deve ser encontrada pois está definida acima
        style_sheet = load_qss_from_file(qss_path)
        if style_sheet:
            app = QApplication.instance()
            if app:
                app.setStyleSheet(style_sheet)
                logger.info(f"Estilo global QSS carregado de {qss_path} e aplicado.")
            else:
                # Fallback se QApplication.instance() for None (improvável neste ponto)
                self.setStyleSheet(style_sheet)
                logger.info(f"Estilo QSS carregado de {qss_path} e aplicado à MainWindow.")
        else:
            logger.warning(f"Nenhum estilo QSS principal ({qss_path}) carregado ou arquivo vazio.")

    def set_window_icon_custom(self):
        try:
            icon_path = Path(__file__).parent.parent / "resources" / "icons" / "robo.png"  #
            if icon_path.exists():
                self.setWindowIcon(QIcon(str(icon_path)))
                logger.info(f"Ícone da MainWindow definido a partir de: {icon_path}")
            else:
                logger.warning(f"Arquivo de ícone não encontrado para MainWindow em: {icon_path}")
        except Exception as e_icon:
            logger.error(f"Erro ao tentar definir o ícone da MainWindow: {e_icon}", exc_info=True)

    def _init_ui(self):
        self.setWindowTitle("Dev Assistant Pro")
        self.setGeometry(100, 100, 1500, 950)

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

    def on_active_session_changed(self, payload: Any):
        active_session: Optional[ChatSession] = payload if isinstance(payload, ChatSession) else None
        logger.debug(f"MainWindow: Sessão ativa mudou (listener): ID {active_session.id if active_session else 'None'}")
        self.signal_update_window_title.emit()
        if self.ui_manager and self.ui_manager.file_explorer_panel:
            self.ui_manager.file_explorer_panel.on_active_session_changed_from_appstate(active_session)

        self.signal_refresh_chat_display.emit(active_session.messages if active_session else [])
        self.signal_refresh_context_balloons.emit(active_session.context_file_paths if active_session else [])
        self.signal_refresh_plan_display.emit(active_session.development_plan if active_session else None)

    def on_application_config_changed(self, payload: Any):
        app_config: Optional[ApplicationConfig] = payload if isinstance(payload, ApplicationConfig) else None
        logger.debug("MainWindow: Configuração da aplicação mudou (listener).")
        self.signal_update_llm_config_display.emit(app_config)

    def on_agent_busy_status_changed(self, is_busy: bool):
        logger.debug(f"MainWindow: Status 'agent_is_busy' mudou para {is_busy} (listener).")
        self.signal_update_agent_busy_status.emit(is_busy)

    def on_status_bar_message_update(self, payload: Any):
        if not isinstance(payload, tuple) or len(payload) < 2:
            logger.warning(f"MainWindow: Payload inválido para on_status_bar_message_update: {payload}")
            return
        message_str: Optional[str] = payload[0]
        clear_after_ms: Optional[int] = payload[1]
        self.signal_update_status_bar.emit(message_str or "Pronto", clear_after_ms if clear_after_ms is not None else 0)

    def on_console_message_added(self, payload: Any):
        if not isinstance(payload, ConsoleMessage):
            logger.warning(f"MainWindow: Payload inválido para on_console_message_added: {type(payload)}")
            return
        self.signal_add_console_message.emit(payload)

    def closeEvent(self, event: Any):  # QCloseEvent
        logger.info("MainWindow: Evento de fechamento recebido.")
        event.accept()

    def _connect_internal_qt_signals(self):
        self.signal_update_status_bar.connect(self._slot_update_status_bar)
        self.signal_update_agent_busy_status.connect(self._slot_update_agent_busy_status)
        self.signal_add_console_message.connect(self._slot_add_console_message)
        self.signal_refresh_chat_display.connect(self._slot_refresh_chat_display)
        self.signal_refresh_plan_display.connect(self._slot_refresh_plan_display)
        self.signal_refresh_context_balloons.connect(self._slot_refresh_context_balloons)
        self.signal_update_llm_config_display.connect(self._slot_update_llm_config_display)
        self.signal_update_window_title.connect(self.update_title)

    @QtSlot(str, object)
    def _slot_update_status_bar(self, message: str, clear_after_obj: object):
        clear_after_ms = int(clear_after_obj) if isinstance(clear_after_obj, (int, float)) else 0
        # logger.debug(f"MainWindow (Slot): Atualizando barra de status: '{message}', clear_after: {clear_after_ms}ms")
        self.status_bar.showMessage(message)

        if self._status_bar_timer:
            self._status_bar_timer.stop()
            self._status_bar_timer.deleteLater()  # Importante para liberar recursos
            self._status_bar_timer = None

        if clear_after_ms > 0:
            self._status_bar_timer = QTimer(self)
            self._status_bar_timer.setSingleShot(True)
            self._status_bar_timer.timeout.connect(lambda: self.status_bar.showMessage("Pronto."))
            self._status_bar_timer.start(clear_after_ms)
        elif (
            message.lower() != "pronto." and clear_after_ms == 0
        ):  # Se a mensagem não for "Pronto." e não tiver tempo, não limpa
            pass  # Mantém a mensagem indefinidamente
        else:  # Se a mensagem for "Pronto." ou clear_after_ms for negativo (ou um 0 não tratado acima)
            self.status_bar.showMessage("Pronto.")

    @QtSlot(bool)
    def _slot_update_agent_busy_status(self, is_busy: bool):
        logger.debug(f"MainWindow (Slot): UI atualizando para agent_is_busy = {is_busy}.")
        if self.ui_manager and self.ui_manager.chat_panel:
            self.ui_manager.chat_panel.set_input_enabled(not is_busy)

    @QtSlot(object)
    def _slot_add_console_message(self, console_msg_dto_obj: object):
        if not isinstance(console_msg_dto_obj, ConsoleMessage):
            return
        console_msg_dto: ConsoleMessage = console_msg_dto_obj
        # logger.debug(f"MainWindow (Slot): Adicionando ao console [{console_msg_dto.tag}]: {console_msg_dto.text[:70]}...")
        if self.ui_manager and self.ui_manager.console_panel:
            self.ui_manager.console_panel.add_message(console_msg_dto.text, console_msg_dto.tag)

    @QtSlot(object)
    def _slot_refresh_chat_display(self, messages_payload: object):
        if self.ui_manager and self.ui_manager.chat_panel:
            self.ui_manager.chat_panel.repopulate_messages(
                messages_payload if isinstance(messages_payload, list) else []
            )

    @QtSlot(object)
    def _slot_refresh_plan_display(self, plan_payload: object):
        plan_dto: Optional[DevelopmentPlan] = plan_payload if isinstance(plan_payload, DevelopmentPlan) else None
        if self.ui_manager and self.ui_manager.plan_display_tab_panel:
            self.ui_manager.plan_display_tab_panel.display_plan(plan_dto)

    @QtSlot(object)
    def _slot_refresh_context_balloons(self, context_paths_payload: object):
        if self.ui_manager and self.ui_manager.chat_panel:
            self.ui_manager.chat_panel.update_context_from_appstate(
                context_paths_payload if isinstance(context_paths_payload, list) else []
            )

    @QtSlot(object)
    def _slot_update_llm_config_display(self, app_config_payload: object):
        app_config: Optional[ApplicationConfig] = (
            app_config_payload if isinstance(app_config_payload, ApplicationConfig) else None
        )
        if (
            self.ui_manager
            and self.ui_manager.settings_tab_panel
            and hasattr(
                self.ui_manager.settings_tab_panel, "update_llm_configs_from_appstate"
            )  # Checar o método correto
            and app_config is not None  # Garantir que app_config não é None
        ):
            # O SettingsPanelQt tem um método update_llm_configs_from_appstate
            self.ui_manager.settings_tab_panel.update_llm_configs_from_appstate(app_config)
        elif app_config is None:
            logger.debug("MainWindow (Slot): app_config_payload é None em _slot_update_llm_config_display.")
