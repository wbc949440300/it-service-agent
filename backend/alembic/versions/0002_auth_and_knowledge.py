"""增加用户认证、工作流归属和知识库引用字段。"""

from alembic import op
import sqlalchemy as sa


revision = "0002_auth_and_knowledge"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('requester', 'support_agent', 'approver', 'admin')",
            name="ck_users_role",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_users_role_active", "users", ["role", "is_active"])
    op.add_column("tickets", sa.Column("knowledge_json", sa.JSON(), nullable=True))
    op.add_column(
        "workflow_runs",
        sa.Column("requested_by_user_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_workflow_runs_requested_by_user_id",
        "workflow_runs",
        "users",
        ["requested_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_workflow_runs_requested_by",
        "workflow_runs",
        ["requested_by_user_id", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_workflow_runs_requested_by", table_name="workflow_runs")
    op.drop_constraint(
        "fk_workflow_runs_requested_by_user_id",
        "workflow_runs",
        type_="foreignkey",
    )
    op.drop_column("workflow_runs", "requested_by_user_id")
    op.drop_column("tickets", "knowledge_json")
    op.drop_index("ix_users_role_active", table_name="users")
    op.drop_table("users")
