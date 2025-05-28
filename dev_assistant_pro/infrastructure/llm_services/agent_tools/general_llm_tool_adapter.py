# dev_assistant_pro/infrastructure/llm_services/agent_tools/general_llm_tool_adapter.py
import json
import logging
import re
from typing import Any, Dict, List, Optional, Type, Union

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field, ValidationError  # Usar pydantic v1 para LangChain tools

from dev_assistant_pro.core.domain.models import ImplementationStep  # DTOs

# Importar interfaces e DTOs
from dev_assistant_pro.core.domain.ports import IFileContextBuilder, ILLMService, LLMPromptDetails

logger = logging.getLogger("DevAssistantApp.Infrastructure.Tool")


class GeneralLLMInputSchema(BaseModel):
    user_message: str = Field(description="A mensagem principal ou especificação para a LLM.")
    # Flags para guiar a construção do prompt para a LLM da ferramenta
    is_plan_request: bool = Field(False, description="True para gerar um plano de implementação completo.")
    is_refine_task_request: bool = Field(False, description="True para refinar um passo específico do plano.")
    # Detalhes para refinamento de passo
    task_to_refine_details_json: Optional[str] = Field(
        None,
        description="String JSON do DTO ImplementationStep a refinar: {'id', 'title', 'description', 'status', 'sub_steps'}.",
    )
    plan_objective_for_refine: Optional[str] = Field(
        None, description="A Especificação do Projeto para contexto do refinamento do passo."
    )
    # Contexto de arquivos (opcional, pode ser pego do AppState pelo PromptBuilder)
    # context_file_paths_json: Optional[str] = Field(None, description="String JSON de uma lista de caminhos de arquivo para contexto.")


