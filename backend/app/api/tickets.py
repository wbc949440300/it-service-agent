"""工单的创建、查询和更新 HTTP 接口。"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Ticket, ToolLog
from app.db.session import get_db
from app.domain.ticket_status import can_transition_status
from app.errors import AppError
from app.schemas.tickets import (
    TicketCreate,
    TicketListResponse,
    TicketResponse,
    TicketStatus,
    TicketUpdate,
)
from agents.it_ticket_agent.schemas import TicketPriority
from agents.it_ticket_agent.rules import HIGH_RISK_KEYWORDS, get_assigned_team
from agents.it_ticket_agent.security import (
    HIGH_RISK_PATTERNS,
    PROMPT_INJECTION_PATTERNS,
)
from app.security.auth import CurrentUser, require_roles


router = APIRouter(prefix="/api/tickets", tags=["工单"])
DatabaseSession = Annotated[Session, Depends(get_db)]


def _requires_human_review(payload: TicketCreate) -> bool:
    """使用服务端规则决定是否审核，不能只相信客户端传入的布尔值。"""

    ticket_text = f"{payload.title}\n{payload.description}".lower()
    security_patterns = tuple(
        pattern
        for patterns in HIGH_RISK_PATTERNS.values()
        for pattern in patterns
    )
    has_risky_text = any(
        pattern in ticket_text
        for pattern in (
            *HIGH_RISK_KEYWORDS,
            *security_patterns,
            *PROMPT_INJECTION_PATTERNS,
        )
    )
    return (
        payload.needs_human_review
        or payload.priority == "P1"
        or payload.category in {"account_access", "data_access", "other"}
        or has_risky_text
    )


def _ticket_query():
    """构造包含评论和审批记录的公共查询。"""

    return select(Ticket).options(
        selectinload(Ticket.comments),
        selectinload(Ticket.approvals),
    )


def _find_ticket_or_raise(
    session: Session,
    ticket_id: str,
    user=None,
) -> Ticket:
    """查找工单；不存在时抛出统一的 404 业务异常。"""

    ticket = session.scalar(_ticket_query().where(Ticket.id == ticket_id))
    if ticket is None:
        raise AppError(404, "ticket_not_found", "工单不存在")
    if user is not None and user.role == "requester" and ticket.requester != user.email:
        # 返回 404，避免泄露其他员工的工单编号是否存在。
        raise AppError(404, "ticket_not_found", "工单不存在")
    return ticket


@router.post(
    "",
    response_model=TicketResponse,
    status_code=status.HTTP_201_CREATED,
    summary="创建工单",
)
def create_ticket(
    payload: TicketCreate,
    session: DatabaseSession,
    _user=Depends(require_roles("support_agent", "admin")),
) -> Ticket:
    """保存一条已分类工单并返回完整数据。"""

    ticket_id = f"TKT-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
    needs_human_review = _requires_human_review(payload)
    assigned_team = get_assigned_team(payload.category)
    initial_status: TicketStatus = "waiting_approval" if needs_human_review else "new"
    ticket_data = payload.model_dump(
        exclude={"assigned_team", "needs_human_review"}
    )
    ticket = Ticket(
        id=ticket_id,
        status=initial_status,
        assigned_team=assigned_team,
        needs_human_review=needs_human_review,
        **ticket_data,
    )
    session.add(ticket)
    session.flush()
    session.add(
        ToolLog(
            tool_name="api_create_ticket",
            ticket_id=ticket_id,
            input_json=payload.model_dump(mode="json"),
            success=True,
            result_json={
                "ticket_id": ticket_id,
                "status": initial_status,
                "assigned_team": assigned_team,
                "needs_human_review": needs_human_review,
            },
        )
    )
    # 新对象的关系字段目前为空，显式赋值便于 Pydantic 稳定序列化。
    ticket.comments = []
    ticket.approvals = []
    return ticket


@router.get(
    "/{ticket_id}",
    response_model=TicketResponse,
    summary="查询单个工单",
)
def get_ticket(
    ticket_id: str,
    session: DatabaseSession,
    user: CurrentUser,
) -> Ticket:
    return _find_ticket_or_raise(session, ticket_id, user)


@router.get(
    "",
    response_model=TicketListResponse,
    summary="分页查询工单",
)
def list_tickets(
    session: DatabaseSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    ticket_status: Annotated[TicketStatus | None, Query(alias="status")] = None,
    priority: TicketPriority | None = None,
) -> TicketListResponse:
    """按更新时间倒序查询工单，并支持状态和优先级过滤。"""

    filters = []
    if user.role == "requester":
        filters.append(Ticket.requester == user.email)
    if ticket_status is not None:
        filters.append(Ticket.status == ticket_status)
    if priority is not None:
        filters.append(Ticket.priority == priority)

    total = session.scalar(select(func.count()).select_from(Ticket).where(*filters))
    items = session.scalars(
        _ticket_query()
        .where(*filters)
        .order_by(Ticket.updated_at.desc(), Ticket.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return TicketListResponse(
        items=[TicketResponse.model_validate(item) for item in items],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.patch(
    "/{ticket_id}",
    response_model=TicketResponse,
    summary="更新工单",
)
def update_ticket(
    ticket_id: str,
    payload: TicketUpdate,
    session: DatabaseSession,
    _user=Depends(require_roles("support_agent", "admin")),
) -> Ticket:
    """只更新请求中明确提供的字段。"""

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise AppError(400, "empty_update", "至少需要提供一个待更新字段")

    ticket = _find_ticket_or_raise(session, ticket_id)
    target_status = changes.get("status")
    if target_status is not None and not can_transition_status(
        ticket.status,
        target_status,
    ):
        raise AppError(
            409,
            "invalid_status_transition",
            f"不允许将工单状态从 {ticket.status} 修改为 {target_status}",
        )

    for field_name, value in changes.items():
        setattr(ticket, field_name, value)
    session.flush()
    session.add(
        ToolLog(
            tool_name="api_update_ticket",
            ticket_id=ticket_id,
            input_json=changes,
            success=True,
            result_json={"ticket_id": ticket_id, "updated": changes},
        )
    )
    return ticket
