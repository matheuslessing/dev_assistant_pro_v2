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
    ImplementationStep,  # Adicionado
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
        self,
        qt_application: QApplication,
        app_state: AppState,
        config_service: ManageApplicationConfigurationService,
        session_service: ManageChatSessionService,
        spec_service: ProjectSpecificationService,
        plan_service: ImplementationPlanService,
        step_exec_service: StepExecutionService,
        agent_service: IAgentService,
        allowed_commands_map: Dict[str, Any],  # Modificado
    ):
        self._qt_app = qt_application
        self._app_state = app_state
        self._config_service = config_service
        self._session_service = session_service
        self._spec_service = spec_service
        self._plan_service = plan_service
        self._step_exec_service = step_exec_service
        self._agent_service = agent_service
        self._allowed_commands_map = allowed_commands_map  # Modificado
        self.main_window: Optional[MainWindow] = None
        self._is_shutting_down = False
        self._active_threads: List[QThread] = []
        logger.debug("MainController inicializado.")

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

        # Configurar CommandRunnerPanel com os comandos permitidos
        if self.main_window and self.main_window.ui_manager:
            settings_tab_panel = self.main_window.ui_manager.get_settings_tab_panel()
            if settings_tab_panel and settings_tab_panel.command_runner_panel:
                settings_tab_panel.command_runner_panel.load_allowed_commands(self._allowed_commands_map)
            elif settings_tab_panel:  # Se settings_tab_panel existe mas command_runner_panel não
                logger.warning(
                    "CommandRunnerPanel não encontrado no SettingsTabPanel para carregar configurações de comando."
                )
            else:
                logger.warning("SettingsTabPanel não encontrado para configurar CommandRunnerPanel.")

        current_app_cfg = self._app_state.application_config
        if (
            current_app_cfg
            and self._app_state.current_session_id is not None
            and current_app_cfg.last_active_session_id != self._app_state.current_session_id
        ):
            try:
                self._config_service.save_app_config(
                    current_app_cfg.copy(  # Pydantic V1 copy
                        update={"last_active_session_id": self._app_state.current_session_id}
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
        app_signals.save_spec_only_requested.connect(self._handle_save_spec_only)
        app_signals.refine_specification_with_agent_requested.connect(self._handle_refine_specification_request)

        # Sinais do PlanDisplayPanel (Passos do Plano)
        app_signals.step_status_change_requested.connect(self._handle_step_status_change)
        app_signals.step_description_edit_requested.connect(self._handle_step_description_edit)
        app_signals.add_manual_sub_step_requested.connect(self._handle_add_manual_sub_step)
        app_signals.refine_step_with_agent_requested.connect(self._handle_refine_step_request_sync_wrapper)
        app_signals.execute_step_with_agent_requested.connect(self._handle_execute_step_request_sync_wrapper)

        # Sinais do CommandRunnerPanel
        app_signals.command_execution_requested.connect(self._handle_command_execution_sync_wrapper)
        app_signals.command_cancel_requested.connect(self._handle_command_cancel)

        # Sinais de Configuração Geral
        app_signals.save_application_config_requested.connect(self._handle_save_all_config_and_state)

        self._qt_app.aboutToQuit.connect(self.on_application_quit)

    def _connect_app_state_listeners(self):
        if not self.main_window:
            return
        logger.debug("Conectando listeners do AppState à MainWindow...")
        self._app_state.add_active_chat_session_listener(self.main_window.on_active_session_changed)
        self._app_state.add_application_config_listener(self.main_window.on_application_config_changed)
        self._app_state.add_agent_is_busy_listener(self.main_window.on_agent_busy_status_changed)
        self._app_state.add_status_bar_message_listener(self.main_window.on_status_bar_message_update)
        self._app_state.add_console_message_added_listener(self.main_window.on_console_message_added)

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
        if not isinstance(user_message_any, str) or not user_message_any.strip():
            return
        user_message: str = user_message_any
        self._session_service.add_message_to_active_session(ChatMessage(sender="Você", content=user_message))

        # --- INÍCIO DA SUGESTÃO ---
        self._app_state.agent_is_busy = True  # Definir antes de iniciar a corrotina
        self._app_state.add_status_bar_message("Assistente processando...", clear_after=None)
        # --- FIM DA SUGESTÃO ---

        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)

        coro = self._process_user_chat_async(user_message)

        @QtSlot(object)
        def on_finished(agent_output: AgentOutput):
            self._process_agent_output_for_chat(agent_output)
            # --- INÍCIO DA SUGESTÃO (no on_finished) ---
            self._app_state.agent_is_busy = False
            self._app_state.add_status_bar_message("Pronto.", clear_after=0)
            # --- FIM DA SUGESTÃO ---
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)  # Já estava aqui, bom

        @QtSlot(Exception)
        def on_error(e: Exception):
            logger.error(f"Erro no processamento assíncrono do chat: {sender} {e}", exc_info=True)
            self._session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Erro: {e}", is_error=True)
            )
            # --- INÍCIO DA SUGESTÃO (no on_error) ---
            self._app_state.agent_is_busy = False
            self._app_state.add_status_bar_message(f"Erro: {str(e)[:50]}", clear_after=5000)
            # --- FIM DA SUGESTÃO ---
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)  # Já estava aqui, bom

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    async def _process_user_chat_async(self, user_message: str) -> AgentOutput:
        agent_input = AgentInput(user_message=user_message, intent="general_chat")
        try:
            return await self._agent_service.invoke_agent(agent_input)
        except Exception as e:
            logger.error(f"Exceção em _process_user_chat_async: {e}", exc_info=True)
            return AgentOutput(response_payload=e)

    def _handle_save_spec_only(self, sender: Any, **kwargs: Any) -> None:
        specification_text_any = kwargs.get("specification_text")
        if not isinstance(specification_text_any, str) or not specification_text_any.strip():
            logger.warning(f"MainController: _handle_save_spec_only com especificação inválida. Sender: {sender}")
            return
        specification_text: str = specification_text_any
        logger.info(f"MainController: Save spec only: '{specification_text[:50]}...'")
        try:
            active_session = self._app_state.active_chat_session
            if active_session:
                current_plan = active_session.development_plan
                if current_plan:
                    updated_plan = current_plan.copy(  # Pydantic V1 copy
                        update={"project_specification": specification_text}
                    )
                else:
                    updated_plan = DevelopmentPlan(
                        project_specification=specification_text, implementation_steps=[]
                    )  # Adicionado implementation_steps
                self._session_service.update_active_session_development_plan(updated_plan)
                self._app_state.add_status_bar_message("Especificação salva.", clear_after=2000)
            else:
                logger.warning("Nenhuma sessão ativa para salvar a especificação.")
                self._app_state.add_status_bar_message("Nenhuma sessão ativa.", clear_after=2000)
        except Exception as e:
            logger.error(f"Erro ao salvar apenas especificação: {e}", exc_info=True)
            QMessageBox.critical(self.main_window, "Erro", f"Falha ao salvar especificação: {e}")

    def _handle_save_spec_and_generate_plan_sync_wrapper(self, sender: Any, **kwargs: Any):
        specification_text_any = kwargs.get("specification_text")
        # logging.info(sender) # Pode ser verboso
        if not isinstance(specification_text_any, str) or not specification_text_any.strip():
            return
        specification_text: str = specification_text_any
        self._session_service.add_message_to_active_session(
            ChatMessage(
                sender="Você", content=f"Gerando plano para especificação {sender}: {specification_text[:60]}..."
            )
        )
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)
        coro = self._plan_service.generate_implementation_plan(specification_text)

        @QtSlot(object)
        def on_finished(result: Any):
            logging.info(result)  # O serviço já loga e atualiza AppState.
            # A atualização do AppState (plano) acionará a UI.
            self._finalize_ui_after_async_task()

        @QtSlot(Exception)
        def on_error(e: Exception):
            logger.error(f"Erro ao gerar plano: {e}", exc_info=True)
            self._finalize_ui_after_async_task(e)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _handle_refine_specification_request(self, sender: Any, **kwargs: Any):
        current_spec_any = kwargs.get("current_spec")
        user_prompt_any = kwargs.get("user_prompt")
        response_handler_callback = kwargs.get("response_handler_callback")

        if not callable(response_handler_callback):
            logger.error(
                f"response_handler_callback não é callable em _handle_refine_specification_request. Sender: {sender}"
            )
            return

        if not (isinstance(current_spec_any, str) and isinstance(user_prompt_any, str)):
            logger.error("Argumentos current_spec ou user_prompt inválidos para _handle_refine_specification_request")
            response_handler_callback(None, "Erro interno: dados inválidos para refinamento.")
            return

        current_spec: str = current_spec_any
        user_prompt: str = user_prompt_any
        logger.info(f"MainController: Refine specification request: '{user_prompt[:50]}...'")
        try:
            # Este método é síncrono, mas chama um LLM que pode ser demorado.
            # Se _spec_service.refine_specification_with_llm se tornar async, precisará de _run_coroutine_in_thread.
            # Por agora, vamos assumir que o ProjectSpecificationService lida com o threading ou é rápido o suficiente.
            # No entanto, ele usa self._app_state.agent_is_busy = True, o que sugere que é demorado.
            # Para consistência, vamos envolvê-lo em uma thread.

            # Idealmente, refine_specification_with_llm seria async.
            # Se não for, e for demorado, este handler bloqueará a UI.
            # O código em project_specification_service.py é síncrono (não async def).
            # Isso significa que rodará na thread do MainController.
            # Para evitar bloqueio, o próprio refine_specification_with_llm
            # deveria ser async, ou ser chamado em uma thread aqui.
            # Como a UI (ObjectiveEditorDialogQt) espera um callback síncrono,
            # e o serviço atualiza AppState.agent_is_busy,
            # vamos manter síncrono por enquanto, mas ciente do potencial bloqueio.
            # Se o bloqueio for um problema, ObjectiveEditorDialogQt precisaria ser redesenhado
            # para lidar com resposta assíncrona.

            # A chamada a `self._llm_service.generate_response` dentro de
            # `ProjectSpecificationService.refine_specification_with_llm`
            # é síncrona. Se `ILLMService.generate_response` for implementada
            # por um adapter que faz uma chamada de rede bloqueante, isso
            # congelará a UI.
            # Solução: `ProjectSpecificationService.refine_specification_with_llm`
            # deveria ser `async` e o `MainController` o chamaria em uma thread.
            # Mas o `ObjectiveEditorDialogQt` espera uma chamada síncrona para o callback.
            # Isso é um design conflict.
            # Por ora, vou manter como está, mas é um ponto CRÍTICO para revisão de performance.
            refinement_result = self._spec_service.refine_specification_with_llm(current_spec, user_prompt)
            response_handler_callback(refinement_result, None)
        except Exception as e:
            logger.error(f"Erro em _handle_refine_specification_request: {e}", exc_info=True)
            response_handler_callback(None, str(e))

    def _handle_step_status_change(self, sender: Any, **kwargs: Any) -> None:
        step_id = kwargs.get("step_id")
        new_status = kwargs.get("new_status")
        if isinstance(step_id, str) and isinstance(new_status, str):
            logger.info(
                f"MainController: Mudança de status para passo '{step_id}' para '{new_status}'. Sender: {sender}"
            )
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
            logger.warning(f"Dados inválidos para edição de descrição: {kwargs}. Sender: {sender}")
            return

        logger.info(f"MainController: Editando descrição do passo '{step_id}' ('{current_title}')")
        dialog = EditTaskDialogQt(
            title=f"Editar Descrição: {current_title[:30]}...",
            label_text="Nova descrição para o passo:",
            initial_text=current_description,
            parent=self.main_window,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_description = dialog.get_text()
            if new_description is not None and new_description.strip() and new_description != current_description:
                try:
                    # Passar o DTO original do passo ou apenas o título e a nova descrição?
                    # O serviço implementation_plan_service.change_step_description espera (step_id, new_description, original_title)
                    self._plan_service.change_step_description(
                        step_id, new_description, current_title
                    )  # original_title é usado para log
                    self._app_state.add_status_bar_message("Descrição do passo atualizada.", clear_after=2000)
                except Exception as e:
                    logger.error(f"Erro ao salvar nova descrição do passo: {e}", exc_info=True)
                    QMessageBox.critical(self.main_window, "Erro", f"Falha ao salvar descrição: {e}")
            elif new_description == current_description:
                logger.info("Descrição não alterada.")
            else:
                logger.info("Edição de descrição resultou em texto vazio ou foi cancelada.")
        else:
            logger.info("Diálogo de edição de descrição cancelado.")

    def _handle_add_manual_sub_step(self, sender: Any, **kwargs: Any) -> None:
        parent_step_id = kwargs.get("parent_step_id")
        # O sinal em signals.py indica parent_step_id, sub_step_title, sub_step_description
        # Mas PlanDisplayPanelQt envia parent_step_id e parent_step_title.
        # O EditTaskDialogQt pegará title e description.
        parent_step_title_from_signal = kwargs.get("parent_step_title")  # O título do pai, para o diálogo

        if not (isinstance(parent_step_id, str) and isinstance(parent_step_title_from_signal, str)):
            logger.warning(f"Dados inválidos para adicionar sub-passo: {kwargs}. Sender: {sender}")
            return

        logger.info(
            f"MainController: Adicionando sub-passo manual a '{parent_step_id}' ('{parent_step_title_from_signal}')"
        )
        dialog = EditTaskDialogQt(
            title=f"Adicionar Sub-Passo a: {parent_step_title_from_signal[:30]}...",
            label_text="Título do Sub-Passo (primeira linha)\nDescrição (linhas seguintes):",
            initial_text="",
            parent=self.main_window,
        )

        if dialog.exec() == QDialog.DialogCode.Accepted:
            full_text = dialog.get_text()
            if full_text is not None and full_text.strip():
                lines = full_text.strip().split("\n", 1)
                sub_step_title = lines[0].strip()
                sub_step_description = lines[1].strip() if len(lines) > 1 else ""

                if not sub_step_title:
                    sub_step_title = sub_step_description[:50] + ("..." if len(sub_step_description) > 50 else "")
                if not sub_step_title:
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

        if not (
            isinstance(step_id_any, str)
            and step_id_any
            and isinstance(step_title_any, str)  # Título pode ser string vazia se descrição existir
            and isinstance(step_description_any, str)  # Descrição pode ser string vazia se título existir
            and isinstance(project_spec_any, str)
            and project_spec_any
        ):
            logger.error(
                f"Argumentos inválidos para _handle_refine_step_request_sync_wrapper: {kwargs}. Sender: {sender}"
            )
            return

        step_id: str = step_id_any
        step_title: str = step_title_any
        step_description: str = step_description_any
        project_spec: str = project_spec_any

        self._finalize_ui_after_async_task(enable_input=False)  # Desabilitar input do chat
        coro = self._plan_service.refine_implementation_step(step_id, step_title, step_description, project_spec)

        @QtSlot(object)
        def on_finished(r: Any):
            logging.info(r)  # Serviço já loga/atualiza AppState
            self._finalize_ui_after_async_task()

        @QtSlot(Exception)
        def on_error(e: Exception):
            logger.error(f"Erro ao refinar passo: {e}", exc_info=True)
            self._finalize_ui_after_async_task(error=e)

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
            logger.error(
                f"Argumentos inválidos para _handle_execute_step_request_sync_wrapper: {kwargs}. Sender: {sender}"
            )
            return

        step_id: str = step_id_any
        step_title: str = step_title_any
        step_description: str = step_description_any
        project_spec: str = project_spec_any

        self._finalize_ui_after_async_task(enable_input=False)
        coro = self._step_exec_service.request_agent_assistance_for_step(
            step_id, step_title, step_description, project_spec
        )

        @QtSlot(object)
        def on_finished(agent_output: AgentOutput):  # O serviço retorna AgentOutput (ou deveria)
            # A resposta do agente é adicionada ao chat pelo próprio StepExecutionService.
            # Aqui só precisamos reabilitar a UI.
            logger.info(agent_output)
            # self._process_agent_output_for_chat(agent_output) # Removido, StepExecutionService já lida com isso
            self._finalize_ui_after_async_task()

        @QtSlot(Exception)
        def on_error(e: Exception):
            logger.error(f"Erro ao executar passo com agente: {e}", exc_info=True)
            # StepExecutionService também deve adicionar mensagem de erro ao chat.
            self._finalize_ui_after_async_task(error=e)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _handle_command_execution_sync_wrapper(self, sender: Any, **kwargs: Any):
        cmd_details = kwargs.get("cmd_details")
        param_value = kwargs.get("param_value")
        if not isinstance(cmd_details, dict):
            logger.error(f"cmd_details inválido: {cmd_details}")
            return

        logger.info(
            f"MainController: Executando comando: {cmd_details.get('cmd')} com param: {param_value}. Sender: {sender}"
        )

        command_name_for_user = cmd_details.get("description", cmd_details.get("cmd", ["Comando Desconhecido"])[0])
        user_message = f"Por favor, execute o comando: {command_name_for_user}."
        if param_value:
            user_message += f" Use o parâmetro: '{param_value}'."

        self._session_service.add_message_to_active_session(ChatMessage(sender="Você", content=user_message))

        cmd_panel = None
        if self.main_window and self.main_window.ui_manager:
            settings_panel = self.main_window.ui_manager.get_settings_tab_panel()
            if settings_panel and hasattr(settings_panel, "command_runner_panel"):
                cmd_panel = settings_panel.command_runner_panel

        if cmd_panel and hasattr(cmd_panel, "set_execution_state"):
            cmd_panel.set_execution_state(True)
        else:
            logger.warning("Não foi possível encontrar CommandRunnerPanel para atualizar UI de execução.")

        # --- INÍCIO DA SUGESTÃO ---
        self._app_state.agent_is_busy = True
        self._app_state.add_status_bar_message(
            f"Agente processando comando: {command_name_for_user[:30]}...", clear_after=None
        )
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)  # Desabilitar chat input também
        # --- FIM DA SUGESTÃO ---

        coro = self._process_user_chat_async(user_message)  # Reutilizar fluxo de chat

        @QtSlot(object)
        def on_finished(agent_output: AgentOutput):
            self._process_agent_output_for_chat(agent_output)

            # --- INÍCIO DA SUGESTÃO (no on_finished) ---
            self._app_state.agent_is_busy = False
            self._app_state.add_status_bar_message("Comando processado pelo agente.", clear_after=3000)
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)  # Reabilitar chat
            # --- FIM DA SUGESTÃO ---

            # self._finalize_ui_after_async_task() # Removido pois a lógica está mais explícita acima
            if cmd_panel and hasattr(cmd_panel, "set_execution_state"):
                cmd_panel.set_execution_state(False)

        @QtSlot(Exception)
        def on_error(e: Exception):
            logger.error(f"Erro ao executar comando via agente: {e}", exc_info=True)
            self._session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Erro ao executar comando: {e}", is_error=True)
            )

            # --- INÍCIO DA SUGESTÃO (no on_error) ---
            self._app_state.agent_is_busy = False
            self._app_state.add_status_bar_message(f"Erro no comando: {str(e)[:50]}", clear_after=5000)
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)  # Reabilitar chat
            # --- FIM DA SUGESTÃO ---

            # self._finalize_ui_after_async_task(error=e) # Removido pois a lógica está mais explícita acima
            if cmd_panel and hasattr(cmd_panel, "set_execution_state"):
                cmd_panel.set_execution_state(False)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _handle_command_cancel(self, sender: Any, **kwargs: Any) -> None:
        logger.info(f"MainController: Solicitação para cancelar comando. Sender: {sender}, Kwargs: {kwargs}")
        # TODO: Implementar lógica de cancelamento de comando.
        # Isso pode envolver:
        # 1. Notificar o ICommandExecutor (SubprocessCommandExecutor) para matar o processo.
        # 2. Notificar o IAgentService se um agente estiver envolvido em uma tarefa longa de comando.
        # 3. Atualizar a UI (ex: reabilitar botões, mostrar mensagem de cancelamento).
        # Por agora, apenas log e mensagem na status bar.
        self._app_state.add_status_bar_message(
            "Funcionalidade de cancelamento de comando (via UI) pendente.", clear_after=3000
        )
        # Se o comando estava sendo executado por um agente (via _process_user_chat_async),
        # o cancelamento de threads/tasks asyncio é complexo.
        # Se o comando é direto via SubprocessCommandExecutor, este precisa de um método cancel.

    def _handle_save_all_config_and_state(self, sender: Any, **kwargs: Any) -> None:
        from_quit = kwargs.get("from_quit", False)
        logger.info(f"MainController: Solicitação para salvar config/estado (from_quit={from_quit}). Sender: {sender}")
        if not self.main_window or not self.main_window.ui_manager:
            if not from_quit:
                logger.error("UI não pronta para salvar.")
                self._app_state.add_status_bar_message("Erro: UI não pronta.", clear_after=3000)
            return

        llm_configs_from_ui: Optional[Tuple[str, LLMProviderConfig]] = None
        settings_panel = self.main_window.ui_manager.get_settings_tab_panel()
        if settings_panel and hasattr(settings_panel, "get_llm_configurations_from_ui"):
            llm_configs_from_ui = settings_panel.get_llm_configurations_from_ui()

        if not llm_configs_from_ui and not from_quit:
            logger.warning("Não foi possível obter configs LLM da UI (ou nenhuma alteração).")
            # Não é necessariamente um erro se o usuário não mexeu nas configs LLM.

        current_app_config = self._app_state.application_config
        if not current_app_config:  # Deveria ser carregado ou criado no init
            logger.warning("ApplicationConfig não encontrado no AppState. Criando um default para salvar.")
            current_app_config = ApplicationConfig()

        config_update_dict = {}
        if llm_configs_from_ui:
            selected_provider_name, provider_config_dto = llm_configs_from_ui
            updated_llm_configs = current_app_config.llm_provider_configs.copy()
            updated_llm_configs[selected_provider_name] = provider_config_dto
            config_update_dict["active_llm_provider_name"] = selected_provider_name
            config_update_dict["llm_provider_configs"] = updated_llm_configs

        if self._app_state.current_session_id is not None:
            config_update_dict["last_active_session_id"] = self._app_state.current_session_id

        if config_update_dict:  # Se houve alguma alteração para fazer
            current_app_config = current_app_config.copy(deep=True, update=config_update_dict)  # Pydantic V1

        try:
            self._config_service.save_app_config(current_app_config)
        except Exception as e:
            logger.error(f"Erro ao salvar AppConfig: {e}", exc_info=True)
            if not from_quit:
                self._app_state.add_status_bar_message(f"Erro ao salvar configs: {e}", clear_after=3000)
            return  # Não continuar se salvar config falhou

        if self._app_state.active_chat_session:
            try:
                self._session_service.save_active_session()
            except Exception as e:
                logger.error(f"Erro ao salvar sessão: {e}", exc_info=True)
                if not from_quit:
                    self._app_state.add_status_bar_message(f"Erro ao salvar sessão: {e}", clear_after=3000)
                return

        if not from_quit:
            self._app_state.add_status_bar_message("Estado e configs salvos!", clear_after=3000)

    def _finalize_ui_after_async_task(self, error: Optional[Exception] = None, enable_input: bool = True) -> None:
        """Chamado pelos slots on_finished/on_error dos CoroutineWorkers para reabilitar a UI."""
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(enable_input)

        if error:
            logger.debug(f"Async task finalizada com erro (relatado ao _finalize_ui_after_async_task): {error}")
        # Adicionar outras reabilitações de UI se necessário, e.g., para CommandRunnerPanel

    def _process_agent_output_for_chat(self, agent_output: AgentOutput):
        payload = agent_output.response_payload
        if isinstance(payload, Exception):
            self._session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Ocorreu um erro: {payload}", is_error=True)
            )
        elif isinstance(payload, str):
            self._session_service.add_message_to_active_session(ChatMessage(sender="Assistente", content=payload))
        elif isinstance(payload, dict):
            try:
                # Se for um plano ou passo, formatar de forma mais legível
                if "implementation_steps" in payload and "project_specification" in payload:
                    # É um DevelopmentPlan
                    plan = DevelopmentPlan.validate(payload)
                    content_str = "Plano de Desenvolvimento Atualizado:\n"
                    content_str += f"Especificação: {plan.project_specification[:100]}...\n"
                    content_str += f"{len(plan.implementation_steps)} passo(s) principais."
                elif "refined_step_data" in payload and isinstance(
                    payload["refined_step_data"], dict
                ):  # LangGraphAdapter pode retornar isso
                    step_dict = payload["refined_step_data"]
                    step = ImplementationStep.validate(step_dict)
                    content_str = f"Passo Refinado (ID: {step.id}):\n"
                    content_str += f"Título: {step.title}\n"
                    content_str += f"Descrição: {step.description[:100]}..."
                elif "id" in payload and "title" in payload and "description" in payload:  # É um ImplementationStep
                    step = ImplementationStep.validate(payload)
                    content_str = f"Passo Refinado (ID: {step.id}):\n"
                    content_str += f"Título: {step.title}\n"
                    content_str += f"Descrição: {step.description[:100]}..."
                else:
                    content_str = json.dumps(payload, indent=2, ensure_ascii=False)
                    content_str = f"```json\n{content_str}\n```"

                self._session_service.add_message_to_active_session(
                    ChatMessage(sender="Assistente", content=content_str)
                )
            except Exception as e_parse:  # Inclui ValidationError
                logger.error(f"Erro ao formatar/validar payload de dicionário do agente: {e_parse}", exc_info=True)
                content_str_fallback = json.dumps(
                    payload, indent=2, ensure_ascii=False, default=str
                )  # default=str para tipos não serializáveis
                self._session_service.add_message_to_active_session(
                    ChatMessage(
                        sender="Assistente",
                        content=f"Resposta estruturada (JSON):\n```json\n{content_str_fallback}\n```",
                    )
                )
        else:
            self._session_service.add_message_to_active_session(
                ChatMessage(
                    sender="Assistente", content=f"Resposta de tipo inesperado: {type(payload)}\n{str(payload)[:200]}"
                )
            )

    def on_application_quit(self) -> None:
        if self._is_shutting_down:
            return
        self._is_shutting_down = True
        logger.info("MainController: Aplicação está fechando. Salvando estado...")
        try:
            self._handle_save_all_config_and_state(self, from_quit=True)
            logger.info("Processo de salvamento ao sair (on_application_quit) concluído.")
        except Exception as e_outer:
            logger.error(f"Erro geral durante on_application_quit: {e_outer}", exc_info=True)

    def _handle_context_item_removal(self, sender: Any, **kwargs: Any):
        path_to_remove_any = kwargs.get("path_to_remove")
        if not isinstance(path_to_remove_any, Path):
            logger.warning(
                f"MainController: _handle_context_item_removal com path inválido: {path_to_remove_any}. Sender: {sender}"
            )
            return

        path_to_remove: Path = path_to_remove_any
        logger.info(f"MainController: Remoção de contexto solicitada para: {path_to_remove}")

        active_session = self._app_state.active_chat_session
        if active_session and active_session.context_file_paths:
            current_context = list(active_session.context_file_paths)
            resolved_path_to_remove = path_to_remove.resolve()

            # Comparar caminhos resolvidos
            new_context = [p for p in current_context if p.resolve() != resolved_path_to_remove]

            if len(new_context) < len(current_context):
                self._session_service.update_active_session_context_files(new_context)
                self._app_state.add_status_bar_message(
                    f"'{path_to_remove.name}' removido do contexto.", clear_after=2000
                )
            else:
                logger.info(
                    f"Caminho {path_to_remove} não encontrado no contexto para remoção (verificando paths resolvidos)."
                )

    def _handle_context_selection_or_cwd_changed(self, sender: Any, **kwargs: Any):
        selected_paths_any = kwargs.get("selected_paths")  # Pode ser None
        new_cwd_any = kwargs.get("new_cwd")  # Pode ser None

        cwd_changed = False
        if new_cwd_any and isinstance(new_cwd_any, Path):
            logger.info(f"MainController: CWD changed via FileExplorer: {new_cwd_any}. Sender: {sender}")
            self._session_service.update_active_session_cwd(new_cwd_any)
            cwd_changed = True

        context_files_changed = False
        if selected_paths_any is not None and isinstance(selected_paths_any, list):
            # Garantir que são Paths e resolvidos
            selected_paths: List[Path] = [Path(p).resolve() for p in selected_paths_any if isinstance(p, (str, Path))]

            # Comparar com o contexto atual no AppState para evitar atualizações desnecessárias
            current_context_in_appstate_resolved = []
            if self._app_state.active_chat_session and self._app_state.active_chat_session.context_file_paths:
                current_context_in_appstate_resolved = [
                    p.resolve() for p in self._app_state.active_chat_session.context_file_paths
                ]

            if set(selected_paths) != set(current_context_in_appstate_resolved):
                logger.info(f"MainController: Context selection changed: {len(selected_paths)} items.")
                self._session_service.update_active_session_context_files(selected_paths)
                context_files_changed = True
            else:
                logger.debug("Context selection não resultou em mudança no AppState (paths já eram os mesmos).")

        if not cwd_changed and not context_files_changed and new_cwd_any is None and selected_paths_any is None:
            logger.warning(
                "MainController: ui_context_selection_changed emitido sem payload útil ou sem causar alteração."
            )

    def _handle_open_objective_editor(self, sender: Any, **kwargs: Any) -> None:
        current_spec_any = kwargs.get("current_specification")
        current_spec: str = ""
        if isinstance(current_spec_any, str):
            current_spec = current_spec_any
        elif current_spec_any is not None:
            logger.warning(
                f"Payload 'current_specification' inesperado para _handle_open_objective_editor: {type(current_spec_any)}. Sender: {sender}"
            )

        logger.debug(f"MainController: Abrindo ObjectiveEditorDialogQt com spec: '{current_spec[:50]}...'")
        if not self.main_window:
            logger.error("MainWindow não está disponível para ser pai do ObjectiveEditorDialogQt.")
            return
        if not self._spec_service:
            logger.error("ProjectSpecificationService não está disponível no MainController.")
            QMessageBox.critical(self.main_window, "Erro Interno", "Serviço de especificação não configurado.")
            return

        dialog = ObjectiveEditorDialogQt(
            project_spec_service=self._spec_service,
            current_specification_text=current_spec,
            parent=self.main_window,
        )
        dialog.exec()
        logger.debug("MainController: ObjectiveEditorDialogQt fechado.")
