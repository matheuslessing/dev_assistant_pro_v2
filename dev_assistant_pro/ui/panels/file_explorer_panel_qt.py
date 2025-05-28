# dev_assistant_pro/ui/panels/file_explorer_panel_qt.py
import logging
from pathlib import Path
from typing import Any, List, Optional, Set

from PyQt6.QtCore import QDir, Qt  # Renomeado pyqtSignal para QtSlot para clareza
from PyQt6.QtCore import pyqtSlot as QtSlot
from PyQt6.QtGui import QFileSystemModel  # Adicionado QPalette, QColor, QBrush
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

logger = logging.getLogger("DevAssistantApp.UI.Panel")


class FileExplorerPanelQt(QWidget):
    def __init__(self, app_state: Optional[AppState] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._app_state = app_state
        self.setObjectName("FileExplorerPanelQt")

        self._current_root_path: Optional[Path] = None
        self._context_paths: Set[Path] = set()

        self._model = QFileSystemModel(self)
        self._model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.Hidden)
        # Não definir root path aqui, será feito em _load_state_from_appstate ou set_root_directory

        self._setup_ui()
        self._connect_signals_slots()

        if self._app_state:
            self._load_state_from_appstate()
        else:  # Se não houver AppState, definir um diretório inicial padrão (ex: home)
            self.set_root_directory(Path(QDir.homePath()))

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(5)

        top_bar_layout = QHBoxLayout()
        self.btn_open_folder = QPushButton("📂 Abrir Pasta")
        top_bar_layout.addWidget(self.btn_open_folder)

        self.path_display_edit = QLineEdit()
        self.path_display_edit.setReadOnly(True)
        self.path_display_edit.setPlaceholderText("Nenhum diretório selecionado")
        top_bar_layout.addWidget(self.path_display_edit)
        main_layout.addLayout(top_bar_layout)

        self.tree_view = QTreeView(self)
        self.tree_view.setModel(self._model)
        self.tree_view.setObjectName("FileExplorerTreeView")
        self.tree_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.setSortingEnabled(True)
        self.tree_view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree_view.setAnimated(True)  # Pequena animação ao expandir/colapsar
        self.tree_view.setIndentation(15)

        header = self.tree_view.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i in range(1, self._model.columnCount()):
            if i == 1:  # Tamanho
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
                self.tree_view.setColumnWidth(i, 100)
            elif i == 3:  # Data de Modificação
                header.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
                self.tree_view.setColumnWidth(i, 150)
            else:
                self.tree_view.setColumnHidden(i, True)

        main_layout.addWidget(self.tree_view)
        self.setLayout(main_layout)

    def _connect_signals_slots(self):
        self.btn_open_folder.clicked.connect(self._handle_open_folder_dialog)
        self.tree_view.customContextMenuRequested.connect(self._show_context_menu)
        # O QFileSystemModel emite layoutChanged quando o diretório raiz muda ou arquivos são alterados.
        # Podemos usar isso para tentar re-estilizar, mas a estilização por item é melhor com delegate.
        self._model.layoutChanged.connect(self._update_tree_view_item_styles_on_layout_change)

    def _load_state_from_appstate(self):
        if not self._app_state:
            return
        active_session = self._app_state.active_chat_session
        initial_path_to_set = Path(QDir.homePath())  # Default seguro

        if active_session:
            if active_session.current_working_directory:
                initial_path_to_set = active_session.current_working_directory
            self._context_paths = set(active_session.context_file_paths or [])
        else:  # Sem sessão ativa, limpar contexto
            self._context_paths.clear()

        self.set_root_directory(initial_path_to_set)  # Isso também chamará _update_tree_view_item_styles

    @QtSlot(Path)
    def set_root_directory(self, directory_path: Path):
        if directory_path and directory_path.is_dir():
            qt_dir_path_str = str(directory_path.resolve())  # Usar caminho absoluto resolvido
            if self._current_root_path == directory_path.resolve():
                # Se o caminho já é o mesmo, apenas garantir que a UI esteja sincronizada
                if self.path_display_edit.text() != qt_dir_path_str:
                    self.path_display_edit.setText(qt_dir_path_str)
                # Não precisa recarregar o modelo se o caminho raiz não mudou
                self._update_tree_view_item_styles()  # Apenas atualizar estilos
                return

            logger.info(f"FileExplorer: Definindo diretório raiz para: {qt_dir_path_str}")
            self._current_root_path = directory_path.resolve()
            self.path_display_edit.setText(qt_dir_path_str)

            # Importante: setRootPath pode ser demorado para diretórios grandes.
            # Considere executar em uma thread se causar congelamentos na UI.
            # Por agora, vamos manter na thread principal.
            root_model_index = self._model.setRootPath(qt_dir_path_str)
            self.tree_view.setRootIndex(root_model_index)

            # Expandir o nó raiz para mostrar o conteúdo inicial (opcional)
            # self.tree_view.expand(root_model_index)
            self.tree_view.scrollTo(root_model_index)
            self._update_tree_view_item_styles()  # Atualizar estilos para o novo diretório
        else:
            logger.warning(f"FileExplorer: Tentativa de definir diretório raiz inválido: {directory_path}")
            self.path_display_edit.setText("Diretório inválido ou inacessível")
            self._model.setRootPath("")  # Limpa a visualização
            self._current_root_path = None
            self._update_tree_view_item_styles()  # Limpar estilos

    def _handle_open_folder_dialog(self):
        start_dir = (
            str(self._current_root_path)
            if self._current_root_path and self._current_root_path.exists()
            else QDir.homePath()
        )
        dir_path_str = QFileDialog.getExistingDirectory(self, "Selecionar Pasta", start_dir)

        if dir_path_str:
            new_path = Path(dir_path_str)
            if self._current_root_path != new_path.resolve():
                self.set_root_directory(new_path)  # Atualiza a UI localmente
                # Notificar o MainController para atualizar o AppState
                # O MainController escutará este sinal e chamará o serviço apropriado.
                app_signals.ui_context_selection_changed.send(
                    self, new_cwd=new_path, context_paths=list(self._context_paths)
                )
                logger.debug(f"Sinal ui_context_selection_changed emitido com novo CWD: {new_path}")

    def _get_selected_paths(self) -> List[Path]:
        selected_indexes = self.tree_view.selectionModel().selectedIndexes()
        paths = set()
        for index in selected_indexes:
            if index.column() == 0:
                file_path_str = self._model.filePath(index)
                if file_path_str:
                    paths.add(Path(file_path_str).resolve())  # Usar caminhos resolvidos
        return list(paths)

    def _show_context_menu(self, position_in_viewport_coords):
        menu = QMenu(self)
        selected_paths = self._get_selected_paths()

        if not selected_paths:
            no_selection_action = menu.addAction("Nenhum item selecionado")
            no_selection_action.setEnabled(False)
        else:
            # Ação para adicionar todos os selecionados ao contexto
            # Verificar se algum dos selecionados *não* está no contexto
            not_all_in_context = any(p not in self._context_paths for p in selected_paths)
            add_action = menu.addAction(f"Adicionar {len(selected_paths)} ao Contexto")
            add_action.setEnabled(not_all_in_context)
            add_action.triggered.connect(self._handle_add_to_context)

            # Ação para remover todos os selecionados do contexto
            # Verificar se algum dos selecionados *está* no contexto
            any_in_context = any(p in self._context_paths for p in selected_paths)
            remove_action = menu.addAction(f"Remover {len(selected_paths)} do Contexto")
            remove_action.setEnabled(any_in_context)
            remove_action.triggered.connect(self._handle_remove_from_context)

        menu.exec(self.tree_view.viewport().mapToGlobal(position_in_viewport_coords))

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
            selected_paths=list(self._context_paths),
            new_cwd=self._current_root_path,  # Enviar CWD atual também, caso seja relevante
        )

    def _update_tree_view_item_styles_on_layout_change(self):
        # Chamado quando o modelo muda (ex: arquivos adicionados/removidos externamente)
        # ou quando o diretório raiz muda.
        # logger.debug("FileExplorer: Layout do modelo mudou, atualizando estilos.")
        self._update_tree_view_item_styles()

    def _update_tree_view_item_styles(self):
        """
        Atualiza o estilo dos itens na árvore para refletir se estão no contexto.
        Esta é uma implementação básica. Para melhor desempenho e aparência,
        um QStyledItemDelegate customizado seria ideal.
        """
        # logger.debug(f"Tentando atualizar estilos. Contexto atual: {self._context_paths}")
        # QFileSystemModel não permite modificar dados como background diretamente por item.
        # A forma de fazer isso visualmente seria com um QStyledItemDelegate.
        # Sem um delegate, não podemos mudar a cor de fundo de itens individuais facilmente.
        # O que podemos fazer é forçar um repaint, mas isso não mudará as cores.
        self.tree_view.viewport().update()

    # --- Slots para Atualizações do AppState (chamados pelo MainController/MainWindow) ---
    @QtSlot(object)  # Payload é ChatSession ou None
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
            if active_session.context_file_paths:
                new_context_paths_set = {p.resolve() for p in active_session.context_file_paths}

        # Atualizar diretório raiz se mudou
        current_resolved_root = self._current_root_path.resolve() if self._current_root_path else None
        if current_resolved_root != new_cwd:
            if new_cwd and new_cwd.is_dir():
                self.set_root_directory(new_cwd)
            elif not new_cwd and current_resolved_root is not None:  # CWD foi removido
                self.path_display_edit.setText("")
                self._model.setRootPath("")
                self._current_root_path = None
                logger.info("FileExplorer: Diretório raiz limpo pois CWD da sessão é None.")

        # Atualizar caminhos de contexto se mudaram
        if self._context_paths != new_context_paths_set:
            self._context_paths = new_context_paths_set
            logger.debug(f"FileExplorer: Contexto atualizado do AppState: {len(self._context_paths)} itens.")
            self._update_tree_view_item_styles()  # Tentar atualizar a UI
