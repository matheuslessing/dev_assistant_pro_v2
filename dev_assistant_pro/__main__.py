# dev_assistant_pro/__main__.py
import logging
import sys
from pathlib import Path

from PyQt6.QtGui import QIcon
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
        icon_path = Path(__file__).parent / "resources" / "icons" / "robo.png"
        if icon_path.exists():
            qt_app.setWindowIcon(QIcon(str(icon_path)))
            logger.info(f"Ícone da aplicação definido a partir de: {icon_path}")
        else:
            logger.warning(f"Arquivo de ícone não encontrado em: {icon_path}. Nenhum ícone de aplicação definido.")
    except Exception as e_icon:
        logger.error(f"Erro ao tentar definir o ícone da aplicação: {e_icon}", exc_info=True)

    try:
        app_state_instance = di_container.app_state_singleton()
        logger.debug("Tentando obter ConfigContainer instance...")
        config_container_instance = (
            di_container.config_container()
        )  # Chama o provider para obter a instância de ConfigContainer
        logger.debug(f"Tipo de config_container_instance: {type(config_container_instance)}")

        main_controller = MainController(
            qt_application=qt_app,
            app_state=app_state_instance,
            config_service=di_container.core_container.manage_app_config_service(),
            session_service=di_container.core_container.manage_chat_session_service(),
            spec_service=di_container.core_container.project_specification_service(),
            plan_service=di_container.core_container.implementation_plan_service(),
            step_exec_service=di_container.core_container.step_execution_service(),
            agent_service=di_container.core_container.agent_service_port_inj(),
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
