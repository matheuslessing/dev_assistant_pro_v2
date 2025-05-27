# dev_assistant_pro/infrastructure/persistence/sqlalchemy_application_config_repository.py
import json
import logging
from typing import Any, Callable, Dict, Optional  # Adicionado Dict, Any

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
        """Helper para obter ou criar a linha de configuração no ORM."""

        # Tenta buscar a configuração existente.
        # session.get() retorna Optional[ApplicationConfigurationORM]
        config_orm_optional: Optional[ApplicationConfigurationORM] = db_session.get(
            ApplicationConfigurationORM, CONFIG_ROW_ID
        )

        if config_orm_optional is not None:
            # Se encontrado, sabemos que é do tipo ApplicationConfigurationORM
            return config_orm_optional
        else:
            # Se não encontrado, criamos uma nova instância.
            logger.info(f"Nenhuma configuração de aplicação (ID: {CONFIG_ROW_ID}) encontrada. Criando com defaults.")
            default_dto = ApplicationConfig()  # Pega os defaults do DTO Pydantic

            # Serializar llm_provider_configs para JSON
            # Garantir que cada LLMProviderConfig seja convertido para dict antes de json.dumps
            serializable_llm_configs: Dict[str, Dict[str, Any]] = {
                name: provider_conf.model_dump(exclude_none=True)
                for name, provider_conf in default_dto.llm_provider_configs.items()
            }
            llm_configs_json_str = json.dumps(serializable_llm_configs)

            # A nova instância é garantidamente do tipo ApplicationConfigurationORM
            new_config_orm = ApplicationConfigurationORM(
                id=CONFIG_ROW_ID,
                active_llm_provider_name=default_dto.active_llm_provider_name,
                llm_provider_configs_json=llm_configs_json_str,
                last_active_session_id=default_dto.last_active_session_id,
            )
            db_session.add(new_config_orm)
            # O commit será feito pelo método público (load/save) que chama este helper.
            return new_config_orm  # Retorna o tipo correto e não None

    def load(self) -> ApplicationConfig:
        logger.debug("Carregando ApplicationConfig do banco de dados.")
        with self._session_factory() as session:
            try:
                # _get_or_create_config_orm agora retorna ApplicationConfigurationORM (não Optional)
                config_orm: ApplicationConfigurationORM = self._get_or_create_config_orm(session)

                # Se _get_or_create_config_orm adicionou um novo objeto à sessão,
                # precisamos comitar para que ele seja persistido e o refresh funcione.
                if config_orm in session.new or session.is_modified(config_orm):
                    session.commit()
                    session.refresh(config_orm)

                llm_configs_dto: Dict[str, LLMProviderConfig] = {}
                if config_orm.llm_provider_configs_json:
                    try:
                        # O JSON armazenado deve ser um dict de dicts
                        loaded_configs_dict_of_dicts = json.loads(config_orm.llm_provider_configs_json)
                        for provider_name, provider_data_dict in loaded_configs_dict_of_dicts.items():
                            if isinstance(provider_data_dict, dict):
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

                # Usar os defaults do DTO ApplicationConfig se algum campo ORM for None inesperadamente
                # (embora os campos ORM tenham tipos que não deveriam ser None, exceto last_active_session_id)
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
                    # Garante que não seja None
                    last_active_session_id=last_session_id,
                )
                logger.info(
                    f"ApplicationConfig carregado: Provider='{app_config_dto.active_llm_provider_name}', LastSessionID='{app_config_dto.last_active_session_id}'"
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
                raise
