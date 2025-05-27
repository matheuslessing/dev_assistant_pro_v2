# dev_assistant_pro/infrastructure/external_services/subprocess_command_executor.py
import asyncio
import logging
import os  # Para os.getcwd()
from pathlib import Path
from typing import AsyncIterator, Callable, List, Optional  # Adicionado Callable

from dev_assistant_pro.core.domain.models import ConsoleMessage  # Para log via callback

# Importar a interface do Port e o DTO do Domínio
from dev_assistant_pro.core.domain.ports import CommandOutputEvent, ICommandExecutor

logger = logging.getLogger("DevAssistantApp.Infrastructure")


class SubprocessCommandExecutor(ICommandExecutor):
    def __init__(self, console_message_callback: Optional[Callable[[ConsoleMessage], None]] = None):
        self._console_message_callback = console_message_callback
        logger.debug("SubprocessCommandExecutor inicializado.")

    def _log_to_console(self, message: str, tag: str = "info", command_str: Optional[str] = None):
        if self._console_message_callback:
            console_msg = ConsoleMessage(text=message, tag=tag)
            self._console_message_callback(console_msg)
        else:
            log_prefix = f"CmdExec ({command_str if command_str else ''}): "
            if tag == "stderr" or tag == "error":
                logger.error(f"{log_prefix}{message}")
            else:
                logger.info(f"{log_prefix}{message}")

    async def _iterate_and_yield_stream(
        self, stream_reader: asyncio.StreamReader, stream_type: str, command_str: str
    ) -> AsyncIterator[CommandOutputEvent]:
        """Helper coroutine para iterar sobre _read_stream e fazer yield."""
        # _read_stream já é um AsyncIterator, então podemos iterar diretamente sobre ele
        async for event in self._read_stream(stream_reader, stream_type, command_str):
            yield event

    async def _read_stream(
        self, stream: asyncio.StreamReader, stream_type: str, command_str: str
    ) -> AsyncIterator[CommandOutputEvent]:
        while True:
            try:
                line_bytes = await stream.readline()
                if not line_bytes:
                    break
                line_str = line_bytes.decode(errors="replace").rstrip()
                yield CommandOutputEvent(type=stream_type, data=line_str, command_str=command_str)
            except asyncio.CancelledError:
                logger.info(f"Leitura do stream '{stream_type}' para '{command_str}' cancelada.")
                break
            except Exception as e:
                error_msg = f"Erro ao ler stream '{stream_type}' para '{command_str}': {e}"
                logger.error(error_msg, exc_info=True)
                yield CommandOutputEvent(type="error", data=error_msg, command_str=command_str)
                break

    async def execute_command(
        self, command_parts: List[str], working_directory: Optional[Path] = None
    ) -> AsyncIterator[CommandOutputEvent]:
        if not command_parts:
            yield CommandOutputEvent(type="error", data="Nenhum comando fornecido para execução.")
            return

        command_str_display = " ".join(command_parts)
        cwd_to_use = str(working_directory) if working_directory else os.getcwd()

        self._log_to_console(f"Executando: $ {command_str_display}", tag="info", command_str=command_str_display)
        self._log_to_console(f"No diretório: {cwd_to_use}", tag="info", command_str=command_str_display)

        process: Optional[asyncio.subprocess.Process] = None  # Anotar tipo
        try:
            process = await asyncio.create_subprocess_exec(
                *command_parts, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, cwd=cwd_to_use
            )

            # Verificar se stdout e stderr não são None antes de usá-los
            if process.stdout is None or process.stderr is None:
                err_msg = "Falha ao obter streams stdout/stderr do processo."
                self._log_to_console(err_msg, "error", command_str_display)
                yield CommandOutputEvent(type="error", data=err_msg, command_str=command_str_display)
                if process.returncode is None:
                    await process.wait()  # Esperar o processo terminar
                yield CommandOutputEvent(
                    type="exit_code", data=process.returncode or -1, command_str=command_str_display
                )
                return

            # Criar tarefas para consumir os streams
            # Envolver a iteração do AsyncIterator em uma corrotina para create_task
            async def consume_stream_and_collect(
                stream_reader: asyncio.StreamReader, stream_type: str, cmd_str: str, output_queue: asyncio.Queue
            ):
                try:
                    async for event_item in self._read_stream(stream_reader, stream_type, cmd_str):
                        await output_queue.put(event_item)
                except Exception as e_stream:  # Capturar exceções da leitura do stream
                    await output_queue.put(
                        CommandOutputEvent(
                            type="error", data=f"Erro no stream {stream_type}: {e_stream}", command_str=cmd_str
                        )
                    )
                finally:
                    await output_queue.put(None)  # Sinalizar fim do stream

            event_queue: asyncio.Queue[Optional[CommandOutputEvent]] = asyncio.Queue()

            stdout_consumer_task = asyncio.create_task(
                consume_stream_and_collect(process.stdout, "stdout", command_str_display, event_queue)
            )
            stderr_consumer_task = asyncio.create_task(
                consume_stream_and_collect(process.stderr, "stderr", command_str_display, event_queue)
            )

            finished_streams = 0
            while finished_streams < 2:  # Esperar que ambos os streams (stdout, stderr) terminem
                try:
                    event = await asyncio.wait_for(
                        event_queue.get(), timeout=0.1
                    )  # Pequeno timeout para não bloquear indefinidamente
                    if event is None:  # Sinal de fim de um stream
                        finished_streams += 1
                    else:
                        yield event
                    event_queue.task_done()
                except asyncio.TimeoutError:
                    # Verificar se o processo terminou enquanto esperávamos na fila
                    if process.returncode is not None:
                        logger.debug(f"Processo '{command_str_display}' terminou enquanto esperava eventos de stream.")
                        break  # Sair do loop de eventos se o processo já terminou
                    continue  # Continuar esperando se o processo ainda está rodando
                except asyncio.CancelledError:
                    logger.info(f"Consumo de eventos para '{command_str_display}' cancelado.")
                    # Cancelar as tarefas consumidoras se ainda estiverem ativas
                    if not stdout_consumer_task.done():
                        stdout_consumer_task.cancel()
                    if not stderr_consumer_task.done():
                        stderr_consumer_task.cancel()
                    # Esperar que as tarefas sejam canceladas
                    await asyncio.gather(stdout_consumer_task, stderr_consumer_task, return_exceptions=True)
                    raise  # Relançar CancelledError para ser tratado pelo bloco except externo

            # Após os streams serem totalmente lidos (ou erro/cancelamento)
            # Garantir que as tarefas consumidoras terminaram
            if not stdout_consumer_task.done():
                stdout_consumer_task.cancel()
            if not stderr_consumer_task.done():
                stderr_consumer_task.cancel()
            await asyncio.gather(stdout_consumer_task, stderr_consumer_task, return_exceptions=True)

            return_code = await process.wait()
            yield CommandOutputEvent(type="exit_code", data=return_code, command_str=command_str_display)
            self._log_to_console(
                f"Comando '{command_str_display}' finalizado com código: {return_code}",
                tag="info" if return_code == 0 else "stderr",
                command_str=command_str_display,
            )

        except FileNotFoundError:
            err_msg = f"Comando não encontrado: {command_parts[0]}"
            self._log_to_console(err_msg, "error", command_str_display)
            yield CommandOutputEvent(type="error", data=err_msg, command_str=command_str_display)
            yield CommandOutputEvent(
                type="exit_code", data=-1, command_str=command_str_display
            )  # Código de erro arbitrário
        except asyncio.CancelledError:
            logger.info(f"Execução do comando '{command_str_display}' cancelada.")
            if process and process.returncode is None:  # Se o processo ainda estiver rodando
                try:
                    process.terminate()
                    await asyncio.wait_for(process.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    logger.warning(f"Timeout ao tentar terminar o processo '{command_str_display}', forçando kill.")
                    process.kill()
                    await process.wait()
                except ProcessLookupError:  # Processo já pode ter terminado
                    pass
            yield CommandOutputEvent(
                type="info", data="Comando cancelado pelo usuário.", command_str=command_str_display
            )
            yield CommandOutputEvent(
                type="exit_code", data=process.returncode if process else -143, command_str=command_str_display
            )  # SIGTERM é 143
        except Exception as e:
            err_msg = f"Erro ao executar comando '{command_str_display}': {e}"
            self._log_to_console(err_msg, "error", command_str_display)
            logger.error(err_msg, exc_info=True)
            yield CommandOutputEvent(type="error", data=err_msg, command_str=command_str_display)
            yield CommandOutputEvent(
                type="exit_code", data=-1, command_str=command_str_display
            )  # Código de erro arbitrário
        finally:
            # Garantir que o processo seja esperado se ainda estiver por aí e não foi cancelado
            if process and process.returncode is None:
                try:
                    await asyncio.wait_for(process.wait(), timeout=0.1)  # Pequeno timeout para não bloquear
                except asyncio.TimeoutError:
                    if process.returncode is None:
                        process.kill()  # Último recurso
                    await process.wait()
                except ProcessLookupError:
                    pass
