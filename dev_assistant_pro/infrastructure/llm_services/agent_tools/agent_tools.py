# dev_assistant_pro/infrastructure/llm_services/agent_tools/command_execution_tool_adapter.py
import asyncio  # Para rodar o comando assíncrono
import logging
from typing import Any, Dict, List, Optional, Type

from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field  # Usar pydantic v1 para LangChain tools

from dev_assistant_pro.core.domain.ports import ICommandExecutor

logger = logging.getLogger("DevAssistantApp.Infrastructure.Tool")


class CommandInputSchema(BaseModel):
    command_key: str = Field(description="A chave do comando predefinido a ser executado, conforme listado.")
    parameter: Optional[str] = Field(None, description="O parâmetro para o comando, se necessário.")
    # Adicionar um campo para o diretório de trabalho se o agente puder especificá-lo
    # working_directory: Optional[str] = Field(None, description="Diretório opcional para executar o comando.")


class CommandExecutionToolAdapter(BaseTool):
    name: str = "execute_predefined_command"
    description: str = (
        "Executa um comando de sistema predefinido a partir de uma lista de comandos permitidos. "
        "Use para tarefas como verificar versões, listar arquivos, ou gerenciar pacotes. "
        "Forneça a 'command_key' exata. Se o comando requer um 'parameter', forneça-o."
    )
    args_schema: Type[BaseModel] = CommandInputSchema  # type: ignore[assignment]

    command_executor: ICommandExecutor  # Interface injetada
    allowed_commands_map: Dict[str, Dict[str, Any]]  # Mapa de comandos permitidos

    def _run(self, command_key: str, parameter: Optional[str] = None) -> str:
        # LangChain tools síncronas não lidam bem com I/O assíncrono diretamente.
        # A melhor abordagem seria tornar a ferramenta assíncrona (_arun)
        # ou usar asyncio.run() aqui, mas isso pode bloquear se o loop asyncio principal
        # estiver em outra thread (como na UI Qt).
        # Para uma ferramenta síncrona, vamos coletar a saída do AsyncIterator.
        logger.info(f"CommandExecutionToolAdapter: Solicitado '{command_key}' com param '{parameter}'")

        if not self.command_executor:
            return "Erro: ICommandExecutor não está disponível."

        cmd_details = self.allowed_commands_map.get(command_key)
        if not cmd_details:
            return f"Erro: Comando '{command_key}' não é permitido ou reconhecido."

        if cmd_details.get("param") and not parameter:
            return f"Erro: Comando '{command_key}' requer um parâmetro ('{cmd_details.get('placeholder', 'parâmetro')}'), mas não foi fornecido."

        # Validação de parâmetro (simples, pode ser expandida)
        if parameter and any(char in parameter for char in ";|&`$()<>\n\t\r"):  # Evitar injeção de comando básica
            return "Erro: Parâmetro contém caracteres inválidos."

        command_parts_list: List[str] = list(cmd_details["cmd"])
        if cmd_details.get("param") and parameter:
            command_parts_list.append(parameter)

        # Como _run é síncrono, precisamos de uma forma de rodar o execute_command assíncrono
        # e coletar sua saída. Isso é um pouco problemático se o loop asyncio principal
        # está em outro lugar (ex: UI Qt).
        # Solução 1: Usar asyncio.run() - pode causar problemas com loops existentes.
        # Solução 2: Se a ferramenta puder ser chamada de um contexto async, _arun é melhor.
        # Solução 3: Para _run, podemos tentar iniciar um novo loop para esta chamada específica,
        #            ou simplificar e dizer que a saída aparecerá no console principal.

        # Simplificação para _run: Informar que o comando foi enfileirado.
        # A saída real será tratada pelo loop de eventos da aplicação que consome CommandOutputEvent.
        # O agente LangGraph pode não ver a saída completa diretamente aqui.
        # Isso é uma limitação de ferramentas síncronas chamando código assíncrono.

        # Para simular uma execução e obter um resultado agregado para o LLM:
        output_lines = []
        error_lines = []
        exit_code = -1

        async def collect_output():
            nonlocal exit_code  # Para modificar a variável no escopo externo
            try:
                async for event in self.command_executor.execute_command(command_parts_list):
                    if event.type == "stdout":
                        output_lines.append(event.data)
                    elif event.type == "stderr":
                        error_lines.append(event.data)
                    elif event.type == "exit_code":
                        exit_code = event.data
                    elif event.type == "error":  # Erro do próprio executor
                        error_lines.append(f"Executor Error: {event.data}")
            except Exception as e_collect:
                error_lines.append(f"Erro ao coletar saída do comando: {e_collect}")

        try:
            # Se já existe um loop asyncio rodando (ex: da UI Qt), asyncio.run dará erro.
            # Precisamos de uma forma de submeter a corrotina ao loop existente.
            # Isso é complexo de fazer de forma genérica a partir de uma ferramenta síncrona.
            # A melhor solução é o agente/LangGraph chamar _arun.
            # Para _run, a resposta mais segura é:
            # self.command_executor.schedule_command(command_parts_list) # Se existisse tal método
            # return f"Comando '{command_key}' solicitado. A saída aparecerá no console da aplicação."

            # Tentativa de rodar e coletar (pode não funcionar bem em todos os contextos de thread)
            asyncio.run(collect_output())  # CUIDADO: Pode conflitar com loop asyncio existente!
        except RuntimeError as re:
            if " asyncio.run() cannot be called from a running event loop" in str(re):
                return f"Erro: Não foi possível executar o comando '{command_key}' de forma síncrona devido a um loop de eventos asyncio já ativo. A ferramenta deve ser chamada de forma assíncrona (_arun)."
            else:
                return f"Erro de runtime ao executar comando '{command_key}': {re}"
        except Exception as e:
            return f"Erro inesperado ao executar comando '{command_key}': {e}"

        result_str = f"Comando '{command_key}' executado.\n"
        if output_lines:
            result_str += "Saída (stdout):\n" + "\n".join(output_lines) + "\n"
        if error_lines:
            result_str += "Erros (stderr/executor):\n" + "\n".join(error_lines) + "\n"
        result_str += f"Código de Saída: {exit_code}"

        # Limitar o tamanho da resposta para o LLM
        max_len = 1500
        if len(result_str) > max_len:
            result_str = result_str[: max_len - 20] + "\n... (saída truncada)"
        return result_str

    async def _arun(self, command_key: str, parameter: Optional[str] = None) -> str:
        logger.info(f"CommandExecutionToolAdapter (_arun): Solicitado '{command_key}' com param '{parameter}'")

        if not self.command_executor:
            return "Erro: ICommandExecutor não está disponível."

        cmd_details = self.allowed_commands_map.get(command_key)
        if not cmd_details:
            return f"Erro: Comando '{command_key}' não é permitido ou reconhecido."

        if cmd_details.get("param") and not parameter:
            return f"Erro: Comando '{command_key}' requer um parâmetro ('{cmd_details.get('placeholder', 'parâmetro')}'), mas não foi fornecido."

        if parameter and any(char in parameter for char in ";|&`$()<>\n\t\r"):
            return "Erro: Parâmetro contém caracteres inválidos."

        command_parts_list: List[str] = list(cmd_details["cmd"])
        if cmd_details.get("param") and parameter:
            command_parts_list.append(parameter)

        output_lines = []
        error_lines = []
        exit_code = -1

        try:
            async for event in self.command_executor.execute_command(command_parts_list):
                if event.type == "stdout":
                    output_lines.append(event.data)
                elif event.type == "stderr":
                    error_lines.append(event.data)
                elif event.type == "exit_code":
                    exit_code = event.data
                elif event.type == "error":
                    error_lines.append(f"Executor Error: {event.data}")
        except Exception as e_collect:
            error_lines.append(f"Erro ao executar ou coletar saída do comando: {e_collect}")

        result_str = f"Comando '{command_key}' executado.\n"
        if output_lines:
            result_str += "Saída (stdout):\n" + "\n".join(output_lines) + "\n"
        if error_lines:
            result_str += "Erros (stderr/executor):\n" + "\n".join(error_lines) + "\n"
        result_str += f"Código de Saída: {exit_code}"

        max_len = 1500
        if len(result_str) > max_len:
            result_str = result_str[: max_len - 20] + "\n... (saída truncada)"
        return result_str
