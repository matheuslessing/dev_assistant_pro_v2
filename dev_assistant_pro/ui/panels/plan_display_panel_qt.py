# dev_assistant_pro/ui/panels/plan_display_panel_qt.py
# from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from typing import Optional

from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import DevelopmentPlan  # Adicionado


class PlanDisplayPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("PlanDisplayPanelQt")

        layout = QVBoxLayout(self)
        label = QLabel("Plan Display Panel (WIP)")
        layout.addWidget(label)
        self.setLayout(layout)

    def display_plan(self, plan: Optional[DevelopmentPlan]):  # Adicionado tipo
        # Placeholder
        pass
