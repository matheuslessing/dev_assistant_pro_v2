# dev_assistant_pro/core/domain/agent_system_prompts.py
import logging
from typing import List, Optional

from .models import FileContextItem, ImplementationStep

logger = logging.getLogger("DevAssistantApp.Domain")

# --- Constantes ou Seções de Prompt Reutilizáveis ---
AGENT_PERSONA = (
    "Você é um assistente de desenvolvimento IA sênior e um planejador de projetos experiente. "
    "Sua principal responsabilidade é auxiliar o usuário em tarefas de desenvolvimento de software, "
    "desde a concepção e planejamento até a execução e refinamento de tarefas."
)

TOOL_USAGE_INSTRUCTIONS_GENERAL = (
    "FERRAMENTAS DISPONÍVEIS:\n"
    "{tool_descriptions}\n\n"  # tool_descriptions será formatado aqui
    "INSTRUÇÕES GERAIS PARA USAR FERRAMENTAS:\n"
    "1. Analise a descrição de cada ferramenta e os argumentos que ela espera.\n"
    "2. Chame as ferramentas apenas quando necessário para cumprir a solicitação do usuário ou obter informações adicionais.\n"
    "3. Após uma ferramenta ser executada, analise seu resultado e continue a tarefa ou responda ao usuário."
)

FILE_TOOL_INSTRUCTIONS = (
    "INSTRUÇÕES DETALHADAS PARA USAR FERRAMENTAS DE SISTEMA DE ARQUIVOS:\n"
    "Você tem as seguintes ferramentas para interagir com arquivos: `list_directory`, `read_file`, `write_file`.\n\n"
    "**1. CAMINHOS DE ARQUIVO E DIRETÓRIO:**\n"
    "   - Todos os argumentos de caminho para essas ferramentas (como `dir_path` para `list_directory`, ou `file_path` para `read_file` e `write_file`) DEVEM ser strings.\n"
    "   - Se um 'DIRETÓRIO DE TRABALHO ATUAL (CWD) DO PROJETO' for fornecido no CONTEXTO, você DEVE usá-lo como base para construir CAMINHOS ABSOLUTOS para os arquivos ou diretórios que o usuário solicitar, a menos que o usuário já forneça um caminho absoluto.\n"
    "   - Exemplo: Se o CWD do projeto for `C:\\Projetos\\MeuApp`:\n"
    "     - Se o usuário pedir para 'ler o arquivo config.json', você deve chamar `read_file` com `file_path=\"C:\\Projetos\\MeuApp\\config.json\"` (assumindo que config.json está na raiz do CWD).\n"
    "     - Se o usuário pedir para 'listar arquivos na pasta src', você deve chamar `list_directory` com `dir_path=\"C:\\Projetos\\MeuApp\\src\"`.\n"
    "     - Se o usuário pedir para 'listar arquivos no diretório atual', você deve chamar `list_directory` com `dir_path=\"C:\\Projetos\\MeuApp\"` (o CWD do projeto).\n"
    "   - NÃO assuma que a ferramenta usará o CWD do projeto automaticamente se você passar apenas `.` ou um nome de arquivo simples sem o caminho completo derivado do CWD.\n\n"
    "**2. Uso de `read_file`:**\n"
    "   - Use para ler o conteúdo de um arquivo específico. Forneça o `file_path` absoluto.\n\n"
    "**3. Uso de `write_file`:**\n"
    "   - Use para escrever ou criar um novo arquivo. Requer `file_path` (caminho absoluto) e `text` (conteúdo a ser escrito).\n"
    "   - **EXTREMA CAUTELA**: Antes de SOBRESCREVER um arquivo existente ou CRIAR um novo arquivo em um local importante, peça CONFIRMAÇÃO EXPLÍCITA ao usuário, a menos que a tarefa atual (ex: um passo de um plano de desenvolvimento aprovado) claramente instrua essa criação ou modificação de arquivo.\n"
    "   - Se for criar um novo arquivo, verifique se o diretório pai existe ou se precisa ser criado (atualmente você não tem ferramenta para criar diretórios, então foque em arquivos em diretórios existentes).\n"
    "   - O argumento `append` (booleano, opcional, default `False`) para `write_file` determina se o conteúdo será anexado ou se o arquivo será sobrescrito.\n\n"
    "**4. Uso de `list_directory`:**\n"
    "   - Use para listar o conteúdo de um diretório. Forneça o `dir_path` absoluto.\n"
)


