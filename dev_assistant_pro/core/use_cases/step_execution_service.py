# dev_assistant_pro/core/use_cases/step_execution_service.py
import json
import logging
from typing import Optional

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ChatMessage, ImplementationStep  # Adicionar DTOs

# Importar interfaces e DTOs
from dev_assistant_pro.core.domain.ports import AgentInput, AgentOutput, IAgentService

from .manage_chat_session_service import ManageChatSessionService  # Para logar no chat da UI

logger = logging.getLogger("DevAssistantApp.CoreUseCases")


class StepExecutionService:
    def __init__(
        self, agent_service: IAgentService, app_state: AppState, chat_session_service: ManageChatSessionService
    ):
        self._agent_service = agent_service
        self._app_state = app_state
        self._chat_session_service = chat_session_service
        logger.debug("StepExecutionService inicializado.")

    async def request_agent_assistance_for_step(
        self, step_id: str, step_title: str, step_description: str, project_specification: str
    ) -> None:
        """
        Prepara e envia uma solicitação ao IAgentService para que o agente
        ajude na implementação/execução de um passo específico do plano.
        A resposta do agente será tratada pela UI/Controlador principal.
        """
        logger.info(f"Solicitando assistência do agente para o passo '{step_id}': '{step_title[:50]}...'")

        # Construir o DTO ImplementationStep para current_step_details
        # O status não é crucial aqui, mas o ID, título e descrição são.
        current_step_dto_for_agent = ImplementationStep(
            id=step_id,
            title=step_title,
            description=step_description,
            status="em progresso",  # Ou o status atual se disponível e relevante para o prompt
        )

        user_message_for_agent = (
            f"FOCO NA EXECUÇÃO/IMPLEMENTAÇÃO DO PASSO DE PLANO ABAIXO. Não refine ou detalhe o passo em si, mas ajude a realizá-lo.\n"
            f"Passo do Plano de Desenvolvimento:\n"
            f"- ID: {step_id}\n"
            f'- Título: "{step_title}"\n'
            f'- Descrição: "{step_description}"\n\n'
            f'Contexto Geral (Especificação do Projeto):\n"""\n{project_specification}\n"""\n\n'
            f"Minha solicitação: Por favor, forneça os próximos passos concretos para implementar este passo. "
            f"Se apropriado, gere o código necessário ou sugira comandos de terminal para executar. "
            f"Se precisar de mais informações ou arquivos de contexto, por favor, peça. "
            f"Lembre-se de usar as ferramentas disponíveis se for para executar um comando ou se precisar de uma chamada LLM separada para uma sub-pergunta complexa."
        )

        agent_input_dto = AgentInput(
            user_message=user_message_for_agent,
            intent="execute_implementation_step",
            intent_details={
                "project_specification": project_specification,
                "current_step_details": current_step_dto_for_agent.model_dump(),  # Passar como dict
            },
        )

        # Adicionar mensagem à UI do chat principal ANTES de chamar o agente
        self._chat_session_service.add_message_to_active_session(
            ChatMessage(sender="Você", content=f"Solicitando ajuda do agente para o passo: {step_title[:60]}...")
        )
        self._app_state.add_status_bar_message(f"Agente trabalhando no passo: {step_title[:30]}...", clear_after=None)
        self._app_state.agent_is_busy = True
        exception_occurred: Optional[Exception] = None

        try:
            # A resposta do agente (AgentOutputDTO) será manipulada pelo AppController/QMainWindow
            # que escuta o sinal 'agent_response_ready' ou similar.
            # Este serviço apenas dispara a invocação.
            agent_output_dto: AgentOutput = await self._agent_service.invoke_agent(agent_input_dto)

            # O AppController/QMainWindow será responsável por adicionar a resposta do agente ao chat.
            # Este serviço não precisa fazer isso diretamente, mas pode logar.
            if isinstance(agent_output_dto.response_payload, Exception):
                logger.error(
                    f"Erro retornado pelo agente ao executar passo '{step_title}': {agent_output_dto.response_payload}"
                )
                # A exceção já foi encapsulada no AgentOutputDTO, o controlador a tratará.
                # Poderíamos adicionar uma mensagem de erro genérica ao chat aqui se quiséssemos.
                self._chat_session_service.add_message_to_active_session(
                    ChatMessage(
                        sender="Assistente",
                        content=f"Ocorreu um erro ao tentar ajudar com o passo: {agent_output_dto.response_payload}",
                        is_error=True,
                    )
                )
            elif isinstance(agent_output_dto.response_payload, str):
                self._chat_session_service.add_message_to_active_session(
                    ChatMessage(sender="Assistente", content=agent_output_dto.response_payload)
                )
            elif isinstance(agent_output_dto.response_payload, dict):  # Se o agente retornar um JSON estruturado
                try:
                    json_response_str = json.dumps(agent_output_dto.response_payload, indent=2)
                    self._chat_session_service.add_message_to_active_session(
                        ChatMessage(
                            sender="Assistente",
                            content=f"Resposta estruturada do agente:\n```json\n{json_response_str}\n```",
                        )
                    )
                except TypeError:  # Se o dict não for serializável para JSON
                    self._chat_session_service.add_message_to_active_session(
                        ChatMessage(
                            sender="Assistente",
                            content=f"Resposta estruturada (não JSON) do agente: {agent_output_dto.response_payload}",
                        )
                    )
            else:
                logger.info(
                    f"Agente respondeu para execução do passo '{step_title}'. Resposta será tratada pelo controlador."
                )

        except Exception as e:
            exception_occurred = e
            logger.error(f"Erro ao solicitar assistência do agente para o passo '{step_title}': {e}", exc_info=True)
            self._app_state.add_status_bar_message(f"Erro na assistência ao passo: {str(e)[:50]}", clear_after=3000)
            self._chat_session_service.add_message_to_active_session(
                ChatMessage(
                    sender="Assistente", content=f"Ocorreu um erro ao solicitar ajuda para o passo: {e}", is_error=True
                )
            )
            # Não precisa relançar aqui, pois o objetivo é apenas disparar e deixar o controlador lidar com a resposta/erro do agente.
        finally:
            self._app_state.agent_is_busy = False
            if exception_occurred is None:
                self._app_state.add_status_bar_message("Pronto.", clear_after=0)
