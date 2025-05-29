# dev_assistant_pro/infrastructure/llm_services/langgraph_agent_adapter.py
import asyncio
import json
import logging
from typing import Any, Dict, List, Optional, TypedDict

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
    ICommandExecutor,
    IFileContextBuilder,
    ILLMService,
)

from .agent_tools.command_execution_tool_adapter import CommandExecutionToolAdapter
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

    # Preserve all keys from llm_step_dict initially, then override with mapped keys
    mapped_data: Dict[str, Any] = {**llm_step_dict}

    for llm_key, dto_key in key_map.items():
        if llm_key in llm_step_dict and llm_key != dto_key:
            # If llm_key and dto_key are different, move value and remove old llm_key
            mapped_data[dto_key] = llm_step_dict[llm_key]
            if dto_key in mapped_data and llm_key in mapped_data:  # if original dto_key was also present
                pass  # keep the value from llm_key
            if llm_key in mapped_data and llm_key != dto_key:  # remove the non-dto key if it's different
                del mapped_data[llm_key]
                # If llm_key and dto_key are same, it's already in mapped_data correctly

    # Handle sub_steps recursively
    sub_steps_llm_candidate_keys = ["sub_steps", "SubPassos", "Sub-passos"]
    sub_steps_llm = None
    actual_sub_steps_key_used = None

    for sub_key in sub_steps_llm_candidate_keys:
        if sub_key in llm_step_dict:  # Check original dict for sub-steps key
            sub_steps_llm = llm_step_dict[sub_key]
            actual_sub_steps_key_used = sub_key
            break

    if isinstance(sub_steps_llm, list):
        mapped_data["sub_steps"] = [
            _map_llm_step_keys_to_dto_keys(sub) for sub in sub_steps_llm if isinstance(sub, dict)
        ]
        # If the key used for sub_steps (e.g., "SubPassos") is different from "sub_steps", remove the old one
        if (
            actual_sub_steps_key_used
            and actual_sub_steps_key_used != "sub_steps"
            and actual_sub_steps_key_used in mapped_data
        ):
            del mapped_data[actual_sub_steps_key_used]

    elif "sub_steps" not in mapped_data:  # Ensure sub_steps exists if no candidates found
        mapped_data["sub_steps"] = []

    # Ensure essential fields are present, even if empty or None, if not already mapped
    # This part might be too aggressive if the LLM is expected to omit them
    # For now, let's assume the LLM provides them or they are optional in the DTO
    # for essential_key in ["id", "title", "description", "status"]:
    #    if essential_key not in mapped_data:
    #        mapped_data[essential_key] = None # Or appropriate default for DTO

    return mapped_data


