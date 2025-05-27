# Exemplo de teste em tests/app_logic/test_app_state.py
from unittest.mock import Mock

import pytest

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ApplicationConfig, ConsoleMessage, LLMProviderConfig


@pytest.fixture
def app_state() -> AppState:
    return AppState()


def test_app_state_initialization(app_state: AppState):
    assert app_state.current_session_id is None
    assert app_state.agent_is_busy is False
    assert app_state.application_config is None


def test_current_session_id_change_notifies_listener(app_state: AppState):
    mock_listener = Mock()
    app_state.add_current_session_id_listener(mock_listener)
    app_state.current_session_id = 10
    mock_listener.assert_called_once_with(10)
    app_state.current_session_id = 10  # Não deve chamar de novo se o valor for o mesmo
    mock_listener.assert_called_once_with(10)  # Ainda chamado apenas uma vez
    app_state.current_session_id = 20
    mock_listener.assert_called_with(20)  # Agora chamado com 20
    assert mock_listener.call_count == 2


def test_add_console_message_notifies_listener(app_state: AppState):
    mock_listener = Mock()
    app_state.add_console_message_added_listener(mock_listener)
    app_state.add_console_message("Test console message", "info")

    # mock_listener.assert_called_once() # Verifica se foi chamado
    # captured_arg = mock_listener.call_args[0][0] # Pega o primeiro argumento posicional
    # assert isinstance(captured_arg, ConsoleMessage)
    # assert captured_arg.text == "Test console message"
    # assert captured_arg.tag == "info"

    # Forma mais robusta de verificar com Pydantic models que podem não ser o mesmo objeto
    assert mock_listener.call_count == 1
    args, kwargs = mock_listener.call_args
    assert len(args) == 1
    captured_msg: ConsoleMessage = args[0]
    assert captured_msg.text == "Test console message"
    assert captured_msg.tag == "info"


def test_application_config_loading_and_llm_params(app_state: AppState):
    config_data = ApplicationConfig(
        active_llm_provider_name="OpenAI",
        llm_provider_configs={
            "OpenAI": LLMProviderConfig(api_key="sk-test", model_name="gpt-4"),
            "Google Gemini": LLMProviderConfig(api_key="gemini-test", model_name="gemini-pro"),
        },
    )
    app_state.load_initial_config(config_data)
    assert app_state.application_config is not None
    assert app_state.application_config.active_llm_provider_name == "OpenAI"

    openai_params = app_state.get_llm_provider_config("OpenAI")
    assert openai_params is not None
    assert openai_params.get("OpenAI API Key") == "sk-test"  # Ajustado para o nome esperado
    assert openai_params.get("model_name") == "gpt-4"

    gemini_params = app_state.get_llm_provider_config("Google Gemini")
    assert gemini_params is not None
    assert gemini_params.get("Gemini API Key") == "gemini-test"  # Ajustado

    # Testar o provedor ativo
    active_params = app_state.get_llm_provider_config()  # Deve pegar OpenAI
    assert active_params is not None
    assert active_params.get("OpenAI API Key") == "sk-test"


# Adicionar mais testes para outros atributos e listeners
