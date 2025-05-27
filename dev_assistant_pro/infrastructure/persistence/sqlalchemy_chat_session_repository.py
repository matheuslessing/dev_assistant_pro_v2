# dev_assistant_pro/infrastructure/persistence/sqlalchemy_chat_session_repository.py
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, List, Optional  # Adicionado Dict, Any

from sqlalchemy import desc  # Para ordenação
from sqlalchemy.orm import Session as SQLAlchemySession
from sqlalchemy.orm import selectinload

from dev_assistant_pro.core.domain.models import ChatMessage, ChatSession, DevelopmentPlan

# Importar a interface do Port e os DTOs do Domínio
from dev_assistant_pro.core.domain.ports import IChatSessionRepository

# Importar os modelos ORM
from .sqlalchemy_models import ChatMessageORM, ChatSessionORM

logger = logging.getLogger("DevAssistantApp.Persistence")


class SQLAlchemyChatSessionRepository(IChatSessionRepository):
    def __init__(self, session_factory: Callable[[], SQLAlchemySession]):
        self._session_factory = session_factory
        logger.debug("SQLAlchemyChatSessionRepository inicializado.")

    def _to_dto(self, session_orm: ChatSessionORM) -> ChatSession:
        """Converte um ChatSessionORM para o DTO ChatSession."""
        messages_dto = [
            ChatMessage(
                sender=msg_orm.sender, content=msg_orm.content, is_error=msg_orm.is_error, timestamp=msg_orm.timestamp
            )
            for msg_orm in sorted(session_orm.messages, key=lambda m: m.timestamp)  # Ordenar mensagens
        ]

        dev_plan_dto: Optional[DevelopmentPlan] = None
        if session_orm.development_plan_json:
            try:
                plan_dict = json.loads(session_orm.development_plan_json)
                dev_plan_dto = DevelopmentPlan.model_validate(plan_dict)  # Pydantic V2
            except (json.JSONDecodeError, TypeError) as e:  # Adicionado TypeError
                logger.error(f"Erro ao decodificar JSON do plano para sessão {session_orm.id}: {e}", exc_info=True)

        context_paths_dto: List[Path] = []
        if session_orm.context_file_paths_json:
            try:
                paths_str_list = json.loads(session_orm.context_file_paths_json)
                context_paths_dto = [Path(p_str) for p_str in paths_str_list]
            except (json.JSONDecodeError, TypeError) as e:
                logger.error(
                    f"Erro ao decodificar JSON dos caminhos de contexto para sessão {session_orm.id}: {e}",
                    exc_info=True,
                )

        project_root_dto = Path(session_orm.project_root_path) if session_orm.project_root_path else None
        cwd_dto = Path(session_orm.current_working_directory) if session_orm.current_working_directory else None

        return ChatSession(
            id=session_orm.id,
            name=session_orm.name,
            project_root_path=project_root_dto,
            created_at=session_orm.created_at,
            last_accessed_at=session_orm.last_accessed_at,
            context_file_paths=context_paths_dto,
            current_working_directory=cwd_dto,
            messages=messages_dto,
            development_plan=dev_plan_dto,
        )

    def _update_orm_from_dto(self, session_orm: ChatSessionORM, session_dto: ChatSession) -> None:
        """Atualiza um ChatSessionORM a partir de um DTO ChatSession (exceto mensagens)."""
        session_orm.name = session_dto.name
        session_orm.project_root_path = str(session_dto.project_root_path) if session_dto.project_root_path else None
        session_orm.last_accessed_at = datetime.now(timezone.utc)  # Sempre atualiza ao salvar

        session_orm.context_file_paths_json = json.dumps([str(p) for p in session_dto.context_file_paths])
        session_orm.current_working_directory = (
            str(session_dto.current_working_directory) if session_dto.current_working_directory else None
        )

        if session_dto.development_plan:
            session_orm.development_plan_json = session_dto.development_plan.model_dump_json(exclude_none=True)
        else:
            session_orm.development_plan_json = None

        # Mensagens são tratadas separadamente devido ao relacionamento e para evitar recriação desnecessária

    def get_by_id(self, session_id: int) -> Optional[ChatSession]:
        logger.debug(f"Buscando ChatSession por ID: {session_id}")
        with self._session_factory() as session:
            try:
                # Usar options para carregar o relacionamento 'messages' eficientemente
                session_orm = (
                    session.query(ChatSessionORM).options(selectinload(ChatSessionORM.messages)).get(session_id)
                )

                if session_orm:
                    # Atualizar last_accessed_at ao carregar
                    session_orm.last_accessed_at = datetime.now(timezone.utc)
                    session.commit()
                    return self._to_dto(session_orm)
                return None
            except Exception as e:
                logger.error(f"Erro ao buscar ChatSession ID {session_id}: {e}", exc_info=True)
                session.rollback()
                return None

    def get_by_name(self, name: str) -> Optional[ChatSession]:
        logger.debug(f"Buscando ChatSession por nome: {name}")
        with self._session_factory() as session:
            try:
                session_orm = (
                    session.query(ChatSessionORM)
                    .options(selectinload(ChatSessionORM.messages))
                    .filter(ChatSessionORM.name == name)
                    .first()
                )

                if session_orm:
                    session_orm.last_accessed_at = datetime.now(timezone.utc)
                    session.commit()
                    return self._to_dto(session_orm)
                return None
            except Exception as e:
                logger.error(f"Erro ao buscar ChatSession por nome '{name}': {e}", exc_info=True)
                session.rollback()
                return None

    def list_recent(self, limit: int = 10) -> List[ChatSession]:
        logger.debug(f"Listando {limit} ChatSessions recentes.")
        with self._session_factory() as session:
            try:
                sessions_orm = (
                    session.query(ChatSessionORM)
                    .options(
                        selectinload(ChatSessionORM.messages)  # Carregar mensagens também
                    )
                    .order_by(
                        desc(ChatSessionORM.last_accessed_at),  # Usar desc() do SQLAlchemy
                        desc(ChatSessionORM.id),
                    )
                    .limit(limit)
                    .all()
                )
                return [self._to_dto(s_orm) for s_orm in sessions_orm]
            except Exception as e:
                logger.error(f"Erro ao listar ChatSessions: {e}", exc_info=True)
                # Não precisa de rollback para SELECT
                return []

    def create_new_session(self, name: str, project_root_path: Optional[Path] = None) -> ChatSession:
        logger.info(f"Criando nova ChatSession: Nome='{name}', Path='{project_root_path}'")
        # Criar um DTO inicial para representar a nova sessão
        # O ID será None inicialmente, o DB o atribuirá.
        # last_accessed_at e created_at terão default_factory.
        new_session_dto = ChatSession(name=name, project_root_path=project_root_path)

        with self._session_factory() as session:
            try:
                session_orm = ChatSessionORM(
                    name=new_session_dto.name,
                    project_root_path=str(new_session_dto.project_root_path)
                    if new_session_dto.project_root_path
                    else None,
                    # created_at e last_accessed_at serão definidos pelo DB/ORM defaults
                    context_file_paths_json=json.dumps([]),  # Default vazio
                    development_plan_json=None,  # Default vazio
                )
                session.add(session_orm)
                session.commit()
                session.refresh(session_orm)  # Para obter o ID gerado e timestamps
                logger.info(f"Nova ChatSessionORM criada com ID: {session_orm.id}, Nome: {session_orm.name}")
                return self._to_dto(session_orm)  # Converter para DTO para retornar
            except Exception as e:
                logger.error(f"Erro ao criar nova ChatSession: {e}", exc_info=True)
                session.rollback()
                raise  # Relançar para que o chamador saiba da falha

    def save_session(self, session_dto: ChatSession) -> ChatSession:
        logger.debug(f"Salvando ChatSession DTO (ID: {session_dto.id}, Nome: '{session_dto.name}')")
        with self._session_factory() as session:
            try:
                orm_to_save: ChatSessionORM  # Declarar o tipo aqui

                if session_dto.id is None:  # Nova sessão
                    logger.info("save_session: ID do DTO é None, criando nova ChatSessionORM.")
                    orm_to_save = ChatSessionORM()
                    # Não precisa adicionar ao session explicitamente aqui se _update_orm_from_dto
                    # for chamado e depois session.add(orm_to_save) antes do commit.
                    # Ou, se _update_orm_from_dto não adiciona, adicione aqui:
                    session.add(orm_to_save)
                else:  # Sessão existente, tentar carregar
                    logger.debug(f"save_session: Tentando carregar ChatSessionORM com ID: {session_dto.id}")
                    # Carregar com o relacionamento de mensagens para evitar problemas se formos modificar a lista
                    # Embora para a estratégia de delete/re-add, pode não ser estritamente necessário no load aqui.
                    loaded_orm = (
                        session.query(ChatSessionORM).options(selectinload(ChatSessionORM.messages)).get(session_dto.id)
                    )

                    if not loaded_orm:
                        logger.error(f"Tentativa de salvar ChatSession com ID {session_dto.id} não encontrado no DB.")
                        raise ValueError(f"ChatSession com ID {session_dto.id} não encontrada para atualização.")
                    orm_to_save = loaded_orm  # Agora loaded_orm é garantidamente ChatSessionORM

                # Atualizar campos do ORM a partir do DTO
                self._update_orm_from_dto(orm_to_save, session_dto)  # Passar o ORM correto

                # Gerenciar mensagens:
                # Estratégia: deletar todas as mensagens antigas do ORM e adicionar as novas do DTO.

                # Limpar a coleção de mensagens existentes no ORM.
                # O cascade="all, delete-orphan" no relacionamento ChatSessionORM.messages
                # cuidará da deleção do banco de dados quando a sessão for comitada,
                # SE as mensagens forem removidas da coleção orm_to_save.messages.

                # Remover da coleção para que o delete-orphan funcione
                orm_to_save.messages.clear()
                # Se você não confia totalmente no delete-orphan ou quer ser explícito:
                # for msg_orm_existing in list(orm_to_save.messages): # Iterar sobre uma cópia
                #     session.delete(msg_orm_existing)
                # session.flush() # Aplicar deletes antes de adicionar novos

                # Adicionar novas mensagens do DTO
                for msg_dto in session_dto.messages:
                    msg_orm = ChatMessageORM(
                        sender=msg_dto.sender,
                        content=msg_dto.content,
                        is_error=msg_dto.is_error,
                        timestamp=msg_dto.timestamp,
                        # session_id será definido pelo SQLAlchemy ao adicionar à coleção de um pai persistido
                        # ou session=orm_to_save (se session_id não for autoinjetado pela relação)
                    )
                    orm_to_save.messages.append(msg_orm)  # Adicionar à coleção do ORM

                if orm_to_save not in session:  # Se for um objeto novo que não foi adicionado
                    session.add(orm_to_save)

                session.commit()

                # Se foi uma criação (ID era None e agora tem um ID), ou para garantir que temos o estado mais recente.
                # O refresh é importante para obter o ID auto-incrementado e quaisquer defaults do servidor.
                if session_dto.id is None or orm_to_save.id is None:  # Checar se o ORM tem ID após o commit
                    session.refresh(orm_to_save)
                    # Se o DTO original não tinha ID, atualize-o (opcional, pois retornamos um novo DTO)
                    # session_dto.id = orm_to_save.id

                # Sempre recarregar as mensagens após o commit para ter os IDs das mensagens e timestamps do DB
                # se eles forem gerados pelo DB e não vierem do DTO.
                # No nosso caso, ChatMessage.timestamp vem do DTO, então pode não ser necessário.
                # Mas para IDs de mensagens, sim.
                if orm_to_save.id is not None:  # Apenas se a sessão foi salva com sucesso
                    session.refresh(orm_to_save, attribute_names=["messages"])

                logger.info(f"ChatSession (ID: {orm_to_save.id}) salva no banco de dados.")
                return self._to_dto(orm_to_save)  # Retornar o DTO atualizado a partir do ORM
            except Exception as e:
                logger.error(f"Erro ao salvar ChatSession (ID: {session_dto.id}): {e}", exc_info=True)
                session.rollback()
                raise

    def delete_session(self, session_id: int) -> None:
        logger.info(f"Deletando ChatSession ID: {session_id}")
        with self._session_factory() as session:
            try:
                session_orm = session.get(ChatSessionORM, session_id)
                if session_orm:
                    session.delete(session_orm)
                    session.commit()
                    logger.info(f"ChatSession ID: {session_id} deletada.")
                else:
                    logger.warning(f"ChatSession ID: {session_id} não encontrada para deleção.")
            except Exception as e:
                logger.error(f"Erro ao deletar ChatSession ID {session_id}: {e}", exc_info=True)
                session.rollback()
                raise
