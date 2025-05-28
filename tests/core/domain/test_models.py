# Exemplo de teste em tests/core/domain/test_models.py
import pytest
from pydantic.v1 import ValidationError

from dev_assistant_pro.core.domain.models import ChatMessage, DevelopmentPlan, ImplementationStep


def test_chat_message_creation():
    msg = ChatMessage(sender="User", content="Hello")
    assert msg.sender == "User"
    assert msg.content == "Hello"
    assert msg.is_error is False


def test_chat_message_empty_sender():
    with pytest.raises(ValidationError):
        ChatMessage(sender=" ", content="Test")


def test_development_plan_with_steps():
    step1 = ImplementationStep(title="Setup", description="Initial setup")
    plan = DevelopmentPlan(project_specification="My great project", implementation_steps=[step1])
    assert plan.project_specification == "My great project"
    assert len(plan.implementation_steps) == 1
    assert plan.implementation_steps[0].title == "Setup"
