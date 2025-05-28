# dev_assistant_pro/infrastructure/llm_services/agent_tools/command_execution_tool_adapter.py
import asyncio
import logging
from pathlib import Path  # Para o working_directory opcional
from typing import Any, Dict, List, Optional, Type

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field  # Usar pydantic v1 para LangChain tools

# Importar a interface do Port e o DTO do Domínio
from dev_assistant_pro.core.domain.ports import ICommandExecutor

logger = logging.getLogger("DevAssistantApp.Infrastructure.Tool")


class CommandInputSchema(BaseModel):
    command_key: str = Field(
        description="A chave do comando predefinido a ser executado, conforme listado nos comandos permitidos."
    )
    parameter: Optional[str] = Field(None, description="O parâmetro para o comando, se o comando o exigir.")
    # Opcional: permitir que o agente especifique um diretório de trabalho.
    # Se não fornecido, o executor usará um padrão (ex: CWD da aplicação ou da sessão).
    working_directory: Optional[str] = Field(
        None,
        description="Caminho opcional do diretório onde o comando deve ser executado. Se omitido, um padrão será usado.",
    )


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
    args_schema: Type[BaseModel] = CommandInputSchema

    command_executor: ICommandExecutor  # Interface injetada
    allowed_commands_map: Dict[str, Dict[str, Any]]  # Mapa de comandos permitidos injetado

    def _run(self, command_key: str, parameter: Optional[str] = None, working_directory: Optional[str] = None) -> str:
        logger.info(
            f"CommandExecutionToolAdapter (_run): Solicitado '{command_key}' com param '{parameter}', CWD: '{working_directory}'"
        )

        if not self.command_executor:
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

        if parameter and any(char in parameter for char in ";|&`$()<>\n\t\r"):  # Validação básica
            logger.warning(f"Parâmetro '{parameter}' para comando '{command_key}' contém caracteres inválidos.")
            return "Erro: O parâmetro fornecido contém caracteres que não são permitidos."

        command_parts_list: List[str] = list(cmd_details["cmd"])  # Começa com o comando base
        if cmd_details.get("param") and parameter:
            command_parts_list.append(parameter)  # Adiciona o parâmetro se necessário e fornecido

        cwd_path: Optional[Path] = None
        if working_directory:
            try:
                cwd_path = Path(working_directory)
                if not cwd_path.is_dir():
                    logger.warning(
                        f"Diretório de trabalho fornecido '{working_directory}' não é um diretório válido. Usando padrão."
                    )
                    cwd_path = None  # Reverter para o padrão se inválido
            except Exception as e_path:
                logger.warning(f"Erro ao processar working_directory '{working_directory}': {e_path}. Usando padrão.")
                cwd_path = None

        # --- Lógica para executar síncronamente um comando assíncrono ---
        # Esta parte é inerentemente problemática se o loop asyncio principal estiver em outra thread.
        # A melhor prática é o agente chamar _arun.
        # Para _run, coletamos a saída de forma bloqueante.

        output_lines: List[str] = []
        error_lines: List[str] = []
        exit_code_val: Any = -1  # Usar Any para o tipo de dado do código de saída

        async def collect_output_sync_context():
            nonlocal exit_code_val  # Para modificar a variável no escopo externo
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
                    elif event.type == "error":  # Erro do próprio executor
                        error_lines.append(f"Executor Error: {event.data}")
            except Exception as e_collect:
                error_lines.append(f"Erro ao coletar saída do comando: {e_collect}")

        try:
            # Tenta obter ou criar um loop de eventos para rodar a corrotina.
            # Isso é arriscado e pode não funcionar bem em aplicações com UI.
            loop = asyncio.get_event_loop_policy().get_event_loop()
            if loop.is_running():
                # Se já há um loop rodando, não podemos usar asyncio.run().
                # Submeter como uma tarefa pode ser uma opção, mas _run espera um resultado síncrono.
                # Esta é uma limitação fundamental de chamar async de sync em LangChain tools.
                logger.error(
                    "CommandExecutionToolAdapter (_run): Tentando executar async em um loop de eventos já ativo. Isso pode não funcionar como esperado ou bloquear."
                )
                # Para um fallback muito simples, apenas informamos que foi agendado.
                # O agente não verá a saída aqui.
                # TODO: Investigar melhores maneiras de lidar com isso ou forçar _arun.
                # asyncio.create_task(self.command_executor.execute_command(command_parts_list, working_directory=cwd_path))
                return (
                    f"Comando '{command_key}' solicitado para execução assíncrona. "
                    f"A saída aparecerá no console principal da aplicação. "
                    f"Esta ferramenta (_run) não pode capturar a saída diretamente neste contexto."
                )

            else:  # Nenhum loop rodando, podemos usar asyncio.run (ainda arriscado em alguns cenários)
                asyncio.run(collect_output_sync_context())
        except RuntimeError as re:
            if " asyncio.run() cannot be called from a running event loop" in str(re):
                logger.error(f"Erro ao executar '{command_key}': asyncio.run() chamado de um loop ativo.")
                return (
                    f"Erro: Não foi possível executar o comando '{command_key}' de forma síncrona devido a um loop de eventos asyncio já ativo. "
                    f"A ferramenta deve ser chamada de forma assíncrona (_arun) ou a aplicação precisa de um bridge async-sync."
                )
            else:
                logger.error(f"Erro de runtime ao executar comando '{command_key}': {re}")
                return f"Erro de runtime ao executar comando '{command_key}': {re}"
        except Exception as e:
            logger.error(f"Erro inesperado ao executar comando '{command_key}': {e}", exc_info=True)
            return f"Erro inesperado ao executar comando '{command_key}': {e}"

        result_str = f"Comando '{command_key}' executado.\n"
        if output_lines:
            result_str += "Saída (stdout):\n" + "\n".join(output_lines) + "\n"
        if error_lines:
            result_str += "Erros (stderr/executor):\n" + "\n".join(error_lines) + "\n"
        result_str += f"Código de Saída: {exit_code_val}"

        max_len = 1500  # Limitar tamanho da resposta para o LLM
        if len(result_str) > max_len:
            result_str = result_str[: max_len - 20] + "\n... (saída truncada)"
        return result_str

    async def _arun(
        self, command_key: str, parameter: Optional[str] = None, working_directory: Optional[str] = None
    ) -> str:
        logger.info(
            f"CommandExecutionToolAdapter (_arun): Solicitado '{command_key}' com param '{parameter}', CWD: '{working_directory}'"
        )

        if not self.command_executor:
            return "Erro Interno: O executor de comandos não está configurado."

        cmd_details = self.allowed_commands_map.get(command_key)
        if not cmd_details:
            return f"Erro: Comando '{command_key}' não é um comando permitido ou reconhecido."

        if cmd_details.get("param") and not parameter:
            placeholder = cmd_details.get("placeholder", "um parâmetro")
            return f"Erro: O comando '{command_key}' requer {placeholder}, mas nenhum foi fornecido."

        if parameter and any(char in parameter for char in ";|&`$()<>\n\t\r"):
            return "Erro: O parâmetro fornecido contém caracteres que não são permitidos."

        command_parts_list: List[str] = list(cmd_details["cmd"])
        if cmd_details.get("param") and parameter:
            command_parts_list.append(parameter)

        cwd_path: Optional[Path] = None
        if working_directory:
            cwd_path = Path(working_directory)
            if not cwd_path.is_dir():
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
