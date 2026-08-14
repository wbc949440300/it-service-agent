"""IT 工单服务使用的 PostgreSQL SQLAlchemy 数据模型。"""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """生成带 UTC 时区的时间，保证不同服务器之间能够正确排序。"""

    return datetime.now(timezone.utc)


IDENTITY_TYPE = BigInteger


class Base(DeclarativeBase):
    """所有 ORM 模型共同继承的基类。"""


class User(Base):
    """系统登录用户；角色由服务端保存，客户端不能自行声明。"""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('requester', 'support_agent', 'approver', 'admin')",
            name="ck_users_role",
        ),
        Index("ix_users_role_active", "role", "is_active"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="requester")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class Ticket(Base):
    """工单主表。"""

    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint(
            "category IN ('account_access', 'network', 'software', 'hardware', "
            "'data_access', 'other')",
            name="ck_tickets_category",
        ),
        CheckConstraint(
            "priority IN ('P1', 'P2', 'P3', 'P4')",
            name="ck_tickets_priority",
        ),
        CheckConstraint(
            "status IN ('new', 'in_progress', 'waiting_approval', 'resolved', "
            "'close', 'rejected')",
            name="ck_tickets_status",
        ),
        Index("ix_tickets_status_updated_at", "status", "updated_at"),
        Index("ix_tickets_assigned_team", "assigned_team"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    requester: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    assigned_team: Mapped[str] = mapped_column(String(100), nullable=False)
    needs_human_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    # 保留既有的数据库列名 attachments_json，避免破坏已经创建的 PostgreSQL 表。
    attachments: Mapped[list[str]] = mapped_column(
        "attachments_json", JSON, nullable=False, default=list
    )
    knowledge: Mapped[dict | None] = mapped_column(
        "knowledge_json", JSON, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    comments: Mapped[list["TicketComment"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan"
    )
    approvals: Mapped[list["TicketApproval"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan"
    )


class TicketComment(Base):
    """工单的人工处理记录。"""

    __tablename__ = "ticket_comments"
    __table_args__ = (Index("ix_ticket_comments_ticket_id", "ticket_id"),)

    id: Mapped[int] = mapped_column(
        IDENTITY_TYPE, primary_key=True, autoincrement=True
    )
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    author: Mapped[str] = mapped_column(String(320), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    ticket: Mapped[Ticket] = relationship(back_populates="comments")


class TicketApproval(Base):
    """高风险工单的人工审批记录。"""

    __tablename__ = "ticket_approvals"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('approve', 'reject')",
            name="ck_ticket_approvals_decision",
        ),
        Index("ix_ticket_approvals_ticket_id", "ticket_id"),
    )

    id: Mapped[int] = mapped_column(
        IDENTITY_TYPE, primary_key=True, autoincrement=True
    )
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False
    )
    reviewer: Mapped[str] = mapped_column(String(320), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    ticket: Mapped[Ticket] = relationship(back_populates="approvals")


class ToolLog(Base):
    """Agent 工具调用审计日志。"""

    __tablename__ = "tool_logs"
    __table_args__ = (
        Index("ix_tool_logs_ticket_id", "ticket_id"),
        Index("ix_tool_logs_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(
        IDENTITY_TYPE, primary_key=True, autoincrement=True
    )
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    ticket_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    input_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    result_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class WorkflowRun(Base):
    """FastAPI 发起的 LangGraph 运行及待审批索引。"""

    __tablename__ = "workflow_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'waiting_approval', 'completed', 'failed')",
            name="ck_workflow_runs_status",
        ),
        Index("ix_workflow_runs_status_updated_at", "status", "updated_at"),
        Index("ix_workflow_runs_ticket_id", "ticket_id"),
        Index("ix_workflow_runs_requested_by", "requested_by_user_id", "updated_at"),
    )

    thread_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    ticket_id: Mapped[str | None] = mapped_column(
        ForeignKey("tickets.id", ondelete="SET NULL"), nullable=True
    )
    requested_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    interrupt_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
