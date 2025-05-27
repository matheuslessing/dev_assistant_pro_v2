# dev_assistant_pro/app_logic/containers.py
import logging
from typing import Any

from dependency_injector import containers, providers
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Importar Interfaces (Ports) do Domínio
from dev_assistant_pro.core.domain.ports import (
    IAgentService,
    IApplicationConfigRepository,
    IChatSessionRepository,
    ICommandExecutor,
    IFileContextBuilder,
    ILLMService,
)

# Importar AppState
from .app_state import AppState

# Importar Casos de Uso/Serviços de Aplicação do Core
# (Estes serão criados no Passo da Fase 2, mas já podemos definir os providers)
# from dev_assistant_pro.core.use_cases.manage_chat_session_service import ManageChatSessionService
# from dev_assistant_pro.core.use_cases.project_specification_service import ProjectSpecificationService
# ...e outros...

# Importar Implementações de Infraestrutura (Adapters)
# (Estes serão criados no Passo da Fase 1, mas já podemos definir os providers)
# from dev_assistant_pro.infrastructure.persistence.sqlalchemy_chat_repository import SQLAlchemyChatSessionRepository
# from dev_assistant_pro.infrastructure.llm_services.langchain_llm_service import LangChainLLMService
# ...e outros...

# Importar Configurações (se usar um objeto de configuração carregado)
# from dev_assistant_pro.config import AppSettings # Exemplo

logger = logging.getLogger(f"DevAssistantApp.{__name__}")  # Usar o logger da aplicação


# --- Container de Configuração da Aplicação ---
class ConfigContainer(containers.DeclarativeContainer):
    """
    Container para configurações carregadas da aplicação (ex: de arquivos, env vars).
    Pode usar Pydantic-settings ou Dynaconf aqui.
    """

    # Exemplo: se você tiver um objeto AppSettings carregado de um arquivo de config
    # config_values = providers.Singleton(AppSettings.load_from_file, "config.yaml")
    # Por enquanto, vamos assumir que as configs são gerenciadas pelo AppState ou ApplicationConfig DTO
    # e persistidas via IApplicationConfigRepository.

    # Para o DATABASE_URL, podemos definir aqui ou carregar de uma config.
    # Por simplicidade, vamos definir diretamente por enquanto.
    db_url = providers.Object("sqlite:///./dev_assistant_pro_v2.db")  # Novo nome de DB


# --- Container de Banco de Dados ---
class DatabaseContainer(containers.DeclarativeContainer):
    """Container para configurações e sessão do banco de dados."""

    config = providers.DependenciesContainer()  # Depende do ConfigContainer para db_url

    engine = providers.Singleton(
        create_engine,
        url=config.db_url,  # Usar o db_url do ConfigContainer
        connect_args={"check_same_thread": False},  # Para SQLite e UI na mesma thread
    )

    session_factory = providers.Singleton(  # Renomeado de session_factory_instance
        sessionmaker, autocommit=False, autoflush=False, bind=engine
    )


# --- Container de Serviços de Infraestrutura (Adapters) ---
class InfrastructureContainer(containers.DeclarativeContainer):
    """
    Container para as implementações concretas das interfaces (ports) do domínio.
    Estes são os adaptadores que interagem com sistemas externos (DB, LLMs, Sistema de Arquivos).
    """

    db_session_factory = providers.Dependency[sessionmaker]  # Vem do DatabaseContainer

    # --- Repositórios ---
    # Exemplo (a classe SQLAlchemyApplicationConfigRepository será criada na Fase 1)
    # application_config_repository_impl = providers.Factory(
    #     SQLAlchemyApplicationConfigRepository,
    #     session_factory=db_session_factory
    # )
    # chat_session_repository_impl = providers.Factory(
    #     SQLAlchemyChatSessionRepository,
    #     session_factory=db_session_factory
    # )

    # --- Serviços Externos / LLM ---
    # Exemplo (a classe LangChainLLMService será criada na Fase 1)
    # app_state_ref = providers.Dependency[AppState] # Para obter configs de LLM
    # llm_service_impl = providers.Factory(
    #     LangChainLLMService,
    #     app_state=app_state_ref # Passa o AppState para o LLMService buscar configs
    # )
    # file_context_builder_impl = providers.Factory(FileContextBuilderImpl) # Se for uma classe simples
    # command_executor_impl = providers.Factory(SubprocessCommandExecutor)
    # agent_service_impl = providers.Factory(
    #     LangGraphAgentAdapter,
    #     llm_service=llm_service_impl, # Injeta a implementação do ILLMService
    #     file_context_builder=file_context_builder_impl,
    #     command_executor=command_executor_impl
    #     # app_state também pode ser injetado aqui se o adapter precisar
    # )

    # Por enquanto, vamos deixar placeholders para as implementações
    # que serão preenchidos nas próximas fases.
    # Usar providers.Provider() como placeholder genérico para uma dependência que será definida.
    application_config_repository_impl: providers.Provider[Any] = providers.Provider()
    chat_session_repository_impl: providers.Provider[Any] = providers.Provider()
    llm_service_impl: providers.Provider[Any] = providers.Provider()
    file_context_builder_impl: providers.Provider[Any] = providers.Provider()
    command_executor_impl: providers.Provider[Any] = providers.Provider()
    agent_service_impl: providers.Provider[Any] = providers.Provider()


