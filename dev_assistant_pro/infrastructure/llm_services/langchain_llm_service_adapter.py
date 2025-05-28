# dev_assistant_pro/infrastructure/llm_services/langchain_llm_service_adapter.py
import logging
from typing import Any, Dict  # Adicionado Any

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from dev_assistant_pro.app_logic.app_state import AppState  # Para obter config do AppState

# Importar interfaces e DTOs
from dev_assistant_pro.core.domain.ports import ILLMService, LLMPromptDetails, LLMResponse

# Importar a fábrica de modelos
from .llm_model_factory import create_llm_chat_model

logger = logging.getLogger("DevAssistantApp.Infrastructure")


class LangChainLLMServiceAdapter(ILLMService):
    def __init__(self, app_state: AppState):
        # O AppState é usado para obter a configuração LLM ativa no momento da chamada.
        # Isso permite que a configuração LLM seja alterada dinamicamente.
        self._app_state = app_state
        self._model_cache: Dict[str, Any] = {}  # Cache simples para instâncias de modelo
        logger.debug("LangChainLLMServiceAdapter inicializado.")

    def _get_active_model(self) -> Any:  # Retorna BaseChatModel do LangChain
        """Obtém ou cria o modelo LLM LangChain ativo com base no AppState."""
        if not self._app_state.application_config:
            raise ValueError("Configuração da aplicação (ApplicationConfig) não carregada no AppState.")

        active_provider_name = self._app_state.application_config.active_llm_provider_name
        provider_config_dto = self._app_state.application_config.llm_provider_configs.get(active_provider_name)

        if not provider_config_dto:
            raise ValueError(f"Configuração para o provedor LLM ativo '{active_provider_name}' não encontrada.")

        # Criar uma chave de cache baseada no provedor e seus parâmetros principais
        # para evitar recriar o modelo desnecessariamente se a config não mudou.
        cache_key_parts = [
            active_provider_name,
            provider_config_dto.model_name or "default_model",
            (provider_config_dto.api_key.get_secret_value()[:5] if provider_config_dto.api_key else "no_key"),
        ]
        # Adicionar parâmetros adicionais relevantes para a identidade do modelo
        if "azure_endpoint" in provider_config_dto.additional_params:
            cache_key_parts.append(str(provider_config_dto.additional_params["azure_endpoint"]))

        cache_key = "_".join(cache_key_parts)

        if cache_key not in self._model_cache:
            logger.info(f"Cache miss para modelo LLM: {cache_key}. Criando nova instância.")
            self._model_cache[cache_key] = create_llm_chat_model(active_provider_name, provider_config_dto)
        else:
            logger.debug(f"Cache hit para modelo LLM: {cache_key}.")

        return self._model_cache[cache_key]

    def generate_response(self, prompt_details: LLMPromptDetails) -> LLMResponse:
        logger.debug(f"Gerando resposta LLM. User message: '{prompt_details.user_message_content[:70]}...'")
        try:
            model = self._get_active_model()

            messages: list[BaseMessage] = []
            system_content = "\n".join(prompt_details.system_instruction_parts)
            if prompt_details.file_context_section:
                system_content += "\n" + prompt_details.file_context_section

            if system_content.strip():  # Adicionar SystemMessage apenas se houver conteúdo
                messages.append(SystemMessage(content=system_content))

            messages.append(HumanMessage(content=prompt_details.user_message_content))

            logger.debug(f"Mensagens enviadas para LLM: {[m.type + ': ' + str(m.content)[:50] for m in messages]}")

            # Verificar se o modelo espera um formato de resposta JSON
            # (o prompt_details pode ter um campo como is_json_expected)
            # Alguns modelos LangChain (OpenAI) podem usar um parâmetro `response_format`
            invoke_kwargs: Dict[str, Any] = {}
            if hasattr(prompt_details, "is_json_expected") and prompt_details.is_json_expected:
                # Para OpenAI, pode-se tentar: invoke_kwargs['response_format'] = {"type": "json_object"}
                # Isso depende do suporte do modelo específico em LangChain.
                # Por enquanto, o prompt do sistema deve instruir o formato JSON.
                logger.info("Resposta JSON esperada, confiando nas instruções do prompt.")

            ai_message: AIMessage = model.invoke(messages, **invoke_kwargs)

            response_content = ai_message.content
            if not isinstance(response_content, str):  # Garantir que seja string
                response_content = str(response_content)

            logger.debug(f"Resposta LLM recebida (conteúdo): '{response_content[:100]}...'")
            return LLMResponse(content=response_content, is_error=False, error_message=None)

        except OutputParserException as ope:  # Se usar parsers de saída LangChain
            logger.error(f"Erro de OutputParserException ao gerar resposta LLM: {ope}", exc_info=True)
            return LLMResponse(content="", is_error=True, error_message=f"Erro ao parsear resposta da LLM: {ope}")
        except Exception as e:
            logger.error(f"Erro ao gerar resposta LLM: {e}", exc_info=True)
            return LLMResponse(content="", is_error=True, error_message=str(e))
