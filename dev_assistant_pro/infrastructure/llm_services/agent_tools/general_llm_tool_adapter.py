# dev_assistant_pro/infrastructure/llm_services/agent_tools/general_llm_tool_adapter.py
import json
import logging
import re
from typing import Any, Dict, List, Optional, Type, Union

from langchain_core.tools import BaseTool

# Usar Pydantic V2 para os schemas de input da ferramenta, conforme erro anterior do MyPy
from pydantic import BaseModel, Field, ValidationError

from dev_assistant_pro.core.domain.models import (
    ImplementationStep,
    LLMPromptDetails,
    LLMResponse,
)

# from pydantic.v1 import BaseModel as BaseModelV1, Field as FieldV1, ValidationError as ValidationErrorV1 # Se precisar de V1 para compatibilidade
# Importar interfaces e DTOs

logger = logging.getLogger("DevAssistantApp.Infrastructure.Tool")


class GeneralLLMInputSchema(BaseModel):  # Usando Pydantic V2 BaseModel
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
    args_schema: Type[BaseModel] = GeneralLLMInputSchema  # Pydantic V2 BaseModel

    llm_service: Any  # Deveria ser ILLMService, mas Any para contornar validação de BaseTool
    file_context_builder: Any  # Deveria ser IFileContextBuilder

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
        task_to_refine_details_dto: Optional[ImplementationStep],  # DTO ImplementationStep
        plan_objective_for_refine_str: Optional[str],
    ) -> LLMPromptDetails:  # Retorna o DTO LLMPromptDetails
        system_parts: List[str] = []
        file_context_str = ""  # Contexto de arquivo não é construído por esta ferramenta diretamente
        # O agente principal deve fornecer contexto de arquivo se necessário para esta chamada de ferramenta.
        is_json_response_expected = False

        if is_plan_request_flag:
            system_parts.append(
                "INSTRUÇÃO PARA LLM DA FERRAMENTA: GERAR PLANO DE IMPLEMENTAÇÃO.\n"
                "A mensagem do usuário (abaixo) contém a Especificação Detalhada do Projeto.\n"
                "Sua ÚNICA tarefa é gerar uma lista de passos de implementação com base nessa Especificação.\n"
                "Sua resposta DEVE ser um ÚNICO objeto JSON bem formado e NADA MAIS. Este JSON deve conter:\n"
                "1. Uma chave OBRIGATÓRIA 'project_specification': string, contendo a especificação original que você usou.\n"
                "2. Uma chave OBRIGATÓRIA 'implementation_steps': uma LISTA de objetos de passo.\n"
                "   Cada objeto de passo DEVE usar ESTRITAMENTE os seguintes nomes de campo em minúsculas e em inglês:\n"
                "     - 'id': string (crie um ID único e curto, ex: 's1', 's2.1').\n"
                "     - 'title': string (curto e acionável).\n"
                "     - 'description': string (detalhada do que fazer).\n"
                "     - 'status': string (sempre 'pendente' inicialmente).\n"
                "   Um passo PODE opcionalmente ter uma chave 'sub_steps': uma LISTA de objetos de sub-passo (mesma estrutura, com os mesmos nomes de campo).\n"
                "Exemplo de um passo em 'implementation_steps':\n"
                '{"id": "s1-config", "title": "Configurar Ambiente", "description": "Instalar Python 3.10+, pip, e criar um virtual environment.", "status": "pendente", "sub_steps": []}'
            )
            is_json_response_expected = True
        elif is_refine_task_request_flag and task_to_refine_details_dto:
            step_id = task_to_refine_details_dto.id
            step_title = task_to_refine_details_dto.title
            step_desc = task_to_refine_details_dto.description
            step_status = task_to_refine_details_dto.status  # Pegar o status original
            spec_context = plan_objective_for_refine_str or "Contexto geral do projeto não fornecido."

            system_parts.append(
                "INSTRUÇÃO PARA LLM DA FERRAMENTA: REFINAR UM PASSO DE IMPLEMENTAÇÃO.\n"
                f"O usuário quer refinar/detalhar o seguinte passo (ID original: {step_id}):\n"
                f"  Título Atual: '{step_title}'\n"
                f"  Descrição Atual: '{step_desc}'\n"
                f"  Status Atual: '{step_status}'\n"
                f"Contexto Geral (Especificação do Projeto): '{spec_context[:200]}...'\n"
                "A mensagem do usuário (abaixo) conterá instruções específicas para este refinamento.\n"
                "Sua tarefa é fornecer uma versão ATUALIZADA e MAIS DETALHADA deste passo. Você pode expandir a 'description' ou adicionar/modificar 'sub_steps'.\n"
                "Sua resposta DEVE ser um ÚNICO objeto JSON bem formado e NADA MAIS, contendo uma chave 'refined_step_data'.\n"
                "O valor de 'refined_step_data' deve ser o objeto COMPLETO do passo atualizado, usando ESTRITAMENTE os seguintes nomes de campo em minúsculas e em inglês:\n"
                "  - 'id': string, O ID original do passo (DEVE ser '{step_id}').\n"  # Reforçar que é string
                "  - 'title': string, O título do passo (pode ser o mesmo ou ligeiramente ajustado).\n"
                "  - 'description': string, A nova descrição detalhada e refinada.\n"
                "  - 'status': string, O status original do passo (DEVE ser '{step_status}').\n"
                "  - 'sub_steps': uma lista (PODE SER VAZIA) de objetos de sub-passo. Cada sub-passo DEVE ter 'id' (string), 'title' (string), 'description' (string), 'status' (string, ex: 'pendente').\n"  # Especificar campos para sub_steps
                "  - 'agent_notes': string (opcional), notas adicionais do agente sobre o passo.\n"  # Adicionar agent_notes se você quiser que a LLM o preencha
                "Exemplo de formato para 'refined_step_data':\n"
                '{"id": "'
                + step_id
                + '", "title": "Título Ajustado", "description": "Nova descrição detalhada...", "status": "'
                + step_status
                + '", "sub_steps": [{"id": "s1.1", "title": "Sub-título Exemplo", "description": "Descrição do sub-passo...", "status": "pendente", "sub_steps": []}], "agent_notes": "Nota opcional."}'
            )
            is_json_response_expected = True
        else:  # Chat geral ou geração de código dentro de um passo de execução
            system_parts.append(
                "Você é um assistente de IA focado. Responda à solicitação do usuário de forma clara e concisa. "
                "Se gerar código, use blocos de markdown padrão (```linguagem ... ```). "
                "Se a tarefa for ajudar na execução de um passo, forneça o código, os comandos ou os próximos passos detalhados para realizar esse passo específico."
            )

        # Criar e retornar o DTO LLMPromptDetails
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
        **kwargs: Any,
    ) -> Union[str, Dict[str, Any]]:
        logger.info(
            f"GeneralLLMToolAdapter: Invocada. PlanReq={is_plan_request}, RefineReq={is_refine_task_request}. "
            f"UserMsg: '{user_message[:50]}...' {kwargs}"
        )

        if not hasattr(self, "llm_service") or self.llm_service is None:
            return "Erro Interno: ILLMService não configurado para GeneralLLMToolAdapter."

        task_details_dto: Optional[ImplementationStep] = None
        if is_refine_task_request and task_to_refine_details_json:
            try:
                task_dict = json.loads(task_to_refine_details_json)
                # Assumindo que ImplementationStep é Pydantic V1 (de models.py)
                task_details_dto = ImplementationStep(**task_dict)
            except (
                json.JSONDecodeError,
                TypeError,
                ValidationError,
            ) as e:  # Usar ValidationError do Pydantic V2 se ImplementationStep for V2
                logger.error(f"Erro ao decodificar/validar task_to_refine_details_json: {e}")
                return f"Erro de Formato: Formato inválido para task_to_refine_details_json: {e}"

        prompt_details_for_tool_llm = self._build_tool_llm_prompt_details(
            user_message,
            is_plan_request,
            is_refine_task_request,
            task_details_dto,
            plan_objective_for_refine,
        )

        llm_response_dto: LLMResponse = self.llm_service.generate_response(prompt_details_for_tool_llm)  # type: ignore

        if llm_response_dto.is_error:
            return f"Erro da LLM da Ferramenta: {llm_response_dto.error_message or 'Erro desconhecido'}"

        raw_response_content = llm_response_dto.content

        if is_plan_request or is_refine_task_request:
            json_block = self._extract_json_block_from_llm_output(raw_response_content)
            if json_block:
                try:
                    parsed_json_output = json.loads(json_block)

                    if isinstance(parsed_json_output, dict):
                        if is_refine_task_request:
                            if "refined_step_data" in parsed_json_output and isinstance(
                                parsed_json_output["refined_step_data"], dict
                            ):
                                logger.info("GeneralLLMTool: Retornando dict de passo refinado (wrapper).")
                                return parsed_json_output  # Retorna o wrapper {"refined_step_data": ...}
                            else:
                                logger.warning(
                                    f"GeneralLLMTool: JSON de passo refinado malformado (sem 'refined_step_data'): {json_block}"
                                )
                                return f"AVISO: Formato de passo refinado inesperado. Resposta: {raw_response_content}"
                        elif is_plan_request:
                            if (
                                "implementation_steps" in parsed_json_output
                                and "project_specification" in parsed_json_output
                            ):
                                logger.info("GeneralLLMTool: Retornando dict de plano de implementação.")
                                return parsed_json_output
                            else:
                                logger.warning(f"GeneralLLMTool: JSON de plano malformado: {json_block}")
                                return f"AVISO: Formato de plano inesperado. Resposta: {raw_response_content}"
                        logger.info("GeneralLLMTool: Retornando dict JSON genérico.")
                        return parsed_json_output
                    else:
                        logger.info(f"GeneralLLMTool: Retornando JSON não-dict como string: {type(parsed_json_output)}")
                        return json.dumps(parsed_json_output)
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
        return raw_response_content

    async def _arun(self, **kwargs: Any) -> Union[str, Dict[str, Any]]:
        logger.warning("Execução assíncrona (_arun) da GeneralLLMToolAdapter é um fallback síncrono.")
        try:
            return self._run(**kwargs)  # type: ignore
        except Exception as e:
            return f"Erro na execução assíncrona fallback da GeneralLLMToolAdapter: {e}"
