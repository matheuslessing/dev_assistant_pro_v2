# dev_assistant_pro/ui/panels/chat_panel_qt.py
import html  # Importar html para escapar
import logging
import re  # Importar re
from datetime import datetime, timezone  # Adicionado timezone
from pathlib import Path
from typing import Any, List, Optional

from PyQt6.QtCore import Qt, QTimer  # Mover QUrl para QtCore
from PyQt6.QtCore import pyqtSlot as QtSlot
from PyQt6.QtGui import QPalette, QTextCursor  # QDesktopServices está em QtGui
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from dev_assistant_pro.app_logic import signals as app_signals
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ChatMessage

logger = logging.getLogger("DevAssistantApp.UI.Panel")


def format_code_block_for_qt(code_content: str, language: Optional[str] = None) -> str:
    lang_str = f" ({language})" if language else ""
    # Usar html.escape para escapar caracteres especiais no código
    escaped_code = html.escape(code_content)  # MUDANÇA AQUI

    palette = QApplication.palette()
    # ... (lógica de cores como antes) ...
    bg_color = "#2e2e2e" if palette.color(QPalette.ColorRole.Window).lightness() < 128 else "#f0f0f0"
    fg_color = "#e0e0e0" if palette.color(QPalette.ColorRole.Window).lightness() < 128 else "#1e1e1e"

    html_str = f"""
    <div style='margin: 5px 0px; padding: 8px; background-color: {bg_color}; border-radius: 4px; font-family: "Consolas", "Courier New", monospace; font-size: 9pt;'>
        <div style='font-size: 7pt; color: #888888; margin-bottom: 4px;'>Código{lang_str}</div>
        <pre style='margin: 0; padding: 0; white-space: pre-wrap; word-wrap: break-word; color: {fg_color};'>{escaped_code}</pre>
    </div>
    """
    return html_str


