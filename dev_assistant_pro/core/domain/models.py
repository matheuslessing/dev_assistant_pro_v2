# dev_assistant_pro/core/domain/models.py
import uuid
from datetime import datetime, timezone  # Usar timezone.utc
from pathlib import Path  # Para caminhos de arquivo/diretório
from typing import Any, Dict, List, Optional, Union  # 'Any' pode ser usado com cautela para campos muito genéricos

from pydantic.v1 import BaseModel, Field, SecretStr, validator

# --- Modelos de Configuração ---


class LLMProviderConfig(BaseModel):
    """Configurações específicas para um provedor LLM."""

    api_key: Optional[SecretStr] = None
    model_name: Optional[str] = None
    # Campos comuns, podem ser expandidos por provedor específico se necessário
    # Ex: Azure pode ter 'endpoint', 'deployment_name', 'api_version'
    # Gemini pode ter 'project_id' etc.
    # Usaremos um campo 'additional_params' para flexibilidade por enquanto.
    additional_params: Dict[str, Any] = Field(default_factory=dict)

    # Exemplo de como você poderia ter campos específicos para Azure:
    # azure_endpoint: Optional[str] = None
    # azure_deployment_name: Optional[str] = None
    # azure_api_version: Optional[str] = None

    class Config:
        validate_assignment = True
        arbitrary_types_allowed = True  # Revalida ao atribuir a campos após a criação


class ApplicationConfig(BaseModel):
    """Configurações globais da aplicação."""

    active_llm_provider_name: str = "OpenAI"  # Default
    llm_provider_configs: Dict[str, LLMProviderConfig] = Field(
        default_factory=lambda: {
            "OpenAI": LLMProviderConfig(model_name="gpt-3.5-turbo"),
            "Google Gemini": LLMProviderConfig(model_name="gemini-1.5-pro-latest"),
            "Azure OpenAI": LLMProviderConfig(additional_params={"api_version": "2023-12-01-preview"}),
        }
    )
    last_active_session_id: Optional[int] = 1  # Default para a primeira sessão

    class Config:
        validate_assignment = True
        arbitrary_types_allowed = True


# --- Modelos de Sessão e Chat ---


class ChatMessage(BaseModel):
    """Representa uma única mensagem no chat."""

    sender: str
    content: str
    is_error: bool = False
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @validator("sender")
    @classmethod
    def sender_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Sender must not be empty")
        return value


class ImplementationStep(BaseModel):
    """Representa um passo no plano de implementação."""

    id: str = Field(default_factory=lambda: f"step_{uuid.uuid4().hex[:8]}")
    title: str
    description: str
    status: str = "pendente"  # Ex: "pendente", "em_progresso", "concluido", "bloqueado"
    agent_notes: Optional[str] = None
    sub_steps: List["ImplementationStep"] = Field(default_factory=list)

    @validator("title")
    @classmethod
    def title_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Step title must not be empty")
        return value

    @validator("status")
    @classmethod
    def status_must_be_valid(cls, value: str) -> str:
        allowed_statuses = {"pendente", "em progresso", "concluído", "bloqueado"}  # Corrigido para "concluído"
        if value not in allowed_statuses:
            raise ValueError(f"Invalid status: {value}. Allowed: {allowed_statuses}")
        return value

    # Para permitir referências futuras (sub_steps: List['ImplementationStep'])
    # model_rebuild() é chamado automaticamente pelo Pydantic após a definição da classe.
    # Se você estiver usando Pydantic V2, isso é feito com `model_rebuild(force=True)` ou
    # `RootModel[List[ImplementationStep]].model_rebuild()`.
    # Para Pydantic V1, `update_forward_refs()` era usado, mas `model_rebuild` é mais moderno.
    # Pydantic geralmente lida com isso bem para tipos List[Self] ou List['ClassName'].
    # Se houver problemas, pode ser necessário chamar explicitamente após todas as classes serem definidas.


class DevelopmentPlan(BaseModel):
    """Representa o plano de desenvolvimento completo para uma especificação."""

    project_specification: str
    implementation_steps: List[ImplementationStep] = Field(default_factory=list)

    @validator("project_specification")
    @classmethod
    def specification_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Project specification must not be empty")
        return value