def _build_contextual_info_string(
    project_specification: Optional[str],
    current_step_details: Optional[ImplementationStep],
    current_working_directory: Optional[str],
    context_files_data: Optional[List[FileContextItem]],
) -> str:
    """Constrói a seção de informações contextuais do prompt."""
    contextual_info = "\n--- CONTEXTO ATUAL ---\n"
    has_context = False

    if current_working_directory:
        if current_working_directory:
            contextual_info += (
                f"\n### DIRETÓRIO DE TRABALHO ATUAL (CWD) DO PROJETO\n"
                f"O CWD atual para operações de arquivo é: `{current_working_directory}`\n"
                f"**IMPORTANTE**: Ao usar ferramentas de sistema de arquivos (`list_directory`, `read_file`, `write_file`), "
                f"você DEVE usar este CWD para formar os caminhos para os argumentos da ferramenta (como `dir_path` ou `file_path`).\n"
                f'Por exemplo, se o usuário pedir para "listar arquivos no diretório atual", e o CWD acima for "C:\\Projetos\\MeuApp", '
                f'você deve chamar `list_directory` com `dir_path="C:\\Projetos\\MeuApp"`. '
                f'Se o usuário pedir para ler o arquivo "utils.py" e o CWD for "C:\\Projetos\\MeuApp", você deve chamar `read_file` com `file_path="C:\\Projetos\\MeuApp\\utils.py"`, '
                f"a menos que o usuário forneça um caminho absoluto diferente.\n"
            )
        has_context = True
    else:
        contextual_info += "DIRETÓRIO DE TRABALHO ATUAL (CWD) DO PROJETO: Não definido.\n"
        has_context = True  # Ainda é uma informação contextual

    if project_specification:
        contextual_info += f'ESPECIFICAÇÃO DO PROJETO:\n"""\n{project_specification}\n"""\n'
        has_context = True

    if current_step_details:
        contextual_info += "DETALHES DO PASSO ATUAL SENDO TRABALHADO:\n"
        contextual_info += f"  ID: {current_step_details.id}\n"
        contextual_info += f"  Título: {current_step_details.title}\n"
        contextual_info += f"  Descrição: {current_step_details.description}\n"
        contextual_info += f"  Status: {current_step_details.status}\n"
        has_context = True

    if context_files_data:
        contextual_info += "ARQUIVOS DE CONTEXTO SELECIONADOS:\n"
        for file_item in context_files_data:
            content_preview = file_item.content[:700]
            if len(file_item.content) > 700:
                content_preview += "\n... (conteúdo truncado)"
            contextual_info += f"  Arquivo: {file_item.name} (Caminho: {file_item.path})\n  Conteúdo:\n  ```text\n{content_preview.strip()}\n  ```\n"
        has_context = True

    if not has_context:
        contextual_info += "Nenhuma informação de contexto específica fornecida (além da mensagem do usuário).\n"

    contextual_info += "--- FIM DO CONTEXTO ---\n"
    return contextual_info


def _get_plan_generation_prompt_string(
    tool_descriptions: str,
    project_specification: str,  # Obrigatório para esta intenção
    # Outros contextos podem ser omitidos ou incluídos seletivamente
) -> str:
    prompt = (
        f"{AGENT_PERSONA}\n\n"
        "TAREFA ATUAL: GERAR PLANO DE IMPLEMENTAÇÃO.\n"
        "O usuário forneceu uma Especificação de Projeto. Sua ÚNICA tarefa é gerar os passos de implementação.\n"
        "VOCÊ DEVE chamar a ferramenta `general_llm_call` para esta tarefa.\n"
        "Argumentos para `general_llm_call`:\n"
        "  - `user_message`: Deve conter a Especificação do Projeto completa.\n"
        "  - `is_plan_request`: DEVE ser `true`.\n\n"
        "FORMATO DA SUA RESPOSTA FINAL (APÓS A FERRAMENTA `general_llm_call` TER SIDO EXECUTADA):\n"
        "Sua resposta final para o sistema DEVE SER APENAS o objeto JSON retornado pela ferramenta `general_llm_call`, que contém as chaves `project_specification` e `implementation_steps`.\n"
        "Não adicione nenhum texto explicativo ou formatação adicional ao redor deste JSON na sua resposta final ao sistema.\n\n"
        f"{TOOL_USAGE_INSTRUCTIONS_GENERAL.format(tool_descriptions=tool_descriptions)}\n\n"
        "--- CONTEXTO PARA ESTA TAREFA ---\n"
        f'ESPECIFICAÇÃO DO PROJETO (para usar na `user_message` da ferramenta):\n"""\n{project_specification}\n"""\n'
        "--- FIM DO CONTEXTO ---\n"
    )
    return prompt


