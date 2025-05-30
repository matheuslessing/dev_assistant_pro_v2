# dev_assistant_pro/__main__.py
import logging
import sys
from pathlib import Path

from PyQt6.QtGui import QFontDatabase, QIcon
from PyQt6.QtWidgets import QApplication

from dev_assistant_pro.app_logic.containers import (
    ApplicationContainer,
    initialize_database_schema,
)
from dev_assistant_pro.app_logic.main_controller import MainController

logging.basicConfig(
    level=logging.DEBUG,  # Mantenha DEBUG durante o desenvolvimento
    format="%(asctime)s - %(levelname)s - %(name)s - %(module)s.%(funcName)s:%(lineno)d - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("DevAssistantApp")


def run_application():
    logger.info("Iniciando Dev Assistant Pro...")

    di_container = ApplicationContainer()

    try:
        db_engine = di_container.db_container.engine()
        initialize_database_schema(db_engine)
        logger.info("Schema do banco de dados inicializado.")
    except Exception as e_db:
        logger.critical(f"Falha CRÍTICA ao inicializar o banco de dados: {e_db}", exc_info=True)
        sys.exit(1)

    qt_app = QApplication(sys.argv)
    qt_app.setOrganizationName("SeuNomeOuEmpresa")
    qt_app.setApplicationName("DevAssistantPro")

    # Carregar a fonte de ícones Material Symbols
    font_dir = Path(__file__).resolve().parent / "resources" / "fonts"
    icon_font_file_name = "MaterialSymbolsOutlined.ttf"  # Certifique-se que este é o nome do seu arquivo
    icon_font_path = font_dir / icon_font_file_name

    if icon_font_path.exists():
        font_id = QFontDatabase.addApplicationFont(str(icon_font_path))
        if font_id != -1:
            font_families = QFontDatabase.applicationFontFamilies(font_id)
            if font_families:
                logger.info(
                    f"Fonte de ícones '{font_families[0]}' (outras: {font_families}) "
                    f"carregada de: {icon_font_path}. "
                    f"Verifique se '{font_families[0]}' é usado em 'constants.py' e QSS."
                )
            else:
                logger.warning(
                    f"Fonte de ícones em {icon_font_path} carregada, mas QFontDatabase não retornou nomes de família."
                )
        else:
            logger.error(f"Falha ao carregar fonte de ícones: {icon_font_path}. addApplicationFont retornou -1.")
    else:
        logger.warning(f"Arquivo da fonte de ícones '{icon_font_file_name}' não encontrado em: {font_dir}.")

    # Definir ícone da aplicação
    try:
        app_icon_file_path = Path(__file__).resolve().parent / "resources" / "icons" / "robo.png"
        if app_icon_file_path.exists():
            qt_app.setWindowIcon(QIcon(str(app_icon_file_path)))
            logger.info(f"Ícone da aplicação definido: {app_icon_file_path}")
        else:
            logger.warning(f"Arquivo de ícone da aplicação não encontrado: {app_icon_file_path}")
    except Exception as e_icon:
        logger.error(f"Erro ao definir ícone da aplicação: {e_icon}", exc_info=True)

    try:
        main_controller = MainController(
            qt_application=qt_app,
            app_state=di_container.app_state_singleton(),
            config_service=di_container.core_container.manage_app_config_service(),
            session_service=di_container.core_container.manage_chat_session_service(),
            spec_service=di_container.core_container.project_specification_service(),
            plan_service=di_container.core_container.implementation_plan_service(),
            step_exec_service=di_container.core_container.step_execution_service(),
            agent_service=di_container.core_container.agent_service_port_inj(),
        )
        logger.info("MainController criado.")
        main_controller.start_application_flow()

    except Exception as e_ctrl:
        logger.critical(f"Erro CRÍTICO ao inicializar MainController ou UI: {e_ctrl}", exc_info=True)
        sys.exit(1)

    logger.info("Iniciando loop de eventos Qt.")
    exit_code = qt_app.exec()
    logger.info(f"Aplicação Qt finalizada com código: {exit_code}")
    sys.exit(exit_code)


if __name__ == "__main__":
    run_application()
