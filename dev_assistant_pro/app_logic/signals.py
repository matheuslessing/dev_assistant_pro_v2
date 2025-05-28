# dev_assistant_pro/app_logic/signals.py
from blinker import signal

# --- Sinais da UI para a Lógica da Aplicação (Controlador/Casos de Uso) ---

# WelcomeScreen / Sessão
new_session_requested = signal("ui-new-session-requested")  # Args: name: str, project_root_path: Optional[Path]
open_session_requested = signal("ui-open-session-requested")  # Args: session_id: int
import_external_project_requested = signal("ui-import-external-project-requested")  # Args: name: str, path: Path

# FileExplorerPanel
ui_context_selection_changed = signal("ui-context-selection-changed")  # Args: selected_paths: List[Path]

# ChatPanel
user_chat_submitted = signal("ui-user-chat-submitted")  # Args: user_message: str
# context_item_removal_requested já foi definido no prompt mestre, será usado pelo ChatPanel e FileExplorer
context_item_removal_requested = signal("ui-context-item-removal-requested")  # Args: path_to_remove: Path

# ObjectiveEditorDialog / PlanDisplayPanel (Especificação)
edit_specification_requested = signal("ui-edit-specification-requested")  # Sinal para abrir o editor
save_spec_and_generate_plan_requested = signal("ui-save-spec-generate-plan-requested")  # Args: specification_text: str
save_spec_only_requested = signal("ui-save-spec-only-requested")  # Args: specification_text: str
refine_specification_with_agent_requested = signal(
    "ui-refine-spec-with-agent-requested"
)  # Args: current_spec: str, user_prompt: str, response_handler_callback: Callable

# PlanDisplayPanel / ImplementationStepsTreeView (Passos do Plano)
step_status_change_requested = signal("ui-step-status-change-requested")  # Args: step_id: str, new_status: str
step_description_edit_requested = signal(
    "ui-step-desc-edit-requested"
)  # Args: step_id: str, current_title: str, current_description: str
add_manual_sub_step_requested = signal(
    "ui-add-manual-sub-step-requested"
)  # Args: parent_step_id: str, sub_step_title: str, sub_step_description: str
refine_step_with_agent_requested = signal(
    "ui-refine-step-with-agent-requested"
)  # Args: step_id: str, step_title: str, step_description: str, project_spec: str
execute_step_with_agent_requested = signal(
    "ui-execute-step-with-agent-requested"
)  # Args: step_id: str, step_title: str, step_description: str, project_spec: str

# CommandRunnerPanel
command_execution_requested = signal(
    "ui-command-execution-requested"
)  # Args: command_key: str (ou cmd_details DTO), param_value: Optional[str]
command_cancel_requested = signal("ui-command-cancel-requested")  # No Args

# LLMConfigPanel / Configurações Gerais
llm_config_changed_in_ui = signal("ui-llm-config-changed")  # Args: provider_name: str, params: Dict
save_application_config_requested = signal(
    "ui-save-app-config-requested"
)  # Pode ser disparado por um botão "Salvar Configs" geral

# --- Sinais da Lógica da Aplicação / Core para a UI ou outros listeners ---
# (Estes são mais como "Eventos de Domínio" ou "Eventos de Estado")
# Muitos destes serão tratados pela UI observando o AppState diretamente.
# Sinais aqui são para eventos mais significativos ou que não se encaixam bem no AppState.

agent_response_ready = signal("app-agent-response-ready")  # Args: agent_output: AgentOutputDTO
# (Este sinal seria emitido pelo AgentOrchestrationService ou seu adapter)

application_config_loaded = signal("app-config-loaded")  # Args: config: ApplicationConfigDTO
active_session_loaded = signal("app-active-session-loaded")  # Args: session: ChatSessionDTO

# Sinal para notificar a UI para atualizar a barra de status (se não usar AppState diretamente)
# status_bar_message_updated = signal('app-status-bar-message-updated') # Args: message: str, clear_after: Optional[int]
# (AppState já tem um mecanismo de listener para isso, então este pode ser redundante)

# Sinal para adicionar mensagem ao console da UI (se não usar AppState diretamente)
# console_message_added = signal('app-console-message-added') # Args: message: ConsoleMessageDTO
# (AppState já tem um mecanismo de listener para isso)

# Sinal para quando o processo de um comando termina
command_execution_finished = signal(
    "app-command-execution-finished"
)  # Args: event: CommandOutputEventDTO (com type='exit_code')

# Sinal para indicar que o agente começou/terminou de processar
# (AppState.agent_is_busy já cobre isso com listeners)
# agent_processing_started = signal('app-agent-processing-started')
# agent_processing_finished = signal('app-agent-processing-finished')