class ChatSession(BaseModel):
    """Representa uma sessão de chat/projeto assistido."""

    id: Optional[int] = None  # Definido pelo repositório ao salvar pela primeira vez
    name: str
    project_root_path: Optional[Path] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_accessed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    context_file_paths: List[Path] = Field(default_factory=list)
    current_working_directory: Optional[Path] = None
    messages: List[ChatMessage] = Field(default_factory=list)
    development_plan: Optional[DevelopmentPlan] = None

    @validator("name")
    @classmethod
    def name_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Session name must not be empty")
        return value

    # Para garantir que last_accessed_at seja atualizado ao modificar outros campos
    # Isso é mais complexo e geralmente tratado na lógica de serviço/repositório
    # ao salvar, em vez de no modelo Pydantic diretamente, a menos que você use
    # um modelo Pydantic mutável com lógica customizada nos setters.
    # Por simplicidade, vamos assumir que o serviço de repositório atualiza last_accessed_at.

    class Config:
        validate_assignment = True
        arbitrary_types_allowed = True


# --- Modelos para Agente e Ferramentas (Exemplos, podem ser expandidos) ---


class FileContextItem(BaseModel):
    """Item de arquivo para contexto do agente."""

    name: str
    path: Path  # Caminho completo para referência, se necessário
    content: str


class AgentToolCallRequest(BaseModel):
    """Solicitação de chamada de ferramenta pelo agente."""

    tool_name: str
    tool_input: Dict[str, Any]


class AgentToolCallResponse(BaseModel):
    """Resposta de uma chamada de ferramenta."""

    tool_name: str
    tool_output: Any  # Pode ser string, dict, etc.
    is_error: bool = False


class AgentStateModel(BaseModel):  # DTO para o AgentState do LangGraph
    """Estado interno do agente LangGraph."""

    messages: List[Any]  # Lista de BaseMessage (LangChain), difícil de tipar estritamente com Pydantic sem wrappers
    context_files_data: List[FileContextItem] = Field(default_factory=list)
    is_plan_generation_request: bool = False
    is_step_refinement_request: bool = False
    is_step_execution_request: bool = False
    project_specification: Optional[str] = None
    current_step_details: Optional[ImplementationStep] = None  # Usar o DTO do passo


class ConsoleMessage(BaseModel):
    """Mensagem para o console da UI."""

    text: str
    tag: str = "stdout"  # stdout, stderr, info, etc.
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CommandOutputEvent(BaseModel):  # MUDAR DE Protocol PARA BaseModel
    """Evento de saída de um comando executado."""

    type: str  # Ex: 'stdout', 'stderr', 'exit_code', 'info', 'error'
    data: Any  # Conteúdo da linha de stdout/stderr, ou o código de saída para 'exit_code'
    command_str: Optional[str] = None  # O comando que gerou este evento

    @validator("type")
    @classmethod
    def type_must_be_valid(cls, value: str) -> str:
        allowed_types = {"stdout", "stderr", "exit_code", "info", "error"}
        if value not in allowed_types:
            raise ValueError(f"Invalid CommandOutputEvent type: {value}. Allowed: {allowed_types}")
        return value


class LLMPromptDetails(BaseModel):  # MUDAR DE Protocol PARA BaseModel
    system_instruction_parts: List[str] = Field(default_factory=list)
    file_context_section: str = ""
    user_message_content: str
    is_json_expected: bool = False  # Adicionado na última iteração


class LLMResponse(BaseModel):  # MUDAR DE Protocol PARA BaseModel
    content: str
    is_error: bool = False
    error_message: Optional[str] = None
    # token_usage: Optional[Dict[str, int]] = None # Exemplo


class AgentInput(BaseModel):  # MUDAR DE Protocol PARA BaseModel
    user_message: str
    intent: Optional[str] = None
    intent_details: Optional[Dict[str, Any]] = None
    # Adicionar outros campos se necessário para construir o AgentStateModel


class AgentOutput(BaseModel):  # MUDAR DE Protocol PARA BaseModel
    response_payload: Union[str, Dict[str, Any], Exception]

    # Adicionar outros metadados da resposta do agente

    class Config:
        arbitrary_types_allowed = True  # Para permitir Exception no Union
