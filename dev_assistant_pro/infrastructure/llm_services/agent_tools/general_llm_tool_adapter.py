# dev_assistant_pro/infrastructure/llm_services/agent_tools/general_llm_tool_adapter.py
import json
import logging
import re
from typing import Any, Dict, List, Optional, Type, Union

from langchain_core.tools import BaseTool

# Usar Pydantic V1 para os schemas de input da ferramenta, para consistência com LangChain e o resto do projeto
from pydantic.v1 import BaseModel, Field, ValidationError

from dev_assistant_pro.core.domain.models import (
    ImplementationStep,  # Este já é Pydantic V1
    LLMPromptDetails,
    LLMResponse,
)

logger = logging.getLogger("DevAssistantApp.Infrastructure.Tool")


class GeneralLLMInputSchema(BaseModel):  # Usando Pydantic V1 BaseModel
    user_message: str = Field(description="A mensagem principal ou especificação para a LLM.")
    is_plan_request: bool = Field(False, description="True para gerar um plano de implementação completo.")
    is_refine_task_request: bool = Field(False, description="True para refinar um passo específico do plano.")
    task_to_refine_details_json: Optional[str] = Field(
        None, description="String JSON do DTO ImplementationStep a refinar."
    )
    plan_objective_for_refine: Optional[str] = Field(None, description="A Especificação do Projeto para contexto.")

    class Config:
        # Configurações do Pydantic V1, se necessário (geralmente não para args_schema simples)
        pass


