"""FastAPI 工单接口的请求和响应模型。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agents.it_ticket_agent.schemas import TicketCategory, TicketPriority
from app.domain.ticket_status import TicketStatus


class TicketCreate(BaseModel):
    """创建一条已经完成分类的工单。"""

    model_config = ConfigDict(extra="forbid")

    requester: str = Field(min_length=1, max_length=320)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    department: str | None = Field(default=None, min_length=1, max_length=100)
    category: TicketCategory
    priority: TicketPriority
    assigned_team: str = Field(min_length=1, max_length=100)
    needs_human_review: bool = False
    summary: str = Field(min_length=1)
    attachments: list[str] = Field(default_factory=list)


class TicketUpdate(BaseModel):
    """更新工单时允许修改的字段；未传入的字段保持原值。"""

    model_config = ConfigDict(extra="forbid")

    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    assigned_team: str | None = Field(default=None, min_length=1, max_length=100)
    summary: str | None = Field(default=None, min_length=1)

    @model_validator(mode="before")
    @classmethod
    def reject_explicit_null(cls, value):
        """字段可以不传，但不能显式传 null 覆盖数据库非空字段。"""

        if isinstance(value, dict):
            null_fields = [
                field_name
                for field_name in cls.model_fields
                if field_name in value and value[field_name] is None
            ]
            if null_fields:
                fields_text = ", ".join(null_fields)
                raise ValueError(f"更新字段不能为 null: {fields_text}")
        return value


class TicketCommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    author: str
    content: str
    created_at: datetime


class TicketApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reviewer: str
    decision: Literal["approve", "reject"]
    comment: str
    created_at: datetime


class TicketResponse(BaseModel):
    """返回给调用方的完整工单。"""
    #拿到orm类读取字段进行整合返回
    model_config = ConfigDict(from_attributes=True)

    id: str
    requester: str
    title: str
    description: str
    department: str | None
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    assigned_team: str
    needs_human_review: bool
    summary: str
    attachments: list[str]
    knowledge: dict | None
    created_at: datetime
    updated_at: datetime
    comments: list[TicketCommentResponse] = Field(default_factory=list)
    approvals: list[TicketApprovalResponse] = Field(default_factory=list)


class TicketListResponse(BaseModel):
    """分页工单列表。"""

    items: list[TicketResponse]
    total: int
    limit: int
    offset: int
