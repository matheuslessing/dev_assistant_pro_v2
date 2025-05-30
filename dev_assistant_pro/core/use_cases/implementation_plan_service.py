# dev_assistant_pro/core/use_cases/implementation_plan_service.py
import logging
import uuid  # Para gerar IDs de sub-passos manuais
from typing import List, Optional

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import (
    ChatMessage,
    DevelopmentPlan,  # Adicionar ChatMessage
    ImplementationStep,
)

# Importar interfaces e DTOs
from dev_assistant_pro.core.domain.ports import AgentInput, AgentOutput, IAgentService

from .manage_chat_session_service import ManageChatSessionService  # Para adicionar mensagens ao chat

logger = logging.getLogger("DevAssistantApp.CoreUseCases")


class ImplementationPlanService:
    def __init__(
        self, agent_service: IAgentService, app_state: AppState, chat_session_service: ManageChatSessionService
    ):  # Para logar no chat da UI
        self._agent_service = agent_service
        self._app_state = app_state
        self._chat_session_service = chat_session_service  # Injetar para adicionar mensagens
        logger.debug("ImplementationPlanService inicializado.")

    async def generate_implementation_plan(self, project_specification: str) -> None:
        """
        Solicita ao agente para gerar um plano de implementação para a especificação dada
        e atualiza o AppState.
        """
        logger.info(f"Solicitando geração de plano para especificação: '{project_specification[:50]}...'")
        if not project_specification.strip():
            self._app_state.add_console_message(
                text="A especificação do projeto não pode estar vazia.", tag="stderr"
            )  # CORRIGIDO
            return

        # Atualizar a especificação no plano atual do AppState (ou criar um novo plano)
        current_plan = (
            self._app_state.active_chat_session.development_plan if self._app_state.active_chat_session else None
        )
        if current_plan:
            updated_plan = current_plan.copy(
                update={
                    "project_specification": project_specification,
                    "implementation_steps": [],  # Limpar passos antigos ao gerar novo plano para nova spec
                }
            )
        else:
            updated_plan = DevelopmentPlan(project_specification=project_specification, implementation_steps=[])

        # Atualizar o AppState ANTES de chamar o agente para que a UI reflita a nova especificação
        if self._app_state.active_chat_session:
            self._chat_session_service.update_active_session_development_plan(updated_plan)
        else:
            # Se não houver sessão ativa, não podemos prosseguir com a geração do plano que depende dela.
            # Isso deve ser tratado pela lógica da UI/Controlador.
            logger.error("Nenhuma sessão ativa para gerar plano de implementação.")
            self._app_state.add_console_message("Erro: Nenhuma sessão de projeto ativa para gerar o plano.", "stderr")
            return

        user_message_for_agent = (
            f"Com base na seguinte Especificação Detalhada do Projeto, por favor, gere um plano de implementação sequencial, passo a passo. "
            f"Cada passo deve ter 'id', 'title', 'description', e 'status' (inicialmente 'pendente'). Você pode aninhar 'sub_steps'.\n"
            f'ESPECIFICAÇÃO DO PROJETO:\n"""\n{project_specification}\n"""\n'
            f"Responda APENAS com o objeto JSON contendo 'implementation_steps' e 'project_specification'."
        )

        agent_input_dto = AgentInput(
            user_message=user_message_for_agent,
            intent="generate_implementation_plan",
            intent_details={"project_specification": project_specification},  # Passar a spec para o agente
        )

        self._app_state.add_status_bar_message("Agente gerando plano de implementação...", clear_after=None)
        self._app_state.agent_is_busy = True
        exception_occurred: Optional[Exception] = None

        try:
            agent_output_dto: AgentOutput = await self._agent_service.invoke_agent(agent_input_dto)

            if isinstance(agent_output_dto.response_payload, Exception):
                raise agent_output_dto.response_payload  # Relançar a exceção do agente

            if isinstance(agent_output_dto.response_payload, dict):
                # Esperamos um dict que possa ser validado como DevelopmentPlan
                try:
                    plan_from_agent = DevelopmentPlan.validate(agent_output_dto.response_payload)
                    # Atualizar o plano no AppState (o ManageChatSessionService faz isso)
                    self._chat_session_service.update_active_session_development_plan(plan_from_agent)
                    self._app_state.add_console_message(
                        f"Plano de implementação gerado para '{plan_from_agent.project_specification[:50]}...'.", "info"
                    )
                    self._chat_session_service.add_message_to_active_session(
                        ChatMessage(
                            sender="Assistente",
                            content=f"Plano de implementação gerado para '{plan_from_agent.project_specification[:50]}...'. Veja o painel 'Plano Projeto'.",
                        )
                    )
                except Exception as e_val:  # Inclui Pydantic ValidationError
                    logger.error(f"Erro ao validar ou processar plano do agente: {e_val}", exc_info=True)
                    self._app_state.add_console_message(
                        f"Erro: Agente retornou plano em formato inesperado: {e_val}", "stderr"
                    )
                    self._chat_session_service.add_message_to_active_session(
                        ChatMessage(
                            sender="Assistente",
                            content=f"Erro ao processar o plano retornado pelo agente: {e_val}",
                            is_error=True,
                        )
                    )
            else:  # Resposta inesperada (não dict)
                logger.error(
                    f"Resposta inesperada do agente para geração de plano: {type(agent_output_dto.response_payload)}"
                )
                self._app_state.add_console_message(
                    "Erro: Agente retornou resposta em formato inesperado para o plano.", "stderr"
                )
                self._chat_session_service.add_message_to_active_session(
                    ChatMessage(
                        sender="Assistente",
                        content="Ocorreu um erro ao gerar o plano: formato de resposta inesperado.",
                        is_error=True,
                    )
                )

        except Exception as e:
            exception_occurred = exception_occurred
            logger.error(f"Erro ao gerar plano de implementação: {e}", exc_info=True)
            self._app_state.add_status_bar_message(f"Erro ao gerar plano: {str(e)[:50]}", clear_after=3000)
            self._chat_session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Ocorreu um erro ao gerar o plano: {e}", is_error=True)
            )
        finally:
            self._app_state.agent_is_busy = False
            if not isinstance(exception_occurred, Exception):  # type: ignore
                self._app_state.add_status_bar_message("Pronto.", clear_after=0)

    def _find_step_recursive(self, steps_list: List[ImplementationStep], step_id: str) -> Optional[ImplementationStep]:
        """Busca recursivamente um passo pelo ID em uma lista de DTOs ImplementationStep."""
        for step in steps_list:
            if step.id == step_id:
                return step
            if step.sub_steps:
                found = self._find_step_recursive(step.sub_steps, step_id)
                if found:
                    return found
        return None

    def _replace_step_recursive(
        self, steps_list: List[ImplementationStep], updated_step_dto: ImplementationStep
    ) -> bool:
        """Substitui recursivamente um passo na lista (ou sub-lista) pelo updated_step_dto com o mesmo ID."""
        for i, step in enumerate(steps_list):
            if step.id == updated_step_dto.id:
                steps_list[i] = updated_step_dto  # Substitui o DTO na lista
                return True
            if step.sub_steps and self._replace_step_recursive(step.sub_steps, updated_step_dto):
                return True
        return False

    def change_step_status(self, step_id: str, new_status: str) -> None:
        logger.info(f"Alterando status do passo '{step_id}' para '{new_status}'")
        active_session = self._app_state.active_chat_session
        if not active_session or not active_session.development_plan:
            self._app_state.add_console_message(
                f"Nenhum plano carregado para mudar status do passo '{step_id}'.", "stderr"
            )
            return

        # Trabalhar em uma cópia profunda do plano para modificar
        plan_copy = active_session.development_plan.copy(deep=True)
        step_to_update = self._find_step_recursive(plan_copy.implementation_steps, step_id)

        if step_to_update:
            try:
                step_to_update.status = new_status  # Pydantic validará o novo status
                self._chat_session_service.update_active_session_development_plan(plan_copy)
                self._app_state.add_console_message(
                    f"Status do passo '{step_to_update.title[:30]}' alterado para '{new_status}'.", "info"
                )
            except ValueError as ve:  # Erro de validação do Pydantic para o status
                logger.error(f"Erro ao alterar status do passo '{step_id}': {ve}")
                self._app_state.add_console_message(
                    f"Erro: Status '{new_status}' inválido para o passo. {ve}", "stderr"
                )
        else:
            self._app_state.add_console_message(
                f"Passo ID '{step_id}' não encontrado para atualização de status.", "stderr"
            )

    def change_step_description(self, step_id: str, new_description: str, original_title: str) -> None:
        logger.info(f"Alterando descrição do passo ID '{step_id}' ('{original_title[:30]}...')")
        active_session = self._app_state.active_chat_session
        if not active_session or not active_session.development_plan:
            return

        plan_copy = active_session.development_plan.copy(deep=True)
        step_to_update = self._find_step_recursive(plan_copy.implementation_steps, step_id)

        if step_to_update:
            step_to_update.description = new_description
            self._chat_session_service.update_active_session_development_plan(plan_copy)
            self._app_state.add_console_message(f"Descrição do passo '{original_title[:30]}' alterada.", "info")
        else:
            self._app_state.add_console_message(f"Passo ID '{step_id}' não encontrado.", "stderr")

    def add_manual_sub_step(self, parent_step_id: str, sub_step_title: str, sub_step_description: str) -> None:
        logger.info(f"Adicionando sub-passo manual a '{parent_step_id}'. Título: '{sub_step_title[:30]}...'")
        active_session = self._app_state.active_chat_session
        if not active_session or not active_session.development_plan:
            self._app_state.add_console_message("Nenhum plano ativo para adicionar sub-passo.", "stderr")
            return

        plan_copy = active_session.development_plan.copy(deep=True)
        parent_step = self._find_step_recursive(plan_copy.implementation_steps, parent_step_id)

        if parent_step:
            new_sub_step_id = f"{parent_step_id}_sub{len(parent_step.sub_steps) + 1}_{uuid.uuid4().hex[:4]}"
            new_sub_step_dto = ImplementationStep(
                id=new_sub_step_id, title=sub_step_title, description=sub_step_description, status="pendente"
            )
            parent_step.sub_steps.append(new_sub_step_dto)
            self._chat_session_service.update_active_session_development_plan(plan_copy)
            self._app_state.add_console_message(
                f"Sub-passo '{new_sub_step_dto.title[:30]}' adicionado a '{parent_step.title[:30]}'.", "info"
            )
        else:
            self._app_state.add_console_message(f"Passo pai ID '{parent_step_id}' não encontrado.", "stderr")

    async def refine_implementation_step(
        self, step_id: str, step_title: str, step_description: str, project_specification: str
    ) -> None:
        logger.info(f"Solicitando refinamento para passo ID: {step_id} ('{step_title[:30]}...')")

        # O agente espera os detalhes do passo como um dict ou DTO.
        # Vamos construir o DTO ImplementationStep para current_step_details.
        # Precisamos do status atual do passo.
        active_session = self._app_state.active_chat_session
        current_step_dto_for_agent: Optional[ImplementationStep] = None
        if active_session and active_session.development_plan:
            found_step = self._find_step_recursive(active_session.development_plan.implementation_steps, step_id)
            if found_step:
                # Criar uma cópia para passar ao agente, não a referência direta do AppState
                current_step_dto_for_agent = found_step.copy()

        if not current_step_dto_for_agent:
            # Se não encontrou o passo para pegar o status, criar um com status default
            current_step_dto_for_agent = ImplementationStep(
                id=step_id, title=step_title, description=step_description, status="pendente"
            )
            logger.warning(
                f"Não foi possível encontrar o passo {step_id} no plano atual para pegar o status. Usando 'pendente'."
            )

        user_message_for_agent = (
            f"Por favor, refine e detalhe o seguinte passo de implementação. Você pode adicionar sub-passos ou expandir a descrição.\n"
            f'Passo Atual (ID: {step_id}, Título: "{step_title}", Descrição: "{step_description}")\n'
            f'Contexto Geral (Especificação do Projeto):\n"""\n{project_specification}\n"""\n'
            f"Retorne o passo refinado (ID original '{step_id}', título, nova descrição, status original, quaisquer 'sub_steps') "
            f"em JSON com chave 'refined_step_data'."
        )

        agent_input_dto = AgentInput(
            user_message=user_message_for_agent,
            intent="refine_implementation_step",
            intent_details={
                "project_specification": project_specification,
                "current_step_details": current_step_dto_for_agent.model_dump(),  # Passar como dict
            },
        )

        self._app_state.add_status_bar_message(f"Agente refinando passo: {step_title[:30]}...", clear_after=None)
        self._app_state.agent_is_busy = True
        self._chat_session_service.add_message_to_active_session(
            ChatMessage(sender="Você", content=f"Solicitando refinamento para o passo: {step_title[:60]}...")
        )
        exception_occurred: Optional[Exception] = None

        try:
            agent_output_dto: AgentOutput = await self._agent_service.invoke_agent(agent_input_dto)

            if isinstance(agent_output_dto.response_payload, Exception):
                raise agent_output_dto.response_payload

            if isinstance(agent_output_dto.response_payload, dict):
                try:
                    # O payload esperado é {"refined_step_data": {...step_details...}}
                    # ou diretamente o passo, como fallback se o agente não usar o wrapper.

                    step_data_to_validate: Optional[dict] = None

                    if "refined_step_data" in agent_output_dto.response_payload and isinstance(
                        agent_output_dto.response_payload["refined_step_data"], dict
                    ):
                        step_data_to_validate = agent_output_dto.response_payload["refined_step_data"]
                        logger.debug("Dados do passo extraídos de 'refined_step_data' para validação.")
                    elif "id" in agent_output_dto.response_payload and "title" in agent_output_dto.response_payload:
                        # Fallback: Se o agente retornou o passo diretamente, sem o wrapper.
                        # Isso é menos ideal, mas pode acontecer.
                        step_data_to_validate = agent_output_dto.response_payload
                        logger.warning(
                            "Agente retornou dados do passo diretamente, sem o wrapper 'refined_step_data'. Tentando validar."
                        )
                    else:
                        # Se não encontrar 'refined_step_data' nem as chaves de um passo diretamente
                        raise ValueError(
                            "Resposta do agente para refinamento de passo não contém 'refined_step_data' ou dados de passo reconhecíveis."
                        )

                    # Agora, antes de validar, vamos aplicar o mapeamento de chaves.
                    # A função _map_llm_step_keys_to_dto_keys já está no LangGraphAgentAdapter,
                    # mas o serviço também pode precisar dela se o adapter não normalizar tudo.
                    # Por simplicidade aqui, vamos assumir que o adapter DEVERIA normalizar.
                    # Se o adapter não normalizar o conteúdo de refined_step_data,
                    # precisaríamos dessa lógica de mapeamento aqui também, ou garantir que
                    # o adapter a aplique no conteúdo de refined_step_data.

                    # Para o erro atual, o problema é a validação do objeto errado.
                    # Vamos focar nisso primeiro. A normalização de chaves será o próximo passo se necessário.

                    # O próximo passo será garantir que o 'step_data_to_validate'
                    # tenha as chaves corretas (id, title, etc.)
                    # O LangGraphAgentAdapter._parse_graph_final_output deveria ter usado
                    # _map_llm_step_keys_to_dto_keys no conteúdo de refined_step_data.
                    # Vamos assumir por enquanto que isso deveria ter acontecido.

                    if not step_data_to_validate:  # Checagem extra
                        raise ValueError(
                            "Não foi possível extrair dados válidos do passo para refinamento da resposta do agente."
                        )

                    refined_step_dto = ImplementationStep.validate(step_data_to_validate)

                    # Atualizar o plano no AppState
                    active_session = self._app_state.active_chat_session
                    if active_session and active_session.development_plan:
                        plan_copy = active_session.development_plan.copy(deep=True)
                        if self._replace_step_recursive(plan_copy.implementation_steps, refined_step_dto):
                            self._chat_session_service.update_active_session_development_plan(plan_copy)
                            self._app_state.add_console_message(
                                f"Passo '{refined_step_dto.title[:30]}' foi refinado.", "info"
                            )
                            self._chat_session_service.add_message_to_active_session(
                                ChatMessage(
                                    sender="Assistente",
                                    content=f"Passo '{refined_step_dto.title[:30]}' foi refinado. Veja o painel 'Plano Projeto'.",
                                )
                            )
                        else:
                            logger.error(
                                f"Não foi possível encontrar/substituir o passo ID '{step_id}' no plano após refinamento."
                            )
                            self._app_state.add_console_message(
                                f"Erro ao aplicar refinamento do passo '{step_id}'.", "stderr"
                            )  # MODIFICADO: Era add_console_message_obj
                    else:
                        logger.error("Nenhuma sessão ativa ou plano para aplicar refinamento de passo.")

                except Exception as e_val:  # Inclui Pydantic ValidationError e ValueError
                    logger.error(f"Erro ao validar ou processar passo refinado do agente: {e_val}", exc_info=True)
                    self._app_state.add_console_message(
                        f"Erro: Agente retornou passo refinado em formato inesperado: {e_val}", "stderr"
                    )  # MODIFICADO: Era add_console_message_obj
                    self._chat_session_service.add_message_to_active_session(
                        ChatMessage(
                            sender="Assistente", content=f"Erro ao processar o passo refinado: {e_val}", is_error=True
                        )
                    )
            else:
                logger.error(
                    f"Resposta inesperada do agente para refinamento de passo: {type(agent_output_dto.response_payload)}"
                )
                self._app_state.add_console_message(
                    "Erro: Agente retornou resposta em formato inesperado para refinamento de passo.", "stderr"
                )
                self._chat_session_service.add_message_to_active_session(
                    ChatMessage(
                        sender="Assistente",
                        content="Ocorreu um erro ao refinar o passo: formato de resposta inesperado.",
                        is_error=True,
                    )
                )

        except Exception as e:
            exception_occurred = e
            logger.error(f"Erro ao refinar passo: {e}", exc_info=True)
            self._app_state.add_status_bar_message(f"Erro ao refinar passo: {str(e)[:50]}", clear_after=3000)
            self._chat_session_service.add_message_to_active_session(
                ChatMessage(sender="Assistente", content=f"Ocorreu um erro ao refinar o passo: {e}", is_error=True)
            )
        finally:
            self._app_state.agent_is_busy = False
            if not isinstance(exception_occurred, Exception):  # type: ignore
                self._app_state.add_status_bar_message("Pronto.", clear_after=0)
