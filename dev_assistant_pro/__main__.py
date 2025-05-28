# dev_assistant_pro/__main__.py
import logging
import sys

# Escolha UMA das seguintes linhas para PyQt6 ou PySide6
from PyQt6.QtWidgets import QApplication

# from PySide6.QtWidgets import QApplication
# Importar o container e a inicialização do DB
from dev_assistant_pro.app_logic.containers import ApplicationContainer, initialize_database_schema

# Importar o MainController
from dev_assistant_pro.app_logic.main_controller import MainController  # Será criado a seguir

# Configurar logging básico
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(name)s - %(levelname)s - %(module)s.%(funcName)s:%(lineno)d - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("DevAssistantApp")  # Logger principal da aplicação


def run_application():
    logger.info("Iniciando Dev Assistant Pro (Qt Version)...")

    # 1. Inicializar o Container de DI
    logger.debug("Inicializando container de DI...")
    di_container = ApplicationContainer()
    # Opcional: Carregar configurações de arquivos externos para o provider de config do DI
    # Ex: di_container.config_container.config.from_yaml('config.yml', required=False)
    # Ex: di_container.config_container.config.from_dotenv('.env', required=False)
    # Por enquanto, db_url e allowed_commands são carregados/definidos dentro do ConfigContainer.

    # 2. Inicializar o schema do banco de dados
    try:
        db_engine = di_container.db_container.engine()
        initialize_database_schema(db_engine)
        logger.info("Schema do banco de dados inicializado/verificado.")
    except Exception as e_db:
        logger.critical(f"Falha CRÍTICA ao inicializar o banco de dados: {e_db}", exc_info=True)
        # Em um app real, mostrar um diálogo de erro antes de sair.
        # from PyQt6.QtWidgets import QMessageBox # Mover import para o topo se usado aqui
        # temp_app_for_msgbox = QApplication.instance() or QApplication(sys.argv) # Garantir que QApplication existe
        # QMessageBox.critical(None, "Erro de Banco de Dados", f"Não foi possível inicializar o banco de dados:\n{e_db}\nA aplicação será encerrada.")
        sys.exit(1)

    # 3. Criar a QApplication (deve ser criada antes de qualquer widget Qt)
    qt_app = QApplication(sys.argv)
    # Você pode definir o nome da organização e da aplicação para configurações do Qt
    qt_app.setOrganizationName("SuaOrganizacao")
    qt_app.setApplicationName("DevAssistantPro")

    # 4. Criar e injetar o MainController
    # O MainController será responsável por orquestrar a UI e a lógica do core.
    # Ele precisará do container para obter serviços e o AppState.
    try:
        # Obter o AppState primeiro, pois o MainController pode depender dele
        app_state_instance = di_container.app_state_singleton_provider()

        # Criar o MainController, injetando suas dependências
        # O MainController não será um provider do DI, mas usará o DI.
        main_controller = MainController(
            qt_application=qt_app,
            app_state=app_state_instance,
            # Injetar os serviços do core que o controller usará diretamente
            # (outros serviços podem ser acessados via container se necessário)
            config_service=di_container.core_container.manage_app_config_service(),
            session_service=di_container.core_container.manage_chat_session_service(),
            spec_service=di_container.core_container.project_specification_service(),
            plan_service=di_container.core_container.implementation_plan_service(),
            step_exec_service=di_container.core_container.step_execution_service(),
            agent_service=di_container.core_container.agent_service_port(),  # A interface para o adapter
            # Passar o container inteiro se o controller precisar resolver mais coisas dinamicamente (menos ideal)
            # di_container=di_container
        )
        logger.info("MainController criado e inicializado.")

        # 5. O MainController inicializa a UI (Welcome Screen, depois Main Window)
        # e carrega o estado inicial da aplicação.
        main_controller.start_application_flow()

    except Exception as e_ctrl:
        logger.critical(f"Erro CRÍTICO ao inicializar o MainController ou UI: {e_ctrl}", exc_info=True)
        # from PyQt6.QtWidgets import QMessageBox # Mover import para o topo
        # temp_app_for_msgbox = QApplication.instance() or QApplication(sys.argv)
        # QMessageBox.critical(None, "Erro Crítico de Inicialização", f"Não foi possível iniciar a aplicação:\n{e_ctrl}\nA aplicação será encerrada.")
        sys.exit(1)

    # 6. Executar o loop de eventos da aplicação Qt
    logger.info("Iniciando loop de eventos da aplicação Qt.")
    exit_code = qt_app.exec()
    logger.info(f"Aplicação Qt finalizada com código de saída: {exit_code}")

    # Opcional: Lógica de limpeza ao sair (ex: parar threads de background)
    # main_controller.cleanup_on_exit() # Se o controller tiver tal método

    sys.exit(exit_code)


if __name__ == "__main__":
    run_application()