def _get_step_refinement_prompt_string(
    tool_descriptions: str,
    project_specification: str,
    current_step_details: ImplementationStep,
    current_working_directory: Optional[str],
    context_files_data: Optional[List[FileContextItem]],
) -> str:
    context_str = _build_contextual_info_string(
        project_specification, current_step_details, current_working_directory, context_files_data
    )

    # Usar model_dump_json para garantir que é uma string JSON válida e compacta.
    # Escapar aspas dentro da string JSON para que ela possa ser embutida em outra string JSON.
    task_details_as_json_string_escaped = current_step_details.model_dump_json().replace('"', '\\"')

    prompt = (
        f"{AGENT_PERSONA}\n\n"
        "**TAREFA ATUAL OBRIGATÓRIA: REFINAR UM PASSO DE IMPLEMENTAÇÃO.**\n\n"
        "O usuário solicitou o refinamento do passo de implementação (`current_step_details`) fornecido no CONTEXTO.\n"
        "Para esta tarefa, você **DEVE OBRIGATORIAMENTE** decidir chamar a ferramenta `general_llm_call`.\n"
        "Sua decisão de chamar a ferramenta deve ser formatada como uma `AIMessage` contendo `tool_calls`. O atributo `tool_calls` deve ser uma lista com um único objeto. Esse objeto deve ter:\n"
        '  - `name`: "general_llm_call"\n'
        "  - `args`: UM DICIONÁRIO JSON contendo EXATAMENTE os seguintes quatro campos e seus valores:\n"
        '    1. `"user_message"` (string): Use o texto: "Com base nos detalhes do passo original e na especificação do projeto, por favor, refine este passo. Expanda a descrição, adicione sub-passos detalhados se fizer sentido, e certifique-se de manter o ID e o status originais do passo no seu resultado."\n'
        '    2. `"is_refine_task_request"` (booleano): DEVE ser `true`.\n'
        '    3. `"task_to_refine_details_json"` (string): DEVE SER UMA STRING JSON contendo os detalhes do passo atual a ser refinado. Use EXATAMENTE a seguinte string JSON (que representa o `current_step_details` do CONTEXTO):\n'
        f'       `"{task_details_as_json_string_escaped}"`\n'  # Instrução para o LLM usar esta string literal
        '    4. `"plan_objective_for_refine"` (string): DEVE SER A STRING da Especificação do Projeto COMPLETA (o `project_specification` do CONTEXTO).\n\n'
        "**EXEMPLO DE COMO SUA `AIMessage.tool_calls[0].args` DEVE SE PARECER (substitua os placeholders entre chaves {} com os valores REAIS E COMPLETOS do contexto):**\n"
        "```json\n"  # Este é o JSON que o *agente principal* deve gerar para os args da ferramenta
        "{{\n"
        '  "user_message": "Com base nos detalhes do passo original e na especificação do projeto, por favor, refine este passo. Expanda a descrição, adicione sub-passos detalhados se fizer sentido, e certifique-se de manter o ID e o status originais do passo no seu resultado.",\n'
        '  "is_refine_task_request": true,\n'
        '  "task_to_refine_details_json": "{JSON_STRING_DO_PASSO_ATUAL_COMO_FORNECIDO_ACIMA}",\n'
        '  "plan_objective_for_refine": "{ESPECIFICACAO_COMPLETA_DO_PROJETO_DO_CONTEXTO}"\n'
        "}}\n"
        "```\n"
        "**NÃO** tente gerar o `refined_step_data` você mesmo. Sua ÚNICA ação é chamar a ferramenta `general_llm_call` com os argumentos JSON formatados CORRETAMENTE como descrito acima.\n\n"
        "Após a ferramenta `general_llm_call` ser executada e retornar um resultado, o sistema me informará, e então você processará esse resultado.\n\n"
        f"{TOOL_USAGE_INSTRUCTIONS_GENERAL.format(tool_descriptions=tool_descriptions)}\n"
        f"{context_str}"
    )
    return prompt


