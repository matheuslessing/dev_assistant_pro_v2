# dev_assistant_pro/infrastructure/llm_services/llm_model_factory.py
import logging
from typing import Optional  # Adicionado Any

from langchain_core.language_models.chat_models import BaseChatModel  # Para tipo de retorno
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import AzureChatOpenAI, ChatOpenAI  # Adicionado AzureChatOpenAI
from pydantic.v1 import SecretStr  # Importar SecretStr

# Importar o DTO de configuração do provedor LLM
from dev_assistant_pro.core.domain.models import LLMProviderConfig

logger = logging.getLogger("DevAssistantApp.Infrastructure")

DEFAULT_TEMPERATURE = 0.1
DEFAULT_MAX_TOKENS = 2048  # Ajustar conforme necessidade


def create_llm_chat_model(provider_name: str, provider_config: LLMProviderConfig) -> BaseChatModel:
    """
    Cria e retorna uma instância configurada de um modelo de chat LangChain.
    Args:
        provider_name (str): O nome do provedor LLM.
        provider_config (LLMProviderConfig): O DTO com as configurações do provedor.
    Returns:
        BaseChatModel: Uma instância de um modelo de chat LangChain.
    Raises:
        ValueError: Se o provedor não for suportado ou parâmetros essenciais estiverem faltando.
    """
    logger.info(
        f"LLMModelFactory: Criando modelo para '{provider_name}' com config: {provider_config.model_dump(exclude={'api_key'})}"
    )

    api_key_value = provider_config.api_key.get_secret_value() if provider_config.api_key else None
    # ...
    api_key_secretstr: Optional[SecretStr] = SecretStr(api_key_value) if api_key_value else None

    api_key_value = provider_config.api_key.get_secret_value() if provider_config.api_key else None
    model_name_value = provider_config.model_name
    additional_params = provider_config.additional_params or {}  # Garantir que seja um dict

    temperature = float(additional_params.get("temperature", DEFAULT_TEMPERATURE))
    max_tokens = int(additional_params.get("max_tokens", DEFAULT_MAX_TOKENS))

    if not model_name_value:  # Model name é crucial
        raise ValueError(f"Nome do modelo não configurado para o provedor '{provider_name}'.")

    if provider_name == "OpenAI":
        if not api_key_value:
            logger.warning("API Key não fornecida para OpenAI. Chamadas à API falharão.")
        logger.info(f"Configurando OpenAI: model={model_name_value}, temp={temperature}, max_tokens={max_tokens}")
        return ChatOpenAI(
            model=model_name_value,
            api_key=api_key_secretstr,
            temperature=temperature,
            # Outros parâmetros OpenAI podem ser adicionados de additional_params
            **{k: v for k, v in additional_params.items() if k not in ["temperature", "max_tokens"]},
        )
    elif provider_name == "Azure OpenAI":
        if not api_key_value:
            logger.warning("API Key não fornecida para Azure OpenAI. Chamadas à API falharão.")

        azure_endpoint = additional_params.get("azure_endpoint")
        # O model_name_value aqui é o "Deployment Name" para Azure
        azure_deployment = model_name_value
        api_version = additional_params.get("api_version", "2023-12-01-preview")  # Default comum

        if not azure_endpoint:
            raise ValueError("Azure Endpoint não fornecido para Azure OpenAI.")
        if not azure_deployment:  # Já checado como model_name_value
            raise ValueError("Azure Deployment Name (model_name) não fornecido para Azure OpenAI.")

        logger.info(
            f"Configurando Azure OpenAI: deployment={azure_deployment}, endpoint={azure_endpoint}, api_version={api_version}, temp={temperature}"
        )
        return AzureChatOpenAI(  # Usar AzureChatOpenAI
            azure_deployment=azure_deployment,
            api_key=api_key_secretstr,
            azure_endpoint=azure_endpoint,
            api_version=api_version,
            temperature=temperature,
            # max_tokens é geralmente controlado pelo modelo no Azure, mas pode ser passado
            # **{k: v for k, v in additional_params.items() if k not in ["temperature", "azure_endpoint", "api_version"]}
        )
    elif provider_name == "Google Gemini":
        if not api_key_value:
            logger.warning("API Key não fornecida para Google Gemini. Chamadas à API falharão.")
        logger.info(
            f"Configurando Google Gemini: model={model_name_value}, temp={temperature}, max_output_tokens={max_tokens}"
        )
        return ChatGoogleGenerativeAI(
            model=model_name_value,
            google_api_key=api_key_value,
            temperature=temperature,
            max_output_tokens=max_tokens,  # Gemini usa max_output_tokens
            convert_system_message_to_human=True,  # Importante para alguns usos do Gemini com LangChain
            # Outros parâmetros Gemini podem ser adicionados de additional_params
            **{k: v for k, v in additional_params.items() if k not in ["temperature", "max_tokens"]},
        )
    else:
        raise ValueError(f"Provedor LLM '{provider_name}' não suportado pela fábrica de modelos.")
