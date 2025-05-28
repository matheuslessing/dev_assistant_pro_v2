# dev_assistant_pro/core/use_cases/project_specification_service.py
import json
import logging
import re  # Certifique-se que 're' está importado
from typing import Optional, TypedDict  # Adicionado TypedDict

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.ports import ILLMService, LLMPromptDetails, LLMResponse

logger = logging.getLogger("DevAssistantApp.CoreUseCases")


# Usar TypedDict para definir a estrutura da resposta esperada
class SpecificationRefinementLLMResponse(TypedDict):
    suggested_text: str
    explanation: str


class ProjectSpecificationService:
    def __init__(self, llm_service: ILLMService, app_state: AppState):
        self._llm_service = llm_service
        self._app_state = app_state
        logger.debug("ProjectSpecificationService inicializado.")

    def refine_specification_with_llm(
        self, current_specification: str, user_prompt_for_refinement: str
    ) -> SpecificationRefinementLLMResponse:  # Agora retorna o TypedDict
        logger.info(f"Refinando especificação. Prompt do usuário: '{user_prompt_for_refinement[:50]}...'")

        system_prompt_for_refinement = (
            "Você é um assistente de escrita especializado em refinar e melhorar textos de especificações de projeto.\n"
            "Dado um texto de especificação atual e uma solicitação do usuário, sua tarefa é fornecer:\n"
            "1. Uma 'suggested_text' da especificação, incorporando a solicitação do usuário.\n"
            "2. Uma 'explanation' concisa das mudanças que você fez e porquê.\n"
            "Responda ESTRITAMENTE no seguinte formato JSON e NADA MAIS:\n"
            '{"suggested_text": "Seu texto de especificação refinado aqui...", "explanation": "Sua explicação aqui..."}\n'
            # ... (resto do prompt)
        )
        full_user_message_for_llm = (
            f'Especificação Atual do Projeto:\n"""\n{current_specification}\n"""\n\n'
            f'Solicitação do Usuário para Refinamento:\n"""\n{user_prompt_for_refinement}\n"""\n\n'
            f"Por favor, refine a 'Especificação Atual do Projeto' com base na 'Solicitação do Usuário'."
        )
        prompt_details = LLMPromptDetails(
            system_instruction_parts=[system_prompt_for_refinement],
            file_context_section="",
            user_message_content=full_user_message_for_llm,
            is_json_expected=True,
        )

        self._app_state.add_status_bar_message("Agente refinando especificação...", clear_after=None)
        self._app_state.agent_is_busy = True

        # Definir uma variável para a exceção para o bloco finally
        exception_occurred: Optional[Exception] = None

        try:
            llm_response_dto: LLMResponse = self._llm_service.generate_response(prompt_details)

            if llm_response_dto.is_error:
                error_msg = f"Erro do LLM ao refinar: {llm_response_dto.error_message or 'Erro desconhecido'}"
                logger.error(f"Erro do LLMService ao refinar especificação: {error_msg}")
                raise ValueError(error_msg)  # Usar ValueError ou uma exceção customizada

            raw_response_content = llm_response_dto.content
            logger.debug(f"Resposta bruta do LLM para refinamento de especificação: {raw_response_content[:200]}...")

            json_payload_str: Optional[str] = None
            match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", raw_response_content.strip(), re.IGNORECASE)
            if match:
                json_payload_str = match.group(1).strip()
            elif raw_response_content.strip().startswith("{") and raw_response_content.strip().endswith("}"):
                json_payload_str = raw_response_content.strip()

            if json_payload_str:
                response_data = json.loads(json_payload_str)
                if (
                    isinstance(response_data, dict)
                    and "suggested_text" in response_data
                    and "explanation" in response_data
                    and isinstance(response_data["suggested_text"], str)
                    and isinstance(response_data["explanation"], str)
                ):
                    # Construir o TypedDict
                    return SpecificationRefinementLLMResponse(
                        suggested_text=response_data["suggested_text"], explanation=response_data["explanation"]
                    )
                else:
                    logger.error("Resposta JSON do refinamento de especificação não continha chaves/tipos esperados.")
                    raise ValueError("Formato de resposta do LLM inesperado (chaves/tipos ausentes ou incorretos).")
            else:
                logger.error(
                    f"Não foi possível extrair JSON da resposta de refinamento. Resposta: {raw_response_content[:200]}"
                )
                raise ValueError("Formato de resposta do LLM inesperado (não é JSON).")

        except Exception as e:
            exception_occurred = e  # Guardar a exceção para o finally
            logger.error(f"Erro ao refinar especificação com LLM: {e}", exc_info=True)
            self._app_state.add_status_bar_message(f"Erro no refinamento: {str(e)[:50]}", clear_after=3000)
            raise  # Relançar para o chamador tratar
        finally:
            self._app_state.agent_is_busy = False
            if exception_occurred is None:  # Se nenhuma exceção ocorreu no bloco try
                self._app_state.add_status_bar_message("Pronto.", clear_after=0)
