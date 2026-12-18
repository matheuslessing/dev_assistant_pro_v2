# Dev Assistant Pro v2

![Python](https://img.shields.io/badge/Python-3.13-1F2937?style=flat-square&logo=python&logoColor=3776AB)
![PyQt6](https://img.shields.io/badge/UI-PyQt6-1F2937?style=flat-square)
![LangGraph](https://img.shields.io/badge/Agents-LangGraph%20%2F%20LangChain-1F2937?style=flat-square)
![Architecture](https://img.shields.io/badge/Architecture-Clean%20%2F%20Ports%20%26%20Adapters-1F2937?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-1F2937?style=flat-square)

Personal desktop prototype (2025) exploring how to build an AI developer assistant in Python using **Clean Architecture / Ports & Adapters** alongside **PyQt6**, **LangChain/LangGraph**, and **SQLAlchemy**.

> **Status:** Study/prototype repository (archived experiment from mid-2025). For my more recent work on multi-agent engineering harnesses and MCP, see [`team-work-plugin`](https://github.com/matheuslessing/team-work-plugin).

## Goals & Architecture

The project refactors an earlier prototype into decoupled layers with dependency injection (`dependency-injector`) and event signaling (`blinker`):

```text
dev_assistant_pro/
├── core/
│   ├── domain/          # Pydantic models, agent tool DTOs, system prompts, and Ports (typing.Protocol)
│   └── use_cases/       # Specification, implementation plan, step execution, chat session & config services
├── infrastructure/
│   ├── llm_services/    # LangChain & LangGraph adapters, supervisor adapter, model factory, agent tools
│   ├── persistence/     # SQLAlchemy ORM models and repositories (sessions & app config)
│   └── external_services/
├── app_logic/           # AppState, DI containers, signals, and main controller
├── ui/                  # PyQt6 desktop interface
└── config/              # Application configuration
```

## Tech Stack

- **Language & Packaging:** Python 3.13, Poetry
- **LLM / Agents:** `langchain`, `langgraph`, `langchain-openai`, `langchain-google-genai`
- **Desktop UI & State:** PyQt6, `blinker`, `dependency-injector`
- **Persistence & Validation:** SQLAlchemy, Alembic, Pydantic
- **Quality Tooling:** Ruff (`ruff.toml`), MyPy (`mypy.ini`), `pre-commit`, tests under `tests/`

## Setup

```bash
poetry install
# Configure your LLM API key(s) in a local .env file (never commit secrets)
poetry run python -m dev_assistant_pro
```

## License

MIT — see `pyproject.toml`.
