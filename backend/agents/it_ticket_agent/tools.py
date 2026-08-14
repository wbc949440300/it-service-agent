"""IT 工单的数据工具。

阶段六开始使用 SQLAlchemy 统一访问 PostgreSQL。工具函数的输入输出保持不变，
所以阶段三至五的 LangGraph 节点不需要跟着修改。
"""

import logging
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from agents.it_ticket_agent.schemas import TicketCategory, TicketPriority
from app.db.models import Ticket, TicketApproval, TicketComment, ToolLog, utc_now
from app.db.session import create_database_tables, session_scope
from app.domain.ticket_status import TicketStatus, can_transition_status


logger = logging.getLogger(__name__)

ApprovalDecision = Literal["approve", "reject"]

class CreateTicketRequest(BaseModel):
    """创建模拟工单时需要的参数。"""

    requester: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    department: str | None = Field(default=None, min_length=1, max_length=100)
    category: TicketCategory
    priority: TicketPriority
    assigned_team: str = Field(min_length=1)
    needs_human_review: bool
    summary: str = Field(min_length=1)
    attachments: list[str] = Field(default_factory=list)
    knowledge: dict | None = None


class UpdateTicketRequest(BaseModel):
    """更新工单状态或优先级时需要的参数。"""

    ticket_id: str = Field(min_length=1)
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    summary: str | None = None


class AssignTicketRequest(BaseModel):
    """分派工单时需要的参数。"""

    ticket_id: str = Field(min_length=1)
    assigned_team: str = Field(min_length=1)


class AddTicketCommentRequest(BaseModel):
    """添加工单处理记录时需要的参数。"""

    ticket_id: str = Field(min_length=1)
    author: str = Field(min_length=1)
    content: str = Field(min_length=1)


class RecordApprovalRequest(BaseModel):
    """保存人工审批决定时需要的参数。"""

    ticket_id: str = Field(min_length=1)
    reviewer: str = Field(min_length=1)
    decision: ApprovalDecision
    comment: str = Field(min_length=1)


def initialize_database() -> None:
    """在配置的 PostgreSQL 中初始化数据表。"""

    create_database_tables()


def _write_log(
    tool_name: str,
    request_data: dict,
    result: dict,
    ticket_id: str | None = None,
) -> None:
    """记录工具调用；日志写入失败不能掩盖原始工具结果。"""

    try:
        with session_scope() as session:
            session.add(
                ToolLog(
                    tool_name=tool_name,
                    ticket_id=ticket_id,
                    input_json=request_data,
                    success=bool(result.get("ok", False)),
                    result_json=result,
                )
            )
    except SQLAlchemyError:
        logger.exception("写入工具审计日志失败: %s", tool_name)


def _ticket_exists(session: Session, ticket_id: str) -> bool:
    """使用主键快速判断工单是否存在。"""

    return session.get(Ticket, ticket_id) is not None


def _datetime_text(value) -> str | None:
    """把数据库时间转换为原工具接口使用的 ISO 字符串。"""

    return value.isoformat() if value is not None else None


def create_ticket(request: CreateTicketRequest) -> dict:
    """创建工单，并返回工单 ID。"""

    ticket_id = f"TKT-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
    status: TicketStatus = (
        "waiting_approval" if request.needs_human_review else "new"
    )

    try:
        with session_scope() as session:
            session.add(
                Ticket(
                    id=ticket_id,
                    requester=request.requester,
                    title=request.title,
                    description=request.description,
                    department=request.department,
                    category=request.category,
                    priority=request.priority,
                    status=status,
                    assigned_team=request.assigned_team,
                    needs_human_review=request.needs_human_review,
                    summary=request.summary,
                    attachments=request.attachments,
                    knowledge=request.knowledge,
                )
            )
        result = {
            "ok": True,
            "ticket_id": ticket_id,
            "status": status,
            "assigned_team": request.assigned_team,
        }
    except SQLAlchemyError as error:
        result = {"ok": False, "error": f"创建工单失败: {error}"}

    _write_log("create_ticket", request.model_dump(), result, ticket_id)
    return result


def update_ticket(request: UpdateTicketRequest) -> dict:
    """更新已有工单，传入哪些字段就更新哪些字段。"""

    request_data = request.model_dump(exclude_none=True)
    fields = {key: value for key, value in request_data.items() if key != "ticket_id"}
    if not fields:
        result = {"ok": False, "error": "至少需要提供一个待更新字段"}
        _write_log("update_ticket", request_data, result, request.ticket_id)
        return result

    try:
        with session_scope() as session:
            ticket = session.get(Ticket, request.ticket_id)
            if ticket is None:
                result = {"ok": False, "error": "工单不存在"}
            else:
                target_status = fields.get("status")
                if target_status is not None and not can_transition_status(
                    ticket.status,
                    target_status,
                ):
                    result = {
                        "ok": False,
                        "error": (
                            f"不允许将工单状态从 {ticket.status} "
                            f"修改为 {target_status}"
                        ),
                    }
                else:
                    for field_name, value in fields.items():
                        setattr(ticket, field_name, value)
                    ticket.updated_at = utc_now()
                    result = {
                        "ok": True,
                        "ticket_id": request.ticket_id,
                        "updated": fields,
                    }
    except SQLAlchemyError as error:
        result = {"ok": False, "error": f"更新工单失败: {error}"}

    _write_log("update_ticket", request_data, result, request.ticket_id)
    return result


