# dev_assistant_pro/core/domain/models.py
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

# MUDANÇA: Importar de pydantic em vez de pydantic.v1
from pydantic import BaseModel, Field, SecretStr, field_validator

# --- Modelos de Configuração ---


class LLMProviderConfig(BaseModel):
    api_key: Optional[SecretStr] = None  # SecretStr do Pydantic V2 é similar
    model_name: Optional[str] = None
    additional_params: Dict[str, Any] = Field(default_factory=dict)

    # MUDANÇA: Config interna agora é model_config (um dicionário)
    model_config = {"validate_assignment": True, "arbitrary_types_allowed": True}


class ApplicationConfig(BaseModel):
    active_llm_provider_name: str = "OpenAI"
    llm_provider_configs: Dict[str, LLMProviderConfig] = Field(
        default_factory=lambda: {
            "OpenAI": LLMProviderConfig(model_name="gpt-3.5-turbo"),
            "Google Gemini": LLMProviderConfig(model_name="gemini-pro"),  # Nome do modelo corrigido
            "Azure OpenAI": LLMProviderConfig(additional_params={"api_version": "2023-12-01-preview"}),
        }
    )
    last_active_session_id: Optional[int] = 1

    model_config = {"validate_assignment": True, "arbitrary_types_allowed": True}


# --- Modelos de Sessão e Chat ---


class ChatMessage(BaseModel):
    sender: str
    content: str
    is_error: bool = False
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    # MUDANÇA: @validator para @field_validator
    @field_validator("sender")
    @classmethod
    def sender_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Sender must not be empty")
        return value


class ImplementationStep(BaseModel):
    id: str = Field(default_factory=lambda: f"step_{uuid.uuid4().hex[:8]}")
    title: str
    description: str
    status: str = "pendente"
    agent_notes: Optional[str] = None
    sub_steps: List["ImplementationStep"] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def title_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Step title must not be empty")
        return value

    @field_validator("status")
    @classmethod
    def status_must_be_valid(cls, value: str) -> str:
        # Se você decidir usar status em inglês internamente e traduzir na UI:
        # allowed_statuses = {"pending", "in progress", "completed", "blocked"}
        # Se mantiver em português internamente (como estava):
        allowed_statuses = {"pendente", "em progresso", "concluído", "bloqueado"}
        if value not in allowed_statuses:
            raise ValueError(f"Invalid status: {value}. Allowed: {allowed_statuses}")
        return value

    # MUDANÇA: Em Pydantic V2, para referências futuras, se houver problemas,
    # chamamos .model_rebuild() na classe após todas as definições,
    # mas geralmente List["ImplementationStep"] funciona bem.
    # Não há mais .update_forward_refs() explícito aqui.


class DevelopmentPlan(BaseModel):
    project_specification: str
    implementation_steps: List[ImplementationStep] = Field(default_factory=list)

    @field_validator("project_specification")
    @classmethod
    def specification_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Project specification must not be empty")
        return value


class ChatSession(BaseModel):
    id: Optional[int] = None
    name: str
    project_root_path: Optional[Path] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_accessed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    context_file_paths: List[Path] = Field(default_factory=list)
    current_working_directory: Optional[Path] = None
    messages: List[ChatMessage] = Field(default_factory=list)
    development_plan: Optional[DevelopmentPlan] = None

    @field_validator("name")
    @classmethod
    def name_must_not_be_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Session name must not be empty")
        return value

    model_config = {"validate_assignment": True, "arbitrary_types_allowed": True}


# --- Modelos para Agente e Ferramentas ---


class FileContextItem(BaseModel):
    name: str
    path: Path
    content: str


class AgentToolCallRequest(BaseModel):
    tool_name: str
    tool_input: Dict[str, Any]


class AgentToolCallResponse(BaseModel):
    tool_name: str
    tool_output: Any
    is_error: bool = False


class AgentStateModel(BaseModel):
    messages: List[Any]  # LangChain BaseMessage. Pydantic V2 é melhor com tipos genéricos.
    # Para maior rigor, você criaria wrappers Pydantic para mensagens LangChain.
    context_files_data: List[FileContextItem] = Field(default_factory=list)
    is_plan_generation_request: bool = False
    is_step_refinement_request: bool = False
    is_step_execution_request: bool = False
    project_specification: Optional[str] = None
    current_step_details: Optional[ImplementationStep] = None


class ConsoleMessage(BaseModel):
    text: str
    tag: str = "stdout"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CommandOutputEvent(BaseModel):
    type: str
    data: Any
    command_str: Optional[str] = None

    @field_validator("type")
    @classmethod
    def type_must_be_valid(cls, value: str) -> str:
        allowed_types = {"stdout", "stderr", "exit_code", "info", "error"}
        if value not in allowed_types:
            raise ValueError(f"Invalid CommandOutputEvent type: {value}. Allowed: {allowed_types}")
        return value


class LLMPromptDetails(BaseModel):
    system_instruction_parts: List[str] = Field(default_factory=list)
    file_context_section: str = ""
    user_message_content: str
    is_json_expected: bool = False


class LLMResponse(BaseModel):
    content: str
    is_error: bool = False
    error_message: Optional[str] = None


class AgentInput(BaseModel):
    user_message: str
    intent: Optional[str] = None
    intent_details: Optional[Dict[str, Any]] = None


class AgentOutput(BaseModel):
    response_payload: Union[str, Dict[str, Any], Exception]

    model_config = {
        "arbitrary_types_allowed": True  # Para permitir Exception
    }


ImplementationStep.model_rebuild()
