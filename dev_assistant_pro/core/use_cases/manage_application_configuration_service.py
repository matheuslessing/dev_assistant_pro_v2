# dev_assistant_pro/core/use_cases/manage_application_configuration_service.py
import logging

# Importar AppState para atualizar o estado da aplicação
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ApplicationConfig

# Importar a interface do Port e o DTO do Domínio
from dev_assistant_pro.core.domain.ports import IApplicationConfigRepository

logger = logging.getLogger("DevAssistantApp.CoreUseCases")


class ManageApplicationConfigurationService:
    def __init__(self, config_repository: IApplicationConfigRepository, app_state: AppState):
        self._config_repository = config_repository
        self._app_state = app_state
        logger.debug("ManageApplicationConfigurationService inicializado.")

    def load_and_apply_app_config(self) -> ApplicationConfig:
        """
        Carrega a configuração da aplicação do repositório e a aplica ao AppState.
        Retorna a configuração carregada.
        """
        logger.info("Carregando configuração da aplicação...")
        try:
            app_config_dto = self._config_repository.load()
            # Atualizar o AppState com a configuração carregada
            # O setter do AppState.application_config notificará os listeners da UI
            self._app_state.application_config = app_config_dto
            logger.info("Configuração da aplicação carregada e aplicada ao AppState.")
            return app_config_dto
        except Exception as e:
            logger.error(f"Falha ao carregar e aplicar configuração da aplicação: {e}", exc_info=True)
            # Em caso de falha, garantir que AppState tenha uma config default válida
            if self._app_state.application_config is None:
                self._app_state.application_config = ApplicationConfig()  # DTO com defaults
            # Relançar para que a camada de apresentação (ou o inicializador da app) possa lidar com isso
            raise

    def save_app_config(self, app_config_dto: ApplicationConfig) -> None:
        """
        Salva a configuração da aplicação fornecida no repositório e atualiza o AppState.
        """
        logger.info("Salvando configuração da aplicação...")
        if not isinstance(app_config_dto, ApplicationConfig):
            logger.error(f"Tipo inválido para app_config_dto: {type(app_config_dto)}. Esperado ApplicationConfig.")
            raise TypeError("app_config_dto deve ser uma instância de ApplicationConfig.")
        try:
            self._config_repository.save(app_config_dto)
            # Atualizar o AppState com a configuração salva
            self._app_state.application_config = app_config_dto
            logger.info("Configuração da aplicação salva e AppState atualizado.")
        except Exception as e:
            logger.error(f"Falha ao salvar configuração da aplicação: {e}", exc_info=True)
            # Relançar para que o chamador possa tratar o erro
            raise

    def get_current_app_config(self) -> ApplicationConfig:
        """Retorna a configuração atual do AppState, carregando-a se ainda não estiver lá."""
        if self._app_state.application_config is None:
            logger.info("Configuração da aplicação não está no AppState, carregando do repositório...")
            return self.load_and_apply_app_config()
        return self._app_state.application_config