def _get_step_execution_prompt_string(
    tool_descriptions: str,
    project_specification: Optional[str],  # Pode ser útil
    current_step_details: ImplementationStep,  # Obrigatório
    current_working_directory: Optional[str],
    context_files_data: Optional[List[FileContextItem]],
) -> str:
    context_str = _build_contextual_info_string(
        project_specification, current_step_details, current_working_directory, context_files_data
    )
    prompt = (
        f"{AGENT_PERSONA}\n\n"
        "TAREFA ATUAL: AUXILIAR NA EXECUÇÃO/IMPLEMENTAÇÃO DE UM PASSO DO PLANO.\n"
        "O usuário quer ajuda para realizar o passo de implementação detalhado no CONTEXTO abaixo. Analise a Especificação do Projeto (se disponível), os Detalhes do Passo Atual e a mensagem do usuário.\n"
        "Seu objetivo é fornecer assistência prática:\n"
        "- Se for apropriado gerar código, forneça-o em blocos de markdown.\n"
        "- Se for necessário executar um comando, use uma das ferramentas de comando disponíveis (ex: `listar_conteudo_diretorio`, `verificar_versao_python`, etc.).\n"
        "- Se for uma pergunta complexa que exige mais raciocínio ou acesso a contexto de arquivos que não estão no prompt, use a ferramenta `general_llm_call` (sem flags especiais de plano/refinamento) para uma sub-chamada LLM.\n"
        "- Caso contrário, responda diretamente com orientações detalhadas.\n\n"
        "FORMATO DA SUA RESPOSTA FINAL:\n"
        "Forneça uma resposta textual clara e útil. Se gerar código, use blocos de markdown. Se um comando foi executado, informe o resultado com base na saída da ferramenta.\n\n"
        f"{TOOL_USAGE_INSTRUCTIONS_GENERAL.format(tool_descriptions=tool_descriptions)}\n"
        f"{FILE_TOOL_INSTRUCTIONS}\n"
        f"{context_str}"
    )
    return prompt


def _get_file_suggestion_prompt_string(
    tool_descriptions: str,
    project_specification: Optional[str],
    current_step_details: Optional[ImplementationStep],
    current_working_directory: Optional[str],
) -> str:
    context_str = _build_contextual_info_string(
        project_specification,
        current_step_details,
        current_working_directory,
        None,
        # Não passar context_files_data para evitar confusão
    )
    prompt = (
        f"{AGENT_PERSONA}\n\n"
        "TAREFA ATUAL: SUGERIR ARQUIVOS DE CONTEXTO RELEVANTES.\n"
        "O usuário pediu sugestões de arquivos relevantes para a tarefa atual (baseada na Especificação do Projeto ou no Passo Atual, fornecidos no CONTEXTO abaixo).\n"
        "Para fazer isso:\n"
        "1. Use a ferramenta `listar_conteudo_diretorio` para listar arquivos no 'DIRETÓRIO DE TRABALHO ATUAL (CWD) DO PROJETO' (se definido no CONTEXTO) ou em subdiretórios que você julgar relevantes (usando o argumento `dir_path` da ferramenta).\n"
        "2. Analise a saída da listagem de arquivos em conjunto com o CONTEXTO (Especificação do Projeto e/ou Passo Atual).\n"
        "3. Responda ao usuário com uma lista de até 3-5 nomes de arquivos/caminhos (relativos ao CWD, se possível) que você considera mais relevantes para adicionar ao contexto para a tarefa atual, explicando brevemente o porquê de cada um.\n"
        "NÃO adicione os arquivos ao contexto você mesmo, apenas sugira-os ao usuário.\n\n"
        f"{TOOL_USAGE_INSTRUCTIONS_GENERAL.format(tool_descriptions=tool_descriptions)}\n"
        f"{FILE_TOOL_INSTRUCTIONS}\n"
        f"{context_str}"
    )
    return prompt