class ChatPanelQt(QWidget):
    # ... (__init__, _setup_ui, _connect_signals_slots, _load_state_from_appstate como antes) ...
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("ChatPanelQt")
        self._current_context_paths_for_display: List[Path] = []
        self._setup_ui()
        self._connect_signals_slots()
        if self._app_state:
            self._load_state_from_appstate()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(5)
        self.context_display_scroll_area = QScrollArea()
        self.context_display_scroll_area.setWidgetResizable(True)
        self.context_display_scroll_area.setFixedHeight(70)
        self.context_display_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.context_display_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.context_widget_container = QWidget()
        self.context_layout = QHBoxLayout(self.context_widget_container)
        self.context_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.context_layout.setContentsMargins(5, 5, 5, 5)
        self.context_layout.setSpacing(5)
        self.context_display_scroll_area.setWidget(self.context_widget_container)
        main_layout.addWidget(self.context_display_scroll_area)
        self.chat_text_area = QTextEdit()
        self.chat_text_area.setReadOnly(True)
        self.chat_text_area.setObjectName("ChatTextArea")
        main_layout.addWidget(self.chat_text_area, 1)
        input_layout = QHBoxLayout()
        self.prompt_input_edit = QLineEdit()
        self.prompt_input_edit.setPlaceholderText("Digite sua mensagem aqui...")
        self.prompt_input_edit.setObjectName("PromptInputEdit")
        input_layout.addWidget(self.prompt_input_edit, 1)
        self.btn_send_message = QPushButton("Enviar")
        self.btn_send_message.setObjectName("SendButton")
        input_layout.addWidget(self.btn_send_message)
        main_layout.addLayout(input_layout)
        self.setLayout(main_layout)
        self._update_context_balloons_display()

    def _connect_signals_slots(self):
        self.btn_send_message.clicked.connect(self._handle_send_message)
        self.prompt_input_edit.returnPressed.connect(self._handle_send_message)

    def _load_state_from_appstate(self):
        if not self._app_state:
            return
        active_session = self._app_state.active_chat_session
        if active_session:
            self.repopulate_messages(active_session.messages)
            self._update_context_balloons_display(active_session.context_file_paths or [])
        else:
            self.chat_text_area.clear()
            self._update_context_balloons_display([])

    def add_message_to_display(self, sender: str, message_text: str, is_error: bool = False):
        sender_color = "#569cd6" if sender == "Você" else "#4ec9b0"
        if is_error:
            sender_color = "#d16969"

        # Escapar o sender para evitar problemas se o nome do sender tiver caracteres HTML
        escaped_sender = html.escape(sender)
        formatted_sender = f"<b style='color:{sender_color};'>{escaped_sender}:</b>"

        last_index = 0
        html_message_parts = []  # Coletar partes da mensagem

        # Usar re.compile uma vez para eficiência se chamado muitas vezes
        code_block_pattern = re.compile(r"```(\w*?)\n([\s\S]+?)\n```", re.DOTALL)

        for match in code_block_pattern.finditer(message_text):
            start_block, end_block = match.span()
            if start_block > last_index:
                # Escapar texto normal e substituir quebras de linha por <br>
                text_part = html.escape(message_text[last_index:start_block]).replace("\n", "<br>")
                html_message_parts.append(text_part)

            language = match.group(1).strip().lower()
            code_content = match.group(2).strip()  # .strip() aqui remove quebras de linha no início/fim do bloco

            html_message_parts.append(format_code_block_for_qt(code_content, language))
            last_index = end_block

        if last_index < len(message_text):
            text_part = html.escape(message_text[last_index:]).replace("\n", "<br>")
            html_message_parts.append(text_part)

        # Montar o HTML final para a mensagem
        # Adicionar uma quebra de linha antes do sender se não for a primeira mensagem
        if self.chat_text_area.toPlainText() != "":
            self.chat_text_area.append("")  # Adiciona um parágrafo vazio (quebra de linha)

        self.chat_text_area.insertHtml(formatted_sender + "<br>" + "".join(html_message_parts))
        self.chat_text_area.append("")  # Adicionar uma quebra de linha extra após a mensagem para espaçamento

        cursor = self.chat_text_area.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.chat_text_area.setTextCursor(cursor)
        self.chat_text_area.ensureCursorVisible()

    # ... (_handle_send_message, set_input_enabled, _update_context_balloons_display, _handle_remove_context_item como antes) ...
    def _handle_send_message(self):
        user_message = self.prompt_input_edit.text().strip()
        if user_message:
            self.prompt_input_edit.clear()
            logger.debug(f"ChatPanelQt: Emitindo sinal user_chat_submitted: '{user_message[:30]}...'")
            app_signals.user_chat_submitted.send(self, user_message=user_message)

    def set_input_enabled(self, enabled: bool):
        self.prompt_input_edit.setEnabled(enabled)
        self.btn_send_message.setEnabled(enabled)
        if enabled:
            QTimer.singleShot(0, self.prompt_input_edit.setFocus)

    def _update_context_balloons_display(self, context_paths: Optional[List[Path]] = None):
        if context_paths is not None:
            self._current_context_paths_for_display = context_paths
        while self.context_layout.count():
            child = self.context_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        if not self._current_context_paths_for_display:
            no_context_label = QLabel("Nenhum arquivo/pasta em contexto.")
            no_context_label.setStyleSheet("color: grey;")
            self.context_layout.addWidget(no_context_label)
        else:
            for path_obj in self._current_context_paths_for_display:
                balloon_frame = QFrame()
                balloon_frame.setObjectName("ContextBalloonFrame")
                balloon_frame.setStyleSheet(
                    "QFrame#ContextBalloonFrame {background-color: #4a4a4a; border-radius: 8px; padding: 3px 5px; margin-right: 5px;}"
                )
                balloon_layout = QHBoxLayout(balloon_frame)
                balloon_layout.setContentsMargins(5, 2, 2, 2)
                balloon_layout.setSpacing(3)
                label_name = QLabel(path_obj.name)
                label_name.setStyleSheet("color: white;")
                balloon_layout.addWidget(label_name)
                btn_remove = QPushButton("x")
                btn_remove.setFixedSize(16, 16)
                btn_remove.setStyleSheet(
                    "QPushButton { font-size: 9pt; color: #cccccc; background-color: transparent; border: none; border-radius: 8px;} QPushButton:hover { background-color: #666666; } QPushButton:pressed { background-color: #555555; }"
                )
                btn_remove.clicked.connect(lambda _, p=path_obj: self._handle_remove_context_item(p))
                balloon_layout.addWidget(btn_remove)
                self.context_layout.addWidget(balloon_frame)
        self.context_layout.addStretch(1)

    def _handle_remove_context_item(self, path_to_remove: Path):
        logger.debug(f"ChatPanelQt: Solicitando remoção do item de contexto: {path_to_remove}")
        app_signals.context_item_removal_requested.send(self, path_to_remove=path_to_remove)

    @QtSlot(object)
    def repopulate_messages(self, messages_payload: Any):
        self.chat_text_area.clear()
        if isinstance(messages_payload, list):
            messages: List[ChatMessage] = []
            for item in messages_payload:  # Garantir que são ChatMessage DTOs
                if isinstance(item, ChatMessage):
                    messages.append(item)
                elif isinstance(item, dict):  # Fallback para dicts
                    messages.append(
                        ChatMessage(
                            sender=item.get("sender", "?"),
                            content=item.get("content", ""),
                            is_error=item.get("is_error", False),
                            timestamp=item.get("timestamp", datetime.now(timezone.utc)),
                        )
                    )  # type: ignore

            logger.info(f"ChatPanelQt: Repopulando chat com {len(messages)} mensagens.")
            for msg_dto in messages:
                self.add_message_to_display(msg_dto.sender, msg_dto.content, msg_dto.is_error)

    @QtSlot(object)
    def update_context_from_appstate(self, context_paths_payload: Any):
        if isinstance(context_paths_payload, list):
            context_paths: List[Path] = [p if isinstance(p, Path) else Path(str(p)) for p in context_paths_payload]
            logger.debug(f"ChatPanelQt: Atualizando balões de contexto do AppState: {len(context_paths)} itens.")
            self._update_context_balloons_display(context_paths)
