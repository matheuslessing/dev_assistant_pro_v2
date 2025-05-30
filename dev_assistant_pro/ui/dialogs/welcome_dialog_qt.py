# dev_assistant_pro/ui/dialogs/welcome_dialog_qt.py
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt  # QSize não é mais necessário aqui se não usarmos setIconSize
from PyQt6.QtGui import (  # QFont e QIcon não são mais para ícones de fonte, mas QIcon para ícone da janela
    QColor,
    QPalette,
)
from PyQt6.QtWidgets import (
    QApplication,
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

from dev_assistant_pro.core.domain.models import ChatSession
from dev_assistant_pro.core.use_cases.manage_chat_session_service import (
    ManageChatSessionService,
)
from dev_assistant_pro.ui.theme import constants as theme_constants
from dev_assistant_pro.ui.theme import material_symbols

logger = logging.getLogger("DevAssistantApp.UI.Dialog")


def load_qss(qss_file_path: Path) -> str:
    try:
        with qss_file_path.open("r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        logger.warning(f"Arquivo QSS não encontrado: {qss_file_path}")
    except Exception as e:
        logger.error(f"Erro ao ler arquivo QSS {qss_file_path}: {e}", exc_info=True)
    return ""


class WelcomeDialogQt(QDialog):
    def __init__(
        self,
        session_service: ManageChatSessionService,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._session_service = session_service
        self.user_choice_action: Optional[str] = None
        self.choice_details: Dict[str, Any] = {}

        self.setObjectName("WelcomeDialog")
        self.setWindowTitle("Bem-vindo ao Dev Assistant Pro")
        self.setMinimumSize(620, 500)
        self.setModal(True)

        self._setup_ui()
        self._apply_styles()
        self._load_recent_sessions()
        self._setup_button_texts_with_icons()  # Renomeado

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(
            int(theme_constants.PADDING_DIALOG_GENERAL.replace("px", "")),
            int(theme_constants.PADDING_DIALOG_GENERAL.replace("px", "")),
            int(theme_constants.PADDING_DIALOG_GENERAL.replace("px", "")),
            int(theme_constants.PADDING_DIALOG_GENERAL.replace("px", "")),
        )
        main_layout.setSpacing(int(theme_constants.SPACING_DIALOG_LAYOUT_GENERAL.replace("px", "")))

        title_label = QLabel("Dev Assistant Pro")
        title_label.setObjectName("TitleLabel")
        main_layout.addWidget(title_label)

        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(15)

        self.btn_new_project = QPushButton()  # Texto será definido em _setup_button_texts_with_icons
        self.btn_new_project.setObjectName("NewProjectButton")
        self.btn_new_project.clicked.connect(self._handle_new_project)
        self.btn_new_project.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_new_project.setFixedHeight(int(theme_constants.BUTTON_FIXED_HEIGHT_PRIMARY.replace("px", "")))
        actions_layout.addWidget(self.btn_new_project)

        self.btn_import_project = QPushButton()  # Texto será definido em _setup_button_texts_with_icons
        self.btn_import_project.setObjectName("ImportProjectButton")
        self.btn_import_project.clicked.connect(self._handle_import_project)
        self.btn_import_project.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_import_project.setFixedHeight(int(theme_constants.BUTTON_FIXED_HEIGHT_PRIMARY.replace("px", "")))
        actions_layout.addWidget(self.btn_import_project)

        main_layout.addLayout(actions_layout)
        main_layout.addSpacing(10)

        recent_group_label = QLabel("Projetos Recentes:")
        recent_group_label.setObjectName("RecentProjectsLabel")
        main_layout.addWidget(recent_group_label)

        self.recent_list_widget = QListWidget()
        self.recent_list_widget.setObjectName("RecentProjectsList")
        self.recent_list_widget.itemDoubleClicked.connect(self._handle_open_selected_recent)
        self.recent_list_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        main_layout.addWidget(self.recent_list_widget, 1)

        self.btn_open_recent = QPushButton()  # Texto será definido
        self.btn_open_recent.setObjectName("OpenRecentButton")
        self.btn_open_recent.clicked.connect(self._handle_open_selected_recent)
        self.btn_open_recent.setEnabled(False)
        self.btn_open_recent.setFixedHeight(int(theme_constants.BUTTON_FIXED_HEIGHT_SECONDARY.replace("px", "")))
        self.recent_list_widget.currentItemChanged.connect(
            lambda current: self.btn_open_recent.setEnabled(
                current is not None
                and "Nenhum projeto" not in current.text()
                and "Erro ao carregar" not in current.text()
            )
        )
        main_layout.addWidget(self.btn_open_recent)
        # main_layout.addStretch(0) # Removido stretch para ver se o botão de sair fica melhor posicionado

        self.btn_exit = QPushButton()  # Texto será definido
        self.btn_exit.setObjectName("ExitButton")
        self.btn_exit.clicked.connect(self._handle_exit)
        self.btn_exit.setFixedHeight(int(theme_constants.BUTTON_FIXED_HEIGHT_SECONDARY.replace("px", "")))
        main_layout.addWidget(self.btn_exit)

        self.setLayout(main_layout)

    def _apply_styles(self):
        qss_file_path = Path(__file__).parent.parent / "theme" / "welcome_dialog_style.qss"
        style_sheet = load_qss(qss_file_path)
        if style_sheet:
            self.setStyleSheet(style_sheet)
        else:
            logger.warning("WelcomeDialogQt: Estilos QSS não aplicados (arquivo vazio ou não encontrado).")

        palette = self.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme_constants.COLOR_TEXT_PLACEHOLDER))
        self.setPalette(palette)  # Aplicar paleta para placeholders
        QApplication.instance().setPalette(palette)  # Tentar aplicar globalmente para subdialogos

    def _setup_button_texts_with_icons(self):
        """Define os textos dos botões, incluindo os caracteres dos ícones da fonte."""
        try:
            # O QSS é responsável por definir a font-family que inclui a fonte de ícones
            # e a fonte de texto normal como fallback.
            self.btn_new_project.setText(f"{material_symbols.ICON_ROCKET_LAUNCH}  Iniciar Novo Projeto")
            self.btn_import_project.setText(f"{material_symbols.ICON_FOLDER_OPEN}  Importar Projeto Externo")
            self.btn_open_recent.setText(f"{material_symbols.ICON_OPEN_IN_NEW}  Abrir Selecionado")
            self.btn_exit.setText(f"{material_symbols.ICON_EXIT_TO_APP}  Sair")
            logger.info("Textos dos botões com ícones da fonte definidos.")
        except AttributeError as e_attr:
            logger.error(
                f"Erro de atributo ao definir texto dos botões com ícones: {e_attr}. "
                f"Verifique se as constantes de ícones em 'material_symbols.py' estão corretas e se o arquivo foi importado.",
                exc_info=True,
            )
        except Exception as e:
            logger.error(f"Erro geral ao definir texto dos botões com ícones: {e}", exc_info=True)

    def _load_recent_sessions(self) -> None:
        self.recent_list_widget.clear()
        try:
            recent_sessions: List[ChatSession] = self._session_service.list_recent_sessions(limit=7)
            if recent_sessions:
                for session_dto in recent_sessions:
                    item_text_name = session_dto.name
                    path_display = "Sem diretório de projeto associado"
                    tooltip_text = f"ID da Sessão: {session_dto.id}"

                    if session_dto.project_root_path:
                        path_str = str(session_dto.project_root_path.resolve())
                        parts = path_str.replace("\\", "/").split("/")
                        path_display = f".../{'/'.join(parts[-2:])}" if len(parts) > 2 else path_str
                        tooltip_text += f"\nDiretório: {path_str}"
                    else:
                        tooltip_text += f"\n{path_display}"

                    list_item = QListWidgetItem()
                    list_item.setText(f"{item_text_name}  ▪  {path_display}")
                    list_item.setToolTip(tooltip_text)
                    list_item.setData(Qt.ItemDataRole.UserRole, session_dto.id)
                    self.recent_list_widget.addItem(list_item)
            else:
                no_items_item = QListWidgetItem("Nenhum projeto recente encontrado.")
                no_items_item.setForeground(QColor(theme_constants.COLOR_TEXT_PLACEHOLDER))
                no_items_item.setFlags(no_items_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)  # type: ignore
                self.recent_list_widget.addItem(no_items_item)
                self.btn_open_recent.setEnabled(False)
        except Exception as e:
            logger.error(f"Erro ao carregar projetos recentes: {e}", exc_info=True)
            error_item = QListWidgetItem("Erro ao carregar projetos recentes.")
            error_item.setForeground(QColor(theme_constants.COLOR_DANGER))
            error_item.setFlags(error_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)  # type: ignore
            self.recent_list_widget.addItem(error_item)
            self.btn_open_recent.setEnabled(False)

    def _create_sub_dialog(self, title: str) -> QDialog:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setModal(True)
        # Tentar aplicar o estilo do pai, ou um estilo específico para subdialogos
        # dialog.setStyleSheet(self.styleSheet()) # Herda o QSS do pai
        return dialog

    def _handle_new_project(self):
        dialog = self._create_sub_dialog("Novo Projeto")
        layout = QVBoxLayout(dialog)
        layout.setSpacing(10)
        layout.setContentsMargins(15, 15, 15, 15)

        name_label = QLabel("Nome do Novo Projeto:")
        layout.addWidget(name_label)
        name_edit = QLineEdit(f"Sessão Dev-{datetime.now().strftime('%Y%m%d-%H%M')}")
        name_edit.setClearButtonEnabled(True)
        layout.addWidget(name_edit)

        path_label = QLabel("Diretório Raiz do Projeto (Opcional):")
        layout.addWidget(path_label)
        path_layout = QHBoxLayout()
        path_layout.setSpacing(5)
        path_edit = QLineEdit()
        path_edit.setPlaceholderText("Selecione ou deixe em branco")
        path_edit.setClearButtonEnabled(True)
        path_layout.addWidget(path_edit, 1)
        btn_browse = QPushButton("Procurar...")
        path_layout.addWidget(btn_browse)
        layout.addLayout(path_layout)

        def browse_path():
            dir_path = QFileDialog.getExistingDirectory(dialog, "Selecione o Diretório Raiz")
            if dir_path:
                path_edit.setText(dir_path)

        btn_browse.clicked.connect(browse_path)

        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)
        layout.addWidget(button_box)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            project_name = name_edit.text().strip()
            project_path_str = path_edit.text().strip()
            if not project_name:
                QMessageBox.warning(self, "Nome Inválido", "O nome do projeto não pode ser vazio.")
                return
            self.user_choice_action = "new_session"
            self.choice_details = {"name": project_name, "path": project_path_str if project_path_str else None}
            self.accept()

    def _handle_import_project(self):
        project_path_str = QFileDialog.getExistingDirectory(self, "Selecione a Pasta Raiz do Projeto Externo")
        if not project_path_str:
            return

        default_name = Path(project_path_str).name  # Usar Path para pegar basename
        dialog = self._create_sub_dialog("Importar Projeto Existente")
        layout = QVBoxLayout(dialog)
        layout.setSpacing(10)
        layout.setContentsMargins(15, 15, 15, 15)

        path_info_label = QLabel(f"Importando de: <tt>{project_path_str}</tt>")
        path_info_label.setWordWrap(True)
        layout.addWidget(path_info_label)

        name_label = QLabel("Nome para esta sessão no assistente:")
        layout.addWidget(name_label)
        name_edit = QLineEdit(default_name)
        name_edit.setClearButtonEnabled(True)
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
            self.user_choice_action = "new_session"
            self.choice_details = {"name": session_name, "path": project_path_str}
            self.accept()

    def _handle_open_selected_recent(self):
        current_item = self.recent_list_widget.currentItem()
        if current_item and current_item.data(Qt.ItemDataRole.UserRole) is not None:
            session_id = current_item.data(Qt.ItemDataRole.UserRole)
            self.user_choice_action = "open_session"
            self.choice_details = {"session_id": int(session_id)}
            self.accept()
        elif current_item:  # Item não selecionável (placeholder)
            pass  # Não faz nada se for "Nenhum projeto..."
        else:  # Nenhum item selecionado de forma alguma
            QMessageBox.information(self, "Nenhuma Seleção", "Por favor, selecione um projeto da lista para abrir.")

    def _handle_exit(self):
        self.user_choice_action = "exit"
        self.reject()

    def get_user_choice(self) -> Tuple[Optional[str], Dict[str, Any]]:
        result_code = self.exec()
        if result_code == QDialog.DialogCode.Accepted and self.user_choice_action:
            return self.user_choice_action, self.choice_details
        return "exit", {}
