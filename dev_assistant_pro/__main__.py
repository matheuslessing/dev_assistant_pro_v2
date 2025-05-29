# dev_assistant_pro/__main__.py
import logging
import sys

from PyQt6.QtWidgets import QApplication

# from PySide6.QtWidgets import QApplication
from dev_assistant_pro.app_logic.containers import ApplicationContainer, initialize_database_schema
from dev_assistant_pro.app_logic.main_controller import MainController

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(name)s - %(levelname)s - %(module)s.%(funcName)s:%(lineno)d - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("DevAssistantApp")


def run_application():
    logger.info("Iniciando Dev Assistant Pro (Qt Version)...")

    logger.debug("Inicializando container de DI...")
    di_container = ApplicationContainer()

    try:
        db_engine = di_container.db_container.engine()
        initialize_database_schema(db_engine)
        logger.info("Schema do banco de dados inicializado/verificado.")
    except Exception as e_db:
        logger.critical(f"Falha CRÍTICA ao inicializar o banco de dados: {e_db}", exc_info=True)
        sys.exit(1)

    qt_app = QApplication(sys.argv)
    qt_app.setOrganizationName("SuaOrganizacao")
    qt_app.setApplicationName("DevAssistantPro")

    try:
        app_state_instance = di_container.app_state_singleton()
        logger.debug("Tentando obter ConfigContainer instance...")
        config_container_instance = (
            di_container.config_container()
        )  # Chama o provider para obter a instância de ConfigContainer
        logger.debug(f"Tipo de config_container_instance: {type(config_container_instance)}")

        logger.debug("Tentando obter o provedor allowed_commands_map da instância de ConfigContainer...")
        map_provider_object = (
            config_container_instance.allowed_commands_map
        )  # Acessa o atributo que é o Singleton provider
        logger.debug(f"Tipo de map_provider_object: {type(map_provider_object)}")

        logger.debug("Tentando chamar o map_provider_object para obter o dicionário...")
        actual_allowed_commands_map_dict = (
            map_provider_object()
        )  # Chama o Singleton provider para obter o valor (o dict)
        logger.debug(f"Tipo de actual_allowed_commands_map_dict: {type(actual_allowed_commands_map_dict)}")
        if isinstance(actual_allowed_commands_map_dict, dict):
            logger.debug(
                f"Conteúdo de actual_allowed_commands_map_dict (primeiros 100 chars): {str(actual_allowed_commands_map_dict)[:100]}"
            )
        else:
            logger.error("actual_allowed_commands_map_dict NÃO é um dicionário!")  # Obter o mapa

        main_controller = MainController(
            qt_application=qt_app,
            app_state=app_state_instance,
            config_service=di_container.core_container.manage_app_config_service(),
            session_service=di_container.core_container.manage_chat_session_service(),
            spec_service=di_container.core_container.project_specification_service(),
            plan_service=di_container.core_container.implementation_plan_service(),
            step_exec_service=di_container.core_container.step_execution_service(),
            agent_service=di_container.core_container.agent_service_port_inj(),
            allowed_commands_map=actual_allowed_commands_map_dict,  # Passar o mapa
        )
        logger.info("MainController criado e inicializado.")

        main_controller.start_application_flow()

    except Exception as e_ctrl:
        logger.critical(f"Erro CRÍTICO ao inicializar o MainController ou UI: {e_ctrl}", exc_info=True)
        sys.exit(1)

    logger.info("Iniciando loop de eventos da aplicação Qt.")
    exit_code = qt_app.exec()
    logger.info(f"Aplicação Qt finalizada com código de saída: {exit_code}")

    sys.exit(exit_code)


if __name__ == "__main__":
    run_application()
