# dev_assistant_pro/infrastructure/external_services/file_context_builder_impl.py
import logging
from pathlib import Path
from typing import Callable, List, Optional  # Adicionado Callable

from dev_assistant_pro.core.domain.models import ConsoleMessage, FileContextItem  # Usar ConsoleMessage para log

# Importar a interface do Port e o DTO do Domínio
from dev_assistant_pro.core.domain.ports import IFileContextBuilder

# Importar AppState para log no console da UI (opcional, ou passar um logger/callback)
# from dev_assistant_pro.app_logic.app_state import AppState

logger = logging.getLogger("DevAssistantApp.Infrastructure")

# Constantes de limite (podem vir de uma configuração no futuro)
DEFAULT_MAX_CONTEXT_FILES = 10
DEFAULT_MAX_FILE_SIZE_BYTES = 100 * 1024  # 100KB
DEFAULT_MAX_TOTAL_CONTEXT_SIZE_BYTES = 500 * 1024  # 500KB


class FileContextBuilderImpl(IFileContextBuilder):
    def __init__(
        self,
        console_message_callback: Optional[Callable[[ConsoleMessage], None]] = None,  # Callback para logar na UI
        max_files: int = DEFAULT_MAX_CONTEXT_FILES,
        max_file_size: int = DEFAULT_MAX_FILE_SIZE_BYTES,
        max_total_size: int = DEFAULT_MAX_TOTAL_CONTEXT_SIZE_BYTES,
    ):
        self._console_message_callback = console_message_callback
        self.max_files = max_files
        self.max_file_size = max_file_size
        self.max_total_size = max_total_size
        logger.debug("FileContextBuilderImpl inicializado.")

    def _log_to_console(self, message: str, tag: str = "info"):
        if self._console_message_callback:
            console_msg = ConsoleMessage(text=message, tag=tag)
            self._console_message_callback(console_msg)
        else:
            # Fallback para o logger padrão se nenhum callback for fornecido
            if tag == "stderr" or tag == "error":
                logger.error(f"FileContextBuilder: {message}")
            else:
                logger.info(f"FileContextBuilder: {message}")

    def build_context_from_paths(self, paths: List[Path]) -> List[FileContextItem]:
        context_items: List[FileContextItem] = []
        total_bytes_read = 0
        files_processed_count = 0

        if not paths:
            return []

        paths_to_log_str = [p.name for p in paths[: self.max_files]]
        self._log_to_console(f"Iniciando leitura de contexto para: {', '.join(paths_to_log_str)}...", "info")

        for file_path in paths:
            if not isinstance(file_path, Path):
                self._log_to_console(
                    f"Item de contexto '{file_path}' não é um objeto Path válido e será ignorado.", "stderr"
                )
                continue

            if files_processed_count >= self.max_files:
                msg = f"Aviso: Limite de {self.max_files} arquivos de contexto atingido. Ignorando o restante."
                self._log_to_console(msg, "stderr")
                break

            if not file_path.is_file():
                # Não logar aviso para cada pasta, pois o usuário pode selecionar pastas intencionalmente
                # e o FileExplorerPanel já lida com a expansão.
                # Apenas arquivos são lidos para conteúdo.
                # self._log_to_console(f"Item '{file_path.name}' não é um arquivo e será ignorado para leitura de conteúdo.", "info")
                continue

            try:
                file_size_bytes = file_path.stat().st_size

                if file_size_bytes == 0:
                    content = ""
                elif file_size_bytes > self.max_file_size:
                    msg = f"Aviso: Arquivo '{file_path.name}' ({file_size_bytes // 1024}KB) excede o limite de {self.max_file_size // 1024}KB e será ignorado."
                    self._log_to_console(msg, "stderr")
                    continue

                if total_bytes_read + file_size_bytes > self.max_total_size:
                    msg = f"Aviso: Limite total de tamanho do contexto (~{self.max_total_size // 1024}KB) atingido. Arquivo '{file_path.name}' e seguintes ignorados."
                    self._log_to_console(msg, "stderr")
                    break

                content = ""
                try:
                    with file_path.open("r", encoding="utf-8") as f:
                        content = f.read()
                except UnicodeDecodeError:
                    try:
                        with file_path.open("r", encoding="latin-1") as f:
                            content = f.read()
                        self._log_to_console(f"Nota: Arquivo '{file_path.name}' lido com encoding latin-1.", "info")
                    except Exception as e_read:
                        self._log_to_console(f"Erro ao ler arquivo '{file_path.name}' com fallback: {e_read}", "stderr")
                        continue  # Pular este arquivo
                except Exception as e_utf8:
                    self._log_to_console(f"Erro ao ler arquivo '{file_path.name}' com UTF-8: {e_utf8}", "stderr")
                    continue  # Pular este arquivo

                context_items.append(
                    FileContextItem(
                        name=file_path.name,
                        path=file_path,  # Guardar o Path completo
                        content=content,
                    )
                )
                total_bytes_read += file_size_bytes
                files_processed_count += 1

            except OSError as e:  # Exceções como PermissionError
                self._log_to_console(
                    f"Erro de sistema ao processar arquivo de contexto '{file_path.name}': {e.strerror}", "stderr"
                )
            except Exception as e_gen:  # Captura geral para erros inesperados
                self._log_to_console(
                    f"Erro inesperado ao processar arquivo de contexto '{file_path.name}': {e_gen}", "stderr"
                )

        if files_processed_count > 0:
            self._log_to_console(
                f"Contexto de {files_processed_count} arquivo(s) preparado ({total_bytes_read // 1024}KB).", "info"
            )
        elif paths:  # Se caminhos foram fornecidos mas nenhum arquivo foi processado
            self._log_to_console("Nenhum arquivo válido encontrado nos caminhos fornecidos para o contexto.", "info")

        return context_items