class GeneralLLMToolAdapter(BaseTool):
    name: str = "general_llm_call"
    description: str = (
        "Usado para interações com a LLM interna da ferramenta, como gerar um plano de implementação "
        "(com 'is_plan_request'=True e 'user_message' contendo a Especificação do Projeto), "
        "ou refinar um passo de um plano (com 'is_refine_task_request'=True, 'task_to_refine_details_json', e 'plan_objective_for_refine'). "
        "Para chat geral ou geração de código dentro de um passo, o agente principal deve usar esta ferramenta sem as flags 'is_plan_request' ou 'is_refine_task_request'."
    )
    args_schema: Type[BaseModel] = GeneralLLMInputSchema

    llm_service: ILLMService  # Interface injetada
    file_context_builder: IFileContextBuilder  # Interface injetada

    # O PromptBuilder para esta ferramenta pode ser interno ou injetado se for complexo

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
        # context_file_paths: Optional[List[Path]] # Se fosse passado diretamente
    ) -> LLMPromptDetails:
        system_parts: List[str] = []
        # O PromptBuilder do agente principal (em LangGraphAgentAdapter) já lida com o contexto de arquivos do AppState.
        # Se esta ferramenta precisar de um contexto de arquivos *diferente* ou *adicional*,
        # ela precisaria recebê-lo ou construí-lo. Por enquanto, vamos assumir que o contexto
        # principal já está no prompt do agente que chama esta ferramenta.
        # Se esta ferramenta precisar de seu próprio contexto de arquivos, ela usaria self.file_context_builder.
        file_context_str = ""
        # if context_file_paths:
        #     file_items = self.file_context_builder.build_context_from_paths(context_file_paths)
        #     if file_items:
        #         file_context_str += "\n\n--- CONTEÚDO DOS ARQUIVOS DE CONTEXTO PARA FERRAMENTA ---\n"
        #         for item in file_items:
        #             file_context_str += f"Arquivo: {item.name}\n```\n{item.content[:500]}...\n```\n" # Limitar preview

        is_json_response_expected = False

        if is_plan_request_flag:
            system_parts.append(
                "INSTRUÇÃO PARA LLM DA FERRAMENTA: GERAR PLANO DE IMPLEMENTAÇÃO.\n"
                "A mensagem do usuário (abaixo) contém a Especificação Detalhada do Projeto.\n"
                "Sua ÚNICA tarefa é gerar uma lista de passos de implementação com base nessa Especificação.\n"
                "Sua resposta DEVE ser um ÚNICO objeto JSON e NADA MAIS. Este JSON deve conter:\n"
                "1. Uma chave OBRIGATÓRIA 'implementation_steps': uma LISTA de objetos de passo (id, title, description, status='pendente', sub_steps opcionais).\n"
                "2. Uma chave OBRIGATÓRIA 'project_specification': string, contendo a especificação original que você usou.\n"
                'Exemplo de um passo: {"id": "s1", "title": "Configurar Ambiente", "description": "...", "status": "pendente", "sub_steps": []}'
            )
            is_json_response_expected = True
        elif is_refine_task_request_flag and task_to_refine_details_dto:
            step_id = task_to_refine_details_dto.id
            step_title = task_to_refine_details_dto.title
            step_desc = task_to_refine_details_dto.description
            spec_context = plan_objective_for_refine_str or "Contexto geral do projeto não fornecido."

            system_parts.append(
                "INSTRUÇÃO PARA LLM DA FERRAMENTA: REFINAR UM PASSO DE IMPLEMENTAÇÃO.\n"
                f"O usuário quer refinar/detalhar o seguinte passo (ID original: {step_id}):\n"
                f"  Título: '{step_title}', Descrição Atual: '{step_desc}'\n"
                f"Contexto Geral (Especificação do Projeto): '{spec_context[:200]}...'\n"
                "A mensagem do usuário (abaixo) conterá instruções específicas para este refinamento.\n"
                "Sua tarefa é fornecer uma versão ATUALIZADA e MAIS DETALHADA deste passo.\n"
                "Sua resposta DEVE ser um ÚNICO objeto JSON bem formado e NADA MAIS, contendo uma chave 'refined_step_data'.\n"
                "O valor de 'refined_step_data' deve ser o objeto COMPLETO do passo atualizado (id, title, description, status original, sub_steps).\n"
                'Exemplo: {"refined_step_data": {"id": "'
                + step_id
                + '", "title": "Título Ajustado", "description": "Nova descrição...", "status": "pendente", "sub_steps": []}}'
            )
            is_json_response_expected = True
        else:  # Chat geral ou geração de código
            system_parts.append(
                "Você é um assistente de IA focado. Responda à solicitação do usuário de forma clara e concisa. "
                "Se gerar código, use blocos de markdown padrão (```linguagem ... ```)."
            )

        return LLMPromptDetails(
            system_instruction_parts=system_parts,
            file_context_section=file_context_str,  # Vazio por enquanto, contexto principal vem do agente
            user_message_content=user_message,
            is_json_expected=is_json_response_expected,  # Passar a flag para o LLMService
        )

    def _run(
        self,
        user_message: str,
        is_plan_request: bool = False,
        is_refine_task_request: bool = False,
        task_to_refine_details_json: Optional[str] = None,
        plan_objective_for_refine: Optional[str] = None,
    ) -> Union[str, Dict[str, Any]]:  # Tipo de retorno já está correto
        logger.info(
            f"GeneralLLMToolAdapter: Invocada. PlanReq={is_plan_request}, RefineReq={is_refine_task_request}. "
            f"UserMsg: '{user_message[:50]}...'"
        )

        if not self.llm_service:
            # Garantir que retornamos uma string
            return "Erro Interno: ILLMService não configurado para GeneralLLMToolAdapter."

        task_details_dto: Optional[ImplementationStep] = None
        if is_refine_task_request and task_to_refine_details_json:
            try:
                task_dict = json.loads(task_to_refine_details_json)
                task_details_dto = ImplementationStep.model_validate(task_dict)
            except (json.JSONDecodeError, TypeError, ValidationError) as e:  # Adicionar ValidationError do Pydantic
                logger.error(f"Erro ao decodificar/validar task_to_refine_details_json: {e}")
                return f"Erro de Formato: Formato inválido para task_to_refine_details_json: {e}"

        prompt_details_for_tool_llm = self._build_tool_llm_prompt_details(
            user_message,
            is_plan_request,
            is_refine_task_request,
            task_details_dto,
            plan_objective_for_refine,
        )

        llm_response_dto = self.llm_service.generate_response(prompt_details_for_tool_llm)

        if llm_response_dto.is_error:
            # Garantir que retornamos uma string
            return f"Erro da LLM da Ferramenta: {llm_response_dto.error_message or 'Erro desconhecido'}"

        raw_response_content = llm_response_dto.content

        if is_plan_request or is_refine_task_request:
            json_block = self._extract_json_block_from_llm_output(raw_response_content)
            if json_block:
                try:
                    parsed_json_output = json.loads(json_block)
                    # parsed_json_output é agora Dict[str, Any] ou List[Any] ou outro tipo JSON

                    # Para refinamento de passo, esperamos {"refined_step_data": {...}}
                    if is_refine_task_request:
                        if isinstance(parsed_json_output, dict) and "refined_step_data" in parsed_json_output:
                            logger.info("GeneralLLMTool: Retornando dict de passo refinado (wrapper).")
                            return parsed_json_output  # Retorna o wrapper completo {"refined_step_data": ...}
                        else:
                            logger.warning(f"GeneralLLMTool: JSON de passo refinado malformado: {json_block}")
                            return f"AVISO: Formato de passo refinado inesperado. Resposta: {raw_response_content}"
                    # Para plano, esperamos {"implementation_steps": ..., "project_specification": ...}
                    elif is_plan_request:
                        if (
                            isinstance(parsed_json_output, dict)
                            and "implementation_steps" in parsed_json_output
                            and "project_specification" in parsed_json_output
                        ):
                            logger.info("GeneralLLMTool: Retornando dict de plano de implementação.")
                            return parsed_json_output  # Retorna o dict do plano
                        else:
                            logger.warning(f"GeneralLLMTool: JSON de plano malformado: {json_block}")
                            return f"AVISO: Formato de plano inesperado. Resposta: {raw_response_content}"

                    # Se for JSON mas não os tipos esperados, ainda é um Dict[str, Any] ou str
                    if isinstance(parsed_json_output, dict):
                        return parsed_json_output
                    else:  # Se parsed_json_output for uma lista ou outro tipo JSON, converta para string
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

        # Se não for um pedido de plano ou refinamento, raw_response_content é uma string
        return raw_response_content

    async def _arun(self, **kwargs: Any) -> Union[str, Dict[str, Any]]:
        # Para uma implementação _arun real, _build_tool_llm_prompt_details e
        # self.llm_service.generate_response precisariam ser assíncronos.
        # Por enquanto, é um fallback síncrono.
        logger.warning("Execução assíncrona (_arun) da GeneralLLMToolAdapter é um fallback síncrono.")
        try:
            return self._run(**kwargs)
        except Exception as e:
            return f"Erro na execução assíncrona fallback da GeneralLLMToolAdapter: {e}"
