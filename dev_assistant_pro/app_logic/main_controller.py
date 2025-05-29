# dev_assistant_pro/app_logic/main_controller.py
import asyncio  # Mantido para os handlers que permanecem async
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# from PySide6.QtWidgets import QApplication, QMessageBox, QDialog
# Worker para corrotinas
from PyQt6.QtCore import QObject, QThread  # Adicionado QModelIndex  # Adicionado QTimer
from PyQt6.QtCore import pyqtSignal as QtSignal
from PyQt6.QtCore import pyqtSlot as QtSlot

# Qt Imports
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox  # Adicionado QDialog

# AppState e Sinais
from dev_assistant_pro.app_logic.app_state import AppState

# DTOs e Interfaces de Serviço do Core
from dev_assistant_pro.core.domain.models import (
    AgentInput,
    AgentOutput,
    ApplicationConfig,
    ChatMessage,
    DevelopmentPlan,
    LLMProviderConfig,
)
from dev_assistant_pro.core.domain.ports import IAgentService
from dev_assistant_pro.core.use_cases.implementation_plan_service import ImplementationPlanService
from dev_assistant_pro.core.use_cases.manage_application_configuration_service import (
    ManageApplicationConfigurationService,
)
from dev_assistant_pro.core.use_cases.manage_chat_session_service import ManageChatSessionService
from dev_assistant_pro.core.use_cases.project_specification_service import ProjectSpecificationService
from dev_assistant_pro.core.use_cases.step_execution_service import StepExecutionService
from dev_assistant_pro.ui.dialogs.edit_task_dialog_qt import EditTaskDialogQt  # Importar o diálogo
from dev_assistant_pro.ui.dialogs.welcome_dialog_qt import WelcomeDialogQt

# UI Imports
from dev_assistant_pro.ui.main_window import MainWindow

from ..ui.dialogs.objective_editor_dialog_qt import ObjectiveEditorDialogQt
from . import signals as app_signals


class CoroutineWorker(QObject):  # Definição do CoroutineWorker como antes
    finished = QtSignal(object)
    error = QtSignal(Exception)

    def __init__(self, coro, parent=None):
        super().__init__(parent)
        self.coro = coro

    @QtSlot()
    def run(self):
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(self.coro)
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(e)
        finally:
            loop.close()


logger = logging.getLogger("DevAssistantApp.AppLogic")


