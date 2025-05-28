# dev_assistant_pro/ui/dialogs/welcome_dialog_qt.py
import logging
import os  # Para os.path.basename
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt

# Qt Imports
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from dev_assistant_pro.core.domain.models import ChatSession  # DTO

# from PySide6.QtWidgets import (
#     QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
#     QListWidget, QListWidgetItem, QFileDialog, QMessageBox, QDialogButtonBox,
#     QSizePolicy
# )
# from PySide6.QtCore import Qt, Signal as pyqtSignal
# Serviços e DTOs
from dev_assistant_pro.core.use_cases.manage_chat_session_service import ManageChatSessionService

logger = logging.getLogger("DevAssistantApp.UI.Dialog")


class WelcomeDialogQt(QDialog):
    # Sinais Blinker podem ser usados aqui se preferir desacoplar do MainController,
    # mas como o MainController já instancia e chama get_user_choice,
    # retornar valores diretamente é mais simples para um diálogo modal.

    def __init__(self, session_service: ManageChatSessionService, parent: Optional[QWidget] = None):  # type: ignore
        super().__init__(parent)
        self._session_service = session_service

        self.user_choice_action: Optional[str] = None  # "new_session", "open_session", "exit"
        self.choice_details: Dict[str, Any] = {}

        self.setWindowTitle("Bem-vindo ao Dev Assistant Pro")
        self.setMinimumSize(600, 450)
        self.setModal(True)  # Bloqueia a janela principal

        self._setup_ui()
        self._load_recent_sessions()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)

        title_label = QLabel("Dev Assistant Pro")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_font = title_label.font()
        title_font.setPointSize(18)
        title_font.setBold(True)
        title_label.setFont(title_font)
        main_layout.addWidget(title_label)

        # --- Botões de Ação Principal ---
        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(10)

        self.btn_new_project = QPushButton("🚀 Iniciar Novo Projeto")
        self.btn_new_project.clicked.connect(self._handle_new_project)
        self.btn_new_project.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        actions_layout.addWidget(self.btn_new_project)

        self.btn_import_project = QPushButton("📂 Importar Projeto Externo")
        self.btn_import_project.clicked.connect(self._handle_import_project)
        self.btn_import_project.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        actions_layout.addWidget(self.btn_import_project)

        main_layout.addLayout(actions_layout)
        main_layout.addSpacing(10)

        # --- Lista de Projetos Recentes ---
        recent_group_label = QLabel("Projetos Recentes:")
        recent_font = recent_group_label.font()
        recent_font.setPointSize(11)
        recent_group_label.setFont(recent_font)
        main_layout.addWidget(recent_group_label)

        self.recent_list_widget = QListWidget()
        self.recent_list_widget.itemDoubleClicked.connect(self._handle_open_selected_recent)
        self.recent_list_widget.setFixedHeight(150)  # Altura fixa para a lista
        main_layout.addWidget(self.recent_list_widget)

        self.btn_open_recent = QPushButton("Abrir Selecionado da Lista")
        self.btn_open_recent.clicked.connect(self._handle_open_selected_recent)
        self.btn_open_recent.setEnabled(False)  # Desabilitado até um item ser selecionado
        self.recent_list_widget.currentItemChanged.connect(
            lambda current: self.btn_open_recent.setEnabled(current is not None)
        )
        main_layout.addWidget(self.btn_open_recent)
        main_layout.addStretch(1)  # Empurra o botão de sair para baixo

        # --- Botão de Sair ---
        self.btn_exit = QPushButton("Sair da Aplicação")
        self.btn_exit.clicked.connect(self._handle_exit)
        # Estilo para o botão de sair (pode ser feito com QSS)
        # self.btn_exit.setStyleSheet("background-color: #d9534f; color: white;")
        main_layout.addWidget(self.btn_exit)

        self.setLayout(main_layout)

    def _load_recent_sessions(self) -> None:
        self.recent_list_widget.clear()
        try:
            recent_sessions: List[ChatSession] = self._session_service.list_recent_sessions(limit=10)
            if recent_sessions:
                for session_dto in recent_sessions:
                    item_text = f"{session_dto.name} (ID: {session_dto.id})"
                    if session_dto.project_root_path:
                        item_text += f" - Dir: ...{session_dto.project_root_path.name}"

                    list_item = QListWidgetItem(item_text)
                    list_item.setData(Qt.ItemDataRole.UserRole, session_dto.id)  # Armazenar ID no item
                    self.recent_list_widget.addItem(list_item)
            else:
                self.recent_list_widget.addItem(QListWidgetItem("Nenhum projeto recente encontrado."))
                self.recent_list_widget.setEnabled(False)
        except Exception as e:
            logger.error(f"Erro ao carregar projetos recentes: {e}", exc_info=True)
            self.recent_list_widget.addItem(QListWidgetItem("Erro ao carregar projetos recentes."))
            self.recent_list_widget.setEnabled(False)

    def _handle_new_project(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Novo Projeto")
        layout = QVBoxLayout(dialog)

        layout.addWidget(QLabel("Nome do Novo Projeto:"))
        name_edit = QLineEdit(f"Nova Sessão {datetime.now().strftime('%Y%m%d-%H%M%S')}")  # type: ignore # datetime não importado
        layout.addWidget(name_edit)

        path_layout = QHBoxLayout()
        path_edit = QLineEdit()
        path_edit.setPlaceholderText("(Opcional) Diretório Raiz do Projeto")
        path_layout.addWidget(path_edit)
        btn_browse = QPushButton("Procurar...")

        def browse_path():
            dir_path = QFileDialog.getExistingDirectory(dialog, "Selecione o Diretório Raiz do Projeto")
            if dir_path:
                path_edit.setText(dir_path)

        btn_browse.clicked.connect(browse_path)
        path_layout.addWidget(btn_browse)
        layout.addLayout(path_layout)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            project_name = name_edit.text().strip()
            project_path = path_edit.text().strip()
            if not project_name:
                QMessageBox.warning(self, "Nome Inválido", "O nome do projeto não pode ser vazio.")
                return

            self.user_choice_action = "new_session"
            self.choice_details = {"name": project_name, "path": project_path if project_path else None}
            self.accept()  # Fecha o WelcomeDialog

    def _handle_import_project(self):
        project_path = QFileDialog.getExistingDirectory(self, "Selecione a Pasta Raiz do Projeto Externo")
        if not project_path:
            return

        default_name = os.path.basename(project_path)

        dialog = QDialog(self)
        dialog.setWindowTitle("Importar Projeto")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"Importando de: {project_path}"))
        layout.addWidget(QLabel("Nome para esta sessão no assistente:"))
        name_edit = QLineEdit(default_name)
        layout.addWidget(name_edit)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            session_name = name_edit.text().strip()
            if not session_name:
                QMessageBox.warning(self, "Nome Inválido", "O nome da sessão não pode ser vazio.")
                return

            self.user_choice_action = "new_session"  # Tratar como nova sessão com caminho
            self.choice_details = {"name": session_name, "path": project_path}
            self.accept()  # Fecha o WelcomeDialog

    def _handle_open_selected_recent(self):
        current_item = self.recent_list_widget.currentItem()
        if current_item:
            session_id = current_item.data(Qt.ItemDataRole.UserRole)
            if session_id is not None:
                self.user_choice_action = "open_session"
                self.choice_details = {"session_id": int(session_id)}
                self.accept()  # Fecha o WelcomeDialog
            else:
                QMessageBox.warning(self, "Erro", "Não foi possível obter o ID da sessão selecionada.")
        else:
            QMessageBox.information(self, "Nenhuma Seleção", "Por favor, selecione um projeto da lista para abrir.")

    def _handle_exit(self):
        self.user_choice_action = "exit"
        self.reject()  # Fecha o WelcomeDialog

    def get_user_choice(self) -> Tuple[Optional[str], Dict[str, Any]]:
        """Mostra o diálogo e retorna a escolha do usuário e detalhes."""
        result_code = self.exec()  # Mostra o diálogo modal e espera

        if result_code == QDialog.DialogCode.Accepted and self.user_choice_action:
            return self.user_choice_action, self.choice_details

        # Se fechado de outra forma (ex: botão X da janela) ou rejeitado sem uma ação clara
        return "exit", {}
