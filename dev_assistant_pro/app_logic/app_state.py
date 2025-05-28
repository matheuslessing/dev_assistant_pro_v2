# dev_assistant_pro/app_logic/app_state.py
import logging
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

# Não precisa mais de BaseModel, Field, PrivateAttr do Pydantic aqui
# AINDA PRECISAMOS DOS DTOS Pydantic para os tipos de dados que AppState armazena
from dev_assistant_pro.core.domain.models import ApplicationConfig, ChatSession, ConsoleMessage

logger = logging.getLogger("DevAssistantApp.AppLogic")


class AppState:  # NÃO HERDA MAIS DE pydantic.v1.BaseModel
    def __init__(self) -> None:  # Adicionar um __init__ para inicializar atributos
        logger.debug("AppState (Python class) __init__")
        # Inicializar atributos privados que armazenam o estado
        self._current_session_id_val: Optional[int] = None
        self._active_chat_session_val: Optional[ChatSession] = None
        self._application_config_val: Optional[ApplicationConfig] = None
        self._agent_is_busy_val: bool = False
        self._status_bar_message_val: Optional[str] = None
        self._status_bar_clear_after_val: Optional[int] = None
        self._console_messages_val: List[ConsoleMessage] = []

        # Listeners
        self._listeners_current_session_id: List[Callable[[Optional[int]], None]] = []
        self._listeners_active_chat_session: List[Callable[[Optional[ChatSession]], None]] = []
        self._listeners_application_config: List[Callable[[Optional[ApplicationConfig]], None]] = []
        self._listeners_agent_is_busy: List[Callable[[bool], None]] = []
        self._listeners_status_bar_message: List[Callable[[Optional[str], Optional[int]], None]] = []
        self._listeners_console_message_added: List[Callable[[ConsoleMessage], None]] = []

    # _notify_listeners como antes
    def _notify_listeners(self, listeners: List[Callable[..., None]], *args: Any, **kwargs: Any) -> None:
        if not listeners:
            return
        for listener in listeners:
            try:
                listener(*args, **kwargs)
            except Exception as e:
                listener_name = getattr(listener, "__name__", str(listener))
                logger.error(f"AppState: Erro ao notificar listener '{listener_name}': {e}", exc_info=True)

    # Properties e Setters como antes, acessando os _..._val
    @property
    def current_session_id(self) -> Optional[int]:
        return self._current_session_id_val

    @current_session_id.setter
    def current_session_id(self, value: Optional[int]):
        if self._current_session_id_val != value:
            self._current_session_id_val = value
            self._notify_listeners(self._listeners_current_session_id, value)

    @property
    def active_chat_session(self) -> Optional[ChatSession]:
        return self._active_chat_session_val

    @active_chat_session.setter
    def active_chat_session(self, value: Optional[ChatSession]):
        old_id = self._active_chat_session_val.id if self._active_chat_session_val else None
        new_id = value.id if value else None
        if self._active_chat_session_val is not value or old_id != new_id:
            self._active_chat_session_val = value
            self._notify_listeners(self._listeners_active_chat_session, value)

    @property
    def application_config(self) -> Optional[ApplicationConfig]:
        return self._application_config_val

    @application_config.setter
    def application_config(self, value: Optional[ApplicationConfig]):
        if self._application_config_val != value:  # DTOs Pydantic são comparáveis
            self._application_config_val = value
            self._notify_listeners(self._listeners_application_config, value)

    @property
    def agent_is_busy(self) -> bool:
        return self._agent_is_busy_val

    @agent_is_busy.setter
    def agent_is_busy(self, value: bool):
        if self._agent_is_busy_val != value:
            self._agent_is_busy_val = value
            self._notify_listeners(self._listeners_agent_is_busy, value)

    @property
    def status_bar_message(self) -> Optional[str]:
        return self._status_bar_message_val

    @property
    def console_messages(self) -> List[ConsoleMessage]:
        return list(self._console_messages_val)

    def add_status_bar_message(self, message: str, clear_after: Optional[int] = None) -> None:
        self._status_bar_message_val = message
        self._status_bar_clear_after_val = clear_after
        payload = (message, clear_after, datetime.now())  # Adicionar timestamp se quiser
        self._notify_listeners(self._listeners_status_bar_message, payload)

    def add_console_message(self, text: str, tag: str = "stdout") -> None:
        console_msg = ConsoleMessage(text=text, tag=tag)
        self._console_messages_val.append(console_msg)
        if len(self._console_messages_val) > 200:
            self._console_messages_val.pop(0)
        self._notify_listeners(self._listeners_console_message_added, console_msg)

    # Métodos add/remove listener como antes
    def add_current_session_id_listener(self, cb):
        self._listeners_current_session_id.append(cb)

    def remove_current_session_id_listener(self, cb):
        self._listeners_current_session_id.remove(cb)

    def add_active_chat_session_listener(self, cb):
        self._listeners_active_chat_session.append(cb)

    def remove_active_chat_session_listener(self, cb):
        self._listeners_active_chat_session.remove(cb)

    def add_application_config_listener(self, cb):
        self._listeners_application_config.append(cb)

    def remove_application_config_listener(self, cb):
        self._listeners_application_config.remove(cb)

    def add_agent_is_busy_listener(self, cb):
        self._listeners_agent_is_busy.append(cb)

    def remove_agent_is_busy_listener(self, cb):
        self._listeners_agent_is_busy.remove(cb)

    def add_status_bar_message_listener(self, cb):
        self._listeners_status_bar_message.append(cb)

    def remove_status_bar_message_listener(self, cb):
        self._listeners_status_bar_message.remove(cb)

    def add_console_message_added_listener(self, cb):
        self._listeners_console_message_added.append(cb)

    def remove_console_message_added_listener(self, cb):
        self._listeners_console_message_added.remove(cb)

    def load_initial_config(self, config: ApplicationConfig):
        self.application_config = config  # Chama o setter

    def get_llm_provider_config(self, provider_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if not self._application_config_val:
            return None
        target_provider = provider_name if provider_name else self._application_config_val.active_llm_provider_name
        provider_config_model = self._application_config_val.llm_provider_configs.get(target_provider)
        if not provider_config_model:
            return None
        params_dict: Dict[str, Any] = {}
        if provider_config_model.api_key:
            params_dict["api_key"] = provider_config_model.api_key.get_secret_value()
        if provider_config_model.model_name:
            params_dict["model_name"] = provider_config_model.model_name
        params_dict.update(provider_config_model.additional_params)
        if "api_key" in params_dict:
            api_key_value = params_dict.pop("api_key")
            if target_provider == "OpenAI":
                params_dict["OpenAI API Key"] = api_key_value
            elif target_provider == "Google Gemini":
                params_dict["Gemini API Key"] = api_key_value
            elif target_provider == "Azure OpenAI":
                params_dict["Azure API Key"] = api_key_value
        if target_provider == "Azure OpenAI":
            if "azure_endpoint" in params_dict:
                params_dict["Azure Endpoint"] = params_dict.pop("azure_endpoint")
            if "azure_deployment_name" in params_dict:
                params_dict["Deployment Name"] = params_dict.pop("azure_deployment_name")
        return params_dict

    def get_active_llm_provider_name(self) -> Optional[str]:
        if self._application_config_val:
            return self._application_config_val.active_llm_provider_name
        return None
