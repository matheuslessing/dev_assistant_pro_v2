# dev_assistant_pro/app_logic/main_controller.py
import asyncio
import json  # Adicionado json
import logging
import sys
from datetime import datetime  # Adicionado datetime
from pathlib import Path
from typing import Any, List, Optional  # Adicionado Dict, List

from PyQt6.QtCore import (
    QObject,
    QThread,
    pyqtSlot,  # Para rodar async em thread
)
from PyQt6.QtCore import pyqtSignal as QtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox

# from PySide6.QtWidgets import QApplication, QMessageBox
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import (
    AgentInput,
    AgentOutput,
    ChatMessage,
)
from dev_assistant_pro.core.domain.ports import IAgentService
from dev_assistant_pro.core.use_cases.implementation_plan_service import ImplementationPlanService
from dev_assistant_pro.core.use_cases.manage_application_configuration_service import (
    ManageApplicationConfigurationService,
)
from dev_assistant_pro.core.use_cases.manage_chat_session_service import ManageChatSessionService
from dev_assistant_pro.core.use_cases.project_specification_service import ProjectSpecificationService
from dev_assistant_pro.core.use_cases.step_execution_service import StepExecutionService
from dev_assistant_pro.ui.dialogs.welcome_dialog_qt import WelcomeDialogQt
from dev_assistant_pro.ui.main_window import MainWindow

from . import signals as app_signals

logger = logging.getLogger("DevAssistantApp.AppLogic")


class CoroutineWorker(QObject):
    finished = QtSignal(object)  # Sinal para emitir o resultado da corrotina
    error = QtSignal(Exception)  # Sinal para emitir exceções

    def __init__(self, coro, parent=None):
        super().__init__(parent)
        self.coro = coro

    @pyqtSlot()
    def run(self):
        try:
            # Criar um novo loop de eventos para esta thread se não houver um
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(self.coro)
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(e)
        finally:
            loop.close()


