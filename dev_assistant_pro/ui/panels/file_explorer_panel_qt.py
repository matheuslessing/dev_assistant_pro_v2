# dev_assistant_pro/ui/panels/file_explorer_panel_qt.py
import logging
from pathlib import Path
from typing import Any, List, Optional, Set

# Adicionar QFont para o ícone do botão
from PyQt6.QtCore import QDir, Qt
from PyQt6.QtCore import pyqtSlot as QtSlot
from PyQt6.QtGui import QFileSystemModel  # Adicionado QFont
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMenu,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from dev_assistant_pro.app_logic import signals as app_signals
from dev_assistant_pro.app_logic.app_state import AppState
from dev_assistant_pro.core.domain.models import ChatSession

# Importar o helper de ícones
from dev_assistant_pro.ui.theme import material_symbols

logger = logging.getLogger("DevAssistantApp.UI.Panel")


class FileExplorerPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("FileExplorerPanelQt")  # objectName para o painel em si

        self._current_root_path: Optional[Path] = None
        self._context_paths: Set[Path] = set()

        self._model = QFileSystemModel(self)
        self._model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.Hidden)

        self._setup_ui()
        self._connect_signals_slots()

        if self._app_state:
            self._load_state_from_appstate()
        else:
            self.set_root_directory(Path(QDir.homePath()))

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)  # Margens pequenas para painéis
        main_layout.setSpacing(5)

        top_bar_layout = QHBoxLayout()
        self.btn_open_folder = QPushButton()  # Texto será definido com ícone
        self.btn_open_folder.setObjectName("OpenFileButton")  # Para QSS
        # Configurar ícone e texto para btn_open_folder
        try:
            # Usar um ícone de pasta ou "upload"
            icon_char_open_folder = material_symbols.ICON_FOLDER_OPEN  # ou ICON_FILE_UPLOAD
            # A fonte do ícone será definida pelo QSS herdado ou específico
            self.btn_open_folder.setText(f"{icon_char_open_folder}  Abrir Pasta")
        except AttributeError:
            logger.warning(
                "Constante de ícone não encontrada em material_symbols.py para btn_open_folder. Usando texto simples."
            )
            self.btn_open_folder.setText(" Abrir Pasta")  # Fallback
        except Exception as e:
            logger.error(f"Erro ao definir ícone para btn_open_folder: {e}", exc_info=True)
            self.btn_open_folder.setText(" Abrir Pasta")  # Fallback

        top_bar_layout.addWidget(self.btn_open_folder)

        self.path_display_edit = QLineEdit()
        self.path_display_edit.setObjectName("PathDisplayEdit")  # Para QSS
        self.path_display_edit.setReadOnly(True)
        self.path_display_edit.setPlaceholderText("Nenhum diretório raiz selecionado")
        top_bar_layout.addWidget(self.path_display_edit, 1)  # Input expande
        main_layout.addLayout(top_bar_layout)

        self.tree_view = QTreeView(self)
        self.tree_view.setModel(self._model)
        self.tree_view.setObjectName("FileExplorerTreeView")  # Já definido
        self.tree_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.setSortingEnabled(True)
        self.tree_view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree_view.setAnimated(True)
        self.tree_view.setIndentation(15)  # Indentação dos itens da árvore

        header = self.tree_view.header()
        header.setObjectName("FileExplorerTreeHeader")  # Para QSS
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)  # Coluna Nome
        # Ocultar outras colunas por padrão, exceto talvez Tamanho
        # A ordem das colunas é: Nome, Tamanho, Tipo, Data de Modificação
        if self._model.columnCount() > 1:  # Tamanho
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
            self.tree_view.setColumnWidth(1, 100)
        if self._model.columnCount() > 2:  # Tipo
            self.tree_view.setColumnHidden(2, True)
        if self._model.columnCount() > 3:  # Data
            header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
            self.tree_view.setColumnWidth(3, 150)
        # Ocultar outras colunas se houver
        for i in range(4, self._model.columnCount()):
            self.tree_view.setColumnHidden(i, True)

        main_layout.addWidget(self.tree_view, 1)  # Árvore expande
        self.setLayout(main_layout)

    # ... (o resto da classe FileExplorerPanelQt permanece o mesmo: _connect_signals_slots, _load_state_from_appstate, etc.)
    # A função _update_tree_view_item_styles ainda não fará muito sem um delegate.

    def _connect_signals_slots(self):
        self.btn_open_folder.clicked.connect(self._handle_open_folder_dialog)
        self.tree_view.customContextMenuRequested.connect(self._show_context_menu)
        if self._model:  # Adicionar checagem
            self._model.layoutChanged.connect(self._update_tree_view_item_styles_on_layout_change)

    def _load_state_from_appstate(self):
        if not self._app_state:
            return
        active_session = self._app_state.active_chat_session
        initial_path_to_set = Path(QDir.homePath())

        if active_session:
            if active_session.current_working_directory:
                initial_path_to_set = active_session.current_working_directory
            self._context_paths = set(active_session.context_file_paths or [])
        else:
            self._context_paths.clear()
        self.set_root_directory(initial_path_to_set)

    @QtSlot(Path)
    def set_root_directory(self, directory_path: Path):
        if directory_path and directory_path.is_dir():
            qt_dir_path_str = str(directory_path.resolve())
            if self._current_root_path == directory_path.resolve():
                if self.path_display_edit.text() != qt_dir_path_str:
                    self.path_display_edit.setText(qt_dir_path_str)
                self._update_tree_view_item_styles()
                return

            logger.info(f"FileExplorer: Definindo diretório raiz para: {qt_dir_path_str}")
            self._current_root_path = directory_path.resolve()
            self.path_display_edit.setText(qt_dir_path_str)

            if self._model:  # Adicionar checagem
                root_model_index = self._model.setRootPath(qt_dir_path_str)
                self.tree_view.setRootIndex(root_model_index)
                self.tree_view.scrollTo(root_model_index)  # Rolar para o topo
            self._update_tree_view_item_styles()
        else:
            logger.warning(f"FileExplorer: Tentativa de definir diretório raiz inválido: {directory_path}")
            self.path_display_edit.setText("Diretório inválido ou inacessível")
            if self._model:  # Adicionar checagem
                self._model.setRootPath("")
            self._current_root_path = None
            self._update_tree_view_item_styles()

    def _handle_open_folder_dialog(self):
        start_dir_str = (
            str(self._current_root_path)
            if self._current_root_path and self._current_root_path.exists()
            else QDir.homePath()
        )
        dir_path_str = QFileDialog.getExistingDirectory(self, "Selecionar Pasta Raiz do Projeto", start_dir_str)

        if dir_path_str:
            new_path = Path(dir_path_str)
            if self._current_root_path != new_path.resolve():
                self.set_root_directory(new_path)
                app_signals.ui_context_selection_changed.send(
                    self,
                    new_cwd=new_path,
                    context_paths=list(self._context_paths),  # Envia lista
                )
                logger.debug(f"Sinal ui_context_selection_changed emitido com novo CWD: {new_path}")

    def _get_selected_paths(self) -> List[Path]:
        if not self.tree_view.selectionModel():  # Checagem de segurança
            return []
        selected_indexes = self.tree_view.selectionModel().selectedIndexes()
        paths = set()  # Usar set para evitar duplicatas de caminhos (mesmo arquivo selecionado em colunas diferentes)
        if self._model:  # Adicionar checagem
            for index in selected_indexes:
                if index.column() == 0:  # Considerar apenas a coluna do nome do arquivo
                    file_path_str = self._model.filePath(index)
                    if file_path_str:
                        paths.add(Path(file_path_str).resolve())
        return list(paths)

    def _show_context_menu(self, position_in_viewport_coords):
        menu = QMenu(self)
        selected_paths = self._get_selected_paths()

        if not selected_paths:
            action = menu.addAction("Nenhum item selecionado")
            action.setEnabled(False)
        else:
            not_all_in_context = any(p not in self._context_paths for p in selected_paths)
            add_action = menu.addAction(f"Adicionar {len(selected_paths)} ao Contexto")
            add_action.setEnabled(not_all_in_context)
            add_action.triggered.connect(self._handle_add_to_context)

            any_in_context = any(p in self._context_paths for p in selected_paths)
            remove_action = menu.addAction(f"Remover {len(selected_paths)} do Contexto")
            remove_action.setEnabled(any_in_context)
            remove_action.triggered.connect(self._handle_remove_from_context)

        viewport = self.tree_view.viewport()
        if viewport:  # Checar se viewport não é None
            menu.exec(viewport.mapToGlobal(position_in_viewport_coords))
        else:
            logger.warning("FileExplorerPanelQt: Viewport não disponível para mostrar menu de contexto.")

    def _handle_add_to_context(self):
        selected_paths = self._get_selected_paths()
        changed = False
        for path in selected_paths:
            if path not in self._context_paths:
                self._context_paths.add(path)
                changed = True
        if changed:
            self._emit_context_paths_changed_signal()
            self._update_tree_view_item_styles()

    def _handle_remove_from_context(self):
        selected_paths = self._get_selected_paths()
        changed = False
        for path in selected_paths:
            if path in self._context_paths:
                self._context_paths.remove(path)
                changed = True
        if changed:
            self._emit_context_paths_changed_signal()
            self._update_tree_view_item_styles()

    def remove_path_from_context_external(self, path_to_remove: Path):
        resolved_path = path_to_remove.resolve()
        if resolved_path in self._context_paths:
            self._context_paths.remove(resolved_path)
            self._emit_context_paths_changed_signal()
            self._update_tree_view_item_styles()
            logger.info(f"'{resolved_path.name}' removido do contexto (externamente).")

    def _emit_context_paths_changed_signal(self):
        logger.debug(f"FileExplorer: Emitindo sinal context_selection_changed com {len(self._context_paths)} caminhos.")
        app_signals.ui_context_selection_changed.send(
            self,
            selected_paths=list(self._context_paths),  # Enviar lista
            new_cwd=self._current_root_path,
        )

    def _update_tree_view_item_styles_on_layout_change(self):
        self._update_tree_view_item_styles()

    def _update_tree_view_item_styles(self):
        # Sem um QStyledItemDelegate, não podemos mudar facilmente cores de fundo
        # de itens individuais do QFileSystemModel.
        # Forçar um repaint é o máximo que podemos fazer para garantir que o QSS geral seja aplicado.
        if self.tree_view.viewport():  # Checar se viewport não é None
            self.tree_view.viewport().update()

    @QtSlot(object)
    def on_active_session_changed_from_appstate(self, payload: Any):
        active_session: Optional[ChatSession] = payload if isinstance(payload, ChatSession) else None
        logger.debug(
            f"FileExplorerPanelQt: Sessão ativa mudou (via AppState). CWD: {active_session.current_working_directory if active_session else 'None'}"
        )

        new_cwd: Optional[Path] = None
        new_context_paths_set: Set[Path] = set()

        if active_session:
            if active_session.current_working_directory:
                new_cwd = active_session.current_working_directory.resolve()
            if active_session.context_file_paths:  # Assegurar que context_file_paths é uma lista de Paths
                new_context_paths_set = {
                    (p.resolve() if isinstance(p, Path) else Path(str(p)).resolve())
                    for p in active_session.context_file_paths
                }

        current_resolved_root = self._current_root_path.resolve() if self._current_root_path else None
        if current_resolved_root != new_cwd:
            if new_cwd and new_cwd.is_dir():
                self.set_root_directory(new_cwd)
            elif not new_cwd and current_resolved_root is not None:
                self.path_display_edit.setText("")
                if self._model:
                    self._model.setRootPath("")
                self._current_root_path = None
                logger.info("FileExplorer: Diretório raiz limpo pois CWD da sessão é None.")

        if self._context_paths != new_context_paths_set:
            self._context_paths = new_context_paths_set
            logger.debug(f"FileExplorer: Contexto atualizado do AppState: {len(self._context_paths)} itens.")
            self._update_tree_view_item_styles()
