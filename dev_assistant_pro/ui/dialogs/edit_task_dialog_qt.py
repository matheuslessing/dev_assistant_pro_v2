# dev_assistant_pro/ui/dialogs/edit_task_dialog_qt.py
import logging
from typing import Optional, Tuple

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QSizePolicy, QTextEdit, QVBoxLayout, QWidget

logger = logging.getLogger("DevAssistantApp.UI.Dialog")


class EditTaskDialogQt(QDialog):
    def __init__(
        self,
        title: str = "Editar Tarefa",
        initial_text: str = "",
        label_text: Optional[str] = None,  # Label opcional acima do QTextEdit
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(450)
        self.setMinimumHeight(250)
        self.setModal(True)  # Tornar o diálogo modal

        self._initial_text = initial_text
        self._edited_text: Optional[str] = None  # Para armazenar o resultado

        self._setup_ui(label_text)
        self._text_edit.setPlainText(self._initial_text)  # Definir texto inicial após UI criada
        self._text_edit.setFocus()  # Focar no campo de texto

    def _setup_ui(self, label_text: Optional[str]) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)  # Adicionar margens
        main_layout.setSpacing(10)

        if label_text:
            info_label = QLabel(label_text)
            info_label.setWordWrap(True)  # Permitir quebra de linha no label
            main_layout.addWidget(info_label)

        self._text_edit = QTextEdit()
        self._text_edit.setObjectName("TaskDescriptionTextEdit")
        self._text_edit.setAcceptRichText(False)  # Apenas texto plano por padrão
        self._text_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        main_layout.addWidget(self._text_edit, 1)  # O 1 faz expandir

        # Botões OK e Cancelar
        # QDialogButtonBox lida com a ordem correta dos botões para o OS
        button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)

        button_box.accepted.connect(self._handle_accept)  # Conectar ao slot de aceitar
        button_box.rejected.connect(self.reject)  # Conectar ao slot de rejeitar (fecha o diálogo)

        main_layout.addWidget(button_box)
        self.setLayout(main_layout)

    def _handle_accept(self) -> None:
        """Chamado quando o botão OK é clicado."""
        self._edited_text = self._text_edit.toPlainText()  # Obter o texto puro
        # logger.debug(f"EditTaskDialogQt: OK clicado. Texto: '{self._edited_text[:50]}...'")
        self.accept()  # Fecha o diálogo com resultado QDialog.DialogCode.Accepted

    def get_text(self) -> Optional[str]:
        """
        Retorna o texto editado se o diálogo foi aceito (botão OK),
        caso contrário, retorna None.
        Este método deve ser chamado APÓS o diálogo ser executado (dialog.exec()).
        """
        # O resultado é armazenado em _edited_text quando OK é clicado.
        # Se o diálogo foi rejeitado (Cancel, X), _edited_text permanecerá None (ou seu valor inicial).
        # No entanto, o padrão é que get_text() só seja chamado se dialog.exec() == QDialog.DialogCode.Accepted.
        return self._edited_text

    @staticmethod
    def get_text_input(
        parent: Optional[QWidget], title: str, label: Optional[str] = None, initial_text: str = ""
    ) -> Tuple[Optional[str], bool]:
        dialog = EditTaskDialogQt(title=title, initial_text=initial_text, label_text=label, parent=parent)

        result_code = dialog.exec()  # Executa o diálogo

        text_from_dialog: Optional[str] = None  # Inicializa como None
        accepted_flag: bool = False

        if result_code == QDialog.DialogCode.Accepted:
            text_from_dialog = dialog.get_text()  # get_text() retorna Optional[str]
            accepted_flag = True
            # Neste ponto, se accepted_flag é True, text_from_dialog deveria ser str (mesmo que vazia)
            # porque _handle_accept define _edited_text.
            # Se _edited_text pudesse ser None mesmo após accept, a anotação de get_text() está correta.

        # A linha 60 seria uma destas, dependendo da formatação:
        return text_from_dialog, accepted_flag  # Retorna Optional[str] e bool