# --- Container do Core da Aplicação (Casos de Uso e AppState) ---
class CoreContainer(containers.DeclarativeContainer):
    """
    Container para a lógica de negócios principal, casos de uso e o AppState.
    Depende de interfaces (ports), não de implementações concretas.
    """

    # Interfaces que serão injetadas com implementações do InfrastructureContainer
    application_config_repo: providers.Dependency[IApplicationConfigRepository] = providers.Dependency()
    chat_session_repo: providers.Dependency[IChatSessionRepository] = providers.Dependency()
    llm_service_port: providers.Dependency[ILLMService] = providers.Dependency()
    file_context_builder_port: providers.Dependency[IFileContextBuilder] = providers.Dependency()
    command_executor_port: providers.Dependency[ICommandExecutor] = providers.Dependency()
    agent_service_port: providers.Dependency[IAgentService] = providers.Dependency()

    # AppState é um Singleton central
    app_state = providers.Singleton(AppState)

    # --- Casos de Uso / Serviços de Aplicação ---
    # Exemplo (as classes de serviço serão criadas na Fase 2)
    # manage_app_config_service = providers.Factory(
    #     ManageApplicationConfigurationService,
    #     config_repo=application_config_repo
    # )
    # manage_chat_session_service = providers.Factory(
    #     ManageChatSessionService,
    #     session_repo=chat_session_repo,
    #     app_state=app_state # Se precisar interagir com AppState
    # )
    # project_specification_service = providers.Factory(
    #     ProjectSpecificationService,
    #     llm_service=llm_service_port,
    #     app_state=app_state
    # )
    # implementation_plan_service = providers.Factory(
    #     ImplementationPlanService,
    #     agent_service=agent_service_port, # Ou llm_service_port se gerar plano sem agente complexo
    #     app_state=app_state
    # )
    # step_execution_service = providers.Factory(
    #     StepExecutionService,
    #     agent_service=agent_service_port,
    #     app_state=app_state
    # )
    # agent_orchestration_service = providers.Factory( # Este é o serviço do core
    #     AgentOrchestrationService,
    #     agent_adapter=agent_service_port, # O adapter da infra é injetado aqui
    #     app_state=app_state
    # )

    # Placeholders por enquanto
    manage_app_config_service: providers.Provider[Any] = providers.Provider()
    manage_chat_session_service: providers.Provider[Any] = providers.Provider()
    project_specification_service: providers.Provider[Any] = providers.Provider()
    implementation_plan_service: providers.Provider[Any] = providers.Provider()
    step_execution_service: providers.Provider[Any] = providers.Provider()
    agent_orchestration_service: providers.Provider[Any] = providers.Provider()


# --- Container Principal da Aplicação ---
class ApplicationContainer(containers.DeclarativeContainer):
    """
    Container principal que monta e interconecta todos os outros containers.
    """

    # Configuração
    config_container = providers.Container(ConfigContainer)

    # Banco de Dados
    db_container = providers.Container(DatabaseContainer, config=config_container)

    # Infraestrutura (Adapters)
    # Passar dependências necessárias para o InfrastructureContainer
    infra_container = providers.Container(
        InfrastructureContainer,
        db_session_factory=db_container.session_factory,
        # app_state_ref=core_container.app_state # Se infra precisar do AppState diretamente
    )

    # Core (Lógica de Negócios e Casos de Uso)
    # Injetar as implementações concretas do infra_container nas interfaces esperadas pelo core_container
    core_container = providers.Container(
        CoreContainer,
        application_config_repo=infra_container.application_config_repository_impl,
        chat_session_repo=infra_container.chat_session_repository_impl,
        llm_service_port=infra_container.llm_service_impl,
        file_context_builder_port=infra_container.file_context_builder_impl,
        command_executor_port=infra_container.command_executor_impl,
        agent_service_port=infra_container.agent_service_impl,
    )

    # Opcional: Um container para a UI se ela tiver componentes que precisam de DI
    # ui_container = providers.Container(UIContainer, core_services=core_container)


# --- Função para inicializar o schema do banco de dados ---
# (Pode ir para um módulo de database utils)
def initialize_database_schema(
    # engine
):
    # Importar Base dos modelos SQLAlchemy (será criado na Fase 1)
    # from dev_assistant_pro.infrastructure.persistence.sqlalchemy_models import Base
    # logger.info("Containers: Chamando Base.metadata.create_all para criar tabelas...")
    # Base.metadata.create_all(bind=engine)
    logger.warning("initialize_database_schema: Modelos SQLAlchemy ainda não definidos. Criação de tabelas adiada.")
    pass
