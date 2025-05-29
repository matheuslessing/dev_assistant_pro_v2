# dev_assistant_pro/app_logic/containers.py
import json  # Adicionado
import logging
from pathlib import Path  # Adicionado
from typing import Any, Dict, cast

from dependency_injector import containers, providers
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import sessionmaker

from dev_assistant_pro.core.domain.ports import (
    IAgentService,
    IApplicationConfigRepository,
    IChatSessionRepository,
    ICommandExecutor,
    IFileContextBuilder,
    ILLMService,
)
from dev_assistant_pro.core.use_cases.implementation_plan_service import ImplementationPlanService
from dev_assistant_pro.core.use_cases.manage_application_configuration_service import (
    ManageApplicationConfigurationService,
)
from dev_assistant_pro.core.use_cases.manage_chat_session_service import ManageChatSessionService
from dev_assistant_pro.core.use_cases.project_specification_service import ProjectSpecificationService
from dev_assistant_pro.core.use_cases.step_execution_service import StepExecutionService
from dev_assistant_pro.infrastructure.external_services.file_context_builder_impl import FileContextBuilderImpl
from dev_assistant_pro.infrastructure.external_services.subprocess_command_executor import SubprocessCommandExecutor
from dev_assistant_pro.infrastructure.llm_services.langchain_llm_service_adapter import LangChainLLMServiceAdapter
from dev_assistant_pro.infrastructure.llm_services.langgraph_agent_adapter import LangGraphAgentAdapter
from dev_assistant_pro.infrastructure.persistence.sqlalchemy_application_config_repository import (
    SQLAlchemyApplicationConfigRepository,
)
from dev_assistant_pro.infrastructure.persistence.sqlalchemy_chat_session_repository import (
    SQLAlchemyChatSessionRepository,
)

# ... (outros imports de DTOs, Ports, Implementações, Casos de Uso) ...
# Certifique-se que todos os imports necessários para as classes usadas abaixo estão presentes
from .app_state import AppState

logger = logging.getLogger(f"DevAssistantApp.{__name__}")


class ConfigContainer(containers.DeclarativeContainer):
    """Container para configurações carregadas da aplicação."""

    db_url = providers.Object("sqlite:///./dev_assistant_pro_v2.db")

    @staticmethod
    # @providers.Singleton
    def _load_allowed_commands() -> Dict[str, Dict[str, Any]]:
        # Assume-se que containers.py está em dev_assistant_pro/app_logic/
        # e allowed_commands.json está em dev_assistant_pro/ (ao lado de __main__.py)
        file_path = Path(__file__).parent.parent / "allowed_commands.json"
        try:
            with open(file_path, encoding="utf-8") as f:
                logger.info(f"Carregando allowed_commands.json de {file_path}")
                loaded_data = json.load(f)
                # Usar cast para assegurar ao MyPy que o tipo é o que esperamos
                data = cast(Dict[str, Dict[str, Any]], loaded_data)
                return data
        except FileNotFoundError:
            logger.error(f"Arquivo allowed_commands.json NÃO ENCONTRADO em {file_path}. Usando mapa vazio.")
            # Tentar um caminho alternativo comum se o CWD for a raiz do projeto
            alt_file_path = Path("dev_assistant_pro/allowed_commands.json")
            try:
                with open(alt_file_path, encoding="utf-8") as f:
                    logger.info(f"Carregando allowed_commands.json de {alt_file_path} (alternativo)")
                    loaded_data = json.load(f)
                    # Usar cast para assegurar ao MyPy que o tipo é o que esperamos
                    data = cast(Dict[str, Dict[str, Any]], loaded_data)
                    return data
            except Exception as e_alt:
                logger.error(
                    f"Falha ao carregar allowed_commands.json de {alt_file_path}: {e_alt}", exc_info=False
                )  # Menos verboso
                return {}
        except Exception as e:
            logger.error(f"Falha CRÍTICA ao carregar allowed_commands.json de {file_path}: {e}", exc_info=True)
            return {}

    allowed_commands_map = providers.Singleton(
        _load_allowed_commands  # Passa a referência do método estático
    )


class DatabaseContainer(containers.DeclarativeContainer):
    config = providers.DependenciesContainer()
    engine = providers.Singleton(create_engine, url=config.db_url, connect_args={"check_same_thread": False})
    session_factory = providers.Singleton(sessionmaker, autocommit=False, autoflush=False, bind=engine)


