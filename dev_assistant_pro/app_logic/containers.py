# dev_assistant_pro/app_logic/containers.py
import json
import logging
import os  # Para os.name
from typing import Any, Dict  # Adicionado Dict

from dependency_injector import containers, providers
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import sessionmaker

from dev_assistant_pro.app_logic.app_state import AppState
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

# ... (outros imports como antes) ...

logger = logging.getLogger(f"DevAssistantApp.{__name__}")


class ConfigContainer(containers.DeclarativeContainer):
    """
    Container para configurações carregadas da aplicação.
    """

    # Carregar configurações de um arquivo YAML ou JSON.
    # O `dependency-injector` procurará por `config.json` ou `config.yaml`
    # nos diretórios especificados em `config_files` ou no diretório atual.
    # Vamos especificar o arquivo diretamente.
    # NOTA: O provider de configuração do DI é mais para configs gerais da app.
    # Para uma lista de comandos, podemos carregar e processar manualmente
    # e depois fornecer como um `providers.Object` ou `providers.Singleton`.

    # Opção A: Carregar e processar manualmente, depois fornecer como Object
    # Esta é mais flexível para processar o cmd_windows/cmd_posix

    # Opção B: Usar providers.Configuration para carregar o JSON bruto
    # e depois um Factory para processá-lo.
    # Vamos com a Opção A por enquanto para simplicidade no processamento do OS.

    # db_url ainda pode ser um Object simples ou vir de uma config mais geral
    db_url = providers.Object("sqlite:///./dev_assistant_pro_v2.db")

    # Carregar e processar o allowed_commands.json
    @providers.Singleton
    def processed_allowed_commands(self) -> Dict[str, Any]:
        commands_file_path = "allowed_commands.json"  # Assumindo que está na raiz do projeto
        processed_cmds = {}
        try:
            with open(commands_file_path, encoding="utf-8") as f:
                raw_cmds = json.load(f)

            for key, details in raw_cmds.items():
                cmd_list = []
                if "cmd" in details:
                    cmd_list = details["cmd"]
                elif os.name == "nt" and "cmd_windows" in details:
                    cmd_list = details["cmd_windows"]
                elif os.name != "nt" and "cmd_posix" in details:
                    cmd_list = details["cmd_posix"]
                else:
                    logger.warning(f"Comando '{key}' não tem uma definição 'cmd' ou específica para o OS ({os.name}).")
                    continue  # Pular este comando

                processed_cmds[key] = {
                    "cmd": cmd_list,
                    "param": details.get("param", False),
                    "placeholder": details.get("placeholder"),
                    "description": details.get("description", "Nenhuma descrição."),
                    "requires_git": details.get("requires_git", False),  # Exemplo de outro metadado
                }
            logger.info(f"Comandos permitidos carregados e processados de '{commands_file_path}'.")
            return processed_cmds
        except FileNotFoundError:
            logger.error(
                f"Arquivo de configuração de comandos '{commands_file_path}' não encontrado. Usando mapa vazio."
            )
            return {}
        except json.JSONDecodeError:
            logger.error(f"Erro ao decodificar JSON do arquivo de comandos '{commands_file_path}'. Usando mapa vazio.")
            return {}
        except Exception as e:
            logger.error(f"Erro inesperado ao carregar comandos de '{commands_file_path}': {e}", exc_info=True)
            return {}


# ... (DatabaseContainer como antes, dependendo de ConfigContainer.db_url) ...
class DatabaseContainer(containers.DeclarativeContainer):
    config = providers.DependenciesContainer()  # db_url virá daqui
    engine = providers.Singleton(create_engine, url=config.db_url, connect_args={"check_same_thread": False})
    session_factory = providers.Singleton(sessionmaker, autocommit=False, autoflush=False, bind=engine)


