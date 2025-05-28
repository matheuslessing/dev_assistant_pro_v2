# dev_assistant_pro/infrastructure/llm_services/agent_tools/general_llm_tool_adapter.py
import json
import logging
import re
from typing import Any, Dict, List, Optional, Type, Union

from langchain_core.tools import BaseTool
from pydantic.v1 import BaseModel, Field, ValidationError  # Adicionar ValidationError de pydantic.v1

from dev_assistant_pro.core.domain.models import ImplementationStep
from dev_assistant_pro.core.domain.ports import LLMPromptDetails, LLMResponse

logger = logging.getLogger("DevAssistantApp.Infrastructure.Tool")


class GeneralLLMInputSchema(BaseModel):  # pydantic.v1.BaseModel
    user_message: str = Field(description="A mensagem principal ou especificação para a LLM.")
    is_plan_request: bool = Field(False, description="True para gerar um plano de implementação completo.")
    is_refine_task_request: bool = Field(False, description="True para refinar um passo específico do plano.")
    task_to_refine_details_json: Optional[str] = Field(
        None, description="String JSON do DTO ImplementationStep a refinar."
    )
    plan_objective_for_refine: Optional[str] = Field(None, description="A Especificação do Projeto para contexto.")


class GeneralLLMToolAdapter(BaseTool):
    name: str = "general_llm_call"
    description: str = (
        "Usado para interações com a LLM interna da ferramenta, como gerar um plano de implementação "
        "(com 'is_plan_request'=True e 'user_message' contendo a Especificação do Projeto), "
        "ou refinar um passo de um plano (com 'is_refine_task_request'=True, 'task_to_refine_details_json', e 'plan_objective_for_refine'). "
        "Para chat geral ou geração de código dentro de um passo, o agente principal deve usar esta ferramenta sem as flags 'is_plan_request' ou 'is_refine_task_request'."
    )
    args_schema: Type[BaseModel] = GeneralLLMInputSchema  # pydantic.v1.BaseModel

    llm_service: Any  # Usando Any como discutido anteriormente para Protocolos em BaseTool
    file_context_builder: Any  # Usando Any

    class Config:
        arbitrary_types_allowed = True

    @staticmethod
    def _extract_json_block_from_llm_output(text: str) -> Optional[str]:
        if not text:
            return None
        match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text, re.IGNORECASE)
        if match:
            json_str = match.group(1).strip()
            logger.debug(f"GeneralLLMTool: JSON extraído de bloco de código: '{json_str[:100]}...'")
            return json_str
        stripped_text = text.strip()
        if (stripped_text.startswith("{") and stripped_text.endswith("}")) or (
            stripped_text.startswith("[") and stripped_text.endswith("]")
        ):
            logger.debug(f"GeneralLLMTool: JSON direto detectado: '{stripped_text[:100]}...'")
            return stripped_text
        logger.warning(f"GeneralLLMTool: Não foi possível extrair um bloco JSON claro de: {text[:100]}")
        return None

    def _build_tool_llm_prompt_details(
        self,
        user_message: str,
        is_plan_request_flag: bool,
        is_refine_task_request_flag: bool,
        task_to_refine_details_dto: Optional[ImplementationStep],
        plan_objective_for_refine_str: Optional[str],
    ) -> LLMPromptDetails:
        system_parts: List[str] = []
        file_context_str = ""  # Contexto de arquivo não é construído por esta ferramenta diretamente
        is_json_response_expected = False

        if is_plan_request_flag:
            system_parts.append(
                f"INSTRUÇÃO PARA LLM DA FERRAMENTA: GERAR PLANO DE IMPLEMENTAÇÃO...{plan_objective_for_refine_str}"
            )  # Prompt completo
            is_json_response_expected = True
        elif is_refine_task_request_flag and task_to_refine_details_dto:
            step_id = task_to_refine_details_dto.id
            # ... (construir prompt de refinamento como antes) ...
            system_parts.append(
                f"INSTRUÇÃO PARA LLM DA FERRAMENTA: REFINAR UM PASSO DE IMPLEMENTAÇÃO (ID: {step_id})..."
            )  # Prompt completo
            is_json_response_expected = True
        else:
            system_parts.append("Você é um assistente de IA focado...")  # Prompt completo

        return LLMPromptDetails(
            system_instruction_parts=system_parts,
            file_context_section=file_context_str,
            user_message_content=user_message,
            is_json_expected=is_json_response_expected,
        )

    def _run(
        self,
        user_message: str,
        is_plan_request: bool = False,
        is_refine_task_request: bool = False,
        task_to_refine_details_json: Optional[str] = None,
        plan_objective_for_refine: Optional[str] = None,
        # **kwargs: Any,
    ) -> Union[str, Dict[str, Any]]:
        logger.info(
            f"GeneralLLMToolAdapter: Invocada. PlanReq={is_plan_request}, RefineReq={is_refine_task_request}. "
            f"UserMsg: '{user_message[:50]}...'"
        )

        # Garantir que ILLMService (mesmo que anotado como Any) foi injetado
        if not hasattr(self, "llm_service") or self.llm_service is None:
            return "Erro Interno: ILLMService não configurado para GeneralLLMToolAdapter."

        task_details_dto: Optional[ImplementationStep] = None
        if is_refine_task_request and task_to_refine_details_json:
            try:
                task_dict = json.loads(task_to_refine_details_json)
                task_details_dto = ImplementationStep.model_validate(task_dict)  # Pydantic V2
                # Se estiver usando Pydantic V1 para ImplementationStep:
                # task_details_dto = ImplementationStep(**task_dict)
            except (json.JSONDecodeError, TypeError, ValidationError) as e:  # ValidationError do Pydantic
                logger.error(f"Erro ao decodificar/validar task_to_refine_details_json: {e}")
                return f"Erro de Formato: Formato inválido para task_to_refine_details_json: {e}"

        prompt_details_for_tool_llm = self._build_tool_llm_prompt_details(
            user_message,
            is_plan_request,
            is_refine_task_request,
            task_details_dto,
            plan_objective_for_refine,
        )

        # Assumindo que self.llm_service é uma instância que implementa ILLMService
        llm_response_dto: LLMResponse = self.llm_service.generate_response(prompt_details_for_tool_llm)  # type: ignore

        if llm_response_dto.is_error:
            return f"Erro da LLM da Ferramenta: {llm_response_dto.error_message or 'Erro desconhecido'}"

        raw_response_content = llm_response_dto.content

        if is_plan_request or is_refine_task_request:
            json_block = self._extract_json_block_from_llm_output(raw_response_content)
            if json_block:
                try:
                    parsed_json_output = json.loads(json_block)  # Isso pode ser List ou Dict

                    if isinstance(parsed_json_output, dict):  # Se for um dicionário JSON
                        if is_refine_task_request:
                            if "refined_step_data" in parsed_json_output:  # Espera o wrapper
                                logger.info("GeneralLLMTool: Retornando dict de passo refinado (wrapper).")
                                return parsed_json_output  # Retorna o wrapper {"refined_step_data": ...}
                            else:
                                logger.warning(
                                    f"GeneralLLMTool: JSON de passo refinado malformado (sem 'refined_step_data'): {json_block}"
                                )
                                return f"AVISO: Formato de passo refinado inesperado (sem 'refined_step_data'). Resposta: {raw_response_content}"
                        elif is_plan_request:
                            if (
                                "implementation_steps" in parsed_json_output
                                and "project_specification" in parsed_json_output
                            ):
                                logger.info("GeneralLLMTool: Retornando dict de plano de implementação.")
                                return parsed_json_output  # Retorna o dict do plano
                            else:
                                logger.warning(f"GeneralLLMTool: JSON de plano malformado: {json_block}")
                                return f"AVISO: Formato de plano inesperado. Resposta: {raw_response_content}"

                        # Se for um dict JSON mas não os tipos esperados, retorna o dict
                        logger.info("GeneralLLMTool: Retornando dict JSON genérico.")
                        return parsed_json_output
                    else:  # Se parsed_json_output for uma lista ou outro tipo JSON, converta para string
                        logger.info(f"GeneralLLMTool: Retornando JSON não-dict como string: {type(parsed_json_output)}")
                        return json.dumps(parsed_json_output)  # Garante que é string

                except json.JSONDecodeError:
                    logger.warning(
                        f"GeneralLLMTool: Falha ao parsear JSON esperado. Resposta: {raw_response_content[:200]}"
                    )
                    return f"AVISO: Falha ao processar resposta JSON da LLM da ferramenta. Resposta: {raw_response_content}"
            else:
                logger.warning(
                    f"GeneralLLMTool: JSON esperado mas não encontrado. Resposta: {raw_response_content[:200]}"
                )
                return f"AVISO: Formato de resposta da LLM da ferramenta inesperado (JSON não encontrado). Resposta: {raw_response_content}"

        # Se não for um pedido de plano ou refinamento, raw_response_content é uma string
        return raw_response_content

    async def _arun(self, **kwargs: Any) -> Union[str, Dict[str, Any]]:
        logger.warning("Execução assíncrona (_arun) da GeneralLLMToolAdapter é um fallback síncrono.")
        try:
            # Chamar _run com os kwargs desempacotados
            return self._run(**kwargs)  # type: ignore
        except Exception as e:
            return f"Erro na execução assíncrona fallback da GeneralLLMToolAdapter: {e}"
