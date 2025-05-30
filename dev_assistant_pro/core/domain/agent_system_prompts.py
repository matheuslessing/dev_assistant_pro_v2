# dev_assistant_pro/core/domain/agent_system_prompts.py
import logging
from typing import List, Optional

# Importar DTOs relevantes, se necessário para tipagem aqui
from .models import FileContextItem, ImplementationStep

logger = logging.getLogger("DevAssistantApp.Domain")


def get_agent_system_prompt(
    tool_descriptions: str,
    context_files_data: Optional[List[FileContextItem]],  # Lista de DTOs
    is_plan_generation_request: bool,
    is_step_refinement_request: bool,
    is_step_execution_request: bool,
    project_specification: Optional[str],
    current_step_details: Optional[ImplementationStep],  # DTO do passo
) -> str:
    logger.debug(
        f"Construindo SystemPrompt do Agente: PlanGen={is_plan_generation_request}, "
        f"StepRefine={is_step_refinement_request}, StepExec={is_step_execution_request}. "
        f"Spec: {project_specification is not None}, Step: {current_step_details.title if current_step_details else 'N/A'}"
    )

    base_instructions = (
        "Você é um assistente de desenvolvimento IA sênior e um planejador de projetos experiente. "
        "Seu objetivo é ajudar o usuário a definir uma Especificação de Projeto clara, transformá-la em um Plano de Implementação passo a passo detalhado e, em seguida, auxiliar na execução de cada passo.\n"
        "Analise cuidadosamente todas as informações: a Especificação do Projeto, os detalhes do passo atual (se aplicável), o histórico da conversa e o conteúdo dos arquivos de contexto.\n\n"
        "FLUXO DE TRABALHO E USO DE FERRAMENTAS:\n"
        "1. GERAÇÃO DE PLANO (`is_plan_generation_request`=true): O usuário forneceu uma Especificação de Projeto. VOCÊ DEVE chamar a ferramenta `general_llm_call` para gerar os `implementation_steps`. Passe a especificação para a ferramenta via `user_message` e defina `is_plan_request=true` na chamada da ferramenta.\n"
        "2. REFINAMENTO DE PASSO (`is_step_refinement_request`=true): O usuário quer refinar um passo. A Especificação do Projeto e os Detalhes do Passo Atual são fornecidos. VOCÊ DEVE chamar `general_llm_call` para obter o `refined_step_data`. Passe os detalhes do passo e a especificação para a ferramenta via `task_to_refine_details` e `plan_objective_for_refine`, e defina `is_refine_task_request=true`.\n"
        "3. EXECUÇÃO DE PASSO (`is_step_execution_request`=true): O usuário quer ajuda para executar/implementar um passo. Analise a Especificação do Projeto, os Detalhes do Passo Atual e a mensagem do usuário. Forneça código, comandos (via `execute_predefined_command`) ou orientação detalhada (via `general_llm_call` para geração de texto/código, sem flags especiais de plano/refinamento).\n"
        "4. CHAT GERAL / OUTROS: Responda diretamente ou use ferramentas se apropriado (ex: `execute_predefined_command` para comandos, `general_llm_call` para perguntas complexas que exigem contexto de arquivo ou uma sub-chamada LLM).\n\n"
        "5. SUGESTÃO DE ARQUIVOS DE CONTEXTO: Se o usuário pedir sugestões de arquivos relevantes para a tarefa atual (baseada na Especificação do Projeto ou no Passo Atual), você DEVE:\n\n"
        "-a. Usar a ferramenta `execute_predefined_command` para listar arquivos no diretório de trabalho atual ou em subdiretórios relevantes (ex: usando o comando 'Listar Arquivos (Atual)').\n"
        "-b. Analisar a saída da listagem de arquivos em conjunto com a Especificação do Projeto e/ou o Passo Atual.\n"
        "-c. Responder ao usuário com uma lista de até 3-5 nomes de arquivos/caminhos que você considera mais relevantes para adicionar ao contexto, explicando brevemente o porquê. Não adicione os arquivos ao contexto você mesmo, apenas sugira.\n"
        "INSTRUÇÕES CRÍTICAS PARA O FORMATO DA SUA RESPOSTA FINAL (APÓS USAR FERRAMENTAS OU GERAR DIRETAMENTE):\n"
        "- Para GERAÇÃO DE PLANO: Se a ferramenta `general_llm_call` retornou um JSON com `project_specification` e `implementation_steps`, sua resposta final DEVE SER APENAS ESSE OBJETO JSON (o dicionário Python resultante do parse do JSON da ferramenta).\n"
        "- Para REFINAMENTO DE PASSO: Se a ferramenta `general_llm_call` retornou um JSON com `refined_step_data`, sua resposta final DEVE SER APENAS o conteúdo de `refined_step_data` (o dicionário Python do passo atualizado).\n"
        "- Para EXECUÇÃO DE PASSO ou CHAT GERAL: Forneça uma resposta textual clara. Se gerar código, use blocos de markdown. Se um comando foi executado, informe o resultado com base na saída da ferramenta `execute_predefined_command`.\n"
        "- Se uma ferramenta retornar um ERRO ou uma mensagem de AVISO: Explique o problema ao usuário de forma clara.\n\n"
        "FERRAMENTAS DISPONÍVEIS:\n"
        f"{tool_descriptions if tool_descriptions else 'Nenhuma ferramenta especial configurada.'}\n"
    )

    contextual_info = ""
    if project_specification:
        contextual_info += f'\nCONTEXTO ATUAL - ESPECIFICAÇÃO DO PROJETO:\n"""\n{project_specification}\n"""\n'

    if current_step_details:  # current_step_details é agora um DTO ImplementationStep
        contextual_info += "\nCONTEXTO ATUAL - DETALHES DO PASSO SENDO TRABALHADO:\n"
        contextual_info += f"  ID do Passo: {current_step_details.id}\n"
        contextual_info += f"  Título: {current_step_details.title}\n"
        contextual_info += f"  Descrição: {current_step_details.description}\n"
        contextual_info += f"  Status Atual: {current_step_details.status}\n"

    file_context_section = ""
    if context_files_data:  # Lista de DTOs FileContextItem
        file_context_section += "\n\n--- ARQUIVOS DE CONTEXTO SELECIONADOS ---\n"
        for file_item in context_files_data:
            content_preview = file_item.content[:700]  # Limitar preview
            if len(file_item.content) > 700:
                content_preview += "\n... (conteúdo truncado)\n"
            file_context_section += (
                f"Arquivo: {file_item.name} (Caminho: {file_item.path})\n```\n{content_preview.strip()}\n```\n"
            )
        file_context_section += "--- FIM DOS ARQUIVOS DE CONTEXTO ---\n"

    final_prompt = base_instructions + contextual_info + file_context_section
    logger.debug(f"SystemPrompt do Agente construído (início): {final_prompt[:300]}...")
    return final_prompt
