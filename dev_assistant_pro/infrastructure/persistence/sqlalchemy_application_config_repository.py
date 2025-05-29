# dev_assistant_pro/infrastructure/persistence/sqlalchemy_application_config_repository.py
import json
import logging
from typing import Any, Callable, Dict, Optional

from sqlalchemy.orm import Session as SQLAlchemySession

from dev_assistant_pro.core.domain.models import ApplicationConfig, LLMProviderConfig
from dev_assistant_pro.core.domain.ports import IApplicationConfigRepository

from .sqlalchemy_models import ApplicationConfigurationORM

logger = logging.getLogger("DevAssistantApp.Persistence")

CONFIG_ROW_ID = 1


class SQLAlchemyApplicationConfigRepository(IApplicationConfigRepository):
    def __init__(self, session_factory: Callable[[], SQLAlchemySession]):
        self._session_factory = session_factory
        logger.debug("SQLAlchemyApplicationConfigRepository inicializado.")

    def _get_or_create_config_orm(self, db_session: SQLAlchemySession) -> ApplicationConfigurationORM:
        config_orm_optional: Optional[ApplicationConfigurationORM] = db_session.get(
            ApplicationConfigurationORM, CONFIG_ROW_ID
        )
        if config_orm_optional is not None:
            return config_orm_optional
        else:
            logger.info(f"Nenhuma config (ID: {CONFIG_ROW_ID}) encontrada. Criando com defaults.")
            default_dto = ApplicationConfig()

            serializable_llm_configs_for_default: Dict[str, Dict[str, Any]] = {}
            for name, provider_conf in default_dto.llm_provider_configs.items():
                provider_dict = provider_conf.dict(exclude_none=True)
                if provider_conf.api_key:  # Se api_key existe e não é None
                    provider_dict["api_key"] = provider_conf.api_key.get_secret_value()  # Pegar a string
                serializable_llm_configs_for_default[name] = provider_dict

            llm_configs_json_str = json.dumps(serializable_llm_configs_for_default)

            new_config_orm = ApplicationConfigurationORM(
                id=CONFIG_ROW_ID,
                active_llm_provider_name=default_dto.active_llm_provider_name,
                llm_provider_configs_json=llm_configs_json_str,
                last_active_session_id=default_dto.last_active_session_id,
            )
            db_session.add(new_config_orm)
            return new_config_orm

    def load(self) -> ApplicationConfig:
        # ... (lógica de load como antes, a desserialização já deve estar correta,
        # pois ao criar LLMProviderConfig(**provider_data_dict), o campo api_key
        # receberá uma string, e o Pydantic SecretStr o converterá.)
        logger.debug("Carregando ApplicationConfig do banco de dados.")
        with self._session_factory() as session:
            try:
                config_orm: ApplicationConfigurationORM = self._get_or_create_config_orm(session)
                if config_orm in session.new or session.is_modified(config_orm):
                    session.commit()
                    session.refresh(config_orm)

                llm_configs_dto: Dict[str, LLMProviderConfig] = {}
                if config_orm.llm_provider_configs_json:
                    try:
                        loaded_configs_dict_of_dicts = json.loads(config_orm.llm_provider_configs_json)
                        for provider_name, provider_data_dict in loaded_configs_dict_of_dicts.items():
                            if isinstance(provider_data_dict, dict):
                                # Ao recriar o LLMProviderConfig, o construtor do SecretStr
                                # aceitará a string do JSON e a converterá para SecretStr.
                                llm_configs_dto[provider_name] = LLMProviderConfig(**provider_data_dict)
                            else:
                                logger.warning(
                                    f"Formato inesperado para config do provedor '{provider_name}' no JSON: {type(provider_data_dict)}"
                                )
                    except (json.JSONDecodeError, TypeError) as e:
                        logger.error(
                            f"Erro ao decodificar llm_provider_configs_json: {e}. Usando defaults.", exc_info=True
                        )
                        return ApplicationConfig()

                active_llm_provider = (
                    config_orm.active_llm_provider_name
                    if config_orm.active_llm_provider_name is not None
                    else ApplicationConfig().active_llm_provider_name
                )
                last_session_id = (
                    config_orm.last_active_session_id
                    if config_orm.last_active_session_id is not None
                    else ApplicationConfig().last_active_session_id
                )

                app_config_dto = ApplicationConfig(
                    active_llm_provider_name=active_llm_provider,
                    llm_provider_configs=llm_configs_dto or ApplicationConfig().llm_provider_configs,
                    last_active_session_id=last_session_id,
                )
                return app_config_dto
            except Exception as e:
                logger.error(f"Erro crítico ao carregar ApplicationConfig: {e}", exc_info=True)
                session.rollback()
                return ApplicationConfig()

    def save(self, config_dto: ApplicationConfig) -> None:
        logger.debug(
            f"Salvando ApplicationConfig: Provider='{config_dto.active_llm_provider_name}', LastSessionID='{config_dto.last_active_session_id}'"
        )
        with self._session_factory() as session:
            try:
                config_orm = self._get_or_create_config_orm(session)  # Retorna ApplicationConfigurationORM

                config_orm.active_llm_provider_name = config_dto.active_llm_provider_name

                # MUDANÇA AQUI para serializar corretamente SecretStr
                serializable_llm_configs: Dict[str, Dict[str, Any]] = {}
                for name, provider_conf_dto in config_dto.llm_provider_configs.items():
                    # Converter o DTO LLMProviderConfig para um dict
                    provider_dict = provider_conf_dto.dict(exclude_none=True)  # Para Pydantic V1
                    # Se api_key existir e for um SecretStr, obter seu valor string
                    if provider_conf_dto.api_key:
                        provider_dict["api_key"] = provider_conf_dto.api_key.get_secret_value()
                    serializable_llm_configs[name] = provider_dict

                config_orm.llm_provider_configs_json = json.dumps(serializable_llm_configs)
                config_orm.last_active_session_id = config_dto.last_active_session_id

                session.commit()
                logger.info("ApplicationConfig salvo no banco de dados.")
            except Exception as e:
                logger.error(f"Erro ao salvar ApplicationConfig: {e}", exc_info=True)
                session.rollback()
                raise
