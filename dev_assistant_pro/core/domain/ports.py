# dev_assistant_pro/core/domain/ports.py
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Protocol, Union

# Importar os DTOs/Models definidos no Passo 0.2
from .models import (
    ApplicationConfig,
    ChatSession,
    FileContextItem,  # Renomeado de FileContextItemDTO para consistência
)

# --- DTOs específicos para Portas/Interfaces (se necessário) ---
# Estes podem ser definidos aqui ou em models.py se forem mais genéricos


class LLMPromptDetails(Protocol):  # Exemplo de DTO para ILLMService
    system_instruction_parts: List[str]
    file_context_section: str
    user_message_content: str
    # Adicionar outros campos que o LLMService precise para construir o prompt
    # ex: is_json_expected: bool


class LLMResponse(Protocol):  # Exemplo de DTO para ILLMService
    content: str
    is_error: bool
    error_message: Optional[str]
    # Adicionar outros campos da resposta do LLM, como token usage, etc.


class CommandOutputEvent(Protocol):  # Exemplo de DTO para ICommandExecutor
    type: str  # 'stdout', 'stderr', 'exit_code', 'info', 'error'
    data: Any
    command_str: Optional[str] = None  # O comando que gerou este evento


class AgentInput(Protocol):  # Exemplo de DTO para IAgentService
    user_message: str
    intent: Optional[str] = None
    intent_details: Optional[Dict[str, Any]] = None
    # Outros campos necessários para o AgentStateModel


class AgentOutput(Protocol):  # Exemplo de DTO para IAgentService
    response_payload: Union[str, Dict[str, Any], Exception]  # Usar Union para tipos de resposta
    # Adicionar outros metadados da resposta do agente


# --- Interfaces de Repositório ---


class IApplicationConfigRepository(Protocol):
    def load(self) -> ApplicationConfig:
        """Carrega a configuração da aplicação."""
        ...

    def save(self, config: ApplicationConfig) -> None:
        """Salva a configuração da aplicação."""
        ...


class IChatSessionRepository(Protocol):
    def get_by_id(self, session_id: int) -> Optional[ChatSession]:
        """Recupera uma sessão de chat pelo seu ID."""
        ...

    def get_by_name(self, name: str) -> Optional[ChatSession]:
        """Recupera uma sessão de chat pelo seu nome (se nomes forem únicos)."""
        ...

    def list_recent(self, limit: int = 10) -> List[ChatSession]:
        """Lista as sessões de chat mais recentes."""
        ...

    def create_new_session(self, name: str, project_root_path: Optional[Path] = None) -> ChatSession:
        """Cria uma nova sessão de chat."""
        # Nota: O nome anterior era 'create', mudei para ser mais explícito.
        ...

    def save_session(self, session: ChatSession) -> ChatSession:
        """Salva (cria ou atualiza) uma sessão de chat. Retorna a sessão com ID atualizado se for nova."""
        # Nota: O nome anterior era 'save', mudei para ser mais explícito.
        ...

    def delete_session(self, session_id: int) -> None:
        """Deleta uma sessão de chat pelo seu ID."""
        ...

    # Métodos adicionais podem ser necessários, como para salvar/carregar apenas mensagens,
    # ou atualizar campos específicos de uma sessão.


# --- Interfaces de Serviço de Infraestrutura/Adapters ---


class ILLMService(Protocol):
    def generate_response(self, prompt_details: LLMPromptDetails) -> LLMResponse:  # Usando DTOs
        """
        Gera uma resposta de um modelo de linguagem grande.
        prompt_details: Um objeto contendo todas as partes necessárias para construir o prompt.
        Retorna um objeto LLMResponse com o conteúdo e status.
        """
        ...


class IFileContextBuilder(Protocol):
    def build_context_from_paths(self, paths: List[Path]) -> List[FileContextItem]:  # Retorna lista de DTOs
        """
        Constrói o contexto a partir de uma lista de caminhos de arquivo/pasta.
        Retorna uma lista de FileContextItem (DTOs).
        """
        ...


class ICommandExecutor(Protocol):
    async def execute_command(
        self,
        # command_parts: List[str], working_directory: Optional[Path] = None
    ) -> AsyncIterator[CommandOutputEvent]:  # Usando DTO
        """
        Executa um comando de sistema de forma assíncrona e faz stream da saída.
        Retorna um iterador assíncrono de CommandOutputEvent.
        """
        # O yield dentro de um método async o torna um gerador assíncrono
        # Este é apenas um stub de interface, a implementação terá o yield.
        # Para satisfazer o linter de protocolo, podemos fazer:
        if False:  # pragma: no cover
            yield  # type: ignore
        ...


class IAgentService(Protocol):  # Ou IAgentOrchestrator
    async def invoke_agent(self, agent_input: AgentInput) -> AgentOutput:  # Usando DTOs
        """
        Invoca o agente principal (LangGraph) com uma entrada e retorna sua saída.
        Pode ser assíncrono se as chamadas de ferramenta ou LLM forem assíncronas.
        """
        ...


# --- Interfaces para Serviços de UI (se necessário desacoplar da implementação Qt) ---
# Exemplo:
# class INotificationService(Protocol):
#     def show_info(self, title: str, message: str) -> None: ...
#     def show_error(self, title: str, message: str) -> None: ...
