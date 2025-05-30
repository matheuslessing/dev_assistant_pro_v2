# dev_assistant_pro/infrastructure/llm_services/langgraph_agent_adapter.py
import asyncio
import json
import logging
from typing import Any, Dict, List, Optional, TypedDict

from langchain_community.tools.file_management import (
    ListDirectoryTool,
    ReadFileTool,
    WriteFileTool,
)

# FileDeleteTool, # Considerar adicionar depois, com cautela
# MoveFileTool,   # Considerar adicionar depois
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool as LangChainBaseTool
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.agent_system_prompts import get_agent_system_prompt
from dev_assistant_pro.core.domain.models import (
    AgentStateModel,
    FileContextItem,
    ImplementationStep,  # Adicionado FileContextItem
)
from dev_assistant_pro.core.domain.ports import (
    AgentInput,
    AgentOutput,
    IAgentService,
    IFileContextBuilder,
    ILLMService,
)

from .agent_tools.general_llm_tool_adapter import GeneralLLMToolAdapter
from .llm_model_factory import create_llm_chat_model

logger = logging.getLogger("DevAssistantApp.Infrastructure")


class GraphAgentState(TypedDict):
    messages: List[BaseMessage]
    agent_data: AgentStateModel


def _map_llm_step_keys_to_dto_keys(llm_step_dict: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(llm_step_dict, dict):
        return llm_step_dict

    key_map = {
        "ID": "id",
        "ID do Passo": "id",  # Já presente
        "Id": "id",
        "id": "id",
        "Título": "title",
        "Title": "title",  # Já presente
        "title": "title",
        "Descrição": "description",
        "Description": "description",  # Já presente
        "description": "description",
        "Status": "status",  # Já presente
        "status": "status",
        "SubPassos": "sub_steps",
        "Sub-passos": "sub_steps",  # Já presente
        "sub_steps": "sub_steps",
        "NotasAgente": "agent_notes",
        "AgentNotes": "agent_notes",  # Já presente
        "agent_notes": "agent_notes",
        # Adicionar mapeamentos específicos que o LLM possa usar para 'id' e 'title' se necessário
        "step_id": "id",  # Adicionado para o caso do refinamento de passo
    }

    # Mapeamento de valores de status
    status_value_map = {
        "pending": "pendente",
        "in progress": "em progresso",
        "in_progress": "em progresso",  # Caso o LLM use underscore
        "completed": "concluído",
        "blocked": "bloqueado",
        # Adicionar os valores em português para garantir que não sejam alterados se já estiverem corretos
        "pendente": "pendente",
        "em progresso": "em progresso",
        "concluído": "concluído",
        "bloqueado": "bloqueado",
    }

    mapped_data: Dict[str, Any] = {}

    for llm_key, value in llm_step_dict.items():
        dto_key = key_map.get(llm_key, llm_key)  # Usa a chave original se não estiver no mapa

        if dto_key == "status" and isinstance(value, str):
            # Converte o valor do status se estiver no status_value_map
            mapped_data[dto_key] = status_value_map.get(value.lower(), value)  # Converte para minúsculo para o match
        elif dto_key == "sub_steps" and isinstance(value, list):
            mapped_data[dto_key] = [
                _map_llm_step_keys_to_dto_keys(sub_step) for sub_step in value if isinstance(sub_step, dict)
            ]
        else:
            mapped_data[dto_key] = value
    return mapped_data


class LangGraphAgentAdapter(IAgentService):
    def __init__(
        self,
        llm_service_for_agent_config_provider: AppState,
        llm_service_for_tool: ILLMService,
        file_context_builder: IFileContextBuilder,
    ):
        self._llm_service_for_agent_config_provider = llm_service_for_agent_config_provider
        self._app_state_ref_for_context = llm_service_for_agent_config_provider
        self._file_context_builder = file_context_builder  # Store injected instance

        self.file_management_tools: List[LangChainBaseTool] = [ListDirectoryTool(), ReadFileTool(), WriteFileTool()]

        self.tools: List[LangChainBaseTool] = self.file_management_tools + [
            GeneralLLMToolAdapter(llm_service=llm_service_for_tool, file_context_builder=file_context_builder),
        ]

        unique_tools_dict: Dict[str, LangChainBaseTool] = {}
        for tool in self.tools:
            if tool.name not in unique_tools_dict:
                unique_tools_dict[tool.name] = tool
        self.tools = list(unique_tools_dict.values())

        workflow = StateGraph(GraphAgentState)
        workflow.add_node("agent_router", self._agent_router_node)
        tool_executor_node = ToolNode(self.tools)
        workflow.add_node("execute_tools", tool_executor_node)
        workflow.set_entry_point("agent_router")
        workflow.add_conditional_edges("agent_router", tools_condition, {"tools": "execute_tools", END: END})
        workflow.add_edge("execute_tools", "agent_router")
        self.graph = workflow.compile()
        logger.info("LangGraphAgentAdapter: Grafo LangGraph compilado.")

    def _prepare_graph_initial_state(self, agent_input_dto: AgentInput) -> GraphAgentState:
        file_context_items_for_graph_state: List[FileContextItem] = []
        # self._app_state_ref_for_context é o AppState
        active_session = self._app_state_ref_for_context.active_chat_session

        if active_session and active_session.context_file_paths:
            logger.debug(f"Preparando contexto de arquivos para o agente: {active_session.context_file_paths}")

            items, warning_messages_from_builder = self._file_context_builder.build_context_from_paths(
                active_session.context_file_paths
            )
            file_context_items_for_graph_state = items

            if warning_messages_from_builder:
                for warning_msg in warning_messages_from_builder:
                    logger.warning(f"FileContextBuilder warning for agent context: {warning_msg}")
                    # Adicionar aviso ao console da UI via AppState
                    # self._app_state_ref_for_context é o AppState
                    self._app_state_ref_for_context.add_console_message(
                        text=warning_msg, tag="stderr"
                    )  # Usar stderr para avisos

            logger.debug(f"Contexto de arquivos construído: {len(file_context_items_for_graph_state)} itens.")
        else:
            logger.debug("Nenhum arquivo de contexto na sessão ativa para o agente.")

        project_spec_from_input: Optional[str] = None
        current_step_from_input: Optional[ImplementationStep] = None

        if agent_input_dto.intent_details:
            project_spec_from_input = agent_input_dto.intent_details.get("project_specification")
            step_dict = agent_input_dto.intent_details.get("current_step_details")
            if step_dict and isinstance(step_dict, dict):
                try:
                    mapped_step_dict = _map_llm_step_keys_to_dto_keys(step_dict)
                    current_step_from_input = ImplementationStep.parse_obj(mapped_step_dict)
                except Exception as e_val:
                    logger.warning(
                        f"Não foi possível validar current_step_details do input: {e_val}. Detalhes: {step_dict}"
                    )
        cwd_for_agent_state: Optional[str] = None
        if active_session and active_session.current_working_directory:
            cwd_for_agent_state = str(
                active_session.current_working_directory.resolve()
            )  # Usar resolve() para caminho absoluto
            logger.info(
                f"_prepare_graph_initial_state: CWD da sessão ativa para o agente: {cwd_for_agent_state}"
            )  # Adicionar Log
        else:
            logger.info("_prepare_graph_initial_state: Nenhum CWD na sessão ativa ou sessão inativa.")

        agent_data_payload = AgentStateModel(
            messages=[],
            context_files_data=file_context_items_for_graph_state,
            is_plan_generation_request=(agent_input_dto.intent == "generate_implementation_plan"),
            is_step_refinement_request=(agent_input_dto.intent == "refine_implementation_step"),
            is_step_execution_request=(agent_input_dto.intent == "execute_implementation_step"),
            project_specification=project_spec_from_input,
            current_step_details=current_step_from_input,
            current_working_directory=cwd_for_agent_state,
        )

        initial_graph_state: GraphAgentState = {
            "messages": [HumanMessage(content=agent_input_dto.user_message)],
            "agent_data": agent_data_payload,
        }
        return initial_graph_state

    def _construct_agent_system_message(self, current_graph_state: GraphAgentState) -> SystemMessage:
        agent_data_dto = current_graph_state["agent_data"]
        # context_files_data já está populado em agent_data_dto por _prepare_graph_initial_state

        system_prompt_content = get_agent_system_prompt(
            tool_descriptions="\n".join([f"- {tool.name}: {tool.description}" for tool in self.tools]),
            context_files_data=agent_data_dto.context_files_data,
            is_plan_generation_request=agent_data_dto.is_plan_generation_request,
            is_step_refinement_request=agent_data_dto.is_step_refinement_request,
            is_step_execution_request=agent_data_dto.is_step_execution_request,
            project_specification=agent_data_dto.project_specification,
            current_step_details=agent_data_dto.current_step_details,
            current_working_directory=agent_data_dto.current_working_directory,
            is_file_suggestion_request=agent_data_dto.is_file_suggestion_request,
        )
        return SystemMessage(content=system_prompt_content)

    def _agent_router_node(self, state: GraphAgentState) -> Dict[str, Any]:
        logger.debug("LangGraphAgentAdapter: Nó agent_router...")

        current_messages_from_state = list(state.get("messages", []))

        desired_system_message_obj = self._get_current_system_message_object(state)

        messages_for_llm: List[BaseMessage]

        if (
            not current_messages_from_state
            or not isinstance(current_messages_from_state[0], SystemMessage)
            or current_messages_from_state[0].content != desired_system_message_obj.content
        ):
            logger.debug("SystemMessage atualizada/adicionada no início de messages_for_llm.")
            temp_messages = [msg for msg in current_messages_from_state if not isinstance(msg, SystemMessage)]
            messages_for_llm = [desired_system_message_obj] + temp_messages
        else:
            logger.debug("SystemMessage existente está correta e é a primeira. Usando lista de mensagens como está.")
            messages_for_llm = list(current_messages_from_state)

            # 2. Checa se a última mensagem é uma ToolMessage indicando um erro da ferramenta
        #    e retorna diretamente uma AIMessage para o usuário, sem chamar o LLM.
        if len(messages_for_llm) > 1 and isinstance(messages_for_llm[-1], ToolMessage):
            last_tool_message = messages_for_llm[-1]
            is_error_in_tool_message_content = False
            if isinstance(last_tool_message.content, str):
                content_lower = last_tool_message.content.lower()
                if (
                    "erro:" in content_lower
                    or "error:" in content_lower
                    or "não é um comando permitido" in content_lower
                    or "comando não encontrado" in content_lower
                    or "falha ao" in content_lower
                ):
                    is_error_in_tool_message_content = True

            logger.debug(
                f"_agent_router_node: Última mensagem é ToolMessage. "
                f"Conteúdo: '{str(last_tool_message.content)[:150]}...'. "
                f"is_error_in_tool_message_content: {is_error_in_tool_message_content}"
            )

            if is_error_in_tool_message_content:
                logger.warning(
                    f"_agent_router_node: Última mensagem é um erro claro da ferramenta: "
                    f"'{last_tool_message.content}'. Não chamando LLM, respondendo diretamente."
                )
                response_to_user = (
                    f"Ocorreu um problema ao tentar usar uma ferramenta interna. "
                    f"Detalhes: {last_tool_message.content}"
                )
                ai_error_response_message = AIMessage(content=response_to_user, tool_calls=[])
                return {"messages": messages_for_llm + [ai_error_response_message], "agent_data": state["agent_data"]}

            # 3. Obter configuração do LLM
        active_config = self._llm_service_for_agent_config_provider.application_config
        if not active_config:
            logger.error("_agent_router_node: Configuração da aplicação não disponível para o agente.")
            error_message = AIMessage(
                content="Erro Crítico: Configuração da aplicação não disponível.", additional_kwargs={"is_error": True}
            )
            return {"messages": messages_for_llm + [error_message], "agent_data": state["agent_data"]}

        active_provider_name = active_config.active_llm_provider_name
        provider_config_dto = active_config.llm_provider_configs.get(active_provider_name)

        if not provider_config_dto:
            logger.error(
                f"_agent_router_node: Configuração para o provedor LLM '{active_provider_name}' não encontrada."
            )
            error_message = AIMessage(
                content=f"Erro Crítico: Configuração para o provedor LLM '{active_provider_name}' não encontrada.",
                additional_kwargs={"is_error": True},
            )
            return {"messages": messages_for_llm + [error_message], "agent_data": state["agent_data"]}

        # 4. Preparar LLM com ferramentas
        try:
            agent_llm = create_llm_chat_model(active_provider_name, provider_config_dto)
            agent_llm_with_tools = agent_llm.bind_tools(self.tools)
        except Exception as e_model:
            logger.error(f"_agent_router_node: Erro ao criar LLM para o agente: {e_model}", exc_info=True)
            error_message = AIMessage(
                content=f"Erro Crítico: Falha ao configurar o modelo LLM do agente: {e_model}",
                additional_kwargs={"is_error": True},
            )
            return {"messages": messages_for_llm + [error_message], "agent_data": state["agent_data"]}

        # 5. Aplicar HACK para Gemini se a última mensagem for ToolMessage (de sucesso)
        messages_for_llm_final_call = list(messages_for_llm)

        if (
            len(messages_for_llm_final_call) > 1
            and isinstance(messages_for_llm_final_call[-1], ToolMessage)
            and active_provider_name == "Google Gemini"
        ):
            last_tool_message_for_hack = messages_for_llm_final_call[-1]
            tool_name_for_hack = (
                last_tool_message_for_hack.name if hasattr(last_tool_message_for_hack, "name") else "ferramenta"
            )
            tool_content_for_hack = str(last_tool_message_for_hack.content)

            # Instrução mais clara para o LLM sobre como processar a saída do comando de listagem
            if "listar arquivos" in tool_name_for_hack.lower():  # Type[Ignore]
                hack_human_message_content = (
                    f"A ferramenta '{tool_name_for_hack}' foi executada e listou os arquivos/pastas. "
                    f"A saída bruta da ferramenta é:\n```text\n{tool_content_for_hack[:1500]}\n```\n"  # Limita o tamanho da saída bruta no prompt
                    "Por favor, analise esta saída, ignore cabeçalhos e informações de volume, e me diga quais são os principais arquivos e pastas listados. "
                    "Depois, prossiga com a tarefa original com base na conversa anterior e nesta listagem de arquivos."
                )
            else:  # Para outras ferramentas, uma mensagem mais genérica
                hack_human_message_content = (
                    f"Resultado da ferramenta '{tool_name_for_hack}' recebido. "
                    f"Conteúdo do resultado (resumido): {tool_content_for_hack[:300]}. "
                    "Analise este resultado e continue a tarefa com base na conversa anterior e neste novo dado."
                )
            messages_for_llm_final_call.append(HumanMessage(content=hack_human_message_content))
            logger.warning(
                f"_agent_router_node: GEMINI HACK aplicado. Adicionada HumanMessage artificial após ToolMessage: "
                f"'{hack_human_message_content[:100]}...'"
            )

        # 6. Invocar LLM
        logger.debug(
            f"_agent_router_node: Mensagens SENDO ENVIADAS para LLM (Provedor: {active_provider_name}): "
            f"{[msg.type + ': ' + str(msg.content)[:70] + (' (tool_calls)' if hasattr(msg, 'tool_calls') and msg.tool_calls else '') for msg in messages_for_llm_final_call]}"
        )
        try:
            ai_response_message = agent_llm_with_tools.invoke(messages_for_llm_final_call)
            logger.debug(f"_agent_router_node: Resposta da LLM: {str(ai_response_message)[:150]}...")
            return {"messages": messages_for_llm_final_call + [ai_response_message], "agent_data": state["agent_data"]}
        except Exception as e_invoke:
            logger.error(f"_agent_router_node: Erro ao invocar LLM: {e_invoke}", exc_info=True)
            if (
                "GenerateContentRequest.contents: contents is not specified" in str(e_invoke)
                and active_provider_name == "Google Gemini"
            ):
                logger.critical(
                    "ERRO PERSISTENTE COM GEMINI: 'contents is not specified' mesmo após HACK. A sequência de mensagens pode ainda ser incompatível com a API do Gemini via LangChain."
                )

            error_message_content = f"Erro interno do agente ao contatar o LLM: {str(e_invoke)[:150]}"
            error_ai_msg = AIMessage(content=error_message_content, additional_kwargs={"is_error": True})
            # Retorna com messages_for_llm (sem o hack, se o hack causou ou não preveniu o erro)
            return {"messages": messages_for_llm + [error_ai_msg], "agent_data": state["agent_data"]}

    def _process_parsed_dict_content(self, parsed_dict: dict, agent_data_dto: Optional[AgentStateModel]) -> AgentOutput:
        """
        Processa um dicionário já parseado para identificar se é um plano,
        um passo refinado (com ou sem wrapper), ou outro JSON.
        Aplica normalização de chaves e retorna o AgentOutput apropriado.
        """
        # CASO A: Agente retornou JSON com o wrapper "refined_step_data"
        if (
            agent_data_dto
            and agent_data_dto.is_step_refinement_request
            and "refined_step_data" in parsed_dict
            and isinstance(parsed_dict["refined_step_data"], dict)
        ):
            logger.info("Parse (dict): JSON com wrapper 'refined_step_data'. Mapeando chaves internas...")
            internal_step_data_llm = parsed_dict["refined_step_data"]
            normalized_internal_step_data = _map_llm_step_keys_to_dto_keys(internal_step_data_llm)
            return AgentOutput(response_payload={"refined_step_data": normalized_internal_step_data})

        # CASO B: Agente retornou um PLANO
        elif (
            agent_data_dto
            and agent_data_dto.is_plan_generation_request
            and "implementation_steps" in parsed_dict
            and "project_specification" in parsed_dict
        ):
            logger.info("Parse (dict): JSON é um PLANO. Mapeando chaves...")
            plan_data_mapped = {"project_specification": parsed_dict["project_specification"]}
            mapped_steps = []
            for step_llm in parsed_dict.get("implementation_steps", []):
                if isinstance(step_llm, dict):
                    mapped_steps.append(_map_llm_step_keys_to_dto_keys(step_llm))
            plan_data_mapped["implementation_steps"] = mapped_steps
            return AgentOutput(response_payload=plan_data_mapped)

        # CASO C: Agente retornou um PASSO REFINADO DIRETAMENTE (sem wrapper)
        elif (
            agent_data_dto
            and agent_data_dto.is_step_refinement_request
            and "id" in parsed_dict
            and "title" in parsed_dict
        ):
            logger.info("Parse (dict): JSON é um PASSO REFINADO (direto, sem wrapper). Mapeando chaves...")
            mapped_step_dict = _map_llm_step_keys_to_dto_keys(parsed_dict)
            return AgentOutput(response_payload=mapped_step_dict)

        # CASO D: Outro JSON (não plano, não passo refinado com wrapper, não passo refinado direto)
        logger.debug(
            f"Parse (dict): JSON não é plano/passo esperado com estrutura conhecida, retornando como dict: {str(parsed_dict)[:100]}"
        )
        return AgentOutput(response_payload=parsed_dict)

    def _process_ai_message_string_content(
        self, content_str: str, agent_data_dto: Optional[AgentStateModel]
    ) -> AgentOutput:
        """
        Processa o conteúdo string de uma AIMessage, tentando extrair e
        parsear JSON, e então processar o dicionário resultante.
        """
        extracted_json_str = GeneralLLMToolAdapter._extract_json_block_from_llm_output(content_str)

        if extracted_json_str:
            try:
                parsed_data = json.loads(extracted_json_str)

                if isinstance(parsed_data, dict):
                    # Delega para o método que processa dicionários
                    return self._process_parsed_dict_content(parsed_data, agent_data_dto)
                else:  # JSON parseado mas não é dict (ex: uma lista)
                    if agent_data_dto and (
                        agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request
                    ):
                        # Se esperávamos um dict (plano/passo) e recebemos outra estrutura JSON
                        error_msg = "Erro: Agente retornou um JSON, mas não no formato de dicionário esperado para [plano/passo]."
                        logger.error(f"{error_msg} Conteúdo: {str(parsed_data)[:200]}")
                        return AgentOutput(
                            response_payload=Exception(f"{error_msg} Resposta: {str(parsed_data)[:100]}")
                        )
                    else:  # JSON não-dict, e não era esperado um dict específico
                        return AgentOutput(response_payload=parsed_data)
            except json.JSONDecodeError as e_json:
                if agent_data_dto and (
                    agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request
                ):
                    error_msg = "Erro: Agente não retornou JSON válido para [plano/passo] conforme esperado."
                    logger.error(f"{error_msg} Erro JSONDecodeError: {e_json}. Resposta original: {content_str[:200]}")
                    return AgentOutput(response_payload=Exception(f"{error_msg} Resposta: {content_str[:100]}"))
                else:
                    logger.warning(
                        f"Falha ao tentar decodificar JSON, mas JSON não era estritamente obrigatório. Retornando string original. Erro: {e_json}"
                    )
                    return AgentOutput(response_payload=content_str)
        else:  # extracted_json_str é None
            if agent_data_dto and (
                agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request
            ):
                error_msg = "Erro: Agente não retornou um bloco JSON claro para [plano/passo] conforme esperado."
                logger.error(f"{error_msg} Resposta original: {content_str[:200]}")
                return AgentOutput(response_payload=Exception(f"{error_msg} Resposta: {content_str[:100]}"))
            else:
                return AgentOutput(response_payload=content_str)

    def _handle_ai_message_output(
        self, ai_message: AIMessage, agent_data_dto: Optional[AgentStateModel]
    ) -> AgentOutput:
        """
        Lida com a lógica de uma AIMessage como a mensagem final do grafo.
        """
        if ai_message.additional_kwargs.get("is_error"):
            return AgentOutput(response_payload=Exception(f"Erro do Agente: {ai_message.content}"))

        if ai_message.tool_calls:
            logger.warning("Parse: Grafo terminou com AIMessage contendo tool_calls. Resposta pode estar incompleta.")
            if ai_message.content and isinstance(ai_message.content, str):
                return AgentOutput(response_payload=ai_message.content)
            return AgentOutput(response_payload=Exception("Erro do Agente: Fluxo de ferramentas incompleto."))

        final_content_from_ai = ai_message.content
        logger.info(
            f"Parse: Usando conteúdo da última AIMessage (não-ferramenta): '{str(final_content_from_ai)[:100]}...'"
        )

        if isinstance(final_content_from_ai, str):
            return self._process_ai_message_string_content(final_content_from_ai, agent_data_dto)
        elif isinstance(final_content_from_ai, dict):
            logger.info("Parse: AIMessage.content já era um dicionário. Processando diretamente.")
            return self._process_parsed_dict_content(final_content_from_ai, agent_data_dto)

        # Fallback para string se for outro tipo inesperado
        logger.warning(
            f"Parse: Conteúdo da AIMessage de tipo inesperado '{type(final_content_from_ai)}'. Convertendo para string."
        )
        return AgentOutput(response_payload=str(final_content_from_ai))

    def _parse_graph_final_output(self, final_graph_state: GraphAgentState) -> AgentOutput:
        logger.debug(
            f"LangGraphAgentAdapter: Analisando {len(final_graph_state.get('messages', []))} mensagens para resposta final."
        )
        messages_history = final_graph_state.get("messages", [])
        agent_data_dto = final_graph_state.get("agent_data")

        if not messages_history:
            return AgentOutput(response_payload=Exception("Erro do Agente: Histórico de mensagens vazio."))

        last_msg_obj = messages_history[-1]

        # Caso 1: Última mensagem é uma AIMessage (com ou sem tool_calls, com ou sem erro)
        if isinstance(last_msg_obj, AIMessage):
            return self._handle_ai_message_output(last_msg_obj, agent_data_dto)

        # Caso 2: Última mensagem é uma ToolMessage (AI não deu um parecer final sobre ela)
        # A lógica original tinha a ToolMessage como penúltima. Se for a última:
        if isinstance(last_msg_obj, ToolMessage):
            logger.warning("Parse: Grafo terminou com ToolMessage. AI não forneceu resposta final sobre a ferramenta.")
            tool_content_any = last_msg_obj.content
            tool_name = last_msg_obj.name  # Pode ser útil para decidir como processar

            # Se a ferramenta for 'general_llm_call' e a intenção era plano/passo,
            # o conteúdo PODE ser um JSON que precisa ser processado similarmente a uma AIMessage.
            if (
                tool_name == "general_llm_call"
                and isinstance(tool_content_any, str)
                and agent_data_dto
                and (agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request)
            ):
                logger.info(
                    f"Parse: ToolMessage da '{tool_name}' pode conter JSON para [plano/passo]. Tentando processar."
                )
                # Reutiliza a lógica de processamento de string de AIMessage
                return self._process_ai_message_string_content(tool_content_any, agent_data_dto)

            # Para outras ferramentas ou outros conteúdos da general_llm_call,
            # podemos tentar parsear como JSON genericamente ou retornar como string.
            if isinstance(tool_content_any, str):
                try:
                    parsed_json = json.loads(tool_content_any)
                    logger.info(f"Parse: ToolMessage '{tool_name}' retornou JSON genérico.")
                    return AgentOutput(response_payload=parsed_json)
                except json.JSONDecodeError:
                    logger.info(f"Parse: ToolMessage '{tool_name}' retornou string não-JSON.")
                    return AgentOutput(response_payload=tool_content_any)
            elif isinstance(tool_content_any, dict):  # Se a ferramenta já retornou um dict
                logger.info(f"Parse: ToolMessage '{tool_name}' retornou dict.")
                return AgentOutput(response_payload=tool_content_any)
            else:  # Outros tipos
                logger.info(f"Parse: ToolMessage '{tool_name}' retornou tipo {type(tool_content_any)}.")
                return AgentOutput(response_payload=str(tool_content_any))

        # Fallback: Tipo de mensagem final inesperado
        logger.error(
            f"Parse: Não foi possível determinar a resposta final do agente. Última mensagem: {last_msg_obj.type if hasattr(last_msg_obj, 'type') else last_msg_obj}"
        )
        return AgentOutput(
            response_payload=Exception("Erro: Resposta final do agente não determinada (tipo de mensagem inesperado).")
        )

    async def invoke_agent(self, agent_input_dto: AgentInput) -> AgentOutput:
        logger.debug(
            f"LangGraphAgentAdapter: Invocando agente com input DTO: Intent='{agent_input_dto.intent}', Msg='{agent_input_dto.user_message[:50]}...'"
        )

        initial_graph_state: GraphAgentState = self._prepare_graph_initial_state(agent_input_dto)

        try:
            # LangGraph invoke/stream são síncronos por padrão.
            # Para rodar em um loop asyncio, precisamos de `graph.ainvoke` ou `graph.astream`
            # ou executar o síncrono em uma thread.
            # O código atual usa asyncio.to_thread para graph.invoke.

            # Configuração para o grafo LangGraph
            config = {"recursion_limit": 15}

            # Se o grafo LangGraph for totalmente compatível com async (ainvoke)
            if hasattr(self.graph, "ainvoke"):
                final_graph_output_any = await self.graph.ainvoke(initial_graph_state, config=config)  # type: ignore[arg-type]
            else:  # Fallback para rodar síncrono em thread
                if hasattr(asyncio, "to_thread"):
                    final_graph_output_any = await asyncio.to_thread(self.graph.invoke, initial_graph_state, config)  # type: ignore[arg-type]
                else:  # Se to_thread não estiver disponível (Python < 3.9) ou em contexto não-async
                    logger.warning(
                        "asyncio.to_thread não disponível e grafo não tem ainvoke. Executando graph.invoke de forma síncrona, pode bloquear."
                    )
                    final_graph_output_any = self.graph.invoke(initial_graph_state, config=config)  # type: ignore[arg-type]

            if (
                isinstance(final_graph_output_any, dict)
                and "messages" in final_graph_output_any
                and "agent_data" in final_graph_output_any
                and isinstance(final_graph_output_any["agent_data"], AgentStateModel)
            ):
                from typing import cast  # Para type hint

                final_graph_state_typed = cast(GraphAgentState, final_graph_output_any)
                return self._parse_graph_final_output(final_graph_state_typed)
            else:
                logger.error(
                    f"LangGraphAgentAdapter: Estado final do grafo inesperado ou malformado: {type(final_graph_output_any)}. Conteúdo: {str(final_graph_output_any)[:200]}"
                )
                return AgentOutput(
                    response_payload=Exception("Erro do Agente: Formato de estado final do grafo inesperado.")
                )

        except Exception as e:
            logger.error(f"LangGraphAgentAdapter: Erro crítico ao invocar o grafo: {e}", exc_info=True)
            return AgentOutput(response_payload=e)

    def _get_current_system_message_object(self, current_graph_state: GraphAgentState) -> SystemMessage:
        """
        Constrói e retorna o objeto SystemMessage atual com base no estado do grafo.
        """
        agent_data_dto = current_graph_state["agent_data"]

        system_prompt_string_content = get_agent_system_prompt(
            tool_descriptions="\n".join([f"- {tool.name}: {tool.description}" for tool in self.tools]),
            context_files_data=agent_data_dto.context_files_data,
            is_plan_generation_request=agent_data_dto.is_plan_generation_request,
            is_step_refinement_request=agent_data_dto.is_step_refinement_request,
            is_step_execution_request=agent_data_dto.is_step_execution_request,
            is_file_suggestion_request=agent_data_dto.is_file_suggestion_request,
            project_specification=agent_data_dto.project_specification,
            current_step_details=agent_data_dto.current_step_details,
            current_working_directory=agent_data_dto.current_working_directory,
        )
        return SystemMessage(content=system_prompt_string_content)
