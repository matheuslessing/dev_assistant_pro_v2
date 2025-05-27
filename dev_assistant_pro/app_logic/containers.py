# dev_assistant_pro/app_logic/containers.py
import logging
from typing import Any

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

# Importar as classes de implementação quando estiverem prontas e descomentadas
from dev_assistant_pro.infrastructure.external_services.file_context_builder_impl import FileContextBuilderImpl
from dev_assistant_pro.infrastructure.external_services.subprocess_command_executor import SubprocessCommandExecutor

from .app_state import AppState

# ... outros imports de implementação ...

logger = logging.getLogger(f"DevAssistantApp.{__name__}")


class ConfigContainer(containers.DeclarativeContainer):
    db_url = providers.Object("sqlite:///./dev_assistant_pro_v2.db")


class DatabaseContainer(containers.DeclarativeContainer):
    config = providers.DependenciesContainer()
    engine = providers.Singleton(create_engine, url=config.db_url, connect_args={"check_same_thread": False})
    session_factory = providers.Singleton(sessionmaker, autocommit=False, autoflush=False, bind=engine)


class InfrastructureContainer(containers.DeclarativeContainer):
    db_session_factory = providers.Dependency[sessionmaker]
    app_state_instance = providers.Dependency[AppState]

    application_config_repository_impl: providers.Provider[Any] = providers.Provider()  # Placeholder
    chat_session_repository_impl: providers.Provider[Any] = providers.Provider()  # Placeholder

    console_message_callback_provider = providers.Callable(
        lambda app_state: app_state.add_console_message, app_state=app_state_instance
    )

    file_context_builder_impl = providers.Factory(
        FileContextBuilderImpl, console_message_callback=console_message_callback_provider
    )
    command_executor_impl = providers.Factory(
        SubprocessCommandExecutor, console_message_callback=console_message_callback_provider
    )

    llm_service_impl: providers.Provider[Any] = providers.Provider()
    agent_service_impl: providers.Provider[Any] = providers.Provider()


class CoreContainer(containers.DeclarativeContainer):
    application_config_repo: providers.Dependency[IApplicationConfigRepository] = providers.Dependency()
    chat_session_repo: providers.Dependency[IChatSessionRepository] = providers.Dependency()
    llm_service_port: providers.Dependency[ILLMService] = providers.Dependency()
    file_context_builder_port: providers.Dependency[IFileContextBuilder] = providers.Dependency()
    command_executor_port: providers.Dependency[ICommandExecutor] = providers.Dependency()
    agent_service_port: providers.Dependency[IAgentService] = providers.Dependency()

    app_state_instance = providers.Dependency[AppState]

    manage_app_config_service: providers.Provider[Any] = providers.Provider()
    manage_chat_session_service: providers.Provider[Any] = providers.Provider()
    project_specification_service: providers.Provider[Any] = providers.Provider()
    implementation_plan_service: providers.Provider[Any] = providers.Provider()
    step_execution_service: providers.Provider[Any] = providers.Provider()
    agent_orchestration_service: providers.Provider[Any] = providers.Provider()


class ApplicationContainer(containers.DeclarativeContainer):
    config_container = providers.Container(ConfigContainer)
    db_container = providers.Container(DatabaseContainer, config=config_container)

    # Este é o provider que cria e gerencia a instância Singleton de AppState
    app_state_singleton_provider = providers.Singleton(AppState)

    infra_container = providers.Container(
        InfrastructureContainer,
        db_session_factory=db_container.session_factory,
        # Aqui, app_state_instance (a dependência no InfrastructureContainer)
        # é satisfeita com app_state_singleton_provider.
        # Quando InfrastructureContainer.app_state_instance é resolvido,
        # ele retorna a instância Singleton de AppState.
        app_state_instance=app_state_singleton_provider,
    )
    core_container = providers.Container(
        CoreContainer,
        application_config_repo=infra_container.application_config_repository_impl,
        chat_session_repo=infra_container.chat_session_repository_impl,
        llm_service_port=infra_container.llm_service_impl,
        file_context_builder_port=infra_container.file_context_builder_impl,
        command_executor_port=infra_container.command_executor_impl,
        agent_service_port=infra_container.agent_service_impl,
        app_state_instance=app_state_singleton_provider,  # Core também recebe a instância
    )


def initialize_database_schema(engine: Engine):
    from dev_assistant_pro.infrastructure.persistence.sqlalchemy_models import Base

    logger.info("Containers: Chamando Base.metadata.create_all para criar tabelas...")
    Base.metadata.create_all(bind=engine)
    logger.info("Containers: Tabelas do banco de dados criadas/verificadas.")