class LangGraphAgentAdapter(IAgentService):
    def __init__(
        self,
        llm_service_for_agent_config_provider: AppState,
        llm_service_for_tool: ILLMService,
        file_context_builder: IFileContextBuilder,
        command_executor: ICommandExecutor,
        allowed_commands_map: Dict[str, Any],
    ):
        self._llm_service_for_agent_config_provider = llm_service_for_agent_config_provider
        self.allowed_commands_map = allowed_commands_map
        self._app_state_ref_for_context = llm_service_for_agent_config_provider
        self._file_context_builder = file_context_builder  # Store injected instance

        logger.info(
            f"LangGraphAgentAdapter inicializado com allowed_commands_map: {list(self.allowed_commands_map.keys())}"
        )

        self.tools: List[LangChainBaseTool] = [
            CommandExecutionToolAdapter(
                command_executor=command_executor,
                allowed_commands_map=self.allowed_commands_map,
            ),
            GeneralLLMToolAdapter(llm_service=llm_service_for_tool, file_context_builder=file_context_builder),
        ]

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
        active_session = self._app_state_ref_for_context.active_chat_session
        if active_session and active_session.context_file_paths:
            logger.debug(f"Preparando contexto de arquivos para o agente: {active_session.context_file_paths}")
            file_context_items_for_graph_state = self._file_context_builder.build_context_from_paths(
                active_session.context_file_paths
            )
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
                    # Map keys before validation if necessary, or assume they are correct from service layer
                    mapped_step_dict = _map_llm_step_keys_to_dto_keys(step_dict)
                    current_step_from_input = ImplementationStep.parse_obj(mapped_step_dict)  # Pydantic V1
                except Exception as e_val:
                    logger.warning(
                        f"Não foi possível validar current_step_details do input: {e_val}. Detalhes: {step_dict}"
                    )

        agent_data_payload = AgentStateModel(
            messages=[],  # Langchain messages are added later
            context_files_data=file_context_items_for_graph_state,
            is_plan_generation_request=(agent_input_dto.intent == "generate_implementation_plan"),
            is_step_refinement_request=(agent_input_dto.intent == "refine_implementation_step"),
            is_step_execution_request=(agent_input_dto.intent == "execute_implementation_step"),
            project_specification=project_spec_from_input,
            current_step_details=current_step_from_input,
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
        )
        return SystemMessage(content=system_prompt_content)

    def _agent_router_node(
        self, state: GraphAgentState
    ) -> Dict[str, Any]:  # Retorno pode ser Dict[str, List[BaseMessage]] ou Dict[str, AgentState]
        logger.debug("LangGraphAgentAdapter: Nó agent_router...")

        active_config = self._llm_service_for_agent_config_provider.application_config
        if not active_config:
            logger.error("Configuração da aplicação não disponível para o agente.")
            # Retornar um estado que leve ao fim com erro
            error_message = AIMessage(
                content="Erro: Configuração da aplicação não disponível.", additional_kwargs={"is_error": True}
            )
            return {"messages": state.get("messages", []) + [error_message], "agent_data": state["agent_data"]}

        active_provider_name = active_config.active_llm_provider_name
        provider_config_dto = active_config.llm_provider_configs.get(active_provider_name)

        if not provider_config_dto:
            logger.error(f"Configuração para o provedor {active_provider_name} não encontrada.")
            error_message = AIMessage(
                content=f"Erro: Configuração para {active_provider_name} não encontrada.",
                additional_kwargs={"is_error": True},
            )
            return {"messages": state.get("messages", []) + [error_message], "agent_data": state["agent_data"]}

        try:
            agent_llm = create_llm_chat_model(active_provider_name, provider_config_dto)
            agent_llm_with_tools = agent_llm.bind_tools(self.tools)
        except Exception as e_model:
            logger.error(f"Erro ao criar LLM para o agente router: {e_model}", exc_info=True)
            error_message = AIMessage(
                content=f"Erro ao configurar LLM do agente: {e_model}", additional_kwargs={"is_error": True}
            )
            return {"messages": state.get("messages", []) + [error_message], "agent_data": state["agent_data"]}

        messages_for_llm = list(state.get("messages", []))
        system_message = self._construct_agent_system_message(state)

        # Ensure system message is first and up-to-date
        if not messages_for_llm or not isinstance(messages_for_llm[0], SystemMessage):
            messages_for_llm.insert(0, system_message)
        elif messages_for_llm[0].content != system_message.content:  # Update if changed
            messages_for_llm[0] = system_message

        logger.debug(
            f"Mensagens para LLM do Agente (router): {[m.type + ': ' + str(m.content)[:60] for m in messages_for_llm]}"
        )

        try:
            ai_response_message = agent_llm_with_tools.invoke(messages_for_llm)
            logger.debug(f"Resposta da LLM do Agente (router): {str(ai_response_message)[:150]}...")
            # O estado do grafo espera que 'messages' seja atualizado
            return {"messages": messages_for_llm + [ai_response_message], "agent_data": state["agent_data"]}
        except Exception as e_invoke:
            logger.error(f"Erro no _agent_router_node ao invocar LLM: {e_invoke}", exc_info=True)
            error_message = AIMessage(
                content=f"Erro interno do agente: {e_invoke}", additional_kwargs={"is_error": True}
            )
            return {"messages": messages_for_llm + [error_message], "agent_data": state["agent_data"]}

    def _parse_graph_final_output(self, final_graph_state: GraphAgentState) -> AgentOutput:
        logger.debug(
            f"LangGraphAgentAdapter: Analisando {len(final_graph_state.get('messages', []))} mensagens para resposta final."
        )
        messages_history = final_graph_state.get("messages", [])
        agent_data_dto = final_graph_state.get("agent_data")

        if not messages_history:
            return AgentOutput(response_payload=Exception("Erro do Agente: Histórico de mensagens vazio."))

        last_msg_obj = messages_history[-1]

        if isinstance(last_msg_obj, AIMessage) and last_msg_obj.additional_kwargs.get("is_error"):
            return AgentOutput(response_payload=Exception(f"Erro do Agente: {last_msg_obj.content}"))

        # Caso 1: AIMessage com tool_calls (agente quer usar ferramenta, mas o grafo terminou?)
        # Isso não deveria acontecer se tools_condition está correto. Indica um fim prematuro.
        if isinstance(last_msg_obj, AIMessage) and last_msg_obj.tool_calls:
            logger.warning("Parse: Grafo terminou com AIMessage contendo tool_calls. Resposta pode estar incompleta.")
            # Tentar usar o conteúdo textual da AIMessage se houver.
            if last_msg_obj.content and isinstance(last_msg_obj.content, str):
                return AgentOutput(response_payload=last_msg_obj.content)
            return AgentOutput(response_payload=Exception("Erro do Agente: Fluxo de ferramentas incompleto."))

        # Caso 2: Resultado de uma ferramenta (GeneralLLMTool ou CommandExecutionTool)
        # A última mensagem é uma AIMessage que confirma/resume a saída da penúltima ToolMessage
        if len(messages_history) >= 2:
            ai_confirm_msg = messages_history[-1]
            tool_msg = messages_history[-2]

            if isinstance(tool_msg, ToolMessage):
                tool_content_any = tool_msg.content  # Pode ser str (JSON) ou dict
                tool_name = tool_msg.name

                logger.info(f"Parse: Processando ToolMessage '{tool_name}'. Conteúdo tipo: {type(tool_content_any)}")

                parsed_tool_content_dict: Optional[Dict] = None
                if isinstance(tool_content_any, str):
                    try:
                        parsed_tool_content_dict = json.loads(tool_content_any)
                    except json.JSONDecodeError:
                        logger.warning(
                            f"Conteúdo da ToolMessage ({tool_name}) não é JSON válido: {tool_content_any[:100]}"
                        )
                        # Se não for JSON, e for uma confirmação simples da AI, retorna o conteúdo da ToolMessage
                        if isinstance(ai_confirm_msg, AIMessage) and (
                            not ai_confirm_msg.content
                            or len(str(ai_confirm_msg.content).strip()) < 40
                            or any(p in str(ai_confirm_msg.content).lower() for p in ["aqui está", "feito", "ok"])
                        ):
                            return AgentOutput(response_payload=tool_content_any)

                elif isinstance(tool_content_any, dict):
                    parsed_tool_content_dict = tool_content_any

                if parsed_tool_content_dict:
                    # Checar se é um plano (gerado pela GeneralLLMTool)
                    if (
                        agent_data_dto
                        and agent_data_dto.is_plan_generation_request
                        and "implementation_steps" in parsed_tool_content_dict
                        and "project_specification" in parsed_tool_content_dict
                    ):
                        logger.info(
                            "Parse: Retornando PLANO (dict) da ToolMessage (general_llm_call). Mapeando chaves..."
                        )
                        plan_data_mapped = {"project_specification": parsed_tool_content_dict["project_specification"]}
                        mapped_steps = []
                        for step_llm in parsed_tool_content_dict.get("implementation_steps", []):
                            if isinstance(step_llm, dict):
                                mapped_steps.append(_map_llm_step_keys_to_dto_keys(step_llm))
                        plan_data_mapped["implementation_steps"] = mapped_steps
                        return AgentOutput(response_payload=plan_data_mapped)

                    # Checar se é um passo refinado (gerado pela GeneralLLMTool)
                    elif (
                        agent_data_dto
                        and agent_data_dto.is_step_refinement_request
                        and "refined_step_data" in parsed_tool_content_dict
                        and isinstance(parsed_tool_content_dict["refined_step_data"], dict)
                    ):
                        logger.info(
                            "Parse: Retornando PASSO REFINADO (dict) da ToolMessage (general_llm_call). Mapeando chaves..."
                        )
                        mapped_step_dict = _map_llm_step_keys_to_dto_keys(parsed_tool_content_dict["refined_step_data"])
                        return AgentOutput(response_payload=mapped_step_dict)

                    # Se for output de CommandExecutionTool ou outro JSON genérico da GeneralLLMTool
                    # e a AI message for apenas uma confirmação, retorne o dict da ferramenta.
                    if isinstance(ai_confirm_msg, AIMessage) and (
                        not ai_confirm_msg.content
                        or len(str(ai_confirm_msg.content).strip()) < 40
                        or any(p in str(ai_confirm_msg.content).lower() for p in ["aqui está", "feito", "ok"])
                    ):
                        logger.info(
                            f"Parse: Retornando dict da ToolMessage '{tool_name}' pois AI é confirmação genérica."
                        )
                        return AgentOutput(response_payload=parsed_tool_content_dict)

        # Caso 3: Resposta direta da LLM principal (última AIMessage sem tool_calls)
        if isinstance(last_msg_obj, AIMessage) and not last_msg_obj.tool_calls:
            final_content_from_ai = last_msg_obj.content
            logger.info(
                f"Parse: Usando conteúdo da última AIMessage (não-ferramenta): '{str(final_content_from_ai)[:100]}...'"
            )

            if isinstance(final_content_from_ai, str):
                # Tentar extrair JSON se o prompt do sistema instruiu JSON
                # O prompt do sistema é bastante específico sobre JSON para plano/passo.
                extracted_json_str = GeneralLLMToolAdapter._extract_json_block_from_llm_output(final_content_from_ai)
                if extracted_json_str:
                    try:
                        parsed_data_from_ai_str = json.loads(extracted_json_str)
                        if isinstance(parsed_data_from_ai_str, dict):
                            if (
                                agent_data_dto
                                and agent_data_dto.is_plan_generation_request
                                and "implementation_steps" in parsed_data_from_ai_str
                                and "project_specification" in parsed_data_from_ai_str
                            ):
                                logger.info("Parse: LLM Principal retornou PLANO. Mapeando chaves...")
                                plan_data_mapped = {
                                    "project_specification": parsed_data_from_ai_str["project_specification"]
                                }
                                mapped_steps = []
                                for step_llm in parsed_data_from_ai_str.get("implementation_steps", []):
                                    if isinstance(step_llm, dict):
                                        mapped_steps.append(_map_llm_step_keys_to_dto_keys(step_llm))
                                plan_data_mapped["implementation_steps"] = mapped_steps
                                return AgentOutput(response_payload=plan_data_mapped)

                            elif (
                                agent_data_dto
                                and agent_data_dto.is_step_refinement_request
                                and
                                # "refined_step_data" in parsed_data_from_ai_str and  # A LLM pode retornar o passo diretamente
                                # isinstance(parsed_data_from_ai_str["refined_step_data"], dict)
                                # Verificar se o dict parece um passo
                                "id" in parsed_data_from_ai_str
                                and "title" in parsed_data_from_ai_str
                                # and "description" in parsed_data_from_ai_str # Descrição pode ser opcional
                            ):
                                logger.info("Parse: LLM Principal retornou PASSO REFINADO (direto). Mapeando chaves...")
                                mapped_step_dict = _map_llm_step_keys_to_dto_keys(
                                    parsed_data_from_ai_str
                                )  # Mapear o dict diretamente
                                return AgentOutput(response_payload=mapped_step_dict)

                            logger.debug(
                                f"Parse: JSON da AIMessage não é plano/passo esperado, retornando como dict: {str(parsed_data_from_ai_str)[:100]}"
                            )
                            return AgentOutput(response_payload=parsed_data_from_ai_str)
                        else:  # JSON parseado não é dict
                            return AgentOutput(
                                response_payload=parsed_data_from_ai_str
                            )  # Retorna o que foi parseado (e.g. list)
                    except json.JSONDecodeError:
                        # Se não for JSON, retorna a string original
                        return AgentOutput(response_payload=final_content_from_ai)
                else:  # Não é JSON claro
                    return AgentOutput(response_payload=final_content_from_ai)  # Retorna string original

            elif isinstance(final_content_from_ai, dict):  # Se o content já for dict (raro para AIMessage.content)
                if (
                    agent_data_dto
                    and agent_data_dto.is_plan_generation_request
                    and "implementation_steps" in final_content_from_ai
                    and "project_specification" in final_content_from_ai
                ):
                    logger.info("Parse: AIMessage.content era dict de PLANO. Mapeando chaves...")
                    plan_data_mapped = {"project_specification": final_content_from_ai["project_specification"]}
                    mapped_steps = []
                    for step_llm in final_content_from_ai.get("implementation_steps", []):
                        if isinstance(step_llm, dict):
                            mapped_steps.append(_map_llm_step_keys_to_dto_keys(step_llm))
                    plan_data_mapped["implementation_steps"] = mapped_steps
                    return AgentOutput(response_payload=plan_data_mapped)

                elif (
                    agent_data_dto
                    and agent_data_dto.is_step_refinement_request
                    and "id" in final_content_from_ai
                    and "title" in final_content_from_ai
                ):
                    logger.info("Parse: AIMessage.content era dict de PASSO. Mapeando chaves...")
                    mapped_step_dict = _map_llm_step_keys_to_dto_keys(final_content_from_ai)
                    return AgentOutput(response_payload=mapped_step_dict)

                return AgentOutput(response_payload=final_content_from_ai)  # Retorna o dict como está

            # Fallback para string se for outro tipo
            return AgentOutput(response_payload=str(final_content_from_ai))

        # Fallback: se a última mensagem for uma ToolMessage (o que significa que a AI não respondeu depois da ferramenta)
        if isinstance(last_msg_obj, ToolMessage):
            logger.warning("Parse: Grafo terminou com ToolMessage. AI não forneceu resposta final sobre a ferramenta.")
            tool_content_str = str(last_msg_obj.content)
            # Tentar parsear como JSON se for o caso
            try:
                parsed_json = json.loads(tool_content_str)
                return AgentOutput(response_payload=parsed_json)
            except json.JSONDecodeError:
                return AgentOutput(response_payload=tool_content_str)

        logger.error(f"Parse: Não foi possível determinar a resposta final do agente. Última mensagem: {last_msg_obj}")
        return AgentOutput(response_payload=Exception("Erro: Resposta final do agente não determinada."))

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
                final_graph_output_any = await self.graph.ainvoke(initial_graph_state, config=config)
            else:  # Fallback para rodar síncrono em thread
                if hasattr(asyncio, "to_thread"):
                    final_graph_output_any = await asyncio.to_thread(self.graph.invoke, initial_graph_state, config)
                else:  # Se to_thread não estiver disponível (Python < 3.9) ou em contexto não-async
                    logger.warning(
                        "asyncio.to_thread não disponível e grafo não tem ainvoke. Executando graph.invoke de forma síncrona, pode bloquear."
                    )
                    final_graph_output_any = self.graph.invoke(initial_graph_state, config=config)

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
