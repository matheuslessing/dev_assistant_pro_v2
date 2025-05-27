# dev_assistant_pro/infrastructure/persistence/sqlalchemy_models.py
from datetime import datetime, timezone  # Importar timezone
from typing import List, Optional  # Adicionar Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.sql import func

# Importar DTOs do domínio para referência e para facilitar a conversão
# (embora a conversão direta não ocorra aqui, mas nos repositórios)


class Base(DeclarativeBase):  # Herdar de DeclarativeBase
    pass


# --- Modelo para Configurações da Aplicação ---
class ApplicationConfigurationORM(Base):
    __tablename__ = "application_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)  # ID fixo para a única linha
    active_llm_provider_name: Mapped[Optional[str]] = mapped_column(String)
    # llm_provider_configs será armazenado como JSON string
    # A estrutura interna do JSON corresponderá a Dict[str, LLMProviderConfigDTO]
    llm_provider_configs_json: Mapped[Optional[str]] = mapped_column(Text)  # JSON string
    last_active_session_id: Mapped[Optional[int]] = mapped_column(Integer)

    def __repr__(self):
        return f"<ApplicationConfigurationORM(id={self.id}, active_llm='{self.active_llm_provider_name}')>"


# --- Modelos para Sessão de Chat e Mensagens ---
class ChatSessionORM(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, index=True)
    project_root_path: Mapped[Optional[str]] = mapped_column(String)  # Armazenar como string
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_accessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc)
    )

    # Campos que armazenam DTOs serializados ou listas como JSON
    context_file_paths_json: Mapped[Optional[str]] = mapped_column(Text)  # Lista de strings (paths)
    current_working_directory: Mapped[Optional[str]] = mapped_column(String)  # Armazenar como string

    # DevelopmentPlanDTO será serializado para JSON
    development_plan_json: Mapped[Optional[str]] = mapped_column(Text)

    messages: Mapped[List["ChatMessageORM"]] = relationship(
        "ChatMessageORM", back_populates="session", cascade="all, delete-orphan", lazy="selectin"
    )

    def __repr__(self):
        return f"<ChatSessionORM(id={self.id}, name='{self.name}')>"


class ChatMessageORM(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("chat_sessions.id"), nullable=False)
    sender: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_error: Mapped[bool] = mapped_column(Boolean, default=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    session: Mapped["ChatSessionORM"] = relationship("ChatSessionORM", back_populates="messages")

    def __repr__(self):
        return f"<ChatMessageORM(id={self.id}, sender='{self.sender}', session_id={self.session_id})>"


# Nota sobre DevelopmentPlan e ImplementationStep:
# Estes são DTOs complexos e aninhados. A forma mais simples de persistí-los com SQLAlchemy
# sem criar tabelas separadas para cada um (o que pode ser excessivo se eles sempre
# pertencem a uma ChatSession) é serializá-los para JSON e armazená-los em uma coluna Text
# na ChatSessionORM.
# Se você precisasse consultar passos individualmente ou ter relações mais complexas,
# então tabelas separadas para DevelopmentPlanORM e ImplementationStepORM seriam necessárias,
# com ForeignKeys apropriados. Para este projeto, serializar para JSON na ChatSessionORM
# é uma abordagem pragmática.

# A função initialize_database_schema em containers.py usará esta 'Base'
# para criar as tabelas.
# Exemplo de como o development_plan_json seria populado no repositório:
# from dev_assistant_pro.core.domain.models import DevelopmentPlan
# plan_dto = DevelopmentPlan(...)
# session_orm.development_plan_json = plan_dto.model_dump_json() # Pydantic V2
# # ou json.dumps(plan_dto.dict()) para Pydantic V1

# E para carregar:
# plan_dict = json.loads(session_orm.development_plan_json)
# plan_dto = DevelopmentPlan.model_validate(plan_dict) # Pydantic V2
# # ou DevelopmentPlan(**plan_dict) para Pydantic V1
