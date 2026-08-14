"""原始工单受理、待审批查询和 LangGraph 恢复接口。"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import WorkflowRun, utc_now
from app.db.session import get_db
from app.errors import AppError
from app.schemas.agent import (
    AgentTicketCreate,
    AgentTicketResponse,
    ApprovalListResponse,
    ApprovalResumeRequest,
    WorkflowRunResponse,
)
from app.security.auth import CurrentUser, require_roles
from app.services.agent_workflow import resume_workflow, start_workflow


router = APIRouter(prefix="/api/agent", tags=["Agent 工作流"])
DatabaseSession = Annotated[Session, Depends(get_db)]


def _interrupt_from_result(result: dict) -> dict | None:
    interrupts = result.get("__interrupt__", ())
    return interrupts[0].value if interrupts else None


def _run_response(run: WorkflowRun, result: dict | None = None) -> dict:
    data = {
        "thread_id": run.thread_id,
        "run_id": run.run_id,
        "ticket_id": run.ticket_id,
        "status": run.status,
        "interrupt": run.interrupt_json,
        "error_message": run.error_message,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
    }
    if result is not None:
        for field in ("classification", "security", "knowledge", "ticket", "approval"):
            data[field] = result.get(field)
    return data


def _mark_failed(session: Session, thread_id: str, error: Exception) -> None:
    session.rollback()
    run = session.get(WorkflowRun, thread_id)
    if run is not None:
        run.status = "failed"
        run.error_message = str(error)[:2000]
        run.updated_at = utc_now()
        session.commit()


@router.post(
    "/tickets",
    response_model=AgentTicketResponse,
    status_code=status.HTTP_201_CREATED,
    summary="提交原始问题并运行工单 Agent",
)
def accept_ticket(
    payload: AgentTicketCreate,
    session: DatabaseSession,
    user: CurrentUser,
) -> dict:
    thread_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    run = WorkflowRun(
        thread_id=thread_id,
        run_id=run_id,
        status="running",
        requested_by_user_id=user.id,
    )
    session.add(run)
    # 先保存运行标识，即使模型调用较慢也能追踪该次执行。
    session.commit()

    try:
        ticket_input = payload.model_dump(mode="json")
        ticket_input["requester"] = user.email
        ticket_input["department"] = payload.department or user.department
        result = start_workflow(ticket_input, thread_id, run_id)
        interrupt = _interrupt_from_result(result)
        ticket_result = result.get("ticket") or {}
        #读workflow_runs表
        run = session.get(WorkflowRun, thread_id)
        run.ticket_id = ticket_result.get("ticket_id")
        run.interrupt_json = interrupt
        run.status = "waiting_approval" if interrupt else "completed"
        run.updated_at = utc_now()
        session.commit()
        return _run_response(run, result)
    except Exception as error:
        _mark_failed(session, thread_id, error)
        raise


@router.get(
    "/approvals",
    response_model=ApprovalListResponse,
    summary="查询待审批工作流",
)
def list_pending_approvals(
    session: DatabaseSession,
    _user=Depends(require_roles("approver", "admin")),
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApprovalListResponse:
    pending = WorkflowRun.status == "waiting_approval"
    total = session.scalar(select(func.count()).select_from(WorkflowRun).where(pending))
    items = session.scalars(
        select(WorkflowRun)
        .where(pending)
        .order_by(WorkflowRun.updated_at.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return ApprovalListResponse(
        items=[
            WorkflowRunResponse(
                thread_id=item.thread_id,
                run_id=item.run_id,
                ticket_id=item.ticket_id,
                status=item.status,
                interrupt=item.interrupt_json,
                error_message=item.error_message,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
            for item in items
        ],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/runs/{thread_id}",
    response_model=WorkflowRunResponse,
    summary="查询工作流运行状态",
)
def get_workflow_run(
    thread_id: str,
    session: DatabaseSession,
    user: CurrentUser,
) -> dict:
    run = session.get(WorkflowRun, thread_id)
    if run is None:
        raise AppError(404, "workflow_not_found", "工作流运行不存在")
    if user.role == "requester" and run.requested_by_user_id != user.id:
        raise AppError(404, "workflow_not_found", "工作流运行不存在")
    return _run_response(run)


@router.post(
    "/approvals/{thread_id}/resume",
    response_model=AgentTicketResponse,
    summary="提交审批并恢复工作流",
)
def approve_and_resume(
    thread_id: str,
    payload: ApprovalResumeRequest,
    session: DatabaseSession,
    user=Depends(require_roles("approver", "admin")),
) -> dict:
    run = session.scalar(
        select(WorkflowRun)
        .where(WorkflowRun.thread_id == thread_id)
        .with_for_update()
    )
    if run is None:
        raise AppError(404, "workflow_not_found", "工作流运行不存在")
    if run.run_id != payload.run_id:
        raise AppError(409, "run_id_mismatch", "run_id 与该工作流不匹配")
    if run.status != "waiting_approval":
        raise AppError(409, "workflow_not_waiting", "工作流当前不处于待审批状态")

    try:
        result = resume_workflow(
            thread_id,
            run.run_id,
            {
                "decision": payload.decision,
                "reviewer": user.email,
                "comment": payload.comment,
            },
        )
        approval = result.get("approval") or {}
        if not approval.get("ok", False):
            raise AppError(
                409,
                "approval_failed",
                approval.get("error", "审批记录保存失败"),
            )
        run.status = "completed"
        run.interrupt_json = None
        run.updated_at = utc_now()
        session.commit()
        return _run_response(run, result)
    except AppError:
        session.rollback()
        raise
    except Exception as error:
        _mark_failed(session, thread_id, error)
        raise