# ... (InfrastructureContainer como antes, mas pegará o mapa processado) ...
class InfrastructureContainer(containers.DeclarativeContainer):
    db_session_factory = providers.Dependency[sessionmaker]
    app_state_instance = providers.Dependency[AppState]
    # allowed_commands_map_config agora espera o Dict processado
    allowed_commands_map_config = providers.Dependency[Dict[str, Any]]

    # ... (repositórios, console_message_callback_provider, etc.) ...
    application_config_repository_impl = providers.Factory(
        SQLAlchemyApplicationConfigRepository, session_factory=db_session_factory
    )
    chat_session_repository_impl = providers.Factory(
        SQLAlchemyChatSessionRepository, session_factory=db_session_factory
    )

    console_message_callback_provider = providers.Callable(
        lambda app_state: app_state.add_console_message, app_state=app_state_instance
    )
    file_context_builder_impl = providers.Factory(
        FileContextBuilderImpl, console_message_callback=console_message_callback_provider
    )
    command_executor_impl = providers.Factory(
        SubprocessCommandExecutor, console_message_callback=console_message_callback_provider
    )

    llm_service_impl = providers.Factory(LangChainLLMServiceAdapter, app_state=app_state_instance)

    agent_service_impl = providers.Factory(
        LangGraphAgentAdapter,
        llm_service_for_agent_config_provider=app_state_instance,
        llm_service_for_tool=llm_service_impl,
        file_context_builder=file_context_builder_impl,
        command_executor=command_executor_impl,
        allowed_commands_map=allowed_commands_map_config,  # Injeta o mapa processado
    )


# ... (CoreContainer como antes) ...
class CoreContainer(containers.DeclarativeContainer):
    # ... (definições como antes) ...
    application_config_repo: providers.Dependency[IApplicationConfigRepository] = providers.Dependency()
    chat_session_repo: providers.Dependency[IChatSessionRepository] = providers.Dependency()
    llm_service_port: providers.Dependency[ILLMService] = providers.Dependency()
    file_context_builder_port: providers.Dependency[IFileContextBuilder] = providers.Dependency()
    command_executor_port: providers.Dependency[ICommandExecutor] = providers.Dependency()
    agent_service_port: providers.Dependency[IAgentService] = providers.Dependency()
    app_state_instance = providers.Dependency[AppState]

    manage_app_config_service = providers.Factory(
        ManageApplicationConfigurationService, config_repository=application_config_repo, app_state=app_state_instance
    )
    manage_chat_session_service = providers.Factory(
        ManageChatSessionService, session_repository=chat_session_repo, app_state=app_state_instance
    )
    project_specification_service = providers.Factory(
        ProjectSpecificationService, llm_service=llm_service_port, app_state=app_state_instance
    )
    implementation_plan_service = providers.Factory(
        ImplementationPlanService,
        agent_service=agent_service_port,
        app_state=app_state_instance,
        chat_session_service=manage_chat_session_service,  # Injetar o serviço de sessão
    )
    step_execution_service = providers.Factory(  # Adicionar provider
        StepExecutionService,
        agent_service=agent_service_port,  # Usa IAgentService
        app_state=app_state_instance,
        chat_session_service=manage_chat_session_service,
    )
    agent_orchestration_service: providers.Provider[Any] = providers.Provider()


class ApplicationContainer(containers.DeclarativeContainer):
    # ConfigContainer agora carrega o mapa de comandos
    config_container = providers.Container(ConfigContainer)

    db_container = providers.Container(DatabaseContainer, config=config_container)  # Passa todo o config_container

    app_state_singleton_provider = providers.Singleton(AppState)

    infra_container = providers.Container(
        InfrastructureContainer,
        db_session_factory=db_container.session_factory,
        app_state_instance=app_state_singleton_provider,
        # Passar o provider do mapa de comandos processados
        allowed_commands_map_config=config_container.processed_allowed_commands,
    )
    core_container = providers.Container(
        CoreContainer,
        application_config_repo=infra_container.application_config_repository_impl,
        chat_session_repo=infra_container.chat_session_repository_impl,
        llm_service_port=infra_container.llm_service_impl,
        file_context_builder_port=infra_container.file_context_builder_impl,
        command_executor_port=infra_container.command_executor_impl,
        agent_service_port=infra_container.agent_service_impl,
        app_state_instance=app_state_singleton_provider,
    )


# ... (initialize_database_schema como antes) ...
def initialize_database_schema(engine: Engine):
    from dev_assistant_pro.infrastructure.persistence.sqlalchemy_models import Base

    logger.info("Containers: Chamando Base.metadata.create_all para criar tabelas...")
    Base.metadata.create_all(bind=engine)
    logger.info("Containers: Tabelas do banco de dados criadas/verificadas.")
