# dev_assistant_pro/infrastructure/llm_services/langgraph_agent_adapter.py
import json
import logging
from typing import Any, Dict, List, Optional, TypedDict

from langchain_community.tools.file_management import (
    ListDirectoryTool,
    ReadFileTool,
    WriteFileTool,
)
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool as LangChainBaseTool
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.agent_system_prompts import get_agent_system_prompt
from dev_assistant_pro.core.domain.models import (
    AgentStateModel,  # Certifique-se que este AgentStateModel tem is_file_suggestion_request
    FileContextItem,
    ImplementationStep,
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
        "ID do Passo": "id",
        "Id": "id",
        "id": "id",
        "step_id": "id",
        "Título": "title",
        "Title": "title",
        "title": "title",
        "Descrição": "description",
        "Description": "description",
        "description": "description",
        "Status": "status",
        "status": "status",
        "SubPassos": "sub_steps",
        "Sub-passos": "sub_steps",
        "sub_steps": "sub_steps",
        "NotasAgente": "agent_notes",
        "AgentNotes": "agent_notes",
        "agent_notes": "agent_notes",
    }
    status_value_map = {
        "pending": "pendente",
        "in progress": "em progresso",
        "in_progress": "em progresso",
        "completed": "concluído",
        "blocked": "bloqueado",
        "pendente": "pendente",
        "em progresso": "em progresso",
        "concluído": "concluído",
        "bloqueado": "bloqueado",
    }
    mapped_data: Dict[str, Any] = {}
    for llm_key, value in llm_step_dict.items():
        dto_key = key_map.get(llm_key, llm_key)
        if dto_key == "status" and isinstance(value, str):
            mapped_data[dto_key] = status_value_map.get(value.lower(), value)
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
        # Removido command_executor e allowed_commands_map se não usados por outras ferramentas
    ):
        self._llm_service_for_agent_config_provider = llm_service_for_agent_config_provider
        self._app_state_ref_for_context = llm_service_for_agent_config_provider  # Alias para clareza
        self._file_context_builder = file_context_builder

        # Ferramentas
        self.file_management_tools: List[LangChainBaseTool] = [
            ListDirectoryTool(callbacks=None),
            ReadFileTool(callbacks=None),
            WriteFileTool(callbacks=None, handle_validation_errors=True),
        ]
        # Adicione aqui outras ferramentas especializadas não-FS se você as tiver
        specialized_other_tools: List[LangChainBaseTool] = []

        self.tools: List[LangChainBaseTool] = (
            specialized_other_tools
            + self.file_management_tools
            + [
                GeneralLLMToolAdapter(
                    llm_service=llm_service_for_tool, file_context_builder=self._file_context_builder
                ),
            ]
        )

        unique_tools_dict: Dict[str, LangChainBaseTool] = {}
        for tool in self.tools:
            if tool.name not in unique_tools_dict:
                unique_tools_dict[tool.name] = tool
        self.tools = list(unique_tools_dict.values())

        logger.info(
            f"LangGraphAgentAdapter inicializado com as seguintes ferramentas: {[tool.name for tool in self.tools]}"
        )

        workflow = StateGraph(GraphAgentState)
        workflow.add_node("agent_router", self._agent_router_node)
        tool_executor_node = ToolNode(self.tools)
        workflow.add_node("execute_tools", tool_executor_node)
        workflow.set_entry_point("agent_router")
        workflow.add_conditional_edges("agent_router", tools_condition, {"tools": "execute_tools", END: END})
        workflow.add_edge("execute_tools", "agent_router")
        self.graph = workflow.compile()
        logger.info("LangGraphAgentAdapter: Grafo LangGraph compilado com ferramentas atualizadas.")

    def _prepare_graph_initial_state(self, agent_input_dto: AgentInput) -> GraphAgentState:
        file_context_items_for_graph_state: List[FileContextItem] = []
        active_session = self._app_state_ref_for_context.active_chat_session

        if active_session and active_session.context_file_paths:
            items, warning_messages = self._file_context_builder.build_context_from_paths(
                active_session.context_file_paths
            )
            file_context_items_for_graph_state = items
            if warning_messages:
                for warning_msg in warning_messages:
                    logger.warning(f"FileContextBuilder warning: {warning_msg}")
                    self._app_state_ref_for_context.add_console_message(text=warning_msg, tag="stderr")
            logger.debug(f"Contexto de arquivos: {len(file_context_items_for_graph_state)} itens.")
        else:
            logger.debug("Nenhum arquivo de contexto na sessão ativa.")

        project_spec_from_input: Optional[str] = None
        current_step_from_input: Optional[ImplementationStep] = None
        if agent_input_dto.intent_details:
            project_spec_from_input = agent_input_dto.intent_details.get("project_specification")
            step_dict = agent_input_dto.intent_details.get("current_step_details")
            if step_dict and isinstance(step_dict, dict):
                try:
                    current_step_from_input = ImplementationStep.model_validate(  # Pydantic V2
                        _map_llm_step_keys_to_dto_keys(step_dict)
                    )
                except Exception as e_val:
                    logger.warning(f"Falha ao validar current_step_details: {e_val}. Detalhes: {step_dict}")

        cwd_for_agent_state: Optional[str] = None
        if active_session and active_session.current_working_directory:
            cwd_for_agent_state = str(active_session.current_working_directory.resolve())
            logger.info(f"_prepare_graph_initial_state: CWD para agente: {cwd_for_agent_state}")
        else:
            logger.info("_prepare_graph_initial_state: Nenhum CWD na sessão.")

        agent_data_payload = AgentStateModel(
            messages=[],
            context_files_data=file_context_items_for_graph_state,
            is_plan_generation_request=(agent_input_dto.intent == "generate_implementation_plan"),
            is_step_refinement_request=(agent_input_dto.intent == "refine_implementation_step"),
            is_step_execution_request=(agent_input_dto.intent == "execute_implementation_step"),
            is_file_suggestion_request=(agent_input_dto.intent == "suggest_context_files"),  # Popula a nova flag
            project_specification=project_spec_from_input,
            current_step_details=current_step_from_input,
            current_working_directory=cwd_for_agent_state,
        )
        initial_graph_state: GraphAgentState = {
            "messages": [HumanMessage(content=agent_input_dto.user_message)],
            "agent_data": agent_data_payload,
        }
        return initial_graph_state

    def _get_current_system_message_object(self, current_graph_state: GraphAgentState) -> SystemMessage:
        agent_data_dto = current_graph_state["agent_data"]
        system_prompt_string_content = get_agent_system_prompt(
            tool_descriptions="\n".join([f"- {tool.name}: {tool.description}" for tool in self.tools]),
            context_files_data=agent_data_dto.context_files_data,
            is_plan_generation_request=agent_data_dto.is_plan_generation_request,
            is_step_refinement_request=agent_data_dto.is_step_refinement_request,
            is_step_execution_request=agent_data_dto.is_step_execution_request,
            is_file_suggestion_request=agent_data_dto.is_file_suggestion_request,  # Passa a nova flag
            project_specification=agent_data_dto.project_specification,
            current_step_details=agent_data_dto.current_step_details,
            current_working_directory=agent_data_dto.current_working_directory,
        )
        return SystemMessage(content=system_prompt_string_content)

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
            logger.debug("SystemMessage existente está correta. Usando lista como está.")
            messages_for_llm = list(current_messages_from_state)

        if len(messages_for_llm) > 1 and isinstance(messages_for_llm[-1], ToolMessage):
            last_tool_message = messages_for_llm[-1]
            is_error_in_tool_content = False
            if isinstance(last_tool_message.content, str):
                content_lower = last_tool_message.content.lower()
                error_keywords = [
                    "erro:",
                    "error:",
                    "não é um comando permitido",
                    "comando não encontrado",
                    "falha ao",
                    "formato inválido",
                    "validationerror",
                ]
                if any(keyword in content_lower for keyword in error_keywords):
                    is_error_in_tool_content = True

            logger.debug(
                f"_agent_router_node: Última msg é ToolMessage. Conteúdo: '{str(last_tool_message.content)[:150]}...'. is_error_in_tool_content: {is_error_in_tool_content}"
            )
            if is_error_in_tool_content:
                logger.warning(
                    f"_agent_router_node: Erro da ferramenta detectado: '{last_tool_message.content}'. Respondendo."
                )
                response_to_user = f"Problema com ferramenta: {last_tool_message.content}"
                ai_response = AIMessage(content=response_to_user, tool_calls=[])
                return {"messages": messages_for_llm + [ai_response], "agent_data": state["agent_data"]}

        active_config = self._app_state_ref_for_context.application_config  # Renomeado para clareza
        if not active_config:
            logger.error("_agent_router_node: AppConfig não disponível.")
            err_msg = AIMessage(
                content="Erro Crítico: Config da app não disponível.", additional_kwargs={"is_error": True}
            )
            return {"messages": messages_for_llm + [err_msg], "agent_data": state["agent_data"]}

        active_provider_name = active_config.active_llm_provider_name
        provider_config_dto = active_config.llm_provider_configs.get(active_provider_name)
        if not provider_config_dto:
            logger.error(f"_agent_router_node: Config para LLM '{active_provider_name}' não encontrada.")
            err_msg = AIMessage(
                content=f"Erro Crítico: Config para LLM '{active_provider_name}' não encontrada.",
                additional_kwargs={"is_error": True},
            )
            return {"messages": messages_for_llm + [err_msg], "agent_data": state["agent_data"]}

        try:
            agent_llm = create_llm_chat_model(active_provider_name, provider_config_dto)
            agent_llm_with_tools = agent_llm.bind_tools(self.tools)
        except Exception as e_model:
            logger.error(f"_agent_router_node: Erro ao criar LLM: {e_model}", exc_info=True)
            err_msg = AIMessage(
                content=f"Erro Crítico: Falha ao setup LLM: {e_model}", additional_kwargs={"is_error": True}
            )
            return {"messages": messages_for_llm + [err_msg], "agent_data": state["agent_data"]}

        messages_for_llm_final_call = list(messages_for_llm)
        if (
            len(messages_for_llm_final_call) > 1
            and isinstance(messages_for_llm_final_call[-1], ToolMessage)
            and active_provider_name == "Google Gemini"
        ):
            last_tool_msg_for_hack = messages_for_llm_final_call[-1]
            # A checagem de erro já aconteceu. Esta é uma ToolMessage de sucesso.
            tool_name = last_tool_msg_for_hack.name if hasattr(last_tool_msg_for_hack, "name") else "ferramenta"
            hack_content = (
                f"Resultado da ferramenta '{tool_name}' foi: '{str(last_tool_msg_for_hack.content)[:300]}'. "
                "Analise e continue."
            )
            messages_for_llm_final_call.append(HumanMessage(content=hack_content))
            logger.warning(f"_agent_router_node: GEMINI HACK aplicado: '{hack_content[:100]}...'")

        logger.debug(
            f"_agent_router_node: Mensagens ENVIADAS para LLM ({active_provider_name}): "
            f"{[msg.type + ': ' + str(msg.content)[:70] + (' (TC)' if hasattr(msg, 'tool_calls') and msg.tool_calls else '') for msg in messages_for_llm_final_call]}"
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
                logger.critical("ERRO GEMINI: 'contents not specified'.")
            err_msg_content = f"Erro interno do agente (LLM invoke): {str(e_invoke)[:150]}"
            error_ai_msg = AIMessage(content=err_msg_content, additional_kwargs={"is_error": True})
            return {"messages": messages_for_llm + [error_ai_msg], "agent_data": state["agent_data"]}

    def _process_parsed_dict_content(self, parsed_dict: dict, agent_data_dto: Optional[AgentStateModel]) -> AgentOutput:
        if not agent_data_dto:
            logger.warning("Parse (dict): agent_data_dto é None. Tratando como JSON genérico.")
            return AgentOutput(response_payload=parsed_dict)

        if agent_data_dto.is_step_refinement_request:
            logger.debug("Parse (dict): Intenção é is_step_refinement_request.")
            data_source = parsed_dict
            if "refined_step_data" in parsed_dict and isinstance(parsed_dict["refined_step_data"], dict):
                data_source = parsed_dict["refined_step_data"]
                logger.info("Parse (dict): Usando dados de 'refined_step_data'.")

            if "id" in data_source and ("title" in data_source or "description" in data_source):  # Checagem mínima
                logger.info("Parse (dict): JSON parece ser um PASSO REFINADO. Mapeando chaves...")
                normalized_step_data = _map_llm_step_keys_to_dto_keys(data_source)
                # Para retornar o wrapper se ele existia no original:
                if "refined_step_data" in parsed_dict:
                    return AgentOutput(response_payload={"refined_step_data": normalized_step_data})
                return AgentOutput(response_payload=normalized_step_data)
            else:
                error_msg = "Erro: Resposta para refinamento de passo não continha 'refined_step_data' válido ou um objeto de passo válido."
                logger.error(f"{error_msg} Dicionário recebido: {str(parsed_dict)[:200]}")
                return AgentOutput(response_payload=Exception(f"{error_msg} Resposta: {str(parsed_dict)[:100]}"))

        elif agent_data_dto.is_plan_generation_request:
            logger.debug("Parse (dict): Intenção é is_plan_generation_request.")
            if "implementation_steps" in parsed_dict and "project_specification" in parsed_dict:
                logger.info("Parse (dict): JSON é um PLANO. Mapeando chaves...")
                plan_data_mapped = {"project_specification": parsed_dict["project_specification"]}
                mapped_steps = []
                for step_llm in parsed_dict.get("implementation_steps", []):
                    if isinstance(step_llm, dict):
                        mapped_steps.append(_map_llm_step_keys_to_dto_keys(step_llm))
                plan_data_mapped["implementation_steps"] = mapped_steps
                return AgentOutput(response_payload=plan_data_mapped)
            else:
                error_msg = "Erro: Resposta para geração de plano não continha 'implementation_steps' e 'project_specification'."
                logger.error(f"{error_msg} Dicionário recebido: {str(parsed_dict)[:200]}")
                return AgentOutput(response_payload=Exception(f"{error_msg} Resposta: {str(parsed_dict)[:100]}"))

        logger.debug(
            f"Parse (dict): Nenhuma intenção específica. Retornando como dicionário genérico: {str(parsed_dict)[:100]}"
        )
        return AgentOutput(response_payload=parsed_dict)

    def _process_ai_message_string_content(
        self, content_str: str, agent_data_dto: Optional[AgentStateModel]
    ) -> AgentOutput:
        extracted_json_str = GeneralLLMToolAdapter._extract_json_block_from_llm_output(content_str)
        if extracted_json_str:
            try:
                parsed_data = json.loads(extracted_json_str)
                if isinstance(parsed_data, dict):
                    return self._process_parsed_dict_content(parsed_data, agent_data_dto)
                else:
                    if agent_data_dto and (
                        agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request
                    ):
                        error_msg = "Erro: JSON parseado não é dicionário para [plano/passo]."
                        logger.error(f"{error_msg} Conteúdo: {str(parsed_data)[:200]}")
                        return AgentOutput(
                            response_payload=Exception(f"{error_msg} Resposta: {str(parsed_data)[:100]}")
                        )
                    return AgentOutput(response_payload=parsed_data)
            except json.JSONDecodeError as e_json:
                if agent_data_dto and (
                    agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request
                ):
                    error_msg = "Erro: Falha ao parsear JSON para [plano/passo]."
                    logger.error(f"{error_msg} Erro: {e_json}. Original: {content_str[:200]}")
                    return AgentOutput(response_payload=Exception(f"{error_msg} Resposta: {content_str[:100]}"))
                logger.warning(f"Falha ao decodificar JSON (não obrigatório): {e_json}. Retornando str.")
                return AgentOutput(response_payload=content_str)
        else:  # Não foi possível extrair JSON
            if agent_data_dto and (
                agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request
            ):
                error_msg = "Erro: Bloco JSON não encontrado para [plano/passo]."
                logger.error(f"{error_msg} Original: {content_str[:200]}")
                return AgentOutput(response_payload=Exception(f"{error_msg} Resposta: {content_str[:100]}"))
            return AgentOutput(response_payload=content_str)

    def _handle_ai_message_output(
        self, ai_message: AIMessage, agent_data_dto: Optional[AgentStateModel]
    ) -> AgentOutput:
        if ai_message.additional_kwargs.get("is_error"):
            return AgentOutput(response_payload=Exception(f"Erro do Agente (sinalizado): {ai_message.content}"))
        if ai_message.tool_calls:
            logger.warning("Parse: Grafo terminou com AIMessage com tool_calls. Incompleto.")
            return AgentOutput(response_payload=Exception("Erro: Fluxo de ferramentas incompleto."))

        final_content_from_ai = ai_message.content
        logger.info(f"Parse: Usando conteúdo da AIMessage final: '{str(final_content_from_ai)[:100]}...'")
        if isinstance(final_content_from_ai, str):
            return self._process_ai_message_string_content(final_content_from_ai, agent_data_dto)
        elif isinstance(final_content_from_ai, dict):
            return self._process_parsed_dict_content(final_content_from_ai, agent_data_dto)

        logger.warning(
            f"Parse: Conteúdo AIMessage tipo inesperado '{type(final_content_from_ai)}'. Convertendo para str."
        )
        return AgentOutput(response_payload=str(final_content_from_ai))

    def _parse_graph_final_output(self, final_graph_state: GraphAgentState) -> AgentOutput:
        logger.debug(f"Analisando {len(final_graph_state.get('messages', []))} mensagens para resposta final.")
        messages_history = final_graph_state.get("messages", [])
        agent_data_dto = final_graph_state.get("agent_data")

        if not messages_history:
            return AgentOutput(response_payload=Exception("Erro: Histórico de mensagens vazio."))
        last_msg_obj = messages_history[-1]

        if isinstance(last_msg_obj, AIMessage):
            return self._handle_ai_message_output(last_msg_obj, agent_data_dto)
        if isinstance(last_msg_obj, ToolMessage):
            logger.warning("Parse: Grafo terminou com ToolMessage. AI não deu parecer final.")
            tool_content_any = last_msg_obj.content
            tool_name = last_msg_obj.name
            if (
                tool_name == "general_llm_call"
                and isinstance(tool_content_any, str)
                and agent_data_dto
                and (agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request)
            ):
                logger.info(f"Parse: ToolMessage de '{tool_name}' (plano/passo) pode ser JSON.")
                return self._process_ai_message_string_content(tool_content_any, agent_data_dto)

            if isinstance(tool_content_any, str):  # Tenta parsear outros resultados de ferramenta como JSON
                try:
                    return AgentOutput(response_payload=json.loads(tool_content_any))
                except json.JSONDecodeError:
                    return AgentOutput(response_payload=tool_content_any)
            elif isinstance(tool_content_any, dict):
                return AgentOutput(response_payload=tool_content_any)
            return AgentOutput(response_payload=str(tool_content_any))

        logger.error(f"Parse: Tipo de mensagem final inesperado: {type(last_msg_obj)}")
        return AgentOutput(response_payload=Exception("Erro: Resposta final do agente não determinada."))

    async def invoke_agent(self, agent_input_dto: AgentInput) -> AgentOutput:
        logger.debug(
            f"LangGraphAgentAdapter: Invocando agente: Intent='{agent_input_dto.intent}', Msg='{agent_input_dto.user_message[:50]}...'"
        )
        initial_graph_state: GraphAgentState = self._prepare_graph_initial_state(agent_input_dto)
        try:
            config = {"recursion_limit": 25}  # Aumentado limite de recursão
            final_output_any = await self.graph.ainvoke(initial_graph_state, config=config)

            if (
                isinstance(final_output_any, dict)
                and "messages" in final_output_any
                and "agent_data" in final_output_any
                and isinstance(final_output_any["agent_data"], AgentStateModel)
            ):
                from typing import cast

                return self._parse_graph_final_output(cast(GraphAgentState, final_output_any))
            else:
                logger.error(
                    f"Estado final do grafo inesperado: {type(final_output_any)}. Conteúdo: {str(final_output_any)[:200]}"
                )
                return AgentOutput(response_payload=Exception("Erro: Formato de estado final do grafo inesperado."))
        except Exception as e:
            logger.error(f"Erro crítico ao invocar grafo: {e}", exc_info=True)
            return AgentOutput(response_payload=e)
