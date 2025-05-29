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
                extracted_json_str = GeneralLLMToolAdapter._extract_json_block_from_llm_output(final_content_from_ai)

                # MOVER A CHAMADA json.loads PARA DENTRO DO IF extracted_json_str:
                if extracted_json_str:  # Somente tenta parsear se algo foi extraído
                    try:
                        parsed_data_from_ai_str = json.loads(extracted_json_str)

                        # Validação da estrutura esperada ANTES de retornar
                        if (
                            agent_data_dto
                            and (agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request)
                            and not isinstance(parsed_data_from_ai_str, dict)
                        ):
                            error_msg = "Erro: Agente retornou um JSON, mas não no formato de dicionário esperado para [plano/passo]."
                            logger.error(f"{error_msg} Conteúdo: {str(parsed_data_from_ai_str)[:200]}")
                            return AgentOutput(
                                response_payload=Exception(
                                    f"{error_msg} Resposta: {str(parsed_data_from_ai_str)[:100]}"
                                )
                            )

                        if isinstance(parsed_data_from_ai_str, dict):
                            # CASO A: Agente retornou JSON com o wrapper "refined_step_data"
                            if (
                                agent_data_dto
                                and agent_data_dto.is_step_refinement_request
                                and "refined_step_data" in parsed_data_from_ai_str
                                and isinstance(parsed_data_from_ai_str["refined_step_data"], dict)
                            ):
                                logger.info(
                                    "Parse: LLM Principal retornou JSON com wrapper 'refined_step_data'. Mapeando chaves internas..."
                                )
                                internal_step_data_llm = parsed_data_from_ai_str["refined_step_data"]
                                normalized_internal_step_data = _map_llm_step_keys_to_dto_keys(internal_step_data_llm)
                                return AgentOutput(
                                    response_payload={"refined_step_data": normalized_internal_step_data}
                                )

                            # CASO B: Agente retornou um PLANO
                            # ... (resto dos casos B, C, D como antes) ...
                            elif (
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

                            # CASO C: Agente retornou um PASSO REFINADO DIRETAMENTE (sem wrapper)
                            elif (
                                agent_data_dto
                                and agent_data_dto.is_step_refinement_request
                                and "id" in parsed_data_from_ai_str
                                and "title" in parsed_data_from_ai_str
                            ):
                                logger.info(
                                    "Parse: LLM Principal retornou PASSO REFINADO (direto, sem wrapper). Mapeando chaves..."
                                )
                                mapped_step_dict = _map_llm_step_keys_to_dto_keys(parsed_data_from_ai_str)
                                return AgentOutput(response_payload=mapped_step_dict)

                            # CASO D: Outro JSON (não plano, não passo refinado com wrapper, não passo refinado direto)
                            logger.debug(
                                f"Parse: JSON da AIMessage não é plano/passo esperado com estrutura conhecida, retornando como dict: {str(parsed_data_from_ai_str)[:100]}"
                            )
                            return AgentOutput(response_payload=parsed_data_from_ai_str)
                        else:  # JSON parseado mas não é dict (ex: uma lista), e não era esperado um plano/passo
                            return AgentOutput(response_payload=parsed_data_from_ai_str)
                    except json.JSONDecodeError as e_json:
                        if agent_data_dto and (
                            agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request
                        ):
                            error_msg = "Erro: Agente não retornou JSON válido para [plano/passo] conforme esperado."
                            logger.error(
                                f"{error_msg} Erro JSONDecodeError: {e_json}. Resposta original: {final_content_from_ai[:200]}"
                            )
                            return AgentOutput(
                                response_payload=Exception(f"{error_msg} Resposta: {final_content_from_ai[:100]}")
                            )
                        else:
                            logger.warning(
                                f"Falha ao tentar decodificar JSON, mas JSON não era estritamente obrigatório para esta intenção. Retornando string original. Erro: {e_json}"
                            )
                            return AgentOutput(response_payload=final_content_from_ai)
                else:  # extracted_json_str é None, significa que não é JSON claro
                    # Se JSON era esperado (plano/passo), isso é um erro.
                    if agent_data_dto and (
                        agent_data_dto.is_plan_generation_request or agent_data_dto.is_step_refinement_request
                    ):
                        error_msg = (
                            "Erro: Agente não retornou um bloco JSON claro para [plano/passo] conforme esperado."
                        )
                        logger.error(f"{error_msg} Resposta original: {final_content_from_ai[:200]}")
                        return AgentOutput(
                            response_payload=Exception(f"{error_msg} Resposta: {final_content_from_ai[:100]}")
                        )
                    else:  # Se JSON não era estritamente necessário, retorna a string original
                        return AgentOutput(response_payload=final_content_from_ai)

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