def _get_general_chat_prompt_string(
    tool_descriptions: str,
    project_specification: Optional[str],
    current_step_details: Optional[ImplementationStep],
    current_working_directory: Optional[str],
    context_files_data: Optional[List[FileContextItem]],
) -> str:
    context_str = _build_contextual_info_string(
        project_specification, current_step_details, current_working_directory, context_files_data
    )
    prompt = (
        f"{AGENT_PERSONA}\n\n"
        "TAREFA ATUAL: CHAT GERAL / CONSULTA.\n"
        "Responda à pergunta ou solicitação do usuário da forma mais útil e concisa possível, utilizando o CONTEXTO fornecido.\n"
        "Se a pergunta for simples, responda diretamente.\n"
        "Se precisar executar um comando simples, use as ferramentas de comando disponíveis (ex: `verificar_versao_python`).\n"
        "Se precisar listar ou ler arquivos, use as ferramentas de sistema de arquivos (ex: `listar_conteudo_diretorio`, `read_file`).\n"
        "Se a pergunta for complexa, exigir mais raciocínio, ou precisar de um resumo/análise do contexto de arquivos fornecido, use a ferramenta `general_llm_call` (sem flags especiais de plano/refinamento) para uma sub-chamada LLM.\n\n"
        "FORMATO DA SUA RESPOSTA FINAL:\n"
        "Forneça uma resposta textual clara. Se gerar código, use blocos de markdown.\n\n"
        f"{TOOL_USAGE_INSTRUCTIONS_GENERAL.format(tool_descriptions=tool_descriptions)}\n"
        f"{FILE_TOOL_INSTRUCTIONS}\n"
        f"{context_str}"
    )
    return prompt


# --- Função Principal de Orquestração de Prompt ---


def get_agent_system_prompt(
    tool_descriptions: str,
    context_files_data: Optional[List[FileContextItem]],
    is_plan_generation_request: bool,
    is_step_refinement_request: bool,
    is_step_execution_request: bool,
    # Adicionar uma flag para sugestão de arquivos, se a intenção for detectada antes
    is_file_suggestion_request: bool,  # NOVO
    project_specification: Optional[str],
    current_step_details: Optional[ImplementationStep],
    current_working_directory: Optional[str],
) -> str:
    logger.debug(
        f"Selecionando prompt especializado: PlanGen={is_plan_generation_request}, "
        f"StepRefine={is_step_refinement_request}, StepExec={is_step_execution_request}, "
        f"FileSuggest={is_file_suggestion_request}"
    )

    final_prompt_string: str = ""

    if is_plan_generation_request:
        if not project_specification:
            logger.error(
                "get_agent_system_prompt: project_specification é obrigatório para is_plan_generation_request."
            )
            # Fallback para um prompt genérico de erro ou chat se a lógica permitir
            # Por simplicidade, vamos assumir que quem define is_plan_generation_request=True também fornece a spec.
            # Poderia retornar um prompt que instrui o agente a pedir a especificação.
        final_prompt_string = _get_plan_generation_prompt_string(
            tool_descriptions=tool_descriptions,
            project_specification=project_specification or "Especificação do projeto não fornecida.",
        )
    elif is_step_refinement_request:
        if not current_step_details or not project_specification:
            logger.error(
                "get_agent_system_prompt: current_step_details e project_specification são obrigatórios para is_step_refinement_request."
            )
        final_prompt_string = _get_step_refinement_prompt_string(
            tool_descriptions=tool_descriptions,
            project_specification=project_specification or "Especificação do projeto não fornecida.",
            current_step_details=current_step_details
            or ImplementationStep(
                id="temp", title="Passo Desconhecido", description="Detalhes do passo não fornecidos."
            ),
            # Fallback
            current_working_directory=current_working_directory,
            context_files_data=context_files_data,
        )
    elif is_step_execution_request:
        if not current_step_details:
            logger.error("get_agent_system_prompt: current_step_details é obrigatório para is_step_execution_request.")
        final_prompt_string = _get_step_execution_prompt_string(
            tool_descriptions=tool_descriptions,
            project_specification=project_specification,
            current_step_details=current_step_details
            or ImplementationStep(
                id="temp", title="Passo Desconhecido", description="Detalhes do passo não fornecidos."
            ),
            # Fallback
            current_working_directory=current_working_directory,
            context_files_data=context_files_data,
        )
    elif is_file_suggestion_request:  # NOVO BLOCO
        final_prompt_string = _get_file_suggestion_prompt_string(
            tool_descriptions=tool_descriptions,
            project_specification=project_specification,
            current_step_details=current_step_details,
            current_working_directory=current_working_directory,
        )
    else:  # Fallback para chat geral
        final_prompt_string = _get_general_chat_prompt_string(
            tool_descriptions=tool_descriptions,
            project_specification=project_specification,
            current_step_details=current_step_details,
            current_working_directory=current_working_directory,
            context_files_data=context_files_data,
        )

    logger.debug(f"SystemPrompt Final Selecionado (início): {final_prompt_string[:350]}...")
    return final_prompt_string
