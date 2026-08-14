"""Data contracts for the IT ticket agent."""

from typing import Literal

from pydantic import BaseModel, Field


TicketCategory = Literal[
    "account_access",
    "network",
    "software",
    "hardware",
    "data_access",
    "other",
]

TicketPriority = Literal["P1", "P2", "P3", "P4"]

#输入类型
class TicketInput(BaseModel):
    """Information submitted by an employee."""

    requester: str = Field(min_length=1, description="Employee name or email")
    title: str = Field(min_length=1, description="Short problem title")
    description: str = Field(min_length=1, description="Full problem description")
    department: str | None = Field(default=None, description="Employee department")
    #附件
    attachments: list[str] = Field(
        default_factory=list,
        description="Attachment names or URLs; file contents are not sent to the model yet",
    )

# 大模型处理后返回类型
class TicketClassification(BaseModel):
    """Structured result produced by the classification step."""

    category: TicketCategory
    priority: TicketPriority
    confidence: float = Field(ge=0.0, le=1.0)
    assigned_team: str
    summary: str
    suggested_actions: list[str] = Field(default_factory=list)
    needs_human_review: bool = False
    reply_draft: str
