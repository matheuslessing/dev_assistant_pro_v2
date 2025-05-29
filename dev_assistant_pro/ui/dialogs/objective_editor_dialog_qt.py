# dev_assistant_pro/ui/dialogs/objective_editor_dialog_qt.py
import html  # Certifique-se que html está importado
import logging
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,  # Adicionado QLabel
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from dev_assistant_pro.app_logic import signals as app_signals
from dev_assistant_pro.core.use_cases.project_specification_service import (
    ProjectSpecificationService,
    SpecificationRefinementLLMResponse,
)

logger = logging.getLogger("DevAssistantApp.UI.Dialog")


class ObjectiveEditorDialogQt(QDialog):
    # ... (__init__, _setup_ui, _connect_signals_slots como antes) ...
    def __init__(
        self,
        project_spec_service: ProjectSpecificationService,
        current_specification_text: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._project_spec_service = project_spec_service
        self._initial_specification_text = current_specification_text
        self.setWindowTitle("Definir/Editar Especificação do Projeto")
        self.setMinimumSize(800, 600)
        self.setModal(True)
        self._original_spec_before_suggestion: Optional[str] = None
        self._agent_suggested_text_cache: Optional[str] = None
        self._setup_ui()
        self._connect_signals_slots()
        self.spec_text_edit.setPlainText(self._initial_specification_text)

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(splitter, 1)
        self.spec_text_edit = QTextEdit()
        self.spec_text_edit.setPlaceholderText("Digite a especificação detalhada do projeto aqui...")
        splitter.addWidget(self.spec_text_edit)
        refinement_widget = QWidget()
        refinement_layout = QVBoxLayout(refinement_widget)
        self.refinement_chat_display = QTextEdit()
        self.refinement_chat_display.setReadOnly(True)
        refinement_layout.addWidget(self.refinement_chat_display, 1)
        self.suggestion_feedback_label = QLabel("")
        self.suggestion_feedback_label.setWordWrap(True)
        refinement_layout.addWidget(self.suggestion_feedback_label)
        suggestion_buttons_layout = QHBoxLayout()
        self.btn_accept_suggestion = QPushButton("Manter Sugestão")
        self.btn_accept_suggestion.setVisible(False)
        self.btn_accept_suggestion.clicked.connect(self._handle_accept_suggestion)
        suggestion_buttons_layout.addWidget(self.btn_accept_suggestion)
        self.btn_revert_suggestion = QPushButton("Reverter para Anterior")
        self.btn_revert_suggestion.setVisible(False)
        self.btn_revert_suggestion.clicked.connect(self._handle_revert_suggestion)
        suggestion_buttons_layout.addWidget(self.btn_revert_suggestion)
        refinement_layout.addLayout(suggestion_buttons_layout)
        refinement_input_layout = QHBoxLayout()
        self.refinement_prompt_edit = QLineEdit()
        self.refinement_prompt_edit.setPlaceholderText("Peça ajuda para refinar a especificação...")
        refinement_input_layout.addWidget(self.refinement_prompt_edit, 1)
        self.btn_send_refinement = QPushButton("Refinar")
        refinement_input_layout.addWidget(self.btn_send_refinement)
        refinement_layout.addLayout(refinement_input_layout)
        splitter.addWidget(refinement_widget)
        splitter.setSizes([500, 300])
        self.button_box = QDialogButtonBox()
        self.btn_save_generate = self.button_box.addButton(
            "Salvar e Gerar Plano", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.btn_save_only = self.button_box.addButton("Salvar Apenas", QDialogButtonBox.ButtonRole.AcceptRole)
        self.button_box.addButton(QDialogButtonBox.StandardButton.Cancel)
        main_layout.addWidget(self.button_box)
        self.setLayout(main_layout)

    def _connect_signals_slots(self):
        self.btn_send_refinement.clicked.connect(self._handle_send_refinement_prompt)
        self.refinement_prompt_edit.returnPressed.connect(self._handle_send_refinement_prompt)
        self.btn_save_generate.clicked.connect(self._handle_save_and_generate)
        self.btn_save_only.clicked.connect(self._handle_save_only)
        self.button_box.rejected.connect(self.reject)

    def _handle_send_refinement_prompt(self):
        user_prompt = self.refinement_prompt_edit.text().strip()
        current_spec = self.spec_text_edit.toPlainText().strip()
        if not user_prompt:
            QMessageBox.warning(self, "Prompt Vazio", "Por favor, digite uma instrução para o refinamento.")
            return
        if self.btn_accept_suggestion.isVisible():
            QMessageBox.information(self, "Sugestão Pendente", "Por favor, mantenha ou reverta a sugestão atual.")
            return
        self.refinement_prompt_edit.clear()
        self._add_to_refinement_chat("Você", user_prompt)  # Corrigido para "Você"
        self._add_to_refinement_chat("Sistema", "Refinando especificação com o agente...")
        self.set_refinement_ui_busy(True)
        try:
            response_data: SpecificationRefinementLLMResponse = (
                self._project_spec_service.refine_specification_with_llm(current_spec, user_prompt)
            )
            self._process_agent_refinement_response(response_data, None)
        except Exception as e:
            self._process_agent_refinement_response(None, str(e))
        finally:
            self.set_refinement_ui_busy(False)

    def _process_agent_refinement_response(
        self, response_data: Optional[SpecificationRefinementLLMResponse], error_message: Optional[str]
    ):
        self.set_refinement_ui_busy(False)
        if error_message:
            self._add_to_refinement_chat("Agente", f"Erro no refinamento: {error_message}", is_error=True)
            QMessageBox.critical(self, "Erro de Refinamento", f"Ocorreu um erro: {error_message}")
            return
        if response_data:
            self._add_to_refinement_chat("Agente", f"Sugestão recebida:\nExplicação: {response_data['explanation']}")
            self._original_spec_before_suggestion = self.spec_text_edit.toPlainText()
            self._agent_suggested_text_cache = response_data["suggested_text"]
            self.spec_text_edit.setPlainText(self._agent_suggested_text_cache)
            self.suggestion_feedback_label.setText(
                f"<b>Sugestão do Agente Aplicada:</b><br>{html.escape(response_data['explanation'])}"
            )  # Escapar explicação
            self.btn_accept_suggestion.setVisible(True)
            self.btn_revert_suggestion.setVisible(True)
            self.spec_text_edit.setReadOnly(True)
        else:
            self._add_to_refinement_chat("Agente", "Não foi possível obter uma sugestão válida.", is_error=True)

    def _handle_accept_suggestion(self):
        self._add_to_refinement_chat("Sistema", "Sugestão do agente mantida.")
        self._clear_suggestion_state()

    def _handle_revert_suggestion(self):
        if self._original_spec_before_suggestion is not None:
            self.spec_text_edit.setPlainText(self._original_spec_before_suggestion)
            self._add_to_refinement_chat("Sistema", "Sugestão do agente revertida para o texto anterior.")
        self._clear_suggestion_state()

    def _clear_suggestion_state(self):
        self.spec_text_edit.setReadOnly(False)
        self.suggestion_feedback_label.clear()
        self.btn_accept_suggestion.setVisible(False)
        self.btn_revert_suggestion.setVisible(False)
        self._original_spec_before_suggestion = None
        self._agent_suggested_text_cache = None

    def _add_to_refinement_chat(
        self, sender: str, message: str, is_error: bool = False
    ) -> None:  # Adicionar tipo de retorno
        color = "red" if is_error else ("#569cd6" if sender == "Você" else "#4ec9b0")  # Usar cores hex
        # Escapar sender e message, e substituir \n por <br> na mensagem
        escaped_sender = html.escape(sender)
        escaped_message_with_br = html.escape(message).replace("\n", "<br>")  # MUDANÇA AQUI

        # Adicionar uma quebra de linha antes se não for a primeira mensagem
        if self.refinement_chat_display.toPlainText() != "":
            self.refinement_chat_display.append("")

        self.refinement_chat_display.append(
            f"<b style='color:{color};'>{escaped_sender}:</b><br>{escaped_message_with_br}"
        )
        # self.refinement_chat_display.append("") # Espaçamento extra

    def set_refinement_ui_busy(self, busy: bool) -> None:  # Adicionar tipo de retorno
        self.refinement_prompt_edit.setEnabled(not busy)
        self.btn_send_refinement.setEnabled(not busy)
        self.spec_text_edit.setReadOnly(busy or self.btn_accept_suggestion.isVisible())

    def _handle_save_and_generate(self) -> None:  # Adicionar tipo de retorno
        if self.btn_accept_suggestion.isVisible():
            self._handle_accept_suggestion()
        final_spec = self.spec_text_edit.toPlainText().strip()
        if not final_spec:
            QMessageBox.warning(self, "Especificação Vazia", "A especificação do projeto não pode estar vazia.")
            return
        app_signals.save_spec_and_generate_plan_requested.send(self, specification_text=final_spec)
        self.accept()

    def _handle_save_only(self) -> None:  # Adicionar tipo de retorno
        if self.btn_accept_suggestion.isVisible():
            self._handle_accept_suggestion()
        final_spec = self.spec_text_edit.toPlainText().strip()
        if not final_spec:
            QMessageBox.warning(self, "Especificação Vazia", "A especificação do projeto não pode estar vazia.")
            return
        app_signals.save_spec_only_requested.send(self, specification_text=final_spec)
        self.accept()
