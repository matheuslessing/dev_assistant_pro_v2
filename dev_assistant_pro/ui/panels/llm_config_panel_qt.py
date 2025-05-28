# dev_assistant_pro/ui/panels/llm_config_panel_qt.py
import logging
from typing import Any, Dict, List, Optional, Tuple  # Adicionado List, Tuple

from pydantic.v1 import SecretStr  # Importar SecretStr do Pydantic V1
from PyQt6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ApplicationConfig, LLMProviderConfig

logger = logging.getLogger("DevAssistantApp.UI.Panel")


class LLMConfigPanelQt(QWidget):
    # ... (__init__, _setup_ui, _on_provider_selected, load_config_from_dto como antes) ...
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("LLMConfigPanelQt")
        self.llm_options_ui_map: Dict[str, List[Dict[str, str]]] = {
            "OpenAI": [
                {"label": "OpenAI API Key", "field_key": "api_key", "placeholder": "sk-..."},
                {"label": "Model Name", "field_key": "model_name", "placeholder": "gpt-4-turbo-preview"},
            ],
            "Azure OpenAI": [
                {"label": "Azure API Key", "field_key": "api_key", "placeholder": "sua-azure-key"},
                {"label": "Deployment Name", "field_key": "model_name", "placeholder": "seu-deployment-name"},
                {
                    "label": "Azure Endpoint",
                    "field_key": "azure_endpoint",
                    "placeholder": "https://seu-recurso.openai.azure.com/",
                },
                {"label": "API Version", "field_key": "api_version", "placeholder": "2023-12-01-preview"},
            ],
            "Google Gemini": [
                {"label": "Gemini API Key", "field_key": "api_key", "placeholder": "AIzaSy..."},
                {"label": "Model Name", "field_key": "model_name", "placeholder": "gemini-1.5-pro-latest"},
            ],
        }
        self._current_field_widgets: Dict[str, QLineEdit] = {}
        self._setup_ui()
        if self._app_state and self._app_state.application_config:
            self.load_config_from_dto(self._app_state.application_config)

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)
        provider_layout = QHBoxLayout()
        provider_layout.addWidget(QLabel("Provedor LLM:"))
        self.provider_combo = QComboBox()
        self.provider_combo.addItems(list(self.llm_options_ui_map.keys()))
        self.provider_combo.currentTextChanged.connect(self._on_provider_selected)
        provider_layout.addWidget(self.provider_combo, 1)
        main_layout.addLayout(provider_layout)
        self.config_scroll_area = QScrollArea()
        self.config_scroll_area.setWidgetResizable(True)
        self.config_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.config_fields_container_widget = QWidget()
        self.config_fields_layout = QFormLayout(self.config_fields_container_widget)
        self.config_fields_layout.setContentsMargins(0, 5, 0, 5)
        self.config_fields_layout.setSpacing(8)
        self.config_scroll_area.setWidget(self.config_fields_container_widget)
        main_layout.addWidget(self.config_scroll_area, 1)
        main_layout.addStretch(0)
        self.setLayout(main_layout)
        if self.provider_combo.count() > 0:
            self._on_provider_selected(self.provider_combo.currentText())

    def _on_provider_selected(self, provider_name: str):
        while self.config_fields_layout.rowCount() > 0:
            self.config_fields_layout.removeRow(0)
        self._current_field_widgets.clear()
        if not provider_name or provider_name not in self.llm_options_ui_map:
            return
        fields_to_create = self.llm_options_ui_map[provider_name]
        saved_provider_config_dto: Optional[LLMProviderConfig] = None
        if self._app_state and self._app_state.application_config:
            saved_provider_config_dto = self._app_state.application_config.llm_provider_configs.get(provider_name)
        for field_info in fields_to_create:
            label_text, field_key, placeholder = (
                field_info["label"],
                field_info["field_key"],
                field_info.get("placeholder", ""),
            )
            line_edit = QLineEdit()
            line_edit.setPlaceholderText(placeholder)
            current_value = ""
            if saved_provider_config_dto:
                if field_key == "api_key" and saved_provider_config_dto.api_key:
                    current_value = saved_provider_config_dto.api_key.get_secret_value()
                elif field_key == "model_name" and saved_provider_config_dto.model_name:
                    current_value = saved_provider_config_dto.model_name
                elif field_key in saved_provider_config_dto.additional_params:
                    current_value = str(saved_provider_config_dto.additional_params[field_key])
            if current_value:
                line_edit.setText(current_value)
            self.config_fields_layout.addRow(label_text + ":", line_edit)
            self._current_field_widgets[field_key] = line_edit

    def load_config_from_dto(self, app_config_dto: ApplicationConfig):
        logger.debug(f"LLMConfigPanelQt: Carregando config do DTO. Provedor: {app_config_dto.active_llm_provider_name}")
        if app_config_dto.active_llm_provider_name in self.llm_options_ui_map:
            self.provider_combo.setCurrentText(app_config_dto.active_llm_provider_name)
        elif self.provider_combo.count() > 0:
            self.provider_combo.setCurrentIndex(0)
        # _on_provider_selected é chamado automaticamente e preenche os campos

    def get_current_configurations(self) -> Tuple[str, LLMProviderConfig]:
        selected_provider_name = self.provider_combo.currentText()
        additional_params_from_ui: Dict[str, Any] = {}
        ui_fields_for_provider = self.llm_options_ui_map.get(selected_provider_name, [])

        api_key_str_val: Optional[str] = None
        model_name_val: Optional[str] = None

        for field_info in ui_fields_for_provider:
            field_key = field_info["field_key"]
            widget = self._current_field_widgets.get(field_key)
            if widget:
                value = widget.text().strip()
                if field_key == "api_key":
                    api_key_str_val = value if value else None
                elif field_key == "model_name":
                    model_name_val = value if value else None
                else:
                    if value:  # Apenas adicionar se houver valor
                        additional_params_from_ui[field_key] = value

        # Converter a string da API key para SecretStr (V1)
        api_key_secret: Optional[SecretStr] = None
        if api_key_str_val:
            api_key_secret = SecretStr(api_key_str_val)

        provider_config_dto = LLMProviderConfig(
            api_key=api_key_secret,  # Passar o SecretStr (V1) ou None
            model_name=model_name_val,
            additional_params=additional_params_from_ui,  # Passar o dict limpo
        )
        return selected_provider_name, provider_config_dto
