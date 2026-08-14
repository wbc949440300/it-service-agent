"""建立应用基线表，并兼容早期 create_all 创建的本地数据库。"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def _create_index_if_missing(
    inspector,
    table_name: str,
    index_name: str,
    columns: list[str],
) -> None:
    existing = {index["name"] for index in inspector.get_indexes(table_name)}
    if index_name not in existing:
        op.create_index(index_name, table_name, columns, unique=False)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "tickets" not in existing_tables:
        op.create_table(
            "tickets",
            sa.Column("id", sa.String(length=32), nullable=False),
            sa.Column("requester", sa.String(length=320), nullable=False),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("department", sa.String(length=100), nullable=True),
            sa.Column("category", sa.String(length=32), nullable=False),
            sa.Column("priority", sa.String(length=2), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("assigned_team", sa.String(length=100), nullable=False),
            sa.Column("needs_human_review", sa.Boolean(), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("attachments_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "category IN ('account_access', 'network', 'software', 'hardware', "
                "'data_access', 'other')",
                name="ck_tickets_category",
            ),
            sa.CheckConstraint(
                "priority IN ('P1', 'P2', 'P3', 'P4')",
                name="ck_tickets_priority",
            ),
            sa.CheckConstraint(
                "status IN ('new', 'in_progress', 'waiting_approval', 'resolved', "
                "'close', 'rejected')",
                name="ck_tickets_status",
            ),
            sa.PrimaryKeyConstraint("id"),
        )
    else:
        columns = {column["name"] for column in inspector.get_columns("tickets")}
        if "department" not in columns:
            op.add_column(
                "tickets",
                sa.Column("department", sa.String(length=100), nullable=True),
            )

    inspector = inspect(bind)
    for index_name, columns in (
        ("ix_tickets_requester", ["requester"]),
        ("ix_tickets_category", ["category"]),
        ("ix_tickets_priority", ["priority"]),
        ("ix_tickets_status", ["status"]),
        ("ix_tickets_status_updated_at", ["status", "updated_at"]),
        ("ix_tickets_assigned_team", ["assigned_team"]),
    ):
        _create_index_if_missing(inspector, "tickets", index_name, columns)

    existing_tables = set(inspect(bind).get_table_names())
    if "ticket_comments" not in existing_tables:
        op.create_table(
            "ticket_comments",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("ticket_id", sa.String(length=32), nullable=False),
            sa.Column("author", sa.String(length=320), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
    _create_index_if_missing(
        inspect(bind),
        "ticket_comments",
        "ix_ticket_comments_ticket_id",
        ["ticket_id"],
    )

    existing_tables = set(inspect(bind).get_table_names())
    if "ticket_approvals" not in existing_tables:
        op.create_table(
            "ticket_approvals",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("ticket_id", sa.String(length=32), nullable=False),
            sa.Column("reviewer", sa.String(length=320), nullable=False),
            sa.Column("decision", sa.String(length=16), nullable=False),
            sa.Column("comment", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "decision IN ('approve', 'reject')",
                name="ck_ticket_approvals_decision",
            ),
            sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
    _create_index_if_missing(
        inspect(bind),
        "ticket_approvals",
        "ix_ticket_approvals_ticket_id",
        ["ticket_id"],
    )

    existing_tables = set(inspect(bind).get_table_names())
    if "tool_logs" not in existing_tables:
        op.create_table(
            "tool_logs",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("tool_name", sa.String(length=100), nullable=False),
            sa.Column("ticket_id", sa.String(length=32), nullable=True),
            sa.Column("input_json", sa.JSON(), nullable=False),
            sa.Column("success", sa.Boolean(), nullable=False),
            sa.Column("result_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
    inspector = inspect(bind)
    _create_index_if_missing(inspector, "tool_logs", "ix_tool_logs_ticket_id", ["ticket_id"])
    _create_index_if_missing(inspector, "tool_logs", "ix_tool_logs_created_at", ["created_at"])

    existing_tables = set(inspect(bind).get_table_names())
    if "workflow_runs" not in existing_tables:
        op.create_table(
            "workflow_runs",
            sa.Column("thread_id", sa.String(length=36), nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("ticket_id", sa.String(length=32), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("interrupt_json", sa.JSON(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "status IN ('running', 'waiting_approval', 'completed', 'failed')",
                name="ck_workflow_runs_status",
            ),
            sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("thread_id"),
            sa.UniqueConstraint("run_id"),
        )
    inspector = inspect(bind)
    _create_index_if_missing(
        inspector,
        "workflow_runs",
        "ix_workflow_runs_status_updated_at",
        ["status", "updated_at"],
    )
    _create_index_if_missing(
        inspector,
        "workflow_runs",
        "ix_workflow_runs_ticket_id",
        ["ticket_id"],
    )


def downgrade() -> None:
    # 不删除可能由旧版本 create_all 建立且包含用户数据的核心工单表。
    op.drop_table("workflow_runs")
