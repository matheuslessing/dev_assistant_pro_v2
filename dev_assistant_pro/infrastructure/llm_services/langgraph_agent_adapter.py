# dev_assistant_pro/infrastructure/llm_services/langgraph_agent_adapter.py
import asyncio  # Adicionado
import json
import logging
from typing import Any, Dict, List, Optional, TypedDict  # Adicionado TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool as LangChainBaseTool
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from dev_assistant_pro.app_logic.app_state import AppState  # Ainda pode ser útil para outras configs
from dev_assistant_pro.core.domain.agent_system_prompts import get_agent_system_prompt
from dev_assistant_pro.core.domain.models import AgentStateModel, ImplementationStep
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

# Importar a fábrica de modelos diretamente aqui para o agente principal
from .llm_model_factory import create_llm_chat_model

logger = logging.getLogger("DevAssistantApp.Infrastructure")


class GraphAgentState(TypedDict):  # Usar TypedDict para o estado do grafo LangGraph
    messages: List[BaseMessage]
    agent_data: AgentStateModel


def _map_llm_step_keys_to_dto_keys(llm_step_dict: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(llm_step_dict, dict):  # Segurança
        return llm_step_dict

    key_map = {
        "ID": "id",
        "ID do Passo": "id",
        "Id": "id",
        "Título": "title",
        "Title": "title",
        "Descrição": "description",
        "Description": "description",
        "Status": "status",
        "SubPassos": "sub_steps",
        "Sub-passos": "sub_steps",
        "sub_steps": "sub_steps",
        # Manter sub_steps se já estiver correto
        "NotasAgente": "agent_notes",
        "AgentNotes": "agent_notes",
        "agent_notes": "agent_notes",
    }

    mapped_data: Dict[str, Any] = {}
    for llm_key, dto_key in key_map.items():
        if llm_key in llm_step_dict:
            mapped_data[dto_key] = llm_step_dict[llm_key]
        # Se a chave dto_key já existir (ex: "id" em vez de "ID"), manter
        elif dto_key in llm_step_dict and dto_key not in mapped_data:
            mapped_data[dto_key] = llm_step_dict[dto_key]

    # Garantir que os campos essenciais que não foram mapeados diretamente (porque a LLM usou o nome correto)
    # sejam incluídos se já estiverem presentes com o nome correto.
    for core_key in ["id", "title", "description", "status", "agent_notes"]:
        if core_key in llm_step_dict and core_key not in mapped_data:
            mapped_data[core_key] = llm_step_dict[core_key]

    # Lidar com sub_steps recursivamente
    # Tentar várias chaves possíveis para sub_steps
    sub_steps_llm = None
    for sub_key in ["sub_steps", "SubPassos", "Sub-passos"]:
        if sub_key in llm_step_dict:
            sub_steps_llm = llm_step_dict[sub_key]
            break

    if isinstance(sub_steps_llm, list):
        mapped_data["sub_steps"] = [
            _map_llm_step_keys_to_dto_keys(sub) for sub in sub_steps_llm if isinstance(sub, dict)
        ]
    elif "sub_steps" not in mapped_data:  # Garantir que sub_steps exista, mesmo que vazio
        mapped_data["sub_steps"] = []

    # Adicionar quaisquer outras chaves que não foram mapeadas mas podem ser válidas (cuidado com isso)
    # for key, value in llm_step_dict.items():
    #     if key not in mapped_data and key not in key_map and key not in key_map.values():
    #         mapped_data[key] = value

    return mapped_data


class LangGraphAgentAdapter(IAgentService):
    def __init__(
        self,
        llm_service_for_agent_config_provider: AppState,  # Para obter config da LLM do agente
        llm_service_for_tool: ILLMService,
        file_context_builder: IFileContextBuilder,
        command_executor: ICommandExecutor,
        # app_state: AppState, # Removido se só usávamos para allowed_commands_map
        allowed_commands_map: Dict[str, Any],  # NOVA DEPENDÊNCIA INJETADA
    ):
        self._llm_service_for_agent_config_provider = llm_service_for_agent_config_provider
        self.allowed_commands_map = allowed_commands_map  # Usar o mapa injetado
        self._app_state_ref_for_context = (
            llm_service_for_agent_config_provider  # Guardar ref para pegar contexto de arquivos
        )

        logger.info(f"LangGraphAgentAdapter inicializado com allowed_commands_map: {self.allowed_commands_map}")

        self.tools: List[LangChainBaseTool] = [
            CommandExecutionToolAdapter(
                command_executor=command_executor,
                allowed_commands_map=self.allowed_commands_map,  # Passar o mapa para a ferramenta
            ),
            GeneralLLMToolAdapter(llm_service=llm_service_for_tool, file_context_builder=file_context_builder),
        ]

        # O modelo LLM para o agente principal será criado no _agent_router_node
        # usando a configuração do _llm_service_for_agent_config_provider (AppState)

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
        # Obter contexto de arquivos do AppState usando o _app_state_ref_for_context
        # e o file_context_builder que foi injetado (embora não diretamente usado aqui,
        # o prompt do sistema pode precisar dele ou o FileContextBuilder pode ser chamado
        # para popular o agent_data_payload.context_files_data).
        # Por enquanto, vamos assumir que o prompt do sistema é inteligente o suficiente
        # ou que o contexto de arquivos é passado de outra forma para o prompt.
        # O ideal é que o FileContextBuilder seja usado para popular context_files_data.

        # Para popular context_files_data:
        # file_context_items: List[FileContextItem] = []
        # if self._app_state_ref_for_context.active_chat_session and self._app_state_ref_for_context.active_chat_session.context_file_paths:
        #     # Precisaríamos de uma instância do FileContextBuilder aqui.
        #     # Se o LangGraphAgentAdapter não tiver uma, o prompt do sistema não terá contexto de arquivo.
        #     # Ou, o FileContextBuilder é usado pelo get_agent_system_prompt.
        #     # Vamos assumir que get_agent_system_prompt lida com isso ou o contexto é None.
        #     pass

        project_spec_from_input: Optional[str] = None
        current_step_from_input: Optional[ImplementationStep] = None

        if agent_input_dto.intent_details:
            project_spec_from_input = agent_input_dto.intent_details.get("project_specification")
            step_dict = agent_input_dto.intent_details.get("current_step_details")
            if step_dict and isinstance(step_dict, dict):
                try:
                    current_step_from_input = ImplementationStep.validate(step_dict)
                except Exception as e_val:
                    logger.warning(f"Não foi possível validar current_step_details do input: {e_val}")

        agent_data_payload = AgentStateModel(
            messages=[],
            context_files_data=[],  # Placeholder - o prompt do sistema pegará do AppState se necessário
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

        # Obter contexto de arquivos do AppState
        # O FileContextBuilder deveria ser usado aqui para popular context_files_data
        # para o prompt do sistema.
        # Por enquanto, o agent_data_dto.context_files_data está vazio.
        # Se o get_agent_system_prompt precisar do FileContextBuilder, ele teria que ser
        # acessível aqui ou o contexto ser preparado antes.
        # Para esta iteração, vamos manter simples e o prompt do sistema pode não ter contexto de arquivo
        # a menos que o FileContextBuilder seja chamado dentro de get_agent_system_prompt
        # usando uma referência ao AppState.

        # Se você tem uma instância do FileContextBuilder disponível aqui:
        # active_session = self._app_state_ref_for_context.active_chat_session
        # context_paths = active_session.context_file_paths if active_session else []
        # file_context_items_for_prompt = self.file_context_builder_injected.build_context_from_paths(context_paths) # Supondo que foi injetado
        # agent_data_dto.context_files_data = file_context_items_for_prompt # Atualizar o DTO

        system_prompt_content = get_agent_system_prompt(
            tool_descriptions="\n".join([f"- {tool.name}: {tool.description}" for tool in self.tools]),
            context_files_data=agent_data_dto.context_files_data,  # Usa o que está no DTO
            is_plan_generation_request=agent_data_dto.is_plan_generation_request,
            is_step_refinement_request=agent_data_dto.is_step_refinement_request,
            is_step_execution_request=agent_data_dto.is_step_execution_request,
            project_specification=agent_data_dto.project_specification,
            current_step_details=agent_data_dto.current_step_details,
        )
        return SystemMessage(content=system_prompt_content)

    def _agent_router_node(self, state: GraphAgentState) -> Dict[str, List[BaseMessage]]:
        logger.debug("LangGraphAgentAdapter: Nó agent_router...")

        active_config = (
            self._llm_service_for_agent_config_provider.application_config
        )  # AppState tem application_config
        if not active_config:
            logger.error("Configuração da aplicação não disponível para o agente.")
            return {
                "messages": [
                    AIMessage(
                        content="Erro: Configuração da aplicação não disponível.", additional_kwargs={"is_error": True}
                    )
                ]
            }

        active_provider_name = active_config.active_llm_provider_name
        provider_config_dto = active_config.llm_provider_configs.get(active_provider_name)

        if not provider_config_dto:
            logger.error(f"Configuração para o provedor {active_provider_name} não encontrada.")
            return {
                "messages": [
                    AIMessage(
                        content=f"Erro: Configuração para {active_provider_name} não encontrada.",
                        additional_kwargs={"is_error": True},
                    )
                ]
            }

        try:
            agent_llm = create_llm_chat_model(active_provider_name, provider_config_dto)
            agent_llm_with_tools = agent_llm.bind_tools(self.tools)
        except Exception as e_model:
            logger.error(f"Erro ao criar LLM para o agente router: {e_model}", exc_info=True)
            return {
                "messages": [
                    AIMessage(
                        content=f"Erro ao configurar LLM do agente: {e_model}", additional_kwargs={"is_error": True}
                    )
                ]
            }

        messages_for_llm = list(state.get("messages", []))
        system_message = self._construct_agent_system_message(state)

        if not messages_for_llm or not isinstance(messages_for_llm[0], SystemMessage):
            messages_for_llm.insert(0, system_message)
        elif messages_for_llm[0].content != system_message.content:
            messages_for_llm[0] = system_message

        logger.debug(
            f"Mensagens para LLM do Agente (router): {[m.type + ': ' + str(m.content)[:60] for m in messages_for_llm]}"
        )

        try:
            ai_response_message = agent_llm_with_tools.invoke(messages_for_llm)
            logger.debug(f"Resposta da LLM do Agente (router): {str(ai_response_message)[:150]}...")
            return {"messages": [ai_response_message]}
        except Exception as e_invoke:
            logger.error(f"Erro no _agent_router_node ao invocar LLM: {e_invoke}", exc_info=True)
            return {
                "messages": [
                    AIMessage(content=f"Erro interno do agente: {e_invoke}", additional_kwargs={"is_error": True})
                ]
            }

    def _parse_graph_final_output(self, final_graph_state: GraphAgentState) -> AgentOutput:
        logger.debug(
            f"LangGraphAgentAdapter: Analisando {len(final_graph_state.get('messages', []))} mensagens para resposta final."
        )
        messages_history = final_graph_state.get("messages", [])
        agent_data_dto = final_graph_state.get("agent_data")  # Obter o AgentStateModel

        if not messages_history:
            return AgentOutput(response_payload=Exception("Erro do Agente: Histórico de mensagens vazio."))

        last_msg_obj = messages_history[-1]

        if isinstance(last_msg_obj, AIMessage) and last_msg_obj.additional_kwargs.get("is_error"):
            return AgentOutput(response_payload=Exception(f"Erro do Agente: {last_msg_obj.content}"))

        # Caso 2: Resultado de uma ferramenta (GeneralLLMTool) - ESTE É O FLUXO IDEAL
        if len(messages_history) >= 2:
            # ... (lógica para extrair de ToolMessage como antes) ...
            # ... se tool_content["refined_step_data"] for encontrado, retorne AgentOutput(response_payload=tool_content["refined_step_data"]) ...
            # ... se tool_content for plano, retorne AgentOutput(response_payload=tool_content ou parsed_json_from_tool) ...
            ai_confirm_msg = messages_history[-1]
            tool_msg = messages_history[-2]
            if (
                isinstance(ai_confirm_msg, AIMessage)
                and not ai_confirm_msg.tool_calls
                and isinstance(tool_msg, ToolMessage)
                and tool_msg.name == "general_llm_call"
            ):
                tool_content = tool_msg.content
                is_generic_confirm = (
                    not ai_confirm_msg.content
                    or len(str(ai_confirm_msg.content).strip()) < 40
                    or any(p in str(ai_confirm_msg.content).lower() for p in ["aqui está", "feito", "ok"])
                )
                if is_generic_confirm:
                    if isinstance(tool_content, dict):
                        if "refined_step_data" in tool_content and isinstance(tool_content["refined_step_data"], dict):
                            logger.info("Parse: Retornando PASSO REFINADO (dict) da ToolMessage (general_llm_call).")
                            return AgentOutput(response_payload=tool_content["refined_step_data"])
                        elif "implementation_steps" in tool_content and "project_specification" in tool_content:
                            logger.info("Parse: Retornando PLANO (dict) da ToolMessage (general_llm_call).")
                            return AgentOutput(response_payload=tool_content)
                    elif isinstance(tool_content, str):  # Se a ferramenta retornou string JSON
                        try:
                            parsed_json_from_tool = json.loads(tool_content)
                            if isinstance(parsed_json_from_tool, dict):
                                if "refined_step_data" in parsed_json_from_tool and isinstance(
                                    parsed_json_from_tool["refined_step_data"], dict
                                ):
                                    return AgentOutput(response_payload=parsed_json_from_tool["refined_step_data"])
                                if (
                                    "implementation_steps" in parsed_json_from_tool
                                    and "project_specification" in parsed_json_from_tool
                                ):
                                    return AgentOutput(response_payload=parsed_json_from_tool)
                        except json.JSONDecodeError:
                            pass  # Cai para o próximo bloco

        # Caso 3: Resposta direta da LLM principal (última AIMessage sem tool_calls)
        if isinstance(last_msg_obj, AIMessage) and not last_msg_obj.tool_calls:
            final_content_from_ai = last_msg_obj.content
            logger.info(
                f"Parse: Usando conteúdo da última AIMessage (não-ferramenta): '{str(final_content_from_ai)[:100]}...'"
            )

            if isinstance(final_content_from_ai, str):
                extracted_json_str = GeneralLLMToolAdapter._extract_json_block_from_llm_output(final_content_from_ai)
                if extracted_json_str:
                    try:
                        parsed_data_from_ai_str = json.loads(extracted_json_str)
                        if isinstance(parsed_data_from_ai_str, dict):
                            # É um refinamento de passo e a LLM principal gerou o wrapper?
                            if (
                                agent_data_dto
                                and agent_data_dto.is_step_refinement_request
                                and "refined_step_data" in parsed_data_from_ai_str
                                and isinstance(parsed_data_from_ai_str["refined_step_data"], dict)
                            ):
                                logger.info(
                                    "Parse: LLM Principal retornou wrapper refined_step_data. Mapeando chaves..."
                                )
                                mapped_step_dict = _map_llm_step_keys_to_dto_keys(
                                    parsed_data_from_ai_str["refined_step_data"]
                                )
                                return AgentOutput(response_payload=mapped_step_dict)

                            # É uma geração de plano e a LLM principal gerou o plano?
                            elif (
                                agent_data_dto
                                and agent_data_dto.is_plan_generation_request
                                and "implementation_steps" in parsed_data_from_ai_str
                                and "project_specification" in parsed_data_from_ai_str
                            ):
                                logger.info("Parse: LLM Principal retornou plano. Mapeando chaves dos passos...")
                                # Mapear chaves para cada passo e sub-passo no plano
                                plan_data_mapped = {
                                    "project_specification": parsed_data_from_ai_str["project_specification"]
                                }
                                mapped_steps = []
                                for step_llm in parsed_data_from_ai_str.get("implementation_steps", []):
                                    if isinstance(step_llm, dict):
                                        mapped_steps.append(_map_llm_step_keys_to_dto_keys(step_llm))
                                plan_data_mapped["implementation_steps"] = mapped_steps
                                return AgentOutput(response_payload=plan_data_mapped)

                            logger.warning(
                                f"Parse: JSON da AIMessage não é plano/passo esperado: {str(parsed_data_from_ai_str)[:100]}"
                            )
                            return AgentOutput(response_payload=parsed_data_from_ai_str)  # Retorna o dict como está
                        else:  # JSON parseado não é dict
                            return AgentOutput(response_payload=parsed_data_from_ai_str)
                    except json.JSONDecodeError:
                        return AgentOutput(response_payload=final_content_from_ai)  # Retorna string original
                else:  # Não é JSON claro
                    return AgentOutput(response_payload=final_content_from_ai)
            elif isinstance(final_content_from_ai, dict):  # Se o content já for dict
                # Aplicar mapeamento se for refinamento de passo
                if agent_data_dto and agent_data_dto.is_step_refinement_request:
                    logger.info("Parse: AIMessage final era dict (refinamento). Mapeando chaves...")
                    # Assumir que este dict é o conteúdo de refined_step_data
                    mapped_step_dict = _map_llm_step_keys_to_dto_keys(final_content_from_ai)
                    return AgentOutput(response_payload=mapped_step_dict)
                # Aplicar mapeamento se for geração de plano
                elif agent_data_dto and agent_data_dto.is_plan_generation_request:
                    logger.info("Parse: AIMessage final era dict (plano). Mapeando chaves...")
                    plan_data_mapped = {"project_specification": final_content_from_ai.get("project_specification", "")}
                    mapped_steps = []
                    for step_llm in final_content_from_ai.get("implementation_steps", []):
                        if isinstance(step_llm, dict):
                            mapped_steps.append(_map_llm_step_keys_to_dto_keys(step_llm))
                    plan_data_mapped["implementation_steps"] = mapped_steps
                    return AgentOutput(response_payload=plan_data_mapped)

                return AgentOutput(response_payload=final_content_from_ai)

            return AgentOutput(response_payload=str(final_content_from_ai))

        # ... (fallback para ToolMessage e erro final como antes) ...
        if isinstance(last_msg_obj, ToolMessage):
            return AgentOutput(response_payload=str(last_msg_obj.content))
        return AgentOutput(response_payload=Exception("Erro: Resposta final não determinada."))

    async def invoke_agent(self, agent_input_dto: AgentInput) -> AgentOutput:
        logger.debug(
            f"LangGraphAgentAdapter: Invocando agente com input DTO: Intent='{agent_input_dto.intent}', Msg='{agent_input_dto.user_message[:50]}...'"
        )

        initial_graph_state: GraphAgentState = self._prepare_graph_initial_state(agent_input_dto)

        try:
            final_graph_output_any: Any  # O tipo de retorno de graph.invoke é Any ou um dict genérico
            if hasattr(asyncio, "to_thread"):
                final_graph_output_any = await asyncio.to_thread(
                    self.graph.invoke, initial_graph_state, {"recursion_limit": 15}
                )
            else:
                logger.warning("asyncio.to_thread não disponível, executando grafo LangGraph de forma síncrona.")
                final_graph_output_any = self.graph.invoke(initial_graph_state, {"recursion_limit": 15})

            # Verificar e converter para GraphAgentState antes de passar para _parse_graph_final_output
            if (
                isinstance(final_graph_output_any, dict)
                and "messages" in final_graph_output_any
                and "agent_data" in final_graph_output_any
                and isinstance(final_graph_output_any["agent_data"], AgentStateModel)
            ):
                # Realizar um cast explícito se tivermos certeza da estrutura
                # ou construir um novo GraphAgentState se necessário.
                # Como GraphAgentState é um TypedDict, podemos fazer um cast.
                from typing import cast

                final_graph_state_typed = cast(GraphAgentState, final_graph_output_any)

                return self._parse_graph_final_output(final_graph_state_typed)
            else:
                logger.error(
                    f"LangGraphAgentAdapter: Estado final do grafo inesperado ou malformado: {type(final_graph_output_any)}"
                )
                return AgentOutput(
                    response_payload=Exception("Erro do Agente: Formato de estado final do grafo inesperado.")
                )

        except Exception as e:
            logger.error(f"LangGraphAgentAdapter: Erro crítico ao invocar o grafo: {e}", exc_info=True)
            return AgentOutput(response_payload=e)
