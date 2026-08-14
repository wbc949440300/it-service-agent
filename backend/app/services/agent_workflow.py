"""FastAPI 与 LangGraph 之间的持久化工作流服务。"""

from contextlib import contextmanager
from typing import Iterator
from uuid import UUID

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from sqlalchemy import make_url

from agents.it_ticket_agent.graph import build_graph
from app.db.session import configured_database_url


# 数据库格式的调整
def checkpoint_database_url(database_url: str | None = None) -> str:
    """将 SQLAlchemy URL 转为 psycopg 可识别的 PostgreSQL URL。"""

    url = make_url(database_url or configured_database_url())
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def setup_checkpoint_tables(database_url: str | None = None) -> None:
    """安装 LangGraph 官方 checkpointer 所需的表和内部迁移。"""

    with PostgresSaver.from_conn_string(
            checkpoint_database_url(database_url)
    ) as checkpointer:
        checkpointer.setup()
        # 建立graph内部表 checkpoints
        """
        checkpoints：存储每一步图运行快照、对话上下文断点
        checkpoint_writes：分步中间缓存数据
        checkpoint_blobs：存放大二进制 / 超长文本数据
        migrations：记录表结构版本，用于自动升级 
        """


@contextmanager
def persistent_graph(database_url: str | None = None) -> Iterator:
    """每次请求使用独立连接，避免并发请求共享一个 psycopg 连接。"""

    with PostgresSaver.from_conn_string(
            checkpoint_database_url(database_url)
    ) as checkpointer:
        yield build_graph(checkpointer=checkpointer)


def graph_config(thread_id: str, run_id: str) -> dict:
    """thread_id 定位检查点，run_id 标识这次业务运行。"""

    return {
        "configurable": {"thread_id": thread_id},
        "run_id": UUID(run_id),
    }


def start_workflow(ticket_input: dict, thread_id: str, run_id: str) -> dict:
    with persistent_graph() as graph:
        # 返回status
        return graph.invoke(
            {"ticket_input": ticket_input},
            config=graph_config(thread_id, run_id),
        )


def resume_workflow(
        thread_id: str,
        run_id: str,
        approval: dict,
) -> dict:
    with persistent_graph() as graph:
        return graph.invoke(
            Command(resume=approval),
            config=graph_config(thread_id, run_id),
        )
