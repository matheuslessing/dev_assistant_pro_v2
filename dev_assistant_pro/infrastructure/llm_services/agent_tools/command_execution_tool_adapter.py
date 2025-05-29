# dev_assistant_pro/infrastructure/llm_services/agent_tools/command_execution_tool_adapter.py
import asyncio
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Type  # Adicionado Type

from langchain_core.tools import BaseTool
from pydantic.v1 import BaseModel, Field  # Mantido Pydantic V1

from dev_assistant_pro.core.domain.ports import ICommandExecutor  # Corrigido import

logger = logging.getLogger("DevAssistantApp.Infrastructure.Tool")


class CommandInputSchema(BaseModel):  # Pydantic V1
    command_key: str = Field(
        description="A chave do comando predefinido a ser executado, conforme listado nos comandos permitidos."
    )
    parameter: Optional[str] = Field(None, description="O parâmetro para o comando, se o comando o exigir.")
    working_directory: Optional[str] = Field(
        None,
        description="Caminho opcional do diretório onde o comando deve ser executado. Se omitido, um padrão será usado.",
    )

    class Config:
        # Configurações do Pydantic V1, se necessário
        pass


class CommandExecutionToolAdapter(BaseTool):
    name: str = "execute_predefined_command"
    description: str = (
        "Executa um comando de sistema predefinido a partir de uma lista de comandos permitidos. "
        "Use esta ferramenta para tarefas como verificar versões de software, listar arquivos em um diretório, "
        "ou executar scripts de build/gerenciamento de pacotes. "
        "Você DEVE fornecer a 'command_key' exata de um comando que está na lista de comandos permitidos. "
        "Se o comando específico identificado pela 'command_key' requer um parâmetro, você DEVE fornecê-lo através do campo 'parameter'. "
        "Opcionalmente, você pode sugerir um 'working_directory' para a execução do comando."
    )
    args_schema: Type[BaseModel] = CommandInputSchema  # type: ignore[assignment]

    command_executor: ICommandExecutor  # Interface injetada
    allowed_commands_map: Dict[str, Dict[str, Any]]

    # Removido Config interno da classe CommandExecutionToolAdapter,
    # pois BaseTool do LangChain já tem sua própria Config.
    # Se precisar de validação de atribuição ou arbitrary_types_allowed para os campos
    # da própria ferramenta (command_executor, allowed_commands_map), isso é feito
    # na Config do Pydantic V1 da classe que herda de BaseTool, se BaseTool em si for um modelo Pydantic.
    # No entanto, LangChain BaseTool não é um modelo Pydantic da mesma forma.
    # A validação de tipos para command_executor e allowed_commands_map é feita em runtime.

    def _determine_command_parts(self, cmd_details: Dict[str, Any], parameter: Optional[str]) -> List[str]:
        """Helper para determinar a lista de partes do comando."""
        # Determinar qual chave de comando usar (cmd, cmd_windows, cmd_posix)
        # Por simplicidade, vamos assumir que 'cmd' existe ou que o DI container
        # já resolveu isso ao carregar allowed_commands.json.
        # Se precisar de lógica OS-specific aqui, ela seria adicionada.

        base_cmd_parts: List[str] = []
        if "cmd" in cmd_details and isinstance(cmd_details["cmd"], list):
            base_cmd_parts = list(cmd_details["cmd"])
        elif "cmd_windows" in cmd_details and isinstance(cmd_details["cmd_windows"], list) and os.name == "nt":
            base_cmd_parts = list(cmd_details["cmd_windows"])
        elif "cmd_posix" in cmd_details and isinstance(cmd_details["cmd_posix"], list) and os.name != "nt":
            base_cmd_parts = list(cmd_details["cmd_posix"])
        else:
            # Fallback se nenhuma chave específica for encontrada ou se o tipo estiver errado
            # Isso indica um problema com allowed_commands.json ou a lógica de carregamento
            logger.error(f"Detalhes do comando malformados ou chave de comando ausente para OS atual: {cmd_details}")
            raise ValueError("Detalhes do comando malformados ou chave de comando ausente.")

        if not base_cmd_parts:  # Segurança extra
            raise ValueError("Lista de comando base está vazia.")

        command_parts_list = list(base_cmd_parts)  # Criar cópia
        if cmd_details.get("param") and parameter:
            command_parts_list.append(parameter)
        return command_parts_list

    def _run(
        self, command_key: str, parameter: Optional[str] = None, working_directory: Optional[str] = None, **kwargs: Any
    ) -> str:
        logger.info(
            f"CommandExecutionToolAdapter (_run): Solicitado '{command_key}' com param '{parameter}', CWD: '{working_directory}', Kwargs: {kwargs}"
        )

        if not hasattr(self, "command_executor") or self.command_executor is None:
            logger.error("ICommandExecutor não está disponível para CommandExecutionToolAdapter.")
            return "Erro Interno: O executor de comandos não está configurado."

        cmd_details = self.allowed_commands_map.get(command_key)
        if not cmd_details:
            logger.warning(f"Comando '{command_key}' não encontrado no mapa de comandos permitidos.")
            return f"Erro: Comando '{command_key}' não é um comando permitido ou reconhecido. Verifique a lista de comandos disponíveis."

        if cmd_details.get("param") and not parameter:
            placeholder = cmd_details.get("placeholder", "um parâmetro")
            logger.warning(f"Comando '{command_key}' requer parâmetro '{placeholder}', mas não foi fornecido.")
            return f"Erro: O comando '{command_key}' requer {placeholder}, mas nenhum foi fornecido."

        if parameter and any(char in parameter for char in ";|&`$()<>\n\t\r"):
            logger.warning(f"Parâmetro '{parameter}' para comando '{command_key}' contém caracteres inválidos.")
            return "Erro: O parâmetro fornecido contém caracteres que não são permitidos."

        try:
            command_parts_list = self._determine_command_parts(cmd_details, parameter)
        except ValueError as ve:
            return f"Erro ao preparar comando '{command_key}': {ve}"

        cwd_path: Optional[Path] = None
        if working_directory:
            try:
                cwd_path = Path(working_directory)
                if not cwd_path.is_dir():
                    logger.warning(
                        f"Diretório de trabalho fornecido '{working_directory}' não é um diretório válido. Usando padrão."
                    )
                    cwd_path = None
            except Exception as e_path:
                logger.warning(f"Erro ao processar working_directory '{working_directory}': {e_path}. Usando padrão.")
                cwd_path = None

        output_lines: List[str] = []
        error_lines: List[str] = []
        exit_code_val: Any = -1

        async def collect_output_sync_context():
            nonlocal exit_code_val
            try:
                async for event in self.command_executor.execute_command(
                    command_parts_list, working_directory=cwd_path
                ):
                    if event.type == "stdout":
                        output_lines.append(str(event.data))
                    elif event.type == "stderr":
                        error_lines.append(str(event.data))
                    elif event.type == "exit_code":
                        exit_code_val = event.data
                    elif event.type == "error":
                        error_lines.append(f"Executor Error: {event.data}")
            except Exception as e_collect:
                error_lines.append(f"Erro ao coletar saída do comando: {e_collect}")

        try:
            loop = asyncio.get_event_loop_policy().get_event_loop()
            if loop.is_running():
                # Este é o cenário problemático. A melhor solução é o agente usar _arun.
                # Se _run for chamado de um loop em execução, não podemos usar asyncio.run().
                # Criar uma nova tarefa no loop existente e esperar por ela de forma síncrona
                # é complexo e propenso a deadlocks se não for feito com cuidado.
                # A resposta mais segura para _run neste caso é indicar que a execução síncrona não é ideal.
                logger.error(
                    "CommandExecutionToolAdapter (_run): Tentando executar async em um loop de eventos já ativo. "
                    "Isso pode bloquear ou não funcionar como esperado. Use _arun para execução assíncrona."
                )
                # Para um fallback, podemos tentar criar uma tarefa e aguardar com um timeout,
                # mas isso ainda é arriscado.
                # future = asyncio.run_coroutine_threadsafe(collect_output_sync_context(), loop)
                # future.result(timeout=30) # Bloqueia, com timeout
                # A solução mais simples e menos propensa a erros para _run neste caso:
                return (
                    f"Comando '{command_key}' solicitado para execução, mas _run foi chamado de um loop asyncio ativo. "
                    f"A saída pode não ser capturada diretamente por esta chamada síncrona. "
                    f"Considere usar a chamada assíncrona da ferramenta (_arun)."
                )

            else:  # Nenhum loop rodando, podemos usar asyncio.run (ainda arriscado em alguns cenários de UI)
                asyncio.run(collect_output_sync_context())
        except RuntimeError as re_async:
            if " asyncio.run() cannot be called from a running event loop" in str(re_async):
                logger.error(f"Erro ao executar '{command_key}': asyncio.run() chamado de um loop ativo.")
                return (
                    f"Erro: Não foi possível executar o comando '{command_key}' de forma síncrona devido a um loop de eventos asyncio já ativo. "
                    f"A ferramenta deve ser chamada de forma assíncrona (_arun) ou a aplicação precisa de um bridge async-sync."
                )
            else:
                logger.error(f"Erro de runtime ao executar comando '{command_key}': {re_async}")
                return f"Erro de runtime ao executar comando '{command_key}': {re_async}"
        except Exception as e:
            logger.error(f"Erro inesperado ao executar comando '{command_key}': {e}", exc_info=True)
            return f"Erro inesperado ao executar comando '{command_key}': {e}"

        result_str = f"Comando '{command_key}' executado.\n"
        if output_lines:
            result_str += "Saída (stdout):\n" + "\n".join(output_lines) + "\n"
        if error_lines:
            result_str += "Erros (stderr/executor):\n" + "\n".join(error_lines) + "\n"
        result_str += f"Código de Saída: {exit_code_val}"

        max_len = 1500
        if len(result_str) > max_len:
            result_str = result_str[: max_len - 20] + "\n... (saída truncada)"
        return result_str

    async def _arun(
        self, command_key: str, parameter: Optional[str] = None, working_directory: Optional[str] = None, **kwargs: Any
    ) -> str:
        logger.info(
            f"CommandExecutionToolAdapter (_arun): Solicitado '{command_key}' com param '{parameter}', CWD: '{working_directory}', Kwargs: {kwargs}"
        )

        if not hasattr(self, "command_executor") or self.command_executor is None:
            return "Erro Interno: O executor de comandos não está configurado."

        cmd_details = self.allowed_commands_map.get(command_key)
        if not cmd_details:
            return f"Erro: Comando '{command_key}' não é um comando permitido ou reconhecido."

        if cmd_details.get("param") and not parameter:
            placeholder = cmd_details.get("placeholder", "um parâmetro")
            return f"Erro: O comando '{command_key}' requer {placeholder}, mas nenhum foi fornecido."

        if parameter and any(char in parameter for char in ";|&`$()<>\n\t\r"):
            return "Erro: O parâmetro fornecido contém caracteres que não são permitidos."

        try:
            command_parts_list = self._determine_command_parts(cmd_details, parameter)
        except ValueError as ve:
            return f"Erro ao preparar comando '{command_key}': {ve}"

        cwd_path: Optional[Path] = None
        if working_directory:
            try:
                cwd_path = Path(working_directory)
                if not cwd_path.is_dir():
                    cwd_path = None
            except Exception:  # Captura qualquer erro ao criar Path
                cwd_path = None

        output_lines: List[str] = []
        error_lines: List[str] = []
        exit_code_val: Any = -1

        try:
            async for event in self.command_executor.execute_command(command_parts_list, working_directory=cwd_path):
                if event.type == "stdout":
                    output_lines.append(str(event.data))
                elif event.type == "stderr":
                    error_lines.append(str(event.data))
                elif event.type == "exit_code":
                    exit_code_val = event.data
                elif event.type == "error":
                    error_lines.append(f"Executor Error: {event.data}")
        except Exception as e_collect:
            logger.error(f"Erro durante a execução assíncrona do comando '{command_key}': {e_collect}", exc_info=True)
            error_lines.append(f"Erro ao executar ou coletar saída do comando: {e_collect}")

        result_str = f"Comando '{command_key}' executado.\n"
        if output_lines:
            result_str += "Saída (stdout):\n" + "\n".join(output_lines) + "\n"
        if error_lines:
            result_str += "Erros (stderr/executor):\n" + "\n".join(error_lines) + "\n"
        result_str += f"Código de Saída: {exit_code_val}"

        max_len = 1500
        if len(result_str) > max_len:
            result_str = result_str[: max_len - 20] + "\n... (saída truncada)"
        return result_str
