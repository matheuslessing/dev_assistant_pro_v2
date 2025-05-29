# dev_assistant_pro/ui/panels/plan_display_panel_qt.py
import functools
import logging
from typing import Any, List, Optional

from PyQt6.QtCore import QModelIndex, Qt
from PyQt6.QtCore import pyqtSlot as QtSlot
from PyQt6.QtGui import (
    QBrush,
    QColorConstants,  # Adicionado QBrush, QColorConstants
    QStandardItem,
    QStandardItemModel,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from dev_assistant_pro.app_logic import signals as app_signals
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ChatSession, DevelopmentPlan, ImplementationStep

# ObjectiveEditorDialogQt não é instanciado diretamente aqui, então o import não é estritamente necessário
# a menos que seja usado para type hinting em algum lugar (o que não é o caso atualmente).
# from dev_assistant_pro.ui.dialogs.objective_editor_dialog_qt import ObjectiveEditorDialogQt

logger = logging.getLogger("DevAssistantApp.UI.Panel")

STEP_ID_ROLE = Qt.ItemDataRole.UserRole  # Já usado para ID
STEP_DTO_ROLE = Qt.ItemDataRole.UserRole + 1  # Já usado para DTO completo


class PlanDisplayPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("PlanDisplayPanelQt")
        self._current_project_specification: str = "Nenhuma especificação definida."

        self.steps_tree_model = QStandardItemModel(self)
        self.steps_tree_model.setHorizontalHeaderLabels(["Passo / Título", "Status", "ID"])

        self._setup_ui()
        self._connect_signals_slots()

        # Carregar estado inicial se o AppState já estiver populado
        # A conexão via MainController/MainWindow garantirá atualizações subsequentes
        if self._app_state:
            self.on_active_session_changed_from_appstate(self._app_state.active_chat_session)

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)

        # --- Seção da Especificação do Projeto ---
        spec_header_layout = QHBoxLayout()
        self.spec_scroll_area = QScrollArea()
        self.spec_scroll_area.setWidgetResizable(True)
        self.spec_scroll_area.setFrameShape(QFrame.Shape.StyledPanel)
        self.spec_scroll_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        self.spec_scroll_area.setFixedHeight(80)

        self.spec_label = QLabel(self._current_project_specification)
        self.spec_label.setWordWrap(True)
        self.spec_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.spec_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.spec_scroll_area.setWidget(self.spec_label)

        spec_header_layout.addWidget(self.spec_scroll_area, 1)

        self.btn_edit_specification = QPushButton("Definir/Editar Especificação")
        self.btn_edit_specification.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        spec_header_layout.addWidget(self.btn_edit_specification)
        main_layout.addLayout(spec_header_layout)

        # --- Seção do Plano de Implementação (Passos) ---
        plan_steps_group = QFrame()
        plan_steps_group.setObjectName("PlanStepsGroupFrame")
        plan_steps_layout = QVBoxLayout(plan_steps_group)
        plan_steps_layout.setContentsMargins(0, 5, 0, 0)

        plan_steps_label = QLabel("Plano de Implementação (Passos):")
        font = plan_steps_label.font()
        font.setBold(True)
        plan_steps_label.setFont(font)
        plan_steps_layout.addWidget(plan_steps_label)

        self.steps_tree_view = QTreeView()
        self.steps_tree_view.setObjectName("StepsTreeView")
        self.steps_tree_view.setModel(self.steps_tree_model)

        self.steps_tree_view.setHeaderHidden(False)
        self.steps_tree_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.steps_tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.steps_tree_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.steps_tree_view.setUniformRowHeights(True)
        self.steps_tree_view.setAnimated(True)
        self.steps_tree_view.setIndentation(15)
        self.steps_tree_view.setSortingEnabled(False)  # Desabilitar ordenação por clique no header por enquanto

        header = self.steps_tree_view.header()
        if header:
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)  # Título
            if self.steps_tree_model.columnCount() > 1:  # Status
                header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
                self.steps_tree_view.setColumnWidth(1, 120)
            if self.steps_tree_model.columnCount() > 2:  # ID
                self.steps_tree_view.setColumnHidden(2, True)

        plan_steps_layout.addWidget(self.steps_tree_view, 1)
        main_layout.addWidget(plan_steps_group, 1)
        self.setLayout(main_layout)

    def find_item_by_step_id(
        self, step_id: str, parent_item: Optional[QStandardItem] = None
    ) -> Optional[QStandardItem]:
        """Busca recursivamente um QStandardItem na árvore pelo ID do passo armazenado."""
        effective_parent_item = parent_item
        if effective_parent_item is None:
            effective_parent_item = self.steps_tree_model.invisibleRootItem()

        # Adicionar esta checagem
        if effective_parent_item is None:  # Embora invisibleRootItem() não deva retornar None
            return None

        for row in range(effective_parent_item.rowCount()):
            # O item que armazena o ID e o DTO é o da primeira coluna (título)
            title_item = effective_parent_item.child(row, 0)  # title_item pode ser None
            if title_item:  # Checar se title_item não é None
                item_step_id = title_item.data(STEP_ID_ROLE)
                if item_step_id == step_id:
                    return title_item  # Retorna o item da coluna do título

                # Buscar em sub-itens
                # title_item (que se torna parent_item na chamada recursiva) aqui é garantido como não-None
                found_in_child = self.find_item_by_step_id(step_id, title_item)
                if found_in_child:
                    return found_in_child
        return None

    def update_step_in_tree(self, updated_step_dto: ImplementationStep) -> None:
        """Atualiza um passo existente na árvore com os dados do DTO."""
        logger.debug(f"Atualizando passo '{updated_step_dto.id}' na árvore.")
        title_item = self.find_item_by_step_id(updated_step_dto.id)

        if title_item:
            # Atualizar dados do item
            title_item.setText(updated_step_dto.title)
            title_item.setData(updated_step_dto, STEP_DTO_ROLE)  # Atualizar o DTO armazenado

            # Atualizar item de status (coluna 1)
            status_item_index = title_item.index().siblingAtColumn(1)
            status_item = self.steps_tree_model.itemFromIndex(status_item_index)
            if status_item:
                status_text = updated_step_dto.status.replace("_", " ").capitalize()
                status_item.setText(status_text)
                self._apply_status_style(status_item, updated_step_dto.status)

            logger.info(f"Passo '{updated_step_dto.id}' atualizado na árvore.")
        else:
            logger.warning(
                f"Não foi possível encontrar o item para o passo ID '{updated_step_dto.id}' na árvore para atualização."
            )

    def _connect_signals_slots(self) -> None:
        self.btn_edit_specification.clicked.connect(self._handle_edit_specification)
        self.steps_tree_view.customContextMenuRequested.connect(self._show_step_context_menu)
        self.steps_tree_view.doubleClicked.connect(self._handle_step_double_click)
        # self._model.layoutChanged.connect(...) # Removido, _model era QFileSystemModel, agora é QStandardItemModel

    def _load_state_from_appstate(self) -> None:  # Chamado no __init__
        """Carrega o plano da sessão ativa no AppState, se houver."""
        if not self._app_state:
            return
        self.on_active_session_changed_from_appstate(self._app_state.active_chat_session)

    def _populate_steps_tree_model(self, steps: List[ImplementationStep], parent_qt_item: QStandardItem) -> None:
        for step_dto in steps:
            title_item = QStandardItem(step_dto.title)
            title_item.setData(step_dto.id, STEP_ID_ROLE)
            title_item.setData(step_dto, STEP_DTO_ROLE)
            title_item.setEditable(False)

            status_text = step_dto.status.replace("_", " ").capitalize()
            status_item = QStandardItem(status_text)
            status_item.setEditable(False)
            self._apply_status_style(status_item, step_dto.status)  # Aplicar estilo

            id_item = QStandardItem(step_dto.id)
            id_item.setEditable(False)

            parent_qt_item.appendRow([title_item, status_item, id_item])

            if step_dto.sub_steps:
                self._populate_steps_tree_model(step_dto.sub_steps, title_item)

    def _clear_steps_tree_model(self) -> None:
        # Guardar os labels do header antes de limpar
        header_labels = [
            self.steps_tree_model.headerData(i, Qt.Orientation.Horizontal)
            for i in range(self.steps_tree_model.columnCount())
        ]
        if not any(header_labels) or len(header_labels) < 2:  # Se não conseguiu pegar ou está incompleto
            header_labels = ["Passo / Título", "Status", "ID"]

        self.steps_tree_model.clear()  # clear() remove tudo, incluindo header data

        # Reaplicar os header labels
        self.steps_tree_model.setHorizontalHeaderLabels(header_labels)

        # Reconfigurar o header da view
        header = self.steps_tree_view.header()
        if header:
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            if self.steps_tree_model.columnCount() > 1:
                header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
                self.steps_tree_view.setColumnWidth(1, 120)
            if self.steps_tree_model.columnCount() > 2:
                self.steps_tree_view.setColumnHidden(2, True)

    @QtSlot(object)  # Payload é DevelopmentPlan ou None
    def display_plan(self, plan_payload: Any) -> None:
        plan_dto: Optional[DevelopmentPlan] = plan_payload if isinstance(plan_payload, DevelopmentPlan) else None
        logger.debug(f"PlanDisplayPanelQt: display_plan chamado com DTO: {'DevelopmentPlan' if plan_dto else 'None'}")

        self._clear_steps_tree_model()  # Limpar a árvore antes de popular

        if plan_dto:  # Não precisa mais de isinstance(plan_dto, DevelopmentPlan) por causa da linha acima
            self._current_project_specification = plan_dto.project_specification
            spec_display_text = self._current_project_specification
            if len(spec_display_text) > 200:
                spec_display_text = spec_display_text[:197] + "..."
            self.spec_label.setText(spec_display_text)

            root_item_for_model = self.steps_tree_model.invisibleRootItem()
            if root_item_for_model:  # Checagem para MyPy e segurança
                self._populate_steps_tree_model(plan_dto.implementation_steps, root_item_for_model)

            self.steps_tree_view.expandAll()
            logger.info("PlanDisplayPanelQt: Especificação e plano exibidos.")
        else:
            self._current_project_specification = "Nenhuma especificação definida. Clique no botão para começar."
            self.spec_label.setText(self._current_project_specification)
            # _clear_steps_tree_model já foi chamado
            logger.info("PlanDisplayPanelQt: Nenhuma especificação/plano para exibir.")

    def _handle_edit_specification(self) -> None:
        logger.debug("Botão 'Definir/Editar Especificação' clicado.")
        current_spec_from_state = self._current_project_specification
        if current_spec_from_state == "Nenhuma especificação definida. Clique no botão para começar.":
            current_spec_from_state = ""
        app_signals.edit_specification_requested.send(self, current_specification=current_spec_from_state)

    @QtSlot(object)  # Payload é ChatSession ou None
    def on_active_session_changed_from_appstate(self, payload: Any):
        active_session: Optional[ChatSession] = payload if isinstance(payload, ChatSession) else None
        logger.debug("PlanDisplayPanelQt: Sessão ativa mudou (via AppState).")

        # Chamar display_plan com o plano da sessão ativa (ou None)
        self.display_plan(active_session.development_plan if active_session else None)

    def _get_step_dto_from_index(self, index: QModelIndex) -> Optional[ImplementationStep]:
        if not index.isValid():
            return None
        # O item que contém os dados é o da primeira coluna (0)
        # Se o índice clicado for de outra coluna, precisamos pegar o "irmão" da coluna 0
        title_item_index = index.siblingAtColumn(0)
        item = self.steps_tree_model.itemFromIndex(title_item_index)
        if item:
            step_data = item.data(Qt.ItemDataRole.UserRole + 1)  # Onde armazenamos o DTO completo
            if isinstance(step_data, ImplementationStep):
                return step_data
        return None

    def _handle_step_double_click(self, index: QModelIndex) -> None:
        step_dto_val = self._get_step_dto_from_index(index)
        if step_dto_val:
            logger.debug(
                f"PlanDisplayPanelQt: Duplo clique no passo ID '{step_dto_val.id}', Título: '{step_dto_val.title}'"
            )
            app_signals.step_description_edit_requested.send(
                self,
                step_id=step_dto_val.id,
                current_title=step_dto_val.title,
                current_description=step_dto_val.description,
            )

    def _show_step_context_menu(self, position_in_viewport_coords) -> None:
        index = self.steps_tree_view.indexAt(position_in_viewport_coords)
        step_dto_optional = self._get_step_dto_from_index(index)
        if not step_dto_optional:
            return

        step_dto: ImplementationStep = step_dto_optional
        menu = QMenu(self)
        status_submenu = menu.addMenu("Mudar Status para")
        assert status_submenu is not None
        for status_val_option in ["pendente", "em progresso", "concluído", "bloqueado"]:
            action = status_submenu.addAction(status_val_option.capitalize())
            assert action is not None
            # Usar partial para capturar os valores atuais
            action.triggered.connect(
                functools.partial(self._emit_status_change_signal, step_id=step_dto.id, new_status=status_val_option)
            )

        menu.addSeparator()
        edit_desc_action = menu.addAction("Editar Descrição do Passo")
        assert edit_desc_action is not None
        edit_desc_action.triggered.connect(lambda: self._handle_step_double_click(index))
        add_sub_step_action = menu.addAction("Adicionar Sub-Passo Manualmente")
        assert add_sub_step_action is not None
        add_sub_step_action.triggered.connect(
            functools.partial(self._emit_add_sub_step_signal, parent_step_dto=step_dto)
        )

        refine_action = menu.addAction("Refinar Passo com IA")
        assert refine_action is not None
        refine_action.triggered.connect(functools.partial(self._emit_refine_step_signal, step_dto=step_dto))
        menu.addSeparator()
        work_on_action = menu.addAction("Trabalhar neste Passo com Agente")
        assert work_on_action is not None
        work_on_action.triggered.connect(functools.partial(self._emit_execute_step_signal, step_dto=step_dto))
        viewport = self.steps_tree_view.viewport()
        if viewport:
            menu.exec(viewport.mapToGlobal(position_in_viewport_coords))

    def _emit_status_change_signal(self, step_id: str, new_status: str) -> None:
        app_signals.step_status_change_requested.send(self, step_id=step_id, new_status=new_status)

    def _emit_add_sub_step_signal(self, parent_step_dto: ImplementationStep) -> None:
        logger.debug(f"Solicitando adição de sub-passo para: {parent_step_dto.id}")
        app_signals.add_manual_sub_step_requested.send(
            self, parent_step_id=parent_step_dto.id, parent_step_title=parent_step_dto.title
        )

    def _emit_refine_step_signal(self, step_dto: ImplementationStep) -> None:
        logger.debug(f"Solicitando refinamento para o passo: {step_dto.id}")
        project_spec = ""
        if (
            self._app_state
            and self._app_state.active_chat_session
            and self._app_state.active_chat_session.development_plan
        ):
            project_spec = self._app_state.active_chat_session.development_plan.project_specification

        if not project_spec:  # Garantir que não seja None
            logger.warning("Não foi possível refinar o passo: especificação do projeto não encontrada no AppState.")
            # Você pode querer mostrar uma mensagem ao usuário aqui
            return

        app_signals.refine_step_with_agent_requested.send(
            self,
            step_id=step_dto.id,
            step_title=step_dto.title,
            step_description=step_dto.description,
            project_spec=project_spec,
        )

    def _emit_execute_step_signal(self, step_dto: ImplementationStep) -> None:
        logger.debug(f"Solicitando execução do passo com agente: {step_dto.id}")
        project_spec = ""
        if (
            self._app_state
            and self._app_state.active_chat_session
            and self._app_state.active_chat_session.development_plan
        ):
            project_spec = self._app_state.active_chat_session.development_plan.project_specification

        if not project_spec:
            logger.warning("Não foi possível executar o passo: especificação do projeto não encontrada no AppState.")
            return

        app_signals.execute_step_with_agent_requested.send(
            self,
            step_id=step_dto.id,
            step_title=step_dto.title,
            step_description=step_dto.description,
            project_spec=project_spec,
        )

    def _update_tree_view_item_styles_on_layout_change(self) -> None:
        # Este método era para QFileSystemModel, não é mais necessário para QStandardItemModel
        # A atualização de estilo é feita ao popular ou quando o status muda (TODO)
        pass

    def _apply_status_style(self, status_item: QStandardItem, status_str: str) -> None:
        """Aplica estilo ao item de status com base na string de status."""
        status_item.setForeground(QBrush(QColorConstants.Black))  # Reset para default
        status_item.setFont(self.steps_tree_view.font())  # Reset para default

        if status_str == "concluído":
            status_item.setForeground(QBrush(QColorConstants.DarkGreen))
            # status_item.setFont(QFont(self.steps_tree_view.font().family(), -1, QFont.Weight.Bold))
        elif status_str == "bloqueado":
            status_item.setForeground(QBrush(QColorConstants.Red))
        elif status_str == "em progresso":
            status_item.setForeground(QBrush(QColorConstants.Blue))
        # "pendente" usa a cor padrão