class MainController:
    def __init__(
        self,  # ... (construtor como antes) ...
        qt_application: QApplication,
        app_state: AppState,
        config_service: ManageApplicationConfigurationService,
        session_service: ManageChatSessionService,
        spec_service: ProjectSpecificationService,
        plan_service: ImplementationPlanService,
        step_exec_service: StepExecutionService,
        agent_service: IAgentService,
        allowed_commands: Dict[str, Any],
    ):
        self._qt_app = qt_application
        self._app_state = app_state
        self._config_service = config_service
        self._session_service = session_service
        self._spec_service = spec_service
        self._plan_service = plan_service
        self._step_exec_service = step_exec_service
        self._agent_service = agent_service
        self._allowed_commands = allowed_commands
        self.main_window: Optional[MainWindow] = None
        self._is_shutting_down = False
        self._active_threads: List[QThread] = []
        logger.debug("MainController inicializado.")

    # ... (_load_initial_app_state, start_application_flow como antes) ...
    def _load_initial_app_state(self):
        logger.info("Carregando estado inicial da aplicação...")
        try:
            app_config = self._config_service.load_and_apply_app_config()
            logger.info(
                f"Configurações da aplicação carregadas. Provedor LLM ativo: {app_config.active_llm_provider_name if app_config else 'N/A'}"
            )
        except Exception as e:
            logger.error(f"Erro ao carregar estado inicial da aplicação: {e}", exc_info=True)
            QMessageBox.critical(
                None, "Erro de Inicialização", f"Não foi possível carregar as configurações da aplicação:\n{e}"
            )
            self._qt_app.quit()
            sys.exit(1)

    def start_application_flow(self):
        self._load_initial_app_state()
        welcome_dialog = WelcomeDialogQt(session_service=self._session_service)
        user_action, details = welcome_dialog.get_user_choice()
        if user_action == "exit":
            self._qt_app.quit()
            return
        session_loaded_or_created = False
        if user_action == "new_session":
            session_name = details.get("name", f"Nova Sessão {datetime.now().strftime('%Y%m%d%H%M%S')}")
            project_path_str = details.get("path")
            project_path = Path(project_path_str) if project_path_str else None
            try:
                self._session_service.create_new_session(name=session_name, project_root_path=project_path)
                session_loaded_or_created = True
            except Exception as e:
                QMessageBox.critical(None, "Erro", f"Não foi possível criar sessão:\n{e}")
                self._qt_app.quit()
                return
        elif user_action == "open_session":
            session_id = details.get("session_id")
            if isinstance(session_id, int) and self._session_service.load_session_as_active(session_id):
                session_loaded_or_created = True
            else:
                QMessageBox.critical(None, "Erro", f"Não foi possível carregar sessão ID {session_id}.")
                self._qt_app.quit()
                return
        if not session_loaded_or_created or not self._app_state.active_chat_session:
            QMessageBox.critical(None, "Erro", "Nenhuma sessão ativa.")
            self._qt_app.quit()
            return
        self.main_window = MainWindow(app_state=self._app_state)
        self._connect_ui_signals()
        self._connect_app_state_listeners()
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.get_settings_tab_panel():
            self.main_window.ui_manager.get_settings_tab_panel().load_command_runner_config(self._allowed_commands)
        current_app_cfg = self._app_state.application_config
        if (
            current_app_cfg
            and self._app_state.current_session_id is not None
            and current_app_cfg.last_active_session_id != self._app_state.current_session_id
        ):
            try:
                self._config_service.save_app_config(
                    current_app_cfg.copy(
                        deep=True, update={"last_active_session_id": self._app_state.current_session_id}
                    )
                )
            except Exception as e:
                logger.error(f"Falha ao salvar last_active_session_id: {e}")
        self.main_window.show()
        self.main_window.update_title()

    def _connect_ui_signals(self):
        if not self.main_window:
            return
        logger.debug("Conectando sinais Blinker da UI ao MainController...")

        # Sinais do ChatPanel e FileExplorer
        app_signals.user_chat_submitted.connect(self._handle_user_chat_submission_sync_wrapper)
        app_signals.context_item_removal_requested.connect(self._handle_context_item_removal)
        app_signals.ui_context_selection_changed.connect(self._handle_context_selection_or_cwd_changed)

        # Sinais do ObjectiveEditorDialog e PlanDisplayPanel (Especificação)
        app_signals.edit_specification_requested.connect(self._handle_open_objective_editor)
        app_signals.save_spec_and_generate_plan_requested.connect(self._handle_save_spec_and_generate_plan_sync_wrapper)
        app_signals.save_spec_only_requested.connect(self._handle_save_spec_only)  # Handler síncrono a ser criado
        app_signals.refine_specification_with_agent_requested.connect(self._handle_refine_specification_request)

        # Sinais do PlanDisplayPanel (Passos do Plano) - ADICIONAR ESTAS CONEXÕES
        app_signals.step_status_change_requested.connect(self._handle_step_status_change)
        app_signals.step_description_edit_requested.connect(self._handle_step_description_edit)
        app_signals.add_manual_sub_step_requested.connect(self._handle_add_manual_sub_step)
        app_signals.refine_step_with_agent_requested.connect(self._handle_refine_step_request_sync_wrapper)
        app_signals.execute_step_with_agent_requested.connect(self._handle_execute_step_request_sync_wrapper)

        # Sinais do CommandRunnerPanel
        app_signals.command_execution_requested.connect(
            self._handle_command_execution_sync_wrapper
        )  # Handler a ser criado/adaptado
        app_signals.command_cancel_requested.connect(self._handle_command_cancel)  # Handler a ser criado/adaptado

        # Sinais de Configuração Geral
        app_signals.save_application_config_requested.connect(self._handle_save_all_config_and_state)

        self._qt_app.aboutToQuit.connect(self.on_application_quit)

    # ... (_connect_app_state_listeners como antes) ...
    def _connect_app_state_listeners(self):
        if not self.main_window:
            return
        logger.debug("Conectando listeners do AppState à MainWindow...")
        self._app_state.add_active_chat_session_listener(self.main_window.on_active_session_changed)
        self._app_state.add_application_config_listener(self.main_window.on_application_config_changed)
        self._app_state.add_agent_is_busy_listener(self.main_window.on_agent_busy_status_changed)
        self._app_state.add_status_bar_message_listener(self.main_window.on_status_bar_message_update)
        self._app_state.add_console_message_added_listener(self.main_window.on_console_message_added)

    # --- Handlers para Sinais Blinker da UI ---

    # ... (_run_coroutine_in_thread, _handle_user_chat_submission_sync_wrapper, _process_user_chat_async como antes) ...
    def _run_coroutine_in_thread(self, coro, on_finished_slot, on_error_slot):
        thread = QThread()
        worker = CoroutineWorker(coro)
        worker.moveToThread(thread)
        worker.finished.connect(on_finished_slot)
        worker.error.connect(on_error_slot)
        thread.started.connect(worker.run)

        def cleanup_thread():
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            worker.deleteLater()
            thread.deleteLater()

        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.finished.connect(cleanup_thread)
        self._active_threads.append(thread)
        thread.start()

    def _handle_user_chat_submission_sync_wrapper(self, sender: Any, **kwargs: Any):
        user_message_any = kwargs.get("user_message")
        logging.info(sender)
        if not isinstance(user_message_any, str) or not user_message_any.strip():
            return
        user_message: str = user_message_any
        self._session_service.add_message_to_active_session(ChatMessage(sender="Você", content=user_message))
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)
        coro = self._process_user_chat_async(user_message)

        @QtSlot(object)
        def on_finished(agent_output: AgentOutput):
            self._process_agent_output_for_chat(agent_output)
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        @QtSlot(Exception)
        def on_error(e: Exception):
            self._session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Erro: {e}", is_error=True)
            )
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    async def _process_user_chat_async(self, user_message: str) -> AgentOutput:
        agent_input = AgentInput(user_message=user_message, intent="general_chat")
        try:
            return await self._agent_service.invoke_agent(agent_input)
        except Exception as e:
            logger.error(f"Exceção em _process_user_chat_async: {e}", exc_info=True)
            return AgentOutput(response_payload=e)

    def _handle_save_spec_only(self, sender: Any, **kwargs: Any) -> None:  # Novo handler síncrono
        specification_text_any = kwargs.get("specification_text")
        if not isinstance(specification_text_any, str) or not specification_text_any.strip():
            logger.warning(f"MainController: _handle_save_spec_only com especificação inválida.{sender}")
            return
        specification_text: str = specification_text_any
        logger.info(f"MainController: Save spec only: '{specification_text[:50]}...'")
        try:
            # Atualizar a especificação no plano atual do AppState
            active_session = self._app_state.active_chat_session
            if active_session:
                current_plan = active_session.development_plan
                if current_plan:
                    updated_plan = current_plan.copy(deep=True, update={"project_specification": specification_text})
                else:
                    updated_plan = DevelopmentPlan(project_specification=specification_text)
                self._session_service.update_active_session_development_plan(updated_plan)
                self._app_state.add_status_bar_message("Especificação salva.", clear_after=2000)
            else:
                logger.warning("Nenhuma sessão ativa para salvar a especificação.")
                self._app_state.add_status_bar_message("Nenhuma sessão ativa.", clear_after=2000)
        except Exception as e:
            logger.error(f"Erro ao salvar apenas especificação: {e}", exc_info=True)
            QMessageBox.critical(self.main_window, "Erro", f"Falha ao salvar especificação: {e}")

    def _handle_save_spec_and_generate_plan_sync_wrapper(self, sender: Any, **kwargs: Any):  # Wrapper síncrono
        specification_text_any = kwargs.get("specification_text")
        logging.info(sender)
        if not isinstance(specification_text_any, str) or not specification_text_any.strip():
            return
        specification_text: str = specification_text_any
        self._session_service.add_message_to_active_session(
            ChatMessage(sender="Você", content=f"Gerando plano para especificação: {specification_text[:60]}...")
        )
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)
        coro = self._plan_service.generate_implementation_plan(specification_text)

        @QtSlot(object)
        def on_finished(result: Any):
            logging.info(result)
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        @QtSlot(Exception)
        def on_error(e: Exception):
            logging.info(e)
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _handle_refine_specification_request(self, sender: Any, **kwargs: Any):
        current_spec_any = kwargs.get("current_spec")
        user_prompt_any = kwargs.get("user_prompt")
        response_handler_callback = kwargs.get("response_handler_callback")  # Tipo é Callable

        # Checar se o callback é callable ANTES de usá-lo
        if not callable(response_handler_callback):
            logger.error(f"response_handler_callback não é callable em _handle_refine_specification_request {sender}")
            return  # Ou levantar um erro

        if not (isinstance(current_spec_any, str) and isinstance(user_prompt_any, str)):
            logger.error("Argumentos current_spec ou user_prompt inválidos para _handle_refine_specification_request")
            response_handler_callback(
                None, "Erro interno: dados inválidos para refinamento."
            )  # Chamar o callback com erro
            return

        current_spec: str = current_spec_any
        user_prompt: str = user_prompt_any
        logger.info(f"MainController: Refine specification request: '{user_prompt[:50]}...'")
        try:
            refinement_result = self._spec_service.refine_specification_with_llm(current_spec, user_prompt)
            response_handler_callback(refinement_result, None)
        except Exception as e:
            logger.error(f"Erro em _handle_refine_specification_request: {e}", exc_info=True)
            response_handler_callback(None, str(e))

    # --- Handlers para Ações de Passos do Plano (Conectados em _connect_ui_signals) ---
    def _handle_step_status_change(self, sender: Any, **kwargs: Any) -> None:
        step_id = kwargs.get("step_id")
        new_status = kwargs.get("new_status")
        if isinstance(step_id, str) and isinstance(new_status, str):
            logger.info(f"MainController: Mudança de status para passo '{step_id}' para '{new_status}' {sender}")
            try:
                self._plan_service.change_step_status(step_id, new_status)
            except Exception as e:
                logger.error(f"Erro ao mudar status do passo: {e}", exc_info=True)
                QMessageBox.critical(self.main_window, "Erro", f"Falha ao mudar status: {e}")
        else:
            logger.warning(f"Dados inválidos para mudança de status: {kwargs}")

    def _handle_step_description_edit(self, sender: Any, **kwargs: Any) -> None:
        step_id = kwargs.get("step_id")
        current_title = kwargs.get("current_title")
        current_description = kwargs.get("current_description")
        if not (isinstance(step_id, str) and isinstance(current_title, str) and isinstance(current_description, str)):
            logger.warning(f"Dados inválidos para edição de descrição: {kwargs} {sender}")
            return

        logger.info(f"MainController: Editando descrição do passo '{step_id}' ('{current_title}')")

        # Usar o método estático ou instanciar diretamente
        # new_description, ok = EditTaskDialogQt.get_text_input(
        #     parent=self.main_window,
        #     title=f"Editar Descrição: {current_title[:30]}...",
        #     label="Nova descrição para o passo:",
        #     initial_text=current_description
        # )

        dialog = EditTaskDialogQt(
            title=f"Editar Descrição: {current_title[:30]}...",
            label_text="Nova descrição para o passo:",
            initial_text=current_description,
            parent=self.main_window,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:  # Checar se o usuário clicou OK
            new_description = dialog.get_text()  # Obter o texto após o diálogo ser aceito
            if new_description is not None and new_description.strip() and new_description != current_description:
                try:
                    self._plan_service.change_step_description(step_id, new_description, current_title)
                    self._app_state.add_status_bar_message("Descrição do passo atualizada.", clear_after=2000)
                except Exception as e:
                    logger.error(f"Erro ao salvar nova descrição do passo: {e}", exc_info=True)
                    QMessageBox.critical(self.main_window, "Erro", f"Falha ao salvar descrição: {e}")
            elif new_description == current_description:
                logger.info("Descrição não alterada.")
            else:  # Vazio
                logger.info("Edição de descrição resultou em texto vazio.")
        else:
            logger.info("Diálogo de edição de descrição cancelado.")

    def _handle_add_manual_sub_step(self, sender: Any, **kwargs: Any) -> None:
        parent_step_id = kwargs.get("parent_step_id")
        parent_step_title = kwargs.get("parent_step_title")
        if not (isinstance(parent_step_id, str) and isinstance(parent_step_title, str)):
            logger.warning(f"Dados inválidos para adicionar sub-passo: {kwargs} {sender}")
            return

        logger.info(f"MainController: Adicionando sub-passo manual a '{parent_step_id}' ('{parent_step_title}')")

        # Usar o método estático ou instanciar diretamente
        # text_input, ok = EditTaskDialogQt.get_text_input(
        #     parent=self.main_window,
        #     title=f"Adicionar Sub-Passo a: {parent_step_title[:30]}...",
        #     label_text="Título do Sub-Passo (primeira linha)\nDescrição (linhas seguintes):",
        #     initial_text=""
        # )
        dialog = EditTaskDialogQt(
            title=f"Adicionar Sub-Passo a: {parent_step_title[:30]}...",
            label_text="Título do Sub-Passo (primeira linha)\nDescrição (linhas seguintes):",
            initial_text="",
            parent=self.main_window,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:  # Checar se o usuário clicou OK
            full_text = dialog.get_text()  # Obter o texto após o diálogo ser aceito
            if full_text is not None and full_text.strip():
                lines = full_text.strip().split("\n", 1)
                sub_step_title = lines[0].strip()
                sub_step_description = lines[1].strip() if len(lines) > 1 else ""

                if not sub_step_title:  # Se o título for vazio, usar início da descrição ou um placeholder
                    sub_step_title = sub_step_description[:50] + ("..." if len(sub_step_description) > 50 else "")
                if not sub_step_title:  # Se ambos forem vazios após o processamento
                    QMessageBox.warning(
                        self.main_window, "Entrada Inválida", "Título ou descrição do sub-passo não pode ser vazio."
                    )
                    return

                try:
                    self._plan_service.add_manual_sub_step(parent_step_id, sub_step_title, sub_step_description)
                    self._app_state.add_status_bar_message("Sub-passo adicionado.", clear_after=2000)
                except Exception as e:
                    logger.error(f"Erro ao adicionar sub-passo manual: {e}", exc_info=True)
                    QMessageBox.critical(self.main_window, "Erro", f"Falha ao adicionar sub-passo: {e}")
            else:
                logger.info("Adição de sub-passo cancelada ou entrada vazia.")
        else:
            logger.info("Diálogo de adição de sub-passo cancelado.")

    def _handle_refine_step_request_sync_wrapper(self, sender: Any, **kwargs: Any):
        step_id_any = kwargs.get("step_id")
        step_title_any = kwargs.get("step_title")
        step_description_any = kwargs.get("step_description")
        project_spec_any = kwargs.get("project_spec")

        # Checagens mais robustas
        if not (
            isinstance(step_id_any, str)
            and step_id_any
            and isinstance(step_title_any, str)  # Título pode ser string vazia
            and isinstance(step_description_any, str)  # Descrição pode ser string vazia
            and isinstance(project_spec_any, str)
            and project_spec_any
        ):
            logger.error(f"Argumentos inválidos para _handle_refine_step_request_sync_wrapper: {kwargs} {sender}")
            return

        # Agora podemos anotar com segurança
        step_id: str = step_id_any
        step_title: str = step_title_any
        step_description: str = step_description_any
        project_spec: str = project_spec_any

        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)
        coro = self._plan_service.refine_implementation_step(step_id, step_title, step_description, project_spec)

        @QtSlot(object)
        def on_finished(r: Any):
            logging.info(r)
            self._finalize_ui_after_async_task()

        @QtSlot(Exception)
        def on_error(e: Exception):
            self._finalize_ui_after_async_task(e)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _handle_execute_step_request_sync_wrapper(self, sender: Any, **kwargs: Any):
        step_id_any = kwargs.get("step_id")
        step_title_any = kwargs.get("step_title")
        step_description_any = kwargs.get("step_description")
        project_spec_any = kwargs.get("project_spec")

        if not (
            isinstance(step_id_any, str)
            and step_id_any
            and isinstance(step_title_any, str)
            and isinstance(step_description_any, str)
            and isinstance(project_spec_any, str)
            and project_spec_any
        ):
            logger.error(f"Argumentos inválidos para _handle_execute_step_request_sync_wrapper: {kwargs} {sender}")
            return

        step_id: str = step_id_any
        step_title: str = step_title_any
        step_description: str = step_description_any
        project_spec: str = project_spec_any
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)
        coro = self._step_exec_service.request_agent_assistance_for_step(
            step_id, step_title, step_description, project_spec
        )

        @QtSlot(object)
        def on_finished(r: Any):
            logging.info(r)
            self._finalize_ui_after_async_task()

        @QtSlot(Exception)
        def on_error(e: Exception):
            self._finalize_ui_after_async_task(e)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _handle_command_execution_sync_wrapper(self, sender: Any, **kwargs: Any):  # Novo wrapper
        cmd_details = kwargs.get("cmd_details")
        param_value = kwargs.get("param_value")
        if not isinstance(cmd_details, dict):
            logger.error(f"cmd_details inválido: {cmd_details}")
            return

        logger.info(f"MainController: Executando comando: {cmd_details.get('cmd')} com param: {param_value} {sender}")
        # A execução de comando via agente é assíncrona
        # O CommandExecutionToolAdapter._arun é async e o IAgentService.invoke_agent é async.
        # O MainController já tem o _app_state.agent_is_busy para feedback.
        # A ferramenta de comando em si não precisa de um wrapper sync aqui se o agente a chama.
        # Se a UI fosse chamar um ICommandExecutor diretamente, aí sim precisaria de wrapper.
        # Por agora, o sinal da UI vai para o agente.

        # Construir a mensagem para o agente executar o comando
        user_message = (
            f"Por favor, execute o comando predefinido com a chave que corresponde a: {cmd_details.get('cmd')}."
        )
        if param_value:
            user_message += f" Use o parâmetro: '{param_value}'."

        # Adicionar ao chat
        self._session_service.add_message_to_active_session(ChatMessage(sender="Você", content=user_message))
        if self.main_window and self.main_window.ui_manager:  # Checar ui_manager
            settings_panel = self.main_window.ui_manager.get_settings_tab_panel()
            if settings_panel and hasattr(settings_panel, "set_command_execution_ui_state"):
                settings_panel.set_command_execution_ui_state(True)
        # Atualizar UI do CommandRunnerPanel
        if self.main_window and self.main_window.ui_manager:
            settings_panel = self.main_window.ui_manager.get_settings_tab_panel()
            if settings_panel and hasattr(settings_panel, "set_command_execution_ui_state"):  # Checar hasattr
                settings_panel.set_command_execution_ui_state(True)

        coro = self._process_user_chat_async(user_message)  # Reutilizar o fluxo de chat para o agente

        @QtSlot(object)
        def on_finished(agent_output: AgentOutput):
            self._process_agent_output_for_chat(agent_output)
            self._finalize_ui_after_async_task()
            if self.main_window and self.main_window.ui_manager:  # Checar ui_manager
                settings_panel = self.main_window.ui_manager.get_settings_tab_panel()
                if settings_panel and hasattr(settings_panel, "set_command_execution_ui_state"):
                    settings_panel.set_command_execution_ui_state(False)

        @QtSlot(Exception)
        def on_error(e: Exception):
            self._session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Erro ao executar comando: {e}", is_error=True)
            )
            self._finalize_ui_after_async_task(e)
            if self.main_window and self.main_window.ui_manager:  # Checar ui_manager
                settings_panel = self.main_window.ui_manager.get_settings_tab_panel()
                if settings_panel and hasattr(settings_panel, "set_command_execution_ui_state"):
                    settings_panel.set_command_execution_ui_state(False)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _handle_command_cancel(self, sender: Any, **kwargs: Any) -> None:  # Novo handler
        logger.info(f"MainController: Solicitação para cancelar comando.{sender} {kwargs}")
        # A lógica de cancelamento real está no SubprocessCommandExecutor
        # e no CommandExecutionToolAdapter. O agente pode precisar ser notificado
        # ou a ferramenta pode lidar com isso.
        # Por agora, apenas logamos e talvez atualizamos a UI.
        # Se o ICommandExecutor tivesse um método cancel_current_command():
        # if self._di_container.infra_container.command_executor_impl().cancel_current_command():
        #    self._app_state.add_status_bar_message("Cancelamento de comando solicitado.", clear_after=2000)
        # else:
        #    self._app_state.add_status_bar_message("Nenhum comando para cancelar.", clear_after=2000)
        self._app_state.add_status_bar_message(
            "Funcionalidade de cancelamento de comando (via UI) pendente.", clear_after=3000
        )

    def _handle_save_all_config_and_state(self, sender: Any, **kwargs: Any) -> None:
        # ... (como antes) ...
        from_quit = kwargs.get("from_quit", False)  # Checar se veio do on_application_quit
        logger.info(f"MainController: Solicitação para salvar config/estado (from_quit={from_quit}). {sender}")
        if not self.main_window or not self.main_window.ui_manager:
            if not from_quit:
                logger.error("UI não pronta para salvar.")
                self._app_state.add_status_bar_message("Erro: UI não pronta.", clear_after=3000)
            return
        llm_configs_from_ui: Optional[Tuple[str, LLMProviderConfig]] = None
        settings_panel = self.main_window.ui_manager.get_settings_tab_panel()
        if settings_panel and hasattr(settings_panel, "get_llm_configurations_from_ui"):
            llm_configs_from_ui = settings_panel.get_llm_configurations_from_ui()
        if not llm_configs_from_ui and not from_quit:  # Se não for do quit, e não conseguiu pegar, é um problema
            logger.error("Não foi possível obter configs LLM da UI.")
            self._app_state.add_status_bar_message("Erro ao obter configs LLM.", clear_after=3000)
            return

        current_app_config = self._app_state.application_config
        if not current_app_config:
            current_app_config = ApplicationConfig()  # Criar um default se não existir

        if llm_configs_from_ui:  # Atualizar apenas se conseguiu pegar da UI
            selected_provider_name, provider_config_dto = llm_configs_from_ui
            updated_llm_configs = current_app_config.llm_provider_configs.copy()
            updated_llm_configs[selected_provider_name] = provider_config_dto
            current_app_config = current_app_config.copy(
                deep=True,
                update={
                    "active_llm_provider_name": selected_provider_name,
                    "llm_provider_configs": updated_llm_configs,
                    "last_active_session_id": self._app_state.current_session_id,
                },
            )
        elif self._app_state.current_session_id is not None:  # Se não pegou da UI, mas tem sessão, só atualiza last_id
            current_app_config = current_app_config.copy(
                deep=True, update={"last_active_session_id": self._app_state.current_session_id}
            )

        try:
            if current_app_config is not None:
                self._config_service.save_app_config(current_app_config)
        except Exception as e:
            logger.error(f"Erro ao salvar AppConfig: {e}", exc_info=True)
            self._app_state.add_status_bar_message(f"Erro ao salvar configs: {e}", clear_after=3000)
            return
        if self._app_state.active_chat_session:
            try:
                self._session_service.save_active_session()
            except Exception as e:
                logger.error(f"Erro ao salvar sessão: {e}", exc_info=True)
                self._app_state.add_status_bar_message(f"Erro ao salvar sessão: {e}", clear_after=3000)
                return
        if not from_quit:
            self._app_state.add_status_bar_message("Estado e configs salvos!", clear_after=3000)

    def _finalize_ui_after_async_task(self, error: Optional[Exception] = None) -> None:
        """Chamado pelos slots on_finished/on_error dos CoroutineWorkers para reabilitar a UI."""
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        logging.error(error)
        # Adicionar outras reabilitações de UI se necessário

    def _process_agent_output_for_chat(self, agent_output: AgentOutput):
        # ... (como antes) ...
        payload = agent_output.response_payload
        if isinstance(payload, Exception):
            self._session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Ocorreu um erro: {payload}", is_error=True)
            )
        elif isinstance(payload, str):
            self._session_service.add_message_to_active_session(ChatMessage(sender="Assistente", content=payload))
        elif isinstance(payload, dict):
            try:
                content_str = json.dumps(payload, indent=2, ensure_ascii=False)
                self._session_service.add_message_to_active_session(
                    ChatMessage(sender="Assistente", content=f"```json\n{content_str}\n```")
                )
            except TypeError:
                self._session_service.add_message_to_active_session(
                    ChatMessage(sender="Assistente", content=f"Resposta estruturada (não JSON): {payload}")
                )
        else:
            self._session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Resposta de tipo inesperado: {type(payload)}")
            )

    def on_application_quit(self) -> None:  # Adicionada anotação de retorno
        if self._is_shutting_down:
            return
        self._is_shutting_down = True
        logger.info("MainController: Aplicação está fechando. Salvando estado...")

        try:
            # 1. Salvar sessão ativa primeiro, se existir
            if self._app_state.active_chat_session:
                try:
                    self._session_service.save_active_session()
                    logger.info("Sessão ativa salva ao sair.")
                except Exception as e_sess:
                    logger.error(f"Erro ao salvar sessão ativa ao sair: {e_sess}", exc_info=True)

            # 2. Lidar com ApplicationConfig
            # Obter a configuração atual do AppState. Pode ser None se o load inicial falhou.
            initial_app_config: Optional[ApplicationConfig] = self._app_state.application_config

            if initial_app_config is not None:
                # Se temos uma configuração, vamos trabalhar com ela.
                # Criar uma cópia para não modificar o objeto no AppState diretamente aqui,
                # pois o serviço de config já atualiza o AppState ao salvar.
                config_to_process: ApplicationConfig = initial_app_config.copy(deep=True)  # Agora é ApplicationConfig

                # Atualizar last_active_session_id se houver uma sessão ativa atual
                current_session_id_for_config = self._app_state.current_session_id
                if (
                    current_session_id_for_config is not None
                    and config_to_process.last_active_session_id != current_session_id_for_config
                ):
                    logger.debug(
                        f"Atualizando last_active_session_id de {config_to_process.last_active_session_id} para {current_session_id_for_config}"
                    )
                    config_to_process.last_active_session_id = current_session_id_for_config

                try:
                    logger.info(
                        f"Salvando ApplicationConfig ao sair (ID da sessão: {config_to_process.last_active_session_id})..."
                    )
                    self._config_service.save_app_config(config_to_process)  # Passando ApplicationConfig
                except Exception as e_cfg_save:
                    logger.error(f"Erro ao salvar ApplicationConfig ao sair: {e_cfg_save}", exc_info=True)
            else:
                # Se initial_app_config for None, significa que o AppState não tem uma configuração.
                # Isso pode acontecer se o load inicial falhou criticamente.
                # Nesse caso, não há o que salvar ou poderíamos tentar salvar um default absoluto.
                # Por segurança e simplicidade, se não há config no AppState, não tentamos salvar.
                logger.warning("Nenhuma ApplicationConfig encontrada no AppState para salvar ao sair.")

            logger.info("Processo de salvamento ao sair (on_application_quit) concluído.")
        except Exception as e_outer:
            logger.error(f"Erro geral durante on_application_quit: {e_outer}", exc_info=True)

    def _handle_context_item_removal(self, sender: Any, **kwargs: Any):
        path_to_remove_any = kwargs.get("path_to_remove")
        if not isinstance(path_to_remove_any, Path):
            logger.warning(
                f"MainController: _handle_context_item_removal com path inválido: {path_to_remove_any} {sender}"
            )
            return

        path_to_remove: Path = path_to_remove_any
        logger.info(f"MainController: Remoção de contexto solicitada para: {path_to_remove}")

        active_session = self._app_state.active_chat_session
        if active_session and active_session.context_file_paths:
            current_context = list(active_session.context_file_paths)  # Copiar
            if path_to_remove in current_context:
                current_context.remove(path_to_remove)
                self._session_service.update_active_session_context_files(current_context)
                # O AppState notificará a UI (FileExplorer e ChatPanel) para atualizar.
                self._app_state.add_status_bar_message(
                    f"'{path_to_remove.name}' removido do contexto.", clear_after=2000
                )

    def _handle_context_selection_or_cwd_changed(self, sender: Any, **kwargs: Any):
        selected_paths_any = kwargs.get("selected_paths")
        new_cwd_any = kwargs.get("new_cwd")  # Novo kwarg que FileExplorer pode enviar

        if new_cwd_any and isinstance(new_cwd_any, Path):
            logger.info(f"MainController: CWD changed via FileExplorer: {new_cwd_any} {sender}")
            self._session_service.update_active_session_cwd(new_cwd_any)
            # Se o CWD mudou, o contexto de arquivos pode precisar ser reavaliado ou limpo
            # dependendo da lógica desejada. Por enquanto, vamos assumir que mudar CWD
            # não limpa automaticamente o contexto de arquivos, a menos que o usuário o faça.

        if selected_paths_any is not None and isinstance(selected_paths_any, list):
            selected_paths: List[Path] = [Path(p) for p in selected_paths_any if isinstance(p, (str, Path))]
            logger.info(f"MainController: Context selection changed: {len(selected_paths)} items.")
            self._session_service.update_active_session_context_files(selected_paths)
        elif new_cwd_any is None and selected_paths_any is None:  # Sinal emitido sem dados relevantes
            logger.warning("MainController: context_selection_changed sem payload útil.")

    def _handle_open_objective_editor(self, sender: Any, **kwargs: Any) -> None:
        current_spec_any = kwargs.get("current_specification")

        current_spec: str = ""  # Default para string vazia
        if isinstance(current_spec_any, str):
            current_spec = current_spec_any
        elif current_spec_any is not None:  # Se não for string mas não for None, logar aviso
            logger.warning(
                f"Payload 'current_specification' inesperado para _handle_open_objective_editor: {type(current_spec_any)} {sender}"
            )
            # Você pode decidir mostrar um erro ou usar um default.
            # Por enquanto, usaremos string vazia se não for string.

        logger.debug(f"MainController: Abrindo ObjectiveEditorDialogQt com spec: '{current_spec[:50]}...'")

        if not self.main_window:
            logger.error("MainWindow não está disponível para ser pai do ObjectiveEditorDialogQt.")
            return

        # O ProjectSpecificationService (self._spec_service) já está injetado no MainController
        if not self._spec_service:
            logger.error("ProjectSpecificationService não está disponível no MainController.")
            QMessageBox.critical(self.main_window, "Erro Interno", "Serviço de especificação não configurado.")
            return

        dialog = ObjectiveEditorDialogQt(
            project_spec_service=self._spec_service,
            current_specification_text=current_spec,
            parent=self.main_window,  # Definir a janela principal como pai
        )

        # O diálogo é modal. Ele emitirá seus próprios sinais Blinker
        # (save_spec_and_generate_plan_requested, save_spec_only_requested, refine_specification_with_agent_requested)
        # quando os botões apropriados forem clicados. Esses sinais já devem estar conectados
        # em _connect_ui_signals a outros handlers neste controller
        # (ex: _handle_save_spec_and_generate_plan_sync_wrapper, _handle_refine_specification_request).
        dialog.exec()  # Mostra o diálogo modalmente e espera o usuário fechá-lo

        logger.debug("MainController: ObjectiveEditorDialogQt fechado.")
