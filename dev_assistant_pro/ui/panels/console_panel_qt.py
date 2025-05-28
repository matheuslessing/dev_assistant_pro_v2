# dev_assistant_pro/ui/panels/console_panel_qt.py
import logging
from typing import Dict, Optional

from PyQt6.QtCore import pyqtSlot as QtSlot
from PyQt6.QtGui import QColor, QFont, QTextCharFormat  # Adicionado QFont
from PyQt6.QtWidgets import QTextEdit, QVBoxLayout, QWidget

from dev_assistant_pro.app_logic.app_state import AppState  # Para type hint, embora não usado diretamente

logger = logging.getLogger("DevAssistantApp.UI.Panel")


class ConsolePanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state  # Pode não ser necessário se as mensagens vêm via slot
        self.setObjectName("ConsolePanelQt")

        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)  # Sem margens para preencher o espaço do splitter

        self.console_output_text = QTextEdit()
        self.console_output_text.setReadOnly(True)
        self.console_output_text.setObjectName("ConsoleOutputText")
        self.console_output_text.setFont(QFont("Consolas", 9))  # Fonte monoespaçada
        # Estilo pode ser definido via QSS na MainWindow ou App
        # self.console_output_text.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4;")

        main_layout.addWidget(self.console_output_text)
        self.setLayout(main_layout)

        # Formatos de caracteres para diferentes tags
        self._char_formats: Dict[str, QTextCharFormat] = {}  # type: ignore

        stdout_format = QTextCharFormat()
        # stdout_format.setForeground(QColor("white")) # Ajustar cores conforme o tema
        self._char_formats["stdout"] = stdout_format

        stderr_format = QTextCharFormat()
        stderr_format.setForeground(QColor("red"))  # Exemplo
        self._char_formats["stderr"] = stderr_format

        error_format = QTextCharFormat()  # Para erros da aplicação
        error_format.setForeground(QColor("#F92672"))  # Rosa choque, por exemplo
        error_format.setFontWeight(QFont.Weight.Bold)
        self._char_formats["error"] = error_format

        info_format = QTextCharFormat()
        info_format.setForeground(QColor("lightgray"))  # Cinza claro para info
        self._char_formats["info"] = info_format

        # Adicionar mais formatos conforme necessário

    @QtSlot(str, str)  # Assumindo que o slot receberá (texto, tag)
    def add_message(self, text: str, tag: str = "stdout"):
        """Adiciona uma mensagem ao console com uma tag para formatação."""
        cursor = self.console_output_text.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)  # Mover para o final

        # Aplicar formato baseado na tag
        char_format = self._char_formats.get(tag.lower(), self._char_formats["stdout"])
        cursor.setCharFormat(char_format)

        cursor.insertText(text + "\n")  # Inserir texto com o formato

        # Resetar formato para o default após inserir (opcional, mas bom)
        # cursor.setCharFormat(self._char_formats["stdout"])

        self.console_output_text.ensureCursorVisible()  # Rolar para o final

    def clear_console(self):
        self.console_output_text.clear()
