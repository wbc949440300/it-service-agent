"""统一 Agent 受理、审批和工作流恢复接口的数据契约。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


WorkflowStatus = Literal["running", "waiting_approval", "completed", "failed"]


class AgentTicketCreate(BaseModel):
    """员工提交的原始问题，不要求客户端提前分类。"""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    department: str | None = Field(default=None, min_length=1, max_length=100)
    attachments: list[str] = Field(default_factory=list)


class ApprovalResumeRequest(BaseModel):
    """恢复指定运行所需的人工审批结果。"""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(min_length=36, max_length=36)
    decision: Literal["approve", "reject"]
    comment: str = Field(min_length=1)


class WorkflowRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    thread_id: str
    run_id: str
    ticket_id: str | None
    status: WorkflowStatus
    interrupt: dict | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class AgentTicketResponse(WorkflowRunResponse):
    """Agent 执行结果；待审批时会同时返回 interrupt。"""

    classification: dict | None = None
    security: dict | None = None
    knowledge: dict | None = None
    ticket: dict | None = None
    approval: dict | None = None


class ApprovalListResponse(BaseModel):
    items: list[WorkflowRunResponse]
    total: int
    limit: int
    offset: int