class MainController:
    # ... (__init__ como antes) ...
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
    ):
        self._qt_app = qt_application
        self._app_state = app_state
        self._config_service = config_service
        self._session_service = session_service
        self._spec_service = spec_service
        self._plan_service = plan_service
        self._step_exec_service = step_exec_service
        self._agent_service = agent_service
        self._active_threads: List[QThread] = []
        self.main_window: Optional[MainWindow] = None
        self._is_shutting_down = False
        logger.debug("MainController inicializado.")

    def _load_initial_app_state(self):
        logger.info("Carregando estado inicial da aplicação...")
        try:
            app_config = self._config_service.load_and_apply_app_config()
            logger.info(
                f"Configurações da aplicação carregadas. Provedor LLM ativo: {app_config.active_llm_provider_name}"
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
            logger.info("Usuário escolheu sair na Welcome Screen. Encerrando.")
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
            except Exception as e_create:
                QMessageBox.critical(None, "Erro ao Criar Sessão", f"Não foi possível criar a nova sessão:\n{e_create}")
                self._qt_app.quit()
                return
        elif user_action == "open_session":
            session_id_to_open = details.get("session_id")
            if isinstance(session_id_to_open, int):
                if self._session_service.load_session_as_active(session_id_to_open):
                    session_loaded_or_created = True
                else:
                    QMessageBox.critical(
                        None, "Erro ao Abrir Sessão", f"Não foi possível carregar a sessão ID {session_id_to_open}."
                    )
                    self._qt_app.quit()
                    return
            else:
                QMessageBox.critical(None, "Erro Interno", "ID da sessão inválido para abertura.")
                self._qt_app.quit()
                return

        if (
            not session_loaded_or_created
            or not self._app_state.active_chat_session
            or self._app_state.current_session_id is None
        ):
            logger.critical("Fluxo da aplicação chegou à MainWindow sem uma sessão ativa no AppState!")
            QMessageBox.critical(None, "Erro Crítico", "Falha ao definir a sessão ativa da aplicação.")
            self._qt_app.quit()
            return

        logger.info(
            f"Sessão ativa ID: {self._app_state.current_session_id}, Nome: {self._app_state.active_chat_session.name}"
        )

        self.main_window = MainWindow(app_state=self._app_state)
        self._connect_ui_signals()
        self._connect_app_state_listeners()

        if (
            self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.get_settings_tab_panel()
        ):  # get_settings_tab_panel() é o SettingsPanelQt
            self.main_window.ui_manager.get_settings_tab_panel().load_command_runner_config({})

        current_app_config = self._app_state.application_config
        if (
            current_app_config
            and self._app_state.current_session_id is not None
            and current_app_config.last_active_session_id != self._app_state.current_session_id
        ):
            updated_config = current_app_config.copy(
                update={"last_active_session_id": self._app_state.current_session_id}
            )
            try:
                self._config_service.save_app_config(updated_config)
            except Exception as e_save_cfg:
                logger.error(f"Não foi possível salvar last_active_session_id: {e_save_cfg}")

        self.main_window.show()
        self.main_window.update_title()

    def _connect_ui_signals(self):
        if not self.main_window:
            return
        logger.debug("Conectando sinais Blinker da UI ao MainController...")
        app_signals.ui_context_selection_changed.connect(
            self._handle_context_selection_or_cwd_changed
        )  # Renomear handler
        app_signals.user_chat_submitted.connect(
            self._handle_user_chat_submission_sync_wrapper
        )  # Mudar para wrapper síncrono
        app_signals.save_spec_and_generate_plan_requested.connect(self._handle_save_spec_and_generate_plan_sync_wrapper)
        app_signals.refine_specification_with_agent_requested.connect(
            self._handle_refine_specification_request
        )  # Nome do handler corrigido
        app_signals.refine_step_with_agent_requested.connect(
            self._handle_refine_step_request_sync_wrapper
        )  # Nome do handler corrigido
        app_signals.execute_step_with_agent_requested.connect(self._handle_execute_step_request_sync_wrapper)
        app_signals.context_item_removal_requested.connect(self._handle_context_item_removal)  # Novo handler
        self._qt_app.aboutToQuit.connect(self.on_application_quit)

    def _connect_app_state_listeners(self):
        if not self.main_window:
            return
        logger.debug("Conectando listeners do AppState à MainWindow...")
        self._app_state.add_active_chat_session_listener(self.main_window.on_active_session_changed)
        self._app_state.add_application_config_listener(self.main_window.on_application_config_changed)
        self._app_state.add_agent_is_busy_listener(self.main_window.on_agent_busy_status_changed)
        self._app_state.add_status_bar_message_listener(self.main_window.on_status_bar_message_update)  # Corrigido
        self._app_state.add_console_message_added_listener(self.main_window.on_console_message_added)

    def _handle_user_chat_submission_sync_wrapper(self, sender: Any, **kwargs: Any):
        user_message_any = kwargs.get("user_message")
        if not isinstance(user_message_any, str) or not user_message_any.strip():
            logger.warning(
                f"MainController: _handle_user_chat_submission_sync_wrapper recebeu mensagem vazia ou tipo inválido.{sender}"
            )
            return

        user_message: str = user_message_any
        logger.info(f"MainController (SyncWrapper): User chat submitted: '{user_message[:50]}...'")

        # Adicionar mensagem do usuário à UI imediatamente (via serviço)
        self._session_service.add_message_to_active_session(ChatMessage(sender="Você", content=user_message))

        # Desabilitar input do chat na UI
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)

        # Preparar a corrotina
        coro = self._process_user_chat_async(user_message)

        # Definir slots para os resultados da corrotina
        @pyqtSlot(object)
        def on_chat_processing_finished(agent_output: AgentOutput):
            logger.debug("Processamento do chat (async) finalizado.")
            self._process_agent_output_for_chat(agent_output)
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        @pyqtSlot(Exception)
        def on_chat_processing_error(e: Exception):
            logger.error(f"Erro no processamento assíncrono do chat: {e}", exc_info=True)
            self._session_service.add_message_to_active_session(
                ChatMessage(
                    sender="Assistente", content=f"Desculpe, ocorreu um erro no processamento: {e}", is_error=True
                )
            )
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        self._run_coroutine_in_thread(coro, on_chat_processing_finished, on_chat_processing_error)

    async def _process_user_chat_async(self, user_message: str) -> AgentOutput:  # Lógica async original
        """Lógica assíncrona real para processar o chat."""
        agent_input = AgentInput(user_message=user_message, intent="general_chat")
        try:
            agent_output = await self._agent_service.invoke_agent(agent_input)
            return agent_output
        except Exception as e:
            logger.error(f"Exceção em _process_user_chat_async: {e}", exc_info=True)
            # Retornar um AgentOutput com a exceção para ser tratado pelo slot de erro
            return AgentOutput(response_payload=e)

    def _handle_save_spec_and_generate_plan_sync_wrapper(self, sender: Any, **kwargs: Any):
        specification_text_any = kwargs.get("specification_text")
        if not isinstance(specification_text_any, str) or not specification_text_any.strip():
            return
        specification_text: str = specification_text_any

        self._session_service.add_message_to_active_session(
            ChatMessage(sender="Você", content=f"Gerando plano para especificação: {specification_text[:60]}...")
        )
        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)

        coro = self._plan_service.generate_implementation_plan(specification_text)  # Este método já é async

        @pyqtSlot(object)  # O resultado de generate_implementation_plan é None
        def on_finished(result: Any):  # result será None
            logger.info(f"Geração de plano (async) concluída. {sender} {result}")
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        @pyqtSlot(Exception)
        def on_error(e: Exception):
            logger.error(f"Erro na geração de plano (async): {e}", exc_info=True)
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)
            # A mensagem de erro já deve ter sido adicionada ao chat pelo serviço

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _handle_refine_specification_request(self, sender: Any, **kwargs: Any):  # Nome do handler corrigido
        current_spec_any = kwargs.get("current_spec")
        user_prompt_any = kwargs.get("user_prompt")
        response_handler_callback = kwargs.get("response_handler_callback")

        if (
            not isinstance(current_spec_any, str)
            or not isinstance(user_prompt_any, str)
            or not callable(response_handler_callback)
        ):
            logger.error("Argumentos inválidos para _handle_refine_specification_request")
            if callable(response_handler_callback):
                response_handler_callback(None, "Erro interno: dados inválidos para refinamento." + sender)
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

    def on_application_quit(self):
        if self._is_shutting_down:
            return
        self._is_shutting_down = True
        logger.info("MainController: Aplicação está fechando. Salvando estado...")
        try:
            if self._app_state.active_chat_session:
                self._session_service.save_active_session()
            current_app_config = self._app_state.application_config
            if current_app_config:
                if (
                    self._app_state.current_session_id is not None
                    and current_app_config.last_active_session_id != self._app_state.current_session_id
                ):
                    updated_config = current_app_config.model_copy(
                        update={"last_active_session_id": self._app_state.current_session_id}
                    )
                    self._config_service.save_app_config(updated_config)
                elif (
                    self._app_state.current_session_id is None and current_app_config.last_active_session_id is not None
                ):
                    # Se não há sessão ativa mas havia uma salva, manter a salva
                    self._config_service.save_app_config(current_app_config)
                elif self._app_state.current_session_id is not None:  # Salvar mesmo se for igual, para outras configs
                    self._config_service.save_app_config(current_app_config)

            logger.info("Estado salvo com sucesso.")
        except Exception as e:
            logger.error(f"Erro ao salvar estado ao sair: {e}", exc_info=True)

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

    def _handle_refine_step_request_sync_wrapper(self, sender: Any, **kwargs: Any):
        step_id_any = kwargs.get("step_id")
        step_title_any = kwargs.get("step_title")
        step_description_any = kwargs.get("step_description")
        project_spec_any = kwargs.get("project_spec")

        if not (
            isinstance(step_id_any, str)
            and step_id_any
            and isinstance(step_title_any, str)  # Título pode ser vazio, mas deve ser str
            and isinstance(step_description_any, str)  # Descrição pode ser vazia
            and isinstance(project_spec_any, str)
            and project_spec_any
        ):
            logger.error(f"Argumentos inválidos para _handle_refine_step_request: {kwargs}" + sender)
            return

        step_id: str = step_id_any
        step_title: str = step_title_any
        step_description: str = step_description_any
        project_spec: str = project_spec_any
        logger.info(f"MainController: Refine step request: ID='{step_id}', Title='{step_title[:30]}...'")

        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)

        coro = self._plan_service.refine_implementation_step(step_id, step_title, step_description, project_spec)

        @pyqtSlot(object)
        def on_finished(result: Any):
            logger.info(f"MainController: Refine step request: {result}")
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        @pyqtSlot(Exception)
        def on_error(e: Exception):
            logger.error(f"MainController: Refine step request: {e}")
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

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
            logger.error(f"Argumentos inválidos para _handle_execute_step_request: {kwargs}" + sender)
            return

        step_id: str = step_id_any
        step_title: str = step_title_any
        step_description: str = step_description_any
        project_spec: str = project_spec_any
        logger.info(f"MainController: Execute step request: ID='{step_id}', Title='{step_title[:30]}...'")

        if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
            self.main_window.ui_manager.chat_panel.set_input_enabled(False)

        coro = self._step_exec_service.request_agent_assistance_for_step(
            step_id, step_title, step_description, project_spec
        )

        @pyqtSlot(object)
        def on_finished(result: Any):
            logger.error(f"MainController: Execute step request: {result}")
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        @pyqtSlot(Exception)
        def on_error(e: Exception):
            logger.error(f"MainController: Execute step request: {e}")
            if self.main_window and self.main_window.ui_manager and self.main_window.ui_manager.chat_panel:
                self.main_window.ui_manager.chat_panel.set_input_enabled(True)

        self._run_coroutine_in_thread(coro, on_finished, on_error)

    def _run_coroutine_in_thread(self, coro, on_finished_slot, on_error_slot):
        thread = QThread()
        worker = CoroutineWorker(coro)
        worker.moveToThread(thread)

        worker.finished.connect(on_finished_slot)
        worker.error.connect(on_error_slot)

        thread.started.connect(worker.run)

        # Função para limpar a thread da lista quando ela terminar
        def cleanup_thread():
            logger.debug(f"Thread {thread} finalizada, removendo da lista de ativas.")
            if thread in self._active_threads:
                self._active_threads.remove(thread)
            worker.deleteLater()
            thread.deleteLater()

        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.finished.connect(cleanup_thread)  # Usar o slot de limpeza

        self._active_threads.append(thread)  # Adicionar à lista para manter referência
        thread.start()
