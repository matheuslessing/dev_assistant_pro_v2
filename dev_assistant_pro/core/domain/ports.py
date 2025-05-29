# dev_assistant_pro/core/domain/ports.py
from pathlib import Path
from typing import AsyncIterator, List, Optional, Protocol, Tuple, runtime_checkable

# Importar os DTOs/Models definidos no Passo 0.2
from .models import (
    AgentInput,
    AgentOutput,  # Renomeado de FileContextItemDTO para consistência
    ApplicationConfig,
    ChatSession,
    CommandOutputEvent,
    FileContextItem,
    LLMPromptDetails,
    LLMResponse,
)


@runtime_checkable
class IApplicationConfigRepository(Protocol):
    def load(self) -> ApplicationConfig:
        """Carrega a configuração da aplicação."""
        ...

    def save(self, config: ApplicationConfig) -> None:
        """Salva a configuração da aplicação."""
        ...


@runtime_checkable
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


@runtime_checkable
class ILLMService(Protocol):
    def generate_response(self, prompt_details: LLMPromptDetails) -> LLMResponse:  # Usando DTOs
        """
        Gera uma resposta de um modelo de linguagem grande.
        prompt_details: Um objeto contendo todas as partes necessárias para construir o prompt.
        Retorna um objeto LLMResponse com o conteúdo e status.
        """
        ...


@runtime_checkable
class IFileContextBuilder(Protocol):
    def build_context_from_paths(self, paths: List[Path]) -> Tuple[List[FileContextItem], List[str]]:  # Modificado
        """
        Constrói o contexto a partir de uma lista de caminhos de arquivo/pasta.
        Retorna uma tupla contendo a lista de FileContextItem (DTOs) e uma lista de mensagens de aviso.
        """
        ...


@runtime_checkable
class ICommandExecutor(Protocol):
    async def execute_command(
        self,
        command_parts: List[str],  # noqa: ARG002
        working_directory: Optional[Path] = None,  # noqa: ARG002
    ) -> AsyncIterator[CommandOutputEvent]:  # AGORA USA O DTO CommandOutputEvent
        if False:  # pragma: no cover
            yield  # type: ignore
        ...


@runtime_checkable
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
