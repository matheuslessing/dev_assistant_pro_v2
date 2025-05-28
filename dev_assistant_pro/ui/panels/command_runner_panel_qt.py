# dev_assistant_pro/ui/panels/command_runner_panel_qt.py
import logging
from typing import Any, Dict, Optional

from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from dev_assistant_pro.app_logic import signals as app_signals
from dev_assistant_pro.app_logic.app_state import AppState

logger = logging.getLogger("DevAssistantApp.UI.Panel")


class CommandRunnerPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("CommandRunnerPanelQt")

        # Obter allowed_commands do ConfigContainer via AppState ou DI
        # Por enquanto, vamos usar um placeholder. O MainController/App pode popular isso.
        self.allowed_commands_config: Dict[str, Dict[str, Any]] = {}
        if self._app_state and self._app_state.application_config:  # Supondo que AppConfig pode ter isso
            # Esta é uma suposição, o mapa de comandos está no container, não no AppConfig DTO
            # O ideal é que este painel receba o mapa de comandos via construtor/setter
            # vindo do container.
            pass  # Placeholder para carregar comandos

        # Placeholder de comandos se não carregados
        if not self.allowed_commands_config:
            self.allowed_commands_config = {
                "Verificar Versão Python": {"cmd": ["python", "--version"], "param": False, "description": "..."},
                "Listar Arquivos": {"cmd": ["ls", "-la"], "param": False, "description": "..."},
            }

        self._current_command_details: Optional[Dict[str, Any]] = None

        self._setup_ui()
        self._update_param_input_visibility()  # Chamar para configurar estado inicial

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)

        main_layout.addWidget(QLabel("Selecione um Comando Predefinido:"))
        self.command_combo = QComboBox()
        self.command_combo.addItems(list(self.allowed_commands_config.keys()))
        self.command_combo.currentTextChanged.connect(self._on_command_selected)
        main_layout.addWidget(self.command_combo)

        # Frame para o parâmetro (mostrar/esconder)
        self.param_frame = QFrame()  # Usar QFrame para poder esconder/mostrar
        param_layout = QHBoxLayout(self.param_frame)
        param_layout.setContentsMargins(0, 0, 0, 0)
        self.param_label = QLabel("Parâmetro:")
        param_layout.addWidget(self.param_label)
        self.param_input_edit = QLineEdit()
        param_layout.addWidget(self.param_input_edit)
        main_layout.addWidget(self.param_frame)

        self.btn_execute_command = QPushButton("Executar Comando")
        self.btn_execute_command.clicked.connect(self._handle_execute_command)
        main_layout.addWidget(self.btn_execute_command)

        # TODO: Botão de Cancelar Comando (habilitado durante execução)
        self.btn_cancel_command = QPushButton("Cancelar Comando")
        self.btn_cancel_command.clicked.connect(self._handle_cancel_command)
        self.btn_cancel_command.setEnabled(False)  # Inicialmente desabilitado
        main_layout.addWidget(self.btn_cancel_command)

        main_layout.addStretch(1)
        self.setLayout(main_layout)

        if self.command_combo.count() > 0:
            self._on_command_selected(self.command_combo.currentText())

    def _on_command_selected(self, command_display_name: str):
        self._current_command_details = self.allowed_commands_config.get(command_display_name)
        self._update_param_input_visibility()

    def _update_param_input_visibility(self):
        if self._current_command_details and self._current_command_details.get("param", False):
            self.param_frame.show()
            placeholder = self._current_command_details.get("placeholder", "Valor do parâmetro")
            self.param_label.setText(self._current_command_details.get("description_param", "Parâmetro:"))
            self.param_input_edit.setPlaceholderText(placeholder)
            self.param_input_edit.clear()
        else:
            self.param_frame.hide()
            self.param_input_edit.clear()

    def _handle_execute_command(self) -> None:
        if not self._current_command_details:
            QMessageBox.warning(self, "Nenhum Comando", "Nenhum comando selecionado para executar.")
            return

        param_value: Optional[str] = None
        if self._current_command_details.get("param", False):
            param_value = self.param_input_edit.text().strip()
            if not param_value:
                QMessageBox.warning(
                    self, "Parâmetro Necessário", f"O comando '{self.command_combo.currentText()}' requer um parâmetro."
                )
                return

        # Emitir sinal Blinker para o MainController
        logger.debug(
            f"CommandRunner: Emitindo command_execution_requested. Detalhes: {self._current_command_details}, Param: {param_value}"
        )
        app_signals.command_execution_requested.send(
            self,
            # Passar uma cópia dos detalhes do comando para evitar modificação acidental
            # ou passar apenas a chave e o MainController busca os detalhes.
            # Passar detalhes é mais direto para a ferramenta.
            cmd_details=dict(self._current_command_details),
            param_value=param_value,
        )
        # A UI de execução (botões, etc.) será atualizada pelo AppState.agent_is_busy ou um estado específico de comando.

    def _handle_cancel_command(self):
        logger.debug("CommandRunner: Emitindo command_cancel_requested.")
        app_signals.command_cancel_requested.send(self)

    def set_execution_state(self, is_executing: bool):
        """Atualiza a UI com base no estado de execução do comando."""
        self.command_combo.setEnabled(not is_executing)
        self.param_input_edit.setEnabled(not is_executing and self.param_frame.isVisible())
        self.btn_execute_command.setEnabled(not is_executing)
        self.btn_cancel_command.setEnabled(is_executing)
        if is_executing:
            self.btn_execute_command.setText("Executando...")
        else:
            self.btn_execute_command.setText("Executar Comando")

    def load_allowed_commands(self, commands_map: Dict[str, Dict[str, Any]]):
        """Método para popular os comandos permitidos, chamado pelo MainController/App."""
        logger.debug(f"CommandRunnerPanelQt: Carregando comandos permitidos: {len(commands_map)} comandos.")
        self.allowed_commands_config = commands_map
        self.command_combo.clear()
        self.command_combo.addItems(list(self.allowed_commands_config.keys()))
        if self.command_combo.count() > 0:
            self.command_combo.setCurrentIndex(0)  # Dispara _on_command_selected
        else:
            self._current_command_details = None
            self._update_param_input_visibility()