class InfrastructureContainer(containers.DeclarativeContainer):
    db_session_factory_inj = providers.Dependency(instance_of=sessionmaker)
    app_state_inj = providers.Dependency(instance_of=AppState)
    allowed_commands_map_inj = providers.Dependency(instance_of=dict)  # Injetar o mapa de comandos
    _allowed_commands_map_provider_inj = providers.Dependency(instance_of=providers.Provider)

    application_config_repository_impl = providers.Factory(
        SQLAlchemyApplicationConfigRepository, session_factory=db_session_factory_inj
    )
    chat_session_repository_impl = providers.Factory(
        SQLAlchemyChatSessionRepository, session_factory=db_session_factory_inj
    )
    console_message_callback_provider = providers.Callable(
        lambda app_state: app_state.add_console_message, app_state=app_state_inj
    )
    file_context_builder_impl = providers.Factory(
        FileContextBuilderImpl, console_message_callback=console_message_callback_provider
    )
    command_executor_impl = providers.Factory(
        SubprocessCommandExecutor, console_message_callback=console_message_callback_provider
    )
    llm_service_impl = providers.Factory(LangChainLLMServiceAdapter, app_state=app_state_inj)

    _resolved_allowed_commands_map_dict = providers.Callable(
        lambda map_provider: map_provider(),  # Chama o provedor para obter o valor (o dict)
        map_provider=_allowed_commands_map_provider_inj,
    )

    agent_service_impl = providers.Factory(
        LangGraphAgentAdapter,
        llm_service_for_agent_config_provider=app_state_inj,
        llm_service_for_tool=llm_service_impl,
        file_context_builder=file_context_builder_impl,
        command_executor=command_executor_impl,
        allowed_commands_map=_resolved_allowed_commands_map_dict,  # Usar o mapa injetado
    )


class CoreContainer(containers.DeclarativeContainer):
    application_config_repo_port = providers.Dependency[IApplicationConfigRepository]()
    chat_session_repo_port = providers.Dependency[IChatSessionRepository]()
    llm_service_port_inj = providers.Dependency[ILLMService]()
    file_context_builder_port_inj = providers.Dependency[IFileContextBuilder]()
    command_executor_port_inj = providers.Dependency[ICommandExecutor]()
    agent_service_port_inj = providers.Dependency[IAgentService]()
    app_state_core_inj = providers.Dependency(AppState)

    manage_app_config_service = providers.Factory(
        ManageApplicationConfigurationService,
        config_repository=application_config_repo_port,
        app_state=app_state_core_inj,
    )
    manage_chat_session_service = providers.Factory(
        ManageChatSessionService, session_repository=chat_session_repo_port, app_state=app_state_core_inj
    )
    project_specification_service = providers.Factory(
        ProjectSpecificationService, llm_service=llm_service_port_inj, app_state=app_state_core_inj
    )
    implementation_plan_service = providers.Factory(
        ImplementationPlanService,
        agent_service=agent_service_port_inj,
        app_state=app_state_core_inj,
        chat_session_service=manage_chat_session_service,
    )
    step_execution_service = providers.Factory(
        StepExecutionService,
        agent_service=agent_service_port_inj,
        app_state=app_state_core_inj,
        chat_session_service=manage_chat_session_service,
    )


class ApplicationContainer(containers.DeclarativeContainer):
    config_container = providers.Container(ConfigContainer)
    db_container = providers.Container(DatabaseContainer, config=config_container)
    app_state_singleton = providers.Singleton(AppState)

    infra_container = providers.Container(
        InfrastructureContainer,
        db_session_factory_inj=db_container.session_factory,
        app_state_inj=app_state_singleton,
        _allowed_commands_map_provider_inj=config_container.provided.allowed_commands_map,
    )
    core_container = providers.Container(
        CoreContainer,
        application_config_repo_port=infra_container.application_config_repository_impl,
        chat_session_repo_port=infra_container.chat_session_repository_impl,
        llm_service_port_inj=infra_container.llm_service_impl,
        file_context_builder_port_inj=infra_container.file_context_builder_impl,
        command_executor_port_inj=infra_container.command_executor_impl,
        agent_service_port_inj=infra_container.agent_service_impl,
        app_state_core_inj=app_state_singleton,
    )


def initialize_database_schema(engine: Engine):
    from dev_assistant_pro.infrastructure.persistence.sqlalchemy_models import Base

    logger.info("Containers: Chamando Base.metadata.create_all para criar tabelas...")
    Base.metadata.create_all(bind=engine)
    logger.info("Containers: Tabelas do banco de dados criadas/verificadas.")
