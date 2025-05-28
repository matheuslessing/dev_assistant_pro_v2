# dev_assistant_pro/ui/main_window.py
import logging
from typing import Optional  # Adicionado Tuple

# from PySide6.QtWidgets import QMainWindow, QWidget, QVBoxLayout, QMessageBox, QStatusBar
from PyQt6.QtCore import QTimer, pyqtSlot  # Adicionado QTimer
from PyQt6.QtWidgets import QMainWindow, QStatusBar, QWidget

# from PySide6.QtCore import Slot as pyqtSlot # Para PySide6, Slot é importado assim
# AppState e DTOs
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ApplicationConfig, ChatSession, ConsoleMessage
from dev_assistant_pro.ui.ui_manager_qt import UIManagerQt

# UIManagerQt (será criado a seguir)
# from .ui_manager_qt import UIManagerQt

logger = logging.getLogger("DevAssistantApp.UI")


class MainWindow(QMainWindow):
    def __init__(self, app_state: AppState, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        #  Optional[UIManagerQt] = None # Será inicializado em _init_ui
        self.chat_panel = None  # Placeholder para referência direta se necessário
        self.plan_display_panel = None  # Placeholder

        self._status_bar_timer: Optional[QTimer] = None

        self._init_ui()
        self.update_title()
        logger.debug("MainWindow inicializada.")

    def _init_ui(self):
        self.setWindowTitle("Dev Assistant Pro")
        self.setGeometry(100, 100, 1500, 950)  # Posição e tamanho iniciais

        # Widget central e layout principal
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        # main_layout = QVBoxLayout(central_widget) # O UIManagerQt cuidará do layout principal

        # Criar o UIManagerQt que construirá os painéis
        self.ui_manager = UIManagerQt(central_widget, self._app_state)
        # main_layout.addWidget(self.ui_manager) # Adicionar o widget do UIManager ao layout

        # Placeholder: Adicionar uma mensagem de que a UI está em construção
        # temp_label = QLabel("UI Principal em Construção (MainWindow)", self)  # type: ignore # QLabel não importado ainda
        # main_layout.addWidget(temp_label)
        # (Remover este label quando o UIManagerQt estiver pronto)

        # Configurar a barra de status
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Pronto.")

        # TODO: Criar menus (Arquivo, Editar, Ajuda, etc.)
        # self._create_menus()

        # TODO: Criar barras de ferramentas (opcional)
        # self._create_toolbars()

        logger.info("UI da MainWindow inicializada (esqueleto).")

    def update_title(self):
        """Atualiza o título da janela com informações da sessão ativa."""
        base_title = "Dev Assistant Pro"
        if self._app_state.active_chat_session:
            session_name = self._app_state.active_chat_session.name
            session_id = self._app_state.current_session_id  # Ou active_chat_session.id
            self.setWindowTitle(f"{base_title} - {session_name} (Sessão ID: {session_id})")
        else:
            self.setWindowTitle(f"{base_title} - Nenhuma Sessão Ativa")

    # --- Slots para Atualizações do AppState ---
    # Estes métodos são chamados pelos listeners do AppState configurados no MainController

    @pyqtSlot(ChatSession)  # O tipo do argumento deve corresponder ao que o listener do AppState envia
    def on_active_session_changed(self, active_session: Optional[ChatSession]):
        logger.debug(f"MainWindow: Sessão ativa mudou para ID {active_session.id if active_session else 'None'}")
        self.update_title()
        # Atualizar outros painéis da UI que dependem da sessão ativa
        # Ex: self.ui_manager.file_explorer.load_session_context(active_session)
        # Ex: self.ui_manager.chat_panel.repopulate_messages(active_session.messages if active_session else [])
        # Ex: self.ui_manager.plan_display_panel.display_plan(active_session.development_plan if active_session else None)
        if self.chat_panel:  # Exemplo
            self.chat_panel.repopulate_messages(active_session.messages if active_session else [])
        if self.plan_display_panel:
            self.plan_display_panel.display_plan(active_session.development_plan if active_session else None)

    # , app_config: Optional[ApplicationConfig]
    @pyqtSlot(ApplicationConfig)
    def on_application_config_changed(self):
        logger.debug("MainWindow: Configuração da aplicação mudou.")
        # Atualizar painéis da UI que dependem da config (ex: LLMConfigPanel)
        # Ex: self.ui_manager.settings_panel.llm_config_panel.update_configs(app_config)
        pass  # Implementar atualização da UI

    @pyqtSlot(bool)
    def on_agent_busy_status_changed(self, is_busy: bool):
        logger.debug(f"MainWindow: Status 'agent_is_busy' mudou para {is_busy}.")
        # Atualizar UI para indicar estado de ocupado (ex: desabilitar inputs, mostrar spinner)
        # Ex: self.ui_manager.chat_panel.set_input_enabled(not is_busy)
        # Ex: self.status_bar.showMessage("Agente processando..." if is_busy else "Pronto.")
        if self.chat_panel:  # Exemplo
            self.chat_panel.set_input_enabled(not is_busy)

        # A barra de status já é atualizada por on_status_bar_message_update

    @pyqtSlot(str, int)  # message, clear_after (tipos podem precisar ser ajustados)
    def on_status_bar_message_update(self, message: Optional[str], clear_after_ms: Optional[int]):
        # O AppState envia (message, clear_after, timestamp)
        # O listener no MainController deve extrair message e clear_after e emitir um sinal Qt
        # ou chamar este slot diretamente.
        # Para simplificar, vamos assumir que o MainController já extraiu.

        # Se este slot for chamado diretamente pelo listener do AppState (que recebe uma tupla):
        # if isinstance(message, tuple): # 'message' aqui seria a tupla (msg_str, clear_ms, timestamp)
        #     msg_str, clear_ms, _ = message
        # else: # Se chamado por um sinal Qt com args separados
        #    msg_str = message
        #    clear_ms = clear_after_ms

        msg_str = message if message is not None else "Pronto"
        clear_ms = (
            clear_after_ms if clear_after_ms is not None else 0
        )  # Default para não limpar ou limpar imediatamente

        logger.debug(f"MainWindow: Atualizando barra de status: '{msg_str}', clear_after: {clear_ms}ms")
        self.status_bar.showMessage(msg_str)

        if self._status_bar_timer:
            self._status_bar_timer.stop()
            self._status_bar_timer.deleteLater()  # Limpar timer antigo
            self._status_bar_timer = None

        if clear_ms > 0:
            self._status_bar_timer = QTimer(self)
            self._status_bar_timer.setSingleShot(True)
            self._status_bar_timer.timeout.connect(lambda: self.status_bar.showMessage("Pronto."))
            self._status_bar_timer.start(clear_ms)
        elif clear_ms == 0:  # Limpar imediatamente para "Pronto"
            self.status_bar.showMessage("Pronto.")
        # Se clear_ms for None (ou < 0), a mensagem permanece.

    @pyqtSlot(ConsoleMessage)
    def on_console_message_added(self, console_msg_dto: ConsoleMessage):
        logger.debug(f"MainWindow: Nova mensagem para console [{console_msg_dto.tag}]: {console_msg_dto.text[:70]}...")
        # self.ui_manager.console_panel.add_message(console_msg_dto.text, console_msg_dto.tag)
        pass  # Implementar adição ao ConsolePanel

    def closeEvent(self, event):
        """Sobrescreve o evento de fechamento da janela."""
        logger.info("MainWindow: Evento de fechamento recebido.")
        # O MainController.on_application_quit já deve ter sido conectado ao QApplication.aboutToQuit
        # Se precisar de confirmação "Tem certeza que quer sair?" ou lógica adicional aqui:
        # reply = QMessageBox.question(self, 'Sair', "Tem certeza que quer sair do Dev Assistant Pro?",
        #                              QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        #                              QMessageBox.StandardButton.No)
        # if reply == QMessageBox.StandardButton.Yes:
        #     # O MainController.on_application_quit cuidará do salvamento.
        #     event.accept()
        # else:
        #     event.ignore()
        # Por enquanto, vamos apenas aceitar, o salvamento é no MainController.
        event.accept()
