# dev_assistant_pro/infrastructure/external_services/file_context_builder_impl.py
import logging
from pathlib import Path
from typing import Callable, List, Optional, Tuple  # Adicionado Tuple

from dev_assistant_pro.core.domain.models import FileContextItem
from dev_assistant_pro.core.domain.ports import IFileContextBuilder

logger = logging.getLogger("DevAssistantApp.Infrastructure")

DEFAULT_MAX_CONTEXT_FILES = 10
DEFAULT_MAX_FILE_SIZE_BYTES = 100 * 1024  # 100KB
DEFAULT_MAX_TOTAL_CONTEXT_SIZE_BYTES = 500 * 1024  # 500KB


class FileContextBuilderImpl(IFileContextBuilder):
    def __init__(
        self,
        console_message_callback: Optional[Callable[[str, str], None]] = None,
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
            self._console_message_callback(message, tag)
        else:
            if tag == "stderr" or tag == "error":  # Corrigido para 'error'
                logger.error(f"FileContextBuilder: {message}")
            else:
                logger.info(f"FileContextBuilder: {message}")

    # Modificar o tipo de retorno
    def build_context_from_paths(self, paths: List[Path]) -> Tuple[List[FileContextItem], List[str]]:
        context_items: List[FileContextItem] = []
        warning_messages: List[str] = []  # Nova lista para mensagens de aviso
        total_bytes_read = 0
        files_processed_count = 0

        if not paths:
            return [], []

        paths_to_log_str = [p.name for p in paths[: self.max_files]]
        self._log_to_console(f"Iniciando leitura de contexto para: {', '.join(paths_to_log_str)}...", "info")

        for file_path in paths:
            if not isinstance(file_path, Path):
                msg = f"Item de contexto '{file_path}' não é um objeto Path válido e será ignorado."
                self._log_to_console(msg, "stderr")
                warning_messages.append(msg)
                continue

            if files_processed_count >= self.max_files:
                msg = f"Aviso: Limite de {self.max_files} arquivos de contexto atingido. Arquivo '{file_path.name}' e seguintes ignorados."
                self._log_to_console(msg, "stderr")
                warning_messages.append(msg)
                break  # Interrompe o loop se o limite de arquivos for atingido

            if not file_path.is_file():
                # Ignorar diretórios ou itens que não são arquivos, sem necessariamente um aviso,
                # a menos que você queira ser explícito sobre isso.
                # Por ora, apenas pulamos.
                continue

            try:
                file_size_bytes = file_path.stat().st_size

                if file_size_bytes == 0:
                    # Processar arquivos vazios normalmente, se desejado
                    content = ""
                elif file_size_bytes > self.max_file_size:
                    msg = f"Aviso: Arquivo '{file_path.name}' ({file_size_bytes // 1024}KB) excede o limite individual de {self.max_file_size // 1024}KB e foi ignorado."
                    self._log_to_console(msg, "stderr")
                    warning_messages.append(msg)
                    continue

                if (
                    total_bytes_read + file_size_bytes > self.max_total_size and files_processed_count > 0
                ):  # Adicionado 'files_processed_count > 0' para permitir pelo menos um arquivo se ele sozinho exceder o total
                    msg = f"Aviso: Limite total de tamanho do contexto (~{self.max_total_size // 1024}KB) seria excedido. Arquivo '{file_path.name}' e seguintes ignorados."
                    self._log_to_console(msg, "stderr")
                    warning_messages.append(msg)
                    break  # Interrompe o loop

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
                        msg = f"Erro ao ler arquivo '{file_path.name}' com fallback: {e_read}"
                        self._log_to_console(msg, "stderr")
                        warning_messages.append(msg)
                        continue
                except Exception as e_utf8:
                    msg = f"Erro ao ler arquivo '{file_path.name}' com UTF-8: {e_utf8}"
                    self._log_to_console(msg, "stderr")
                    warning_messages.append(msg)
                    continue

                # Se o arquivo sozinho excede o limite total, mas é o primeiro, ainda pode ser adicionado se você quiser essa lógica.
                # A lógica atual com 'break' acima pode impedir isso. Ajuste se necessário.
                # A condição `total_bytes_read + file_size_bytes > self.max_total_size and files_processed_count > 0`
                # já tenta permitir o primeiro arquivo mesmo que grande.

                context_items.append(
                    FileContextItem(
                        name=file_path.name,
                        path=file_path,  # path já é um objeto Path
                        content=content,
                    )
                )
                total_bytes_read += file_size_bytes
                files_processed_count += 1

            except OSError as e:
                msg = f"Erro de sistema ao processar arquivo de contexto '{file_path.name}': {e.strerror}"
                self._log_to_console(msg, "stderr")
                warning_messages.append(msg)
            except Exception as e_gen:
                msg = f"Erro inesperado ao processar arquivo de contexto '{file_path.name}': {e_gen}"
                self._log_to_console(msg, "stderr")
                warning_messages.append(msg)

        if files_processed_count > 0:
            self._log_to_console(
                f"Contexto de {files_processed_count} arquivo(s) preparado ({total_bytes_read // 1024}KB).", "info"
            )
        elif paths and not warning_messages:  # Se caminhos foram fornecidos mas nenhum arquivo processado
            warning_messages.append(
                "Nenhum arquivo válido encontrado ou processado nos caminhos fornecidos para o contexto."
            )

        return context_items, warning_messages
