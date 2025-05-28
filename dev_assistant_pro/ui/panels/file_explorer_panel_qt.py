# dev_assistant_pro/ui/panels/file_explorer_panel_qt.py
import logging
from pathlib import Path
from typing import List, Optional, Set  # Adicionado Set

from PyQt6.QtCore import QDir, Qt, pyqtSlot

# Tentar importar QFileSystemModel de QtWidgets primeiro, que é comum
from PyQt6.QtGui import (  # QPalette está em QtGui
    QAction,
    QFileSystemModel,  # <--- ADICIONAR IMPORT AQUI
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMenu,  # Adicionado QApplication para QGuiApplication.palette()
    QPushButton,
    QTreeView,  # QFileSystemModel ESTAVA FALTANDO AQUI
    QVBoxLayout,
    QWidget,
)

from dev_assistant_pro.app_logic import signals as app_signals
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ChatSession

logger = logging.getLogger("DevAssistantApp.UI.Panel")


class FileExplorerPanelQt(QWidget):
    # Sinal Qt para quando o diretório atual muda NA UI (pode ser usado internamente ou pelo parent)
    # current_directory_changed_qt = QtSignal(str)

    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("FileExplorerPanelQt")

        self._current_root_path: Optional[Path] = None
        self._context_paths: Set[Path] = set()  # Usar um set para evitar duplicatas

        self._model = QFileSystemModel(self)
        self._model.setFilter(
            QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.Hidden
        )  # Mostrar ocultos, mas não . e ..
        self._model.setRootPath(QDir.currentPath())  # Default inicial

        self._setup_ui()
        self._connect_signals_slots()

        # Carregar estado inicial do AppState se disponível
        if self._app_state:
            self._load_state_from_appstate()
            # Conectar listeners do AppState (será feito pelo MainController/MainWindow)
            # self._app_state.add_active_chat_session_listener(self.on_active_session_changed_from_appstate)

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(5)

        # --- Barra de Ferramentas Superior ---
        top_bar_layout = QHBoxLayout()
        self.btn_open_folder = QPushButton("📂 Abrir Pasta")
        top_bar_layout.addWidget(self.btn_open_folder)

        self.path_display_edit = QLineEdit()
        self.path_display_edit.setReadOnly(True)
        self.path_display_edit.setPlaceholderText("Nenhum diretório selecionado")
        top_bar_layout.addWidget(self.path_display_edit)
        main_layout.addLayout(top_bar_layout)

        # --- TreeView ---
        self.tree_view = QTreeView(self)
        self.tree_view.setModel(self._model)
        self.tree_view.setObjectName("FileExplorerTreeView")  # Para QSS
        self.tree_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.setSortingEnabled(True)
        self.tree_view.sortByColumn(0, Qt.SortOrder.AscendingOrder)  # Ordenar por nome

        # Ocultar colunas desnecessárias, mostrar apenas nome e talvez tamanho/tipo/data
        self.tree_view.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)  # Coluna do nome
        for i in range(1, self._model.columnCount()):
            if i == 1:  # Tamanho
                self.tree_view.header().setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
                self.tree_view.setColumnWidth(i, 80)
            elif i == 3:  # Data de Modificação
                self.tree_view.header().setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
                self.tree_view.setColumnWidth(i, 120)
            else:  # Ocultar outras (Tipo, etc.)
                self.tree_view.setColumnHidden(i, True)

        main_layout.addWidget(self.tree_view)

        self.setLayout(main_layout)

    def _connect_signals_slots(self):
        self.btn_open_folder.clicked.connect(self._handle_open_folder_dialog)
        self.tree_view.customContextMenuRequested.connect(self._show_context_menu)
        # A mudança de seleção para contexto será tratada pelo menu de contexto
        # ou por um botão "Adicionar ao Contexto" se preferir.
        # Se quiser atualizar o contexto ao selecionar/desselecionar com checkboxes,
        # seria mais complexo (precisaria de um QStyledItemDelegate).

    def _load_state_from_appstate(self):
        """Carrega o diretório de trabalho e os arquivos de contexto do AppState."""
        if not self._app_state:
            return

        active_session = self._app_state.active_chat_session
        if active_session:
            if active_session.current_working_directory:
                self.set_root_directory(active_session.current_working_directory)

            self._context_paths = set(active_session.context_file_paths or [])
            self._update_tree_view_item_styles()  # Para marcar itens em contexto
        else:  # Sem sessão ativa, limpar
            self.path_display_edit.setText("")
            self._model.setRootPath("")  # Limpar a árvore
            self._current_root_path = None
            self._context_paths.clear()

    @pyqtSlot(Path)  # Slot para ser chamado pelo MainController/MainWindow
    def set_root_directory(self, directory_path: Path):
        if directory_path and directory_path.is_dir():
            logger.info(f"FileExplorer: Definindo diretório raiz para: {directory_path}")
            self._current_root_path = directory_path
            qt_dir_path = str(directory_path)  # QFileSystemModel espera string

            self.path_display_edit.setText(qt_dir_path)
            root_index = self._model.setRootPath(qt_dir_path)
            self.tree_view.setRootIndex(root_index)
            self.tree_view.scrollTo(root_index)  # Rolar para o topo
            self._update_tree_view_item_styles()  # Atualizar estilos para o novo diretório
        else:
            logger.warning(f"FileExplorer: Tentativa de definir diretório raiz inválido: {directory_path}")
            self.path_display_edit.setText("Diretório inválido")
            self._model.setRootPath("")
            self._current_root_path = None

    def _handle_open_folder_dialog(self):
        start_dir = str(self._current_root_path) if self._current_root_path else QDir.homePath()
        dir_path_str = QFileDialog.getExistingDirectory(self, "Selecionar Pasta do Projeto", start_dir)
        if dir_path_str:
            new_path = Path(dir_path_str)
            self.set_root_directory(new_path)
            # Notificar o MainController/AppState sobre a mudança de CWD
            # Isso deve ser feito pelo MainController após este painel emitir um sinal
            # ou o MainController chamar um serviço que atualiza o AppState.
            # Por agora, vamos assumir que o MainController tem um handler para isso.
            if self._app_state:  # Atualizar o CWD da sessão ativa no AppState
                # Idealmente, isso seria via MainController -> ManageChatSessionService
                if self._app_state.active_chat_session:
                    updated_session = self._app_state.active_chat_session.copy(
                        deep=True, update={"current_working_directory": new_path}
                    )
                    self._app_state.active_chat_session = updated_session  # Dispara listener
                else:  # Se não há sessão ativa, apenas define o CWD no AppState (menos comum)
                    # self._app_state.some_global_cwd = new_path (se existisse tal campo)
                    logger.warning("Nenhuma sessão ativa para atualizar CWD, apenas mudando visualização local.")

    def _get_selected_paths(self) -> List[Path]:
        selected_indexes = self.tree_view.selectionModel().selectedIndexes()
        paths = set()  # Usar set para evitar duplicatas se múltiplas colunas forem selecionadas para o mesmo item
        for index in selected_indexes:
            if index.column() == 0:  # Considerar apenas a primeira coluna (nome do arquivo/pasta)
                file_path_str = self._model.filePath(index)
                if file_path_str:
                    paths.add(Path(file_path_str))
        return list(paths)

    def _show_context_menu(self, position):
        menu = QMenu(self)
        selected_paths = self._get_selected_paths()

        if not selected_paths:
            action_no_selection = QAction("Nenhum item selecionado", self)
            action_no_selection.setEnabled(False)
            menu.addAction(action_no_selection)
        else:
            # Verificar se TODOS os selecionados já estão no contexto
            all_selected_in_context = all(p in self._context_paths for p in selected_paths)
            # Verificar se ALGUM dos selecionados está no contexto (para habilitar "Remover")
            any_selected_in_context = any(p in self._context_paths for p in selected_paths)

            action_add_context = QAction(f"Adicionar {len(selected_paths)} ao Contexto", self)
            action_add_context.setEnabled(not all_selected_in_context)  # Habilitar se nem todos estão no contexto
            action_add_context.triggered.connect(self._handle_add_to_context)
            menu.addAction(action_add_context)

            action_remove_context = QAction(f"Remover {len(selected_paths)} do Contexto", self)
            action_remove_context.setEnabled(any_selected_in_context)  # Habilitar se algum estiver no contexto
            action_remove_context.triggered.connect(self._handle_remove_from_context)
            menu.addAction(action_remove_context)

        menu.exec(self.tree_view.viewport().mapToGlobal(position))

    def _handle_add_to_context(self):
        selected_paths = self._get_selected_paths()
        changed = False
        for path in selected_paths:
            if path not in self._context_paths:
                self._context_paths.add(path)
                changed = True
        if changed:
            self._emit_context_changed_signal()
            self._update_tree_view_item_styles()

    def _handle_remove_from_context(self):
        selected_paths = self._get_selected_paths()
        changed = False
        for path in selected_paths:
            if path in self._context_paths:
                self._context_paths.remove(path)
                changed = True
        if changed:
            self._emit_context_changed_signal()
            self._update_tree_view_item_styles()

    def remove_path_from_context_external(self, path_to_remove: Path):
        """Chamado externamente (ex: pelo MainController via ChatPanel) para remover um item."""
        if path_to_remove in self._context_paths:
            self._context_paths.remove(path_to_remove)
            self._emit_context_changed_signal()
            self._update_tree_view_item_styles()
            logger.info(f"'{path_to_remove.name}' removido do contexto (externamente).")

    def _emit_context_changed_signal(self):
        logger.debug(f"FileExplorer: Emitindo sinal context_selection_changed com {len(self._context_paths)} caminhos.")
        # O MainController conectará este sinal Blinker e atualizará o AppState
        # chamando o ManageChatSessionService.
        app_signals.context_selection_changed.send(self, selected_paths=list(self._context_paths))

    def _update_tree_view_item_styles(self):
        """Percorre os itens visíveis na árvore e aplica estilo se estiverem em _context_paths."""
        # Esta é uma forma simples. Para árvores grandes, pode ser ineficiente.
        # Uma abordagem melhor seria usar um QStyledItemDelegate ou atualizar apenas os itens afetados.
        # Por enquanto, vamos forçar um redesenho que reavalia os dados.
        # O QFileSystemModel não tem um método fácil para "repintar" um item específico
        # com base em dados externos.
        # Uma forma de forçar a reavaliação é resetar o modelo, mas isso é pesado.
        # Outra é emitir dataChanged no modelo para os índices relevantes.

        # Solução simples: apenas logar, a UI pode não refletir visualmente de imediato
        # sem um delegate customizado ou reset do modelo.
        # logger.debug(f"Estilos da árvore deveriam ser atualizados. Contexto: {self._context_paths}")

        # Para uma atualização visual simples (pode ser lento para diretórios grandes):
        # Se o modelo já estiver populado, podemos tentar emitir dataChanged para todos os itens.
        # Isso é complexo. Uma alternativa mais simples é que o QFileSystemModel
        # não suporta bem a estilização dinâmica baseada em estado externo sem um delegate.

        # O que podemos fazer é, quando o contexto muda, se o item estiver visível,
        # tentar obter seu QStandardItem (se não for QFileSystemModel) e mudar o background.
        # Com QFileSystemModel, é mais difícil.
        # Por enquanto, a lógica de _context_paths está correta. A representação visual
        # pode ser um refinamento futuro com um delegate.

        # Forçar um layout pode ajudar em alguns casos, mas não para cor de fundo de item.
        # self.tree_view.viewport().update()
        # self.tree_view.updateGeometries()
        pass  # A estilização visual dos itens em contexto será um refinamento.

    # --- Slots para Atualizações do AppState (chamados pelo MainController/MainWindow) ---
    def on_active_session_changed_from_appstate(self, active_session: Optional[ChatSession]):
        logger.debug("FileExplorerPanelQt: Sessão ativa mudou (via AppState listener).")
        if active_session:
            new_cwd = active_session.current_working_directory
            new_context = set(active_session.context_file_paths or [])

            if self._current_root_path != new_cwd:
                if new_cwd:
                    self.set_root_directory(new_cwd)
                else:  # Limpar se CWD for None
                    self.path_display_edit.setText("")
                    self._model.setRootPath("")
                    self._current_root_path = None

            if self._context_paths != new_context:
                self._context_paths = new_context
                self._update_tree_view_item_styles()
        else:  # Nenhuma sessão ativa
            self.path_display_edit.setText("")
            self._model.setRootPath("")
            self._current_root_path = None
            if self._context_paths:  # Se havia contexto, limpar e emitir
                self._context_paths.clear()
                self._emit_context_changed_signal()
            self._update_tree_view_item_styles()