def assign_ticket(request: AssignTicketRequest) -> dict:
    """将已有工单分派到指定支持小组。"""

    try:
        with session_scope() as session:
            ticket = session.get(Ticket, request.ticket_id)
            if ticket is None:
                result = {"ok": False, "error": "工单不存在"}
            else:
                ticket.assigned_team = request.assigned_team
                ticket.updated_at = utc_now()
                result = {
                    "ok": True,
                    "ticket_id": request.ticket_id,
                    "assigned_team": request.assigned_team,
                }
    except SQLAlchemyError as error:
        result = {"ok": False, "error": f"分派工单失败: {error}"}

    _write_log("assign_ticket", request.model_dump(), result, request.ticket_id)
    return result


def add_ticket_comment(request: AddTicketCommentRequest) -> dict:
    """为已有工单增加一条处理记录。"""

    try:
        with session_scope() as session:
            if not _ticket_exists(session, request.ticket_id):
                result = {"ok": False, "error": "工单不存在"}
            else:
                comment = TicketComment(
                    ticket_id=request.ticket_id,
                    author=request.author,
                    content=request.content,
                )
                session.add(comment)
                session.flush()
                result = {
                    "ok": True,
                    "ticket_id": request.ticket_id,
                    "comment_id": comment.id,
                }
    except SQLAlchemyError as error:
        result = {"ok": False, "error": f"添加评论失败: {error}"}

    _write_log("add_ticket_comment", request.model_dump(), result, request.ticket_id)
    return result


def record_approval(request: RecordApprovalRequest) -> dict:
    """记录人工审批，并根据决定更新工单状态。"""

    try:
        with session_scope() as session:
            # PostgreSQL 中加行锁，避免两个审批人同时重复处理同一张工单。
            ticket = session.scalar(
                select(Ticket)
                .where(Ticket.id == request.ticket_id)
                .with_for_update()
            )
            if ticket is None:
                result = {"ok": False, "error": "工单不存在"}
            elif ticket.status != "waiting_approval":
                result = {"ok": False, "error": "工单当前不处于待审批状态"}
            else:
                new_status: TicketStatus = (
                    "in_progress" if request.decision == "approve" else "rejected"
                )
                approval = TicketApproval(
                    ticket_id=request.ticket_id,
                    reviewer=request.reviewer,
                    decision=request.decision,
                    comment=request.comment,
                )
                session.add(approval)
                ticket.status = new_status
                ticket.updated_at = utc_now()
                session.flush()
                result = {
                    "ok": True,
                    "ticket_id": request.ticket_id,
                    "approval_id": approval.id,
                    "decision": request.decision,
                    "status": new_status,
                    "reviewer": request.reviewer,
                }
    except SQLAlchemyError as error:
        result = {"ok": False, "error": f"记录审批失败: {error}"}

    _write_log("record_approval", request.model_dump(), result, request.ticket_id)
    return result


def get_ticket(ticket_id: str) -> dict:
    """读取一条工单，供 Agent、测试和本地调试使用。"""

    try:
        with session_scope() as session:
            ticket = session.scalar(
                select(Ticket)
                .where(Ticket.id == ticket_id)
                .options(
                    selectinload(Ticket.comments),
                    selectinload(Ticket.approvals),
                )
            )
            if ticket is None:
                return {"ok": False, "error": "工单不存在"}

            result = {
                "id": ticket.id,
                "requester": ticket.requester,
                "title": ticket.title,
                "description": ticket.description,
                "department": ticket.department,
                "category": ticket.category,
                "priority": ticket.priority,
                "status": ticket.status,
                "assigned_team": ticket.assigned_team,
                "needs_human_review": ticket.needs_human_review,
                "summary": ticket.summary,
                "attachments": ticket.attachments,
                "created_at": _datetime_text(ticket.created_at),
                "updated_at": _datetime_text(ticket.updated_at),
                "comments": [
                    {
                        "id": comment.id,
                        "author": comment.author,
                        "content": comment.content,
                        "created_at": _datetime_text(comment.created_at),
                    }
                    for comment in ticket.comments
                ],
                "approvals": [
                    {
                        "id": approval.id,
                        "reviewer": approval.reviewer,
                        "decision": approval.decision,
                        "comment": approval.comment,
                        "created_at": _datetime_text(approval.created_at),
                    }
                    for approval in ticket.approvals
                ],
            }
            return {"ok": True, "ticket": result}
    except SQLAlchemyError as error:
        return {"ok": False, "error": f"读取工单失败: {error}"}


initialize_database()
