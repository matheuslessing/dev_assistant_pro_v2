# dev_assistant_pro/core/use_cases/manage_chat_session_service.py
import logging
from pathlib import Path
from typing import List, Optional

# Importar AppState para interagir com o estado da aplicação
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ChatMessage, ChatSession, DevelopmentPlan  # Adicionar DTOs

# Importar a interface do Port e os DTOs do Domínio
from dev_assistant_pro.core.domain.ports import IChatSessionRepository

logger = logging.getLogger("DevAssistantApp.CoreUseCases")


class ManageChatSessionService:
    def __init__(self, session_repository: IChatSessionRepository, app_state: AppState):
        self._session_repository = session_repository
        self._app_state = app_state
        logger.debug("ManageChatSessionService inicializado.")

    def create_new_session(self, name: str, project_root_path: Optional[Path] = None) -> ChatSession:
        """Cria uma nova sessão de chat e a define como ativa no AppState."""
        logger.info(f"Criando nova sessão: Nome='{name}', Path='{project_root_path}'")
        try:
            new_session_dto = self._session_repository.create_new_session(name, project_root_path)
            # Definir a nova sessão como ativa no AppState
            # Isso também atualizará o current_session_id no AppState
            self._app_state.active_chat_session = new_session_dto
            if new_session_dto.id is not None:  # ID deve ser definido após a criação
                self._app_state.current_session_id = new_session_dto.id
            else:
                logger.error("Nova sessão criada sem ID retornado pelo repositório.")
                # Lançar um erro ou lidar com isso, pois o ID é crucial
                raise ValueError("Repositório não retornou ID para nova sessão.")

            logger.info(f"Nova sessão ID {new_session_dto.id} criada e definida como ativa.")
            return new_session_dto
        except Exception as e:
            logger.error(f"Falha ao criar nova sessão '{name}': {e}", exc_info=True)
            raise

    def load_session_as_active(self, session_id: int) -> Optional[ChatSession]:
        """Carrega uma sessão pelo ID e a define como ativa no AppState."""
        logger.info(f"Carregando sessão ID {session_id} como ativa...")
        try:
            session_dto = self._session_repository.get_by_id(session_id)
            if session_dto:
                self._app_state.active_chat_session = session_dto
                self._app_state.current_session_id = session_id
                logger.info(f"Sessão ID {session_id} ('{session_dto.name}') carregada e definida como ativa.")
            else:
                logger.warning(f"Sessão ID {session_id} não encontrada.")
                # Opcional: limpar a sessão ativa no AppState se não encontrada
                # self._app_state.active_chat_session = None
                # self._app_state.current_session_id = None
            return session_dto
        except Exception as e:
            logger.error(f"Falha ao carregar sessão ID {session_id}: {e}", exc_info=True)
            raise

    def save_active_session(self) -> Optional[ChatSession]:
        """Salva o estado da sessão ativa (do AppState) no repositório."""
        active_session_dto = self._app_state.active_chat_session
        if not active_session_dto:
            logger.warning("Nenhuma sessão ativa para salvar.")
            return None

        logger.info(f"Salvando sessão ativa ID {active_session_dto.id} ('{active_session_dto.name}')...")
        try:
            # O repositório deve atualizar last_accessed_at
            saved_session_dto = self._session_repository.save_session(active_session_dto)
            # Re-definir no AppState para garantir que quaisquer atualizações do repositório (ex: ID, timestamps)
            # sejam refletidas e notifiquem os listeners.
            self._app_state.active_chat_session = saved_session_dto
            logger.info(f"Sessão ativa ID {saved_session_dto.id} salva.")
            return saved_session_dto
        except Exception as e:
            logger.error(f"Falha ao salvar sessão ativa ID {active_session_dto.id}: {e}", exc_info=True)
            raise

    def list_recent_sessions(self, limit: int = 10) -> List[ChatSession]:
        """Lista as sessões recentes."""
        logger.debug(f"Listando {limit} sessões recentes...")
        try:
            return self._session_repository.list_recent(limit)
        except Exception as e:
            logger.error(f"Falha ao listar sessões recentes: {e}", exc_info=True)
            return []  # Retornar lista vazia em caso de erro

    def delete_session(self, session_id: int) -> None:
        """Deleta uma sessão."""
        logger.info(f"Deletando sessão ID {session_id}...")
        try:
            self._session_repository.delete_session(session_id)
            # Se a sessão deletada era a ativa, limpar do AppState
            if self._app_state.current_session_id == session_id:
                self._app_state.active_chat_session = None
                self._app_state.current_session_id = None  # Ou definir para um ID de fallback/default
                logger.info(f"Sessão ativa ID {session_id} foi deletada, AppState limpo.")
            logger.info(f"Sessão ID {session_id} deletada.")
        except Exception as e:
            logger.error(f"Falha ao deletar sessão ID {session_id}: {e}", exc_info=True)
            raise

    def get_active_session_development_plan(self) -> Optional[DevelopmentPlan]:
        """Retorna o plano de desenvolvimento da sessão ativa."""
        if self._app_state.active_chat_session:
            return self._app_state.active_chat_session.development_plan
        return None

    def update_active_session_development_plan(self, plan: DevelopmentPlan) -> None:
        """Atualiza o plano de desenvolvimento na sessão ativa no AppState."""
        if self._app_state.active_chat_session:
            # Criar uma nova instância de ChatSession para garantir que o Pydantic e os listeners do AppState
            # detectem a mudança se o objeto DevelopmentPlan for modificado e reatribuído.
            # Ou, se DevelopmentPlan for imutável, apenas reatribuir.
            # Se ChatSession for um Pydantic model, a atribuição a .development_plan
            # deve ser suficiente se Config.validate_assignment = True.
            # Para ser explícito e garantir notificação do AppState sobre a mudança na sessão:

            current_session = self._app_state.active_chat_session
            # Criar uma cópia com o novo plano. Pydantic model_copy é bom para isso.
            updated_session = current_session.model_copy(update={"development_plan": plan})
            self._app_state.active_chat_session = updated_session  # Dispara o setter do AppState
            logger.debug("Plano de desenvolvimento da sessão ativa atualizado no AppState.")
        else:
            logger.warning("Nenhuma sessão ativa para atualizar o plano de desenvolvimento.")

    def add_message_to_active_session(self, message: ChatMessage) -> None:
        """Adiciona uma mensagem à sessão ativa no AppState."""
        if self._app_state.active_chat_session:
            # Similar ao plano, para garantir notificação, podemos precisar recriar/copiar a sessão.
            current_session = self._app_state.active_chat_session
            new_messages = list(current_session.messages)  # Criar cópia da lista
            new_messages.append(message)
            updated_session = current_session.model_copy(update={"messages": new_messages})
            self._app_state.active_chat_session = updated_session
            logger.debug(
                f"Mensagem '{message.sender}: {message.content[:30]}...' adicionada à sessão ativa no AppState."
            )
        else:
            logger.warning("Nenhuma sessão ativa para adicionar mensagem.")

    # Outros métodos para manipular a sessão ativa (contexto, CWD) podem ser adicionados aqui,
    # sempre atualizando o _app_state.active_chat_session para disparar notificações.
    def update_active_session_context_files(self, context_paths: List[Path]) -> None:
        if self._app_state.active_chat_session:
            current_session = self._app_state.active_chat_session
            updated_session = current_session.model_copy(update={"context_file_paths": context_paths})
            self._app_state.active_chat_session = updated_session
            logger.debug("Arquivos de contexto da sessão ativa atualizados no AppState.")
        else:
            logger.warning("Nenhuma sessão ativa para atualizar arquivos de contexto.")

    def update_active_session_cwd(self, cwd: Optional[Path]) -> None:
        if self._app_state.active_chat_session:
            current_session = self._app_state.active_chat_session
            updated_session = current_session.model_copy(update={"current_working_directory": cwd})
            self._app_state.active_chat_session = updated_session
            logger.debug(f"CWD da sessão ativa atualizado para '{cwd}' no AppState.")
        else:
            logger.warning("Nenhuma sessão ativa para atualizar CWD.")
