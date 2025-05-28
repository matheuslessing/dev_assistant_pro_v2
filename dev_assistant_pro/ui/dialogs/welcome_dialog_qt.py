# dev_assistant_pro/ui/dialogs/welcome_dialog_qt.py
# from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QLineEdit, QListWidget, QMessageBox
from typing import Any, Dict, Optional, Tuple

from PyQt6.QtWidgets import QDialog, QLabel, QMessageBox, QPushButton, QVBoxLayout

from dev_assistant_pro.core.use_cases.manage_chat_session_service import ManageChatSessionService


class WelcomeDialogQt(QDialog):
    def __init__(self, session_service: ManageChatSessionService, parent=None):
        super().__init__(parent)
        self._session_service = session_service
        self.user_choice: Optional[str] = None
        self.details: Dict[str, Any] = {}
        self.setWindowTitle("Bem-vindo ao Dev Assistant Pro")
        # Layout básico placeholder
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Welcome Screen (Qt) - Em Construção"))

        # Botões para simular ações
        btn_new = QPushButton("Simular Novo Projeto")
        btn_new.clicked.connect(self._sim_new)
        btn_open = QPushButton("Simular Abrir Sessão ID 1")
        btn_open.clicked.connect(self._sim_open)
        btn_exit = QPushButton("Sair")
        btn_exit.clicked.connect(self._sim_exit)
        layout.addWidget(btn_new)
        layout.addWidget(btn_open)
        layout.addWidget(btn_exit)

        # TODO: Implementar a UI real do WelcomeDialog

    def _sim_new(self):
        self.user_choice = "new_session"
        self.details = {"name": "Sessão Simulada Nova", "path": None}
        self.accept()  # Fecha o diálogo com resultado QDialog.DialogCode.Accepted

    def _sim_open(self):
        # Tentar carregar ou criar sessão 1 para teste
        sessions = self._session_service.list_recent_sessions(1)
        if sessions and sessions[0].id == 1:
            self.user_choice = "open_session"
            self.details = {"session_id": 1}
        else:  # Se a sessão 1 não existir, simular criação dela
            try:
                s = self._session_service.create_new_session(name="Sessão Default 1")
                self.user_choice = "open_session"
                self.details = {"session_id": s.id}
            except Exception as e:
                QMessageBox.warning(self, "Erro", f"Não foi possível criar sessão default: {e}")
                self.user_choice = "exit"  # Forçar saída se não conseguir
        self.accept()

    def _sim_exit(self):
        self.user_choice = "exit"
        self.reject()  # Fecha o diálogo com resultado QDialog.DialogCode.Rejected

    def get_user_choice(self) -> Tuple[Optional[str], Dict[str, Any]]:
        # exec() é bloqueante para QDialog
        result = self.exec()  # Mostra o diálogo e espera
        if result == QDialog.DialogCode.Accepted:
            return self.user_choice, self.details
        return "exit", {}  # Default para sair se fechado ou rejeitado
