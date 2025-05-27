# dev_assistant_pro/infrastructure/persistence/sqlalchemy_application_config_repository.py
import json
import logging
from typing import Callable, Dict  # Adicionado Callable

from sqlalchemy.orm import Session as SQLAlchemySession  # Renomeado para evitar conflito

from dev_assistant_pro.core.domain.models import ApplicationConfig, LLMProviderConfig

# Importar a interface do Port e o DTO do Domínio
from dev_assistant_pro.core.domain.ports import IApplicationConfigRepository

# Importar o modelo ORM
from .sqlalchemy_models import ApplicationConfigurationORM

logger = logging.getLogger("DevAssistantApp.Persistence")  # Usar logger apropriado

CONFIG_ROW_ID = 1  # ID fixo para a única linha de configuração global


class SQLAlchemyApplicationConfigRepository(IApplicationConfigRepository):
    def __init__(self, session_factory: Callable[[], SQLAlchemySession]):
        self._session_factory = session_factory
        logger.debug("SQLAlchemyApplicationConfigRepository inicializado.")

    def _get_or_create_config_orm(self, db_session: SQLAlchemySession) -> ApplicationConfigurationORM:
        """Helper para obter ou criar a linha de configuração no ORM."""
        config_orm: ApplicationConfigurationORM = db_session.get(ApplicationConfigurationORM, CONFIG_ROW_ID)
        if not config_orm:
            logger.info(f"Nenhuma configuração de aplicação (ID: {CONFIG_ROW_ID}) encontrada. Criando com defaults.")
            # Criar um DTO default para obter os valores iniciais
            default_dto = ApplicationConfig()
            config_orm = ApplicationConfigurationORM(
                id=CONFIG_ROW_ID,
                active_llm_provider_name=default_dto.active_llm_provider_name,
                llm_provider_configs_json=default_dto.model_dump_json(
                    exclude_none=True
                ),  # Serializa o dict de LLMProviderConfig
                last_active_session_id=default_dto.last_active_session_id,
            )
            db_session.add(config_orm)
            # O commit será feito pelo método público (load/save)
        return config_orm

    def load(self) -> ApplicationConfig:
        logger.debug("Carregando ApplicationConfig do banco de dados.")
        with self._session_factory() as session:
            try:
                config_orm = self._get_or_create_config_orm(session)
                if session.is_modified(config_orm) or config_orm not in session:  # Se foi criado ou modificado
                    session.commit()  # Garante que a criação seja persistida se ocorreu
                    session.refresh(config_orm)  # Atualiza o objeto ORM com dados do DB (ex: defaults do server)

                # Converter ORM para DTO
                llm_configs_dto: Dict[str, LLMProviderConfig] = {}
                if config_orm.llm_provider_configs_json:
                    try:
                        loaded_configs_dict = json.loads(config_orm.llm_provider_configs_json)
                        for provider_name, provider_data in loaded_configs_dict.items():
                            # Se provider_data já for um dict que corresponde a LLMProviderConfig
                            if isinstance(provider_data, dict):
                                llm_configs_dto[provider_name] = LLMProviderConfig(**provider_data)
                            else:  # Fallback se o formato não for o esperado
                                logger.warning(f"Formato inesperado para config do provedor '{provider_name}' no JSON.")
                    except json.JSONDecodeError:
                        logger.error("Erro ao decodificar llm_provider_configs_json. Usando defaults.", exc_info=True)
                        # Retornar um ApplicationConfig com defaults se o JSON estiver corrompido
                        return ApplicationConfig()  # Retorna DTO com defaults de fábrica

                app_config_dto = ApplicationConfig(
                    active_llm_provider_name=config_orm.active_llm_provider_name
                    or ApplicationConfig().active_llm_provider_name,
                    llm_provider_configs=llm_configs_dto or ApplicationConfig().llm_provider_configs,
                    last_active_session_id=config_orm.last_active_session_id
                    if config_orm.last_active_session_id is not None
                    else ApplicationConfig().last_active_session_id,
                )
                logger.info(
                    f"ApplicationConfig carregado: Provider='{app_config_dto.active_llm_provider_name}', LastSessionID='{app_config_dto.last_active_session_id}'"
                )
                return app_config_dto
            except Exception as e:
                logger.error(f"Erro crítico ao carregar ApplicationConfig: {e}", exc_info=True)
                session.rollback()
                return ApplicationConfig()  # Retornar DTO com defaults em caso de erro grave

    def save(self, config_dto: ApplicationConfig) -> None:
        logger.debug(
            f"Salvando ApplicationConfig: Provider='{config_dto.active_llm_provider_name}', LastSessionID='{config_dto.last_active_session_id}'"
        )
        with self._session_factory() as session:
            try:
                config_orm = self._get_or_create_config_orm(session)

                config_orm.active_llm_provider_name = config_dto.active_llm_provider_name
                # Serializar o Dict[str, LLMProviderConfigDTO] para JSON string
                # Usar model_dump para cada LLMProviderConfig dentro do dict
                serializable_llm_configs = {
                    name: provider_conf.model_dump(exclude_none=True)
                    for name, provider_conf in config_dto.llm_provider_configs.items()
                }
                config_orm.llm_provider_configs_json = json.dumps(serializable_llm_configs)
                config_orm.last_active_session_id = config_dto.last_active_session_id

                session.commit()
                logger.info("ApplicationConfig salvo no banco de dados.")
            except Exception as e:
                logger.error(f"Erro ao salvar ApplicationConfig: {e}", exc_info=True)
                session.rollback()
                # Considerar relançar a exceção ou retornar um status de falha
                raise  # Relançar para que o chamador saiba da falha
