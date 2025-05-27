# dev_assistant_pro/app_logic/app_state.py
import logging
from typing import Any, Callable, Dict, List, Optional  # Adicionado Callable

from pydantic import BaseModel, Field, PrivateAttr

# Importar DTOs do domínio
from dev_assistant_pro.core.domain.models import (
    ApplicationConfig,
    ChatSession,
    ConsoleMessage,
)

logger = logging.getLogger(f"DevAssistantApp.{__name__}")  # Usar o logger da aplicação


# --- Sinais para mudanças no AppState ---
# Estes poderiam ir para signals.py também, mas para atributos específicos do AppState,
# pode ser mais coeso mantê-los aqui ou ter um signals_app_state.py.
# Por simplicidade, vamos defini-los aqui por enquanto.
# Ou, melhor ainda, usar os sinais já definidos em signals.py se eles se encaixarem.
# Vamos assumir que os sinais para notificação da UI serão gerenciados pela classe AppState
# emitindo sinais Blinker mais genéricos ou usando callbacks.

# Para este exemplo, vamos usar um sistema de callbacks mais simples dentro do AppState
# para notificar mudanças, similar ao que você tinha, mas adaptado para Pydantic.
# Blinker pode ser usado para eventos mais amplos da aplicação.


class AppState(BaseModel):
    # Usar PrivateAttr para atributos que não devem fazer parte do schema Pydantic
    # mas são usados internamente pela classe (como listas de listeners).
    _listeners_current_session_id: List[Callable[[Optional[int]], None]] = PrivateAttr(default_factory=list)
    _listeners_active_chat_session: List[Callable[[Optional[ChatSession]], None]] = PrivateAttr(default_factory=list)
    _listeners_application_config: List[Callable[[Optional[ApplicationConfig]], None]] = PrivateAttr(
        default_factory=list
    )
    _listeners_agent_is_busy: List[Callable[[bool], None]] = PrivateAttr(default_factory=list)
    _listeners_status_bar_message: List[Callable[[Optional[str], Optional[int]], None]] = PrivateAttr(
        default_factory=list
    )  # message, clear_after
    _listeners_console_message_added: List[Callable[[ConsoleMessage], None]] = PrivateAttr(default_factory=list)

    # Atributos de Estado (gerenciados por Pydantic)
    # Estes são os campos que Pydantic validará e serializará.
    # Os atributos privados com underscore (_) são os que realmente armazenam os valores.
    # As properties públicas acessam/modificam esses atributos privados e disparam notificações.

    _current_session_id: Optional[int] = Field(None)
    _active_chat_session: Optional[ChatSession] = Field(None)
    _application_config: Optional[ApplicationConfig] = Field(None)
    _agent_is_busy: bool = Field(False)
    _status_bar_message: Optional[str] = Field(None)
    _status_bar_clear_after: Optional[int] = Field(None)  # Em milissegundos
    _console_messages: List[ConsoleMessage] = Field(default_factory=list)  # Histórico de mensagens do console

    # Pydantic config
    class Config:
        validate_assignment = True  # Revalida campos ao serem atribuídos após a instanciação
        # arbitrary_types_allowed = True # Se você precisar armazenar tipos não-Pydantic complexos

    def _notify_listeners(self, listeners: List[Callable[..., None]], *args: Any, **kwargs: Any) -> None:
        """Helper interno para notificar uma lista de listeners."""
        if not listeners:
            return
        # logger.debug(f"Notificando {len(listeners)} listeners com args: {args}, kwargs: {kwargs}")
        for listener in listeners:
            try:
                listener(*args, **kwargs)
            except Exception as e:
                listener_name = getattr(listener, "__name__", str(listener))
                logger.error(f"AppState: Erro ao notificar listener '{listener_name}': {e}", exc_info=True)

    # --- Properties e Setters com Notificação ---

    @property
    def current_session_id(self) -> Optional[int]:
        return self._current_session_id

    @current_session_id.setter
    def current_session_id(self, value: Optional[int]):
        if self._current_session_id != value:
            logger.debug(f"AppState: current_session_id mudou de '{self._current_session_id}' para '{value}'")
            self._current_session_id = value
            self._notify_listeners(self._listeners_current_session_id, value)

    @property
    def active_chat_session(self) -> Optional[ChatSession]:
        return self._active_chat_session

    @active_chat_session.setter
    def active_chat_session(self, value: Optional[ChatSession]):
        # Comparar ChatSession pode ser complexo se eles forem mutáveis.
        # Uma comparação simples de ID ou uma comparação profunda pode ser necessária.
        # Por enquanto, vamos notificar se o objeto em si mudar ou se o ID mudar.
        old_id = self._active_chat_session.id if self._active_chat_session else None
        new_id = value.id if value else None
        if self._active_chat_session is not value or old_id != new_id:
            logger.debug(f"AppState: active_chat_session mudou (ID: {old_id} -> {new_id})")
            self._active_chat_session = value
            self._notify_listeners(self._listeners_active_chat_session, value)

    @property
    def application_config(self) -> Optional[ApplicationConfig]:
        return self._application_config

    @application_config.setter
    def application_config(self, value: Optional[ApplicationConfig]):
        if self._application_config != value:  # Pydantic models são comparáveis por valor
            logger.debug("AppState: application_config mudou.")
            self._application_config = value
            self._notify_listeners(self._listeners_application_config, value)

    @property
    def agent_is_busy(self) -> bool:
        return self._agent_is_busy

    @agent_is_busy.setter
    def agent_is_busy(self, value: bool):
        if self._agent_is_busy != value:
            logger.debug(f"AppState: agent_is_busy mudou para '{value}'")
            self._agent_is_busy = value
            self._notify_listeners(self._listeners_agent_is_busy, value)

    # --- Métodos para adicionar mensagens (que disparam notificações) ---

    def add_status_bar_message(self, message: str, clear_after: Optional[int] = None) -> None:
        """Define uma nova mensagem para a barra de status e notifica os listeners."""
        logger.debug(f"AppState: Nova mensagem da barra de status: '{message}', clear_after: {clear_after}")
        self._status_bar_message = message
        self._status_bar_clear_after = clear_after
        # Notificar com a mensagem e o tempo para limpar
        self._notify_listeners(self._listeners_status_bar_message, message, clear_after)

    def add_console_message(self, text: str, tag: str = "stdout") -> None:
        """Adiciona uma mensagem ao log do console e notifica os listeners."""
        console_msg = ConsoleMessage(text=text, tag=tag)
        self._console_messages.append(console_msg)  # Mantém um histórico se necessário
        if len(self._console_messages) > 200:  # Limitar histórico
            self._console_messages.pop(0)
        logger.debug(f"AppState: Nova mensagem do console [{tag}]: '{text[:100]}...'")
        self._notify_listeners(self._listeners_console_message_added, console_msg)

    # --- Métodos para registrar/desregistrar listeners ---

    def add_current_session_id_listener(self, callback: Callable[[Optional[int]], None]):
        if callback not in self._listeners_current_session_id:
            self._listeners_current_session_id.append(callback)

    def remove_current_session_id_listener(self, callback: Callable[[Optional[int]], None]):
        if callback in self._listeners_current_session_id:
            self._listeners_current_session_id.remove(callback)

    def add_active_chat_session_listener(self, callback: Callable[[Optional[ChatSession]], None]):
        if callback not in self._listeners_active_chat_session:
            self._listeners_active_chat_session.append(callback)

    def remove_active_chat_session_listener(self, callback: Callable[[Optional[ChatSession]], None]):
        if callback in self._listeners_active_chat_session:
            self._listeners_active_chat_session.remove(callback)

    def add_application_config_listener(self, callback: Callable[[Optional[ApplicationConfig]], None]):
        if callback not in self._listeners_application_config:
            self._listeners_application_config.append(callback)

    def remove_application_config_listener(self, callback: Callable[[Optional[ApplicationConfig]], None]):
        if callback in self._listeners_application_config:
            self._listeners_application_config.remove(callback)

    def add_agent_is_busy_listener(self, callback: Callable[[bool], None]):
        if callback not in self._listeners_agent_is_busy:
            self._listeners_agent_is_busy.append(callback)

    def remove_agent_is_busy_listener(self, callback: Callable[[bool], None]):
        if callback in self._listeners_agent_is_busy:
            self._listeners_agent_is_busy.remove(callback)

    def add_status_bar_message_listener(self, callback: Callable[[Optional[str], Optional[int]], None]):
        if callback not in self._listeners_status_bar_message:
            self._listeners_status_bar_message.append(callback)

    def remove_status_bar_message_listener(self, callback: Callable[[Optional[str], Optional[int]], None]):
        if callback in self._listeners_status_bar_message:
            self._listeners_status_bar_message.remove(callback)

    def add_console_message_added_listener(self, callback: Callable[[ConsoleMessage], None]):
        if callback not in self._listeners_console_message_added:
            self._listeners_console_message_added.append(callback)

    def remove_console_message_added_listener(self, callback: Callable[[ConsoleMessage], None]):
        if callback in self._listeners_console_message_added:
            self._listeners_console_message_added.remove(callback)

    # Método para inicializar o AppState com dados carregados (ex: do repositório de configuração)
    def load_initial_config(self, config: ApplicationConfig):
        logger.info("AppState: Carregando configuração inicial.")
        # Usar o setter para garantir que a notificação ocorra se houver listeners já registrados
        # (embora na inicialização, provavelmente não haverá)
        self.application_config = config

    def get_llm_provider_config(self, provider_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if not self._application_config:
            logger.warning("AppState: application_config não carregado ao tentar obter config de provedor LLM.")
            return None

        target_provider = provider_name if provider_name else self._application_config.active_llm_provider_name

        provider_config_model = self._application_config.llm_provider_configs.get(target_provider)
        if not provider_config_model:
            logger.warning(f"AppState: Configuração para o provedor LLM '{target_provider}' não encontrada.")
            return None

        params_dict: Dict[str, Any] = {}  # Começar com um dict vazio para evitar modificar o original
        if provider_config_model.api_key:
            # Usar get_secret_value() para SecretStr
            params_dict["api_key"] = provider_config_model.api_key.get_secret_value()
        if provider_config_model.model_name:
            params_dict["model_name"] = provider_config_model.model_name

        params_dict.update(provider_config_model.additional_params)

        # Renomear 'api_key' para o nome específico do provedor se existir
        if "api_key" in params_dict:
            api_key_value = params_dict.pop("api_key")  # Remove 'api_key' e pega seu valor
            if target_provider == "OpenAI":
                params_dict["OpenAI API Key"] = api_key_value
            elif target_provider == "Google Gemini":
                params_dict["Gemini API Key"] = api_key_value
            # Para Azure, a chave já é específica (ex: "Azure API Key") ou vem de additional_params
            # Se você padronizou para "api_key" no LLMProviderConfig para Azure também, adicione aqui:
            # elif target_provider == "Azure OpenAI":
            #     params_dict["Azure API Key"] = api_key_value

        # Mapear outros nomes de campos específicos se necessário (ex: para Azure)
        if target_provider == "Azure OpenAI":
            # Estes já devem estar em additional_params com os nomes corretos
            # ou você pode mapeá-los aqui se os nomes em additional_params forem genéricos.
            # Exemplo: se additional_params tivesse "endpoint" e você quisesse "Azure Endpoint"
            if "azure_endpoint" in params_dict:  # Supondo que 'azure_endpoint' é a chave em additional_params
                params_dict["Azure Endpoint"] = params_dict.pop("azure_endpoint")
            if "azure_deployment_name" in params_dict:  # Supondo que 'azure_deployment_name' é a chave
                params_dict["Deployment Name"] = params_dict.pop("azure_deployment_name")

        return params_dict

    def get_active_llm_provider_name(self) -> Optional[str]:
        if self._application_config:
            return self._application_config.active_llm_provider_name
        return None

    # Você pode adicionar mais getters e setters conforme necessário
    # para outros atributos, sempre usando o padrão de notificar listeners.