class GeneralLLMToolAdapter(BaseTool):
    name: str = "general_llm_call"
    description: str = (
        "Usado para interações com a LLM interna da ferramenta, como gerar um plano de implementação "
        "(com 'is_plan_request'=True e 'user_message' contendo a Especificação do Projeto), "
        "ou refinar um passo de um plano (com 'is_refine_task_request'=True, 'task_to_refine_details_json', e 'plan_objective_for_refine'). "
        "Para chat geral ou geração de código dentro de um passo, o agente principal deve usar esta ferramenta sem as flags 'is_plan_request' ou 'is_refine_task_request'."
    )
    args_schema: Type[BaseModel] = GeneralLLMInputSchema  # type: ignore[assignment]

    llm_service: Any  # Deveria ser ILLMService
    file_context_builder: Any  # Deveria ser IFileContextBuilder

    class Config:
        arbitrary_types_allowed = True  # type: ignore[assignment]

    @staticmethod
    def _extract_json_block_from_llm_output(text: str) -> Optional[str]:
        if not text:
            return None
        # Tentar encontrar blocos de código JSON
        match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text, re.IGNORECASE | re.DOTALL)
        if match:
            json_str = match.group(1).strip()
            logger.debug(f"GeneralLLMTool: JSON extraído de bloco de código: '{json_str[:100]}...'")
            return json_str

        # Se não houver bloco de código, verificar se o texto inteiro é um JSON
        stripped_text = text.strip()
        if (stripped_text.startswith("{") and stripped_text.endswith("}")) or (
            stripped_text.startswith("[") and stripped_text.endswith("]")
        ):
            logger.debug(f"GeneralLLMTool: JSON direto detectado: '{stripped_text[:100]}...'")
            return stripped_text

        logger.debug(f"GeneralLLMTool: Não foi possível extrair um bloco JSON claro de: {text[:200]}")  # Aumentar log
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
        file_context_str = ""
        is_json_response_expected = False

        if is_plan_request_flag:
            system_parts.append(
                "INSTRUÇÃO PARA LLM DA FERRAMENTA: GERAR PLANO DE IMPLEMENTAÇÃO.\n"
                "A mensagem do usuário (abaixo) contém a Especificação Detalhada do Projeto.\n"
                "Sua ÚNICA tarefa é gerar uma lista de passos de implementação com base nessa Especificação.\n"
                "Sua resposta DEVE ser um ÚNICO objeto JSON bem formado e NADA MAIS. "  # SUGESTÃO 1: Reforço
                "Não inclua nenhum texto explicativo, introdução, conclusão, ou qualquer outro caractere fora do objeto JSON em si. A resposta deve começar com '{' e terminar com '}'.\n"  # SUGESTÃO 1: Continuação
                "Este JSON deve conter:\n"
                "1. Uma chave OBRIGATÓRIA 'project_specification': string, contendo a especificação original que você usou.\n"
                "2. Uma chave OBRIGATÓRIA 'implementation_steps': uma LISTA de objetos de passo.\n"
                "   Cada objeto de passo DEVE usar ESTRITAMENTE os seguintes nomes de campo em minúsculas e em inglês:\n"
                "     - 'id': string (crie um ID único e curto, ex: 's1', 's2.1').\n"
                "     - 'title': string (curto e acionável).\n"
                "     - 'description': string (detalhada do que fazer).\n"
                "     - 'status': string (sempre 'pendente' inicialmente).\n"
                "   Um passo PODE opcionalmente ter uma chave 'sub_steps': uma LISTA de objetos de sub-passo (mesma estrutura, com os mesmos nomes de campo).\n"
                "Exemplo de um passo em 'implementation_steps':\n"
                '{"id": "s1-config", "title": "Configurar Ambiente", "description": "Instalar Python 3.10+, pip, e criar um virtual environment.", "status": "pendente", "sub_steps": []}\n\n'  # Adicionado \n para separar
                "Exemplo da ESTRUTURA COMPLETA do JSON esperado:\n"  # SUGESTÃO 2: Exemplo completo
                "{\n"
                '  "project_specification": "A especificação detalhada do projeto fornecida pelo usuário...",\n'
                '  "implementation_steps": [\n'
                "    {\n"
                '      "id": "s1",\n'
                '      "title": "Passo Principal 1",\n'
                '      "description": "Descrição do passo principal 1.",\n'
                '      "status": "pendente",\n'
                '      "sub_steps": [\n'
                "        {\n"
                '          "id": "s1.1",\n'
                '          "title": "Sub-passo 1.1",\n'
                '          "description": "Descrição do sub-passo 1.1.",\n'
                '          "status": "pendente",\n'
                '          "sub_steps": []\n'
                "        }\n"
                "      ]\n"
                "    },\n"
                "    {\n"
                '      "id": "s2",\n'
                '      "title": "Passo Principal 2",\n'
                '      "description": "Descrição do passo principal 2.",\n'
                '      "status": "pendente",\n'
                '      "sub_steps": []\n'
                "    }\n"
                "  ]\n"
                "}"
            )
            is_json_response_expected = True
        elif is_refine_task_request_flag and task_to_refine_details_dto:
            step_id = task_to_refine_details_dto.id
            step_title = task_to_refine_details_dto.title
            step_desc = task_to_refine_details_dto.description
            step_status = task_to_refine_details_dto.status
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
                "Sua resposta DEVE ser um ÚNICO objeto JSON bem formado e NADA MAIS, contendo uma chave 'refined_step_data'. "  # SUGESTÃO 1
                "Não inclua nenhum texto explicativo ou qualquer outro caractere fora deste objeto JSON principal. A resposta deve começar com '{' e terminar com '}'.\n"  # SUGESTÃO 1
                "O valor de 'refined_step_data' deve ser o objeto COMPLETO do passo atualizado, usando ESTRITAMENTE os seguintes nomes de campo em minúsculas e em inglês:\n"
                "  - 'id': string, O ID original do passo (DEVE ser mantido como '{step_id}').\n"
                "  - 'title': string, O título do passo (pode ser o mesmo ou ligeiramente ajustado).\n"
                "  - 'description': string, A nova descrição detalhada e refinada.\n"
                "  - 'status': string, O status original do passo (DEVE ser mantido como '{step_status}').\n"
                "  - 'sub_steps': uma lista (PODE SER VAZIA) de objetos de sub-passo. Cada sub-passo DEVE ter 'id' (string), 'title' (string), 'description' (string), 'status' (string, ex: 'pendente').\n"
                "  - 'agent_notes': string (opcional), notas adicionais do agente sobre o passo.\n"
                "ATENÇÃO: O uso EXATO destes nomes de campo (id, title, description, status, sub_steps, agent_notes) em minúsculas e em inglês para o objeto dentro de 'refined_step_data' é CRUCIAL.\n\n"  # SUGESTÃO 2
                "Exemplo da ESTRUTURA COMPLETA do JSON esperado:\n"  # SUGESTÃO 3
                "{\n"
                '  "refined_step_data": {\n'
                f'    "id": "{step_id}",\n'  # Usando f-string aqui para o exemplo dinâmico
                '    "title": "Título Ajustado ou Mantido",\n'
                '    "description": "Nova descrição detalhada e refinada...",\n'
                f'    "status": "{step_status}",\n'  # Usando f-string aqui
                '    "sub_steps": [\n'
                "      {\n"
                f'        "id": "{step_id}.sub1",\n'  # Exemplo de ID de sub-passo
                '        "title": "Sub-título Exemplo",\n'
                '        "description": "Descrição do sub-passo...",\n'
                '        "status": "pendente",\n'
                '        "sub_steps": []\n'
                "      }\n"
                "    ],\n"
                '    "agent_notes": "Nota opcional do agente sobre o refinamento."\n'
                "  }\n"
                "}"
            )
            is_json_response_expected = True
        else:
            system_parts.append(
                "Você é um assistente de IA focado. Responda à solicitação do usuário de forma clara e concisa. "
                "Se gerar código, use blocos de markdown padrão (```linguagem ... ```). "
                "Se a tarefa for ajudar na execução de um passo, forneça o código, os comandos ou os próximos passos detalhados para realizar esse passo específico."
            )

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
        **kwargs: Any,  # Adicionado para capturar quaisquer outros argumentos que Langchain possa passar
    ) -> Union[str, Dict[str, Any]]:
        logger.info(
            f"GeneralLLMToolAdapter: Invocada. PlanReq={is_plan_request}, RefineReq={is_refine_task_request}. "
            f"UserMsg: '{user_message[:50]}...' Kwargs: {kwargs}"
        )

        if not hasattr(self, "llm_service") or self.llm_service is None:
            return "Erro Interno: ILLMService não configurado para GeneralLLMToolAdapter."

        task_details_dto: Optional[ImplementationStep] = None
        if is_refine_task_request and task_to_refine_details_json:
            try:
                task_dict = json.loads(task_to_refine_details_json)
                task_details_dto = ImplementationStep.parse_obj(task_dict)  # Pydantic V1 parse_obj
            except (json.JSONDecodeError, TypeError, ValidationError) as e:  # ValidationError de pydantic.v1
                logger.error(f"Erro ao decodificar/validar task_to_refine_details_json: {e}")
                return f"Erro de Formato: Formato inválido para task_to_refine_details_json: {e}"

        prompt_details_for_tool_llm = self._build_tool_llm_prompt_details(
            user_message,
            is_plan_request,
            is_refine_task_request,
            task_details_dto,
            plan_objective_for_refine,
        )

        # mypy pode reclamar aqui se llm_service for Any.
        # Se llm_service for tipado como ILLMService, e ILLMService.generate_response
        # estiver corretamente anotado, mypy não reclamará.
        llm_response_dto: LLMResponse = self.llm_service.generate_response(prompt_details_for_tool_llm)

        if llm_response_dto.is_error:
            return f"Erro da LLM da Ferramenta: {llm_response_dto.error_message or 'Erro desconhecido'}"

        raw_response_content = llm_response_dto.content

        if is_plan_request or is_refine_task_request:
            json_block = self._extract_json_block_from_llm_output(raw_response_content)
            if json_block:
                try:
                    parsed_json_output = json.loads(json_block)

                    # Validação básica da estrutura esperada
                    if isinstance(parsed_json_output, dict):
                        if is_refine_task_request:
                            if "refined_step_data" in parsed_json_output and isinstance(
                                parsed_json_output["refined_step_data"], dict
                            ):
                                logger.info("GeneralLLMTool: Retornando dict de passo refinado (wrapper).")
                                # O agente espera o wrapper {"refined_step_data": {...step_dto...}}
                                return parsed_json_output
                            else:
                                # Se a LLM retornou o passo diretamente sem o wrapper "refined_step_data"
                                # mas o conteúdo parece ser um passo, tente validá-lo e envolvê-lo.
                                # Isso é um fallback e o prompt deve ser ajustado para a LLM ser consistente.
                                try:
                                    ImplementationStep.parse_obj(parsed_json_output)  # Validar se é um passo
                                    logger.warning(
                                        "GeneralLLMTool: Passo refinado retornado sem wrapper 'refined_step_data'. Envolvendo."
                                    )
                                    return {"refined_step_data": parsed_json_output}
                                except ValidationError:
                                    logger.warning(f"GeneralLLMTool: JSON de passo refinado malformado: {json_block}")
                                    return (
                                        f"AVISO: Formato de passo refinado inesperado. Resposta: {raw_response_content}"
                                    )
                        elif is_plan_request:
                            if (
                                "implementation_steps" in parsed_json_output
                                and "project_specification" in parsed_json_output
                                and isinstance(parsed_json_output["implementation_steps"], list)
                            ):
                                logger.info("GeneralLLMTool: Retornando dict de plano de implementação.")
                                return parsed_json_output
                            else:
                                logger.warning(f"GeneralLLMTool: JSON de plano malformado: {json_block}")
                                return f"AVISO: Formato de plano inesperado. Resposta: {raw_response_content}"

                        # Se não for um pedido de plano ou refinamento, mas um JSON foi retornado
                        logger.info("GeneralLLMTool: Retornando dict JSON genérico.")
                        return parsed_json_output
                    else:  # JSON parseado não é um dict (ex: uma lista)
                        logger.info(f"GeneralLLMTool: Retornando JSON não-dict como string: {type(parsed_json_output)}")
                        return json.dumps(parsed_json_output)  # Retornar como string JSON

                except json.JSONDecodeError:
                    logger.warning(
                        f"GeneralLLMTool: Falha ao parsear JSON esperado. Resposta: {raw_response_content[:200]}"
                    )
                    return f"AVISO: Falha ao processar resposta JSON da LLM da ferramenta. Resposta: {raw_response_content}"
            else:  # Nenhum JSON claro encontrado
                logger.warning(
                    f"GeneralLLMTool: JSON esperado mas não encontrado. Resposta: {raw_response_content[:200]}"
                )
                return f"AVISO: Formato de resposta da LLM da ferramenta inesperado (JSON não encontrado). Resposta: {raw_response_content}"

        # Se não for um pedido de plano/refinamento, ou se o JSON não era esperado/encontrado, retorna o texto bruto
        return raw_response_content

    async def _arun(
        self,
        user_message: str,
        is_plan_request: bool = False,
        is_refine_task_request: bool = False,
        task_to_refine_details_json: Optional[str] = None,
        plan_objective_for_refine: Optional[str] = None,
        **kwargs: Any,  # Adicionado para capturar quaisquer outros argumentos que Langchain possa passar
    ) -> Union[str, Dict[str, Any]]:
        # Para esta ferramenta, a lógica de _run e _arun é a mesma, pois
        # a chamada a self.llm_service.generate_response é síncrona.
        # Se self.llm_service.generate_response fosse async, _arun seria diferente.
        logger.warning(
            "Execução assíncrona (_arun) da GeneralLLMToolAdapter está usando a implementação síncrona (_run)."
        )
        try:
            return self._run(
                user_message=user_message,
                is_plan_request=is_plan_request,
                is_refine_task_request=is_refine_task_request,
                task_to_refine_details_json=task_to_refine_details_json,
                plan_objective_for_refine=plan_objective_for_refine,
                **kwargs,
            )
        except Exception as e:
            logger.error(f"Erro na execução assíncrona fallback da GeneralLLMToolAdapter: {e}", exc_info=True)
            return f"Erro na execução assíncrona fallback da GeneralLLMToolAdapter: {e}"
