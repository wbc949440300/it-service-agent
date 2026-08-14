"""数据库连接、连接池和事务会话管理。"""

import os
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Base


PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 本机运行 FastAPI 或 LangGraph 时自动读取项目根目录的数据库配置。
# override=False 可确保测试和 Docker 显式传入的环境变量拥有更高优先级。
# 兼容目录整理前放在仓库根目录的本机配置。
load_dotenv(PROJECT_ROOT.parent / ".env", override=False)
load_dotenv(PROJECT_ROOT / ".env", override=False)


def configured_database_url() -> str:
    """读取 PostgreSQL 地址；缺少或类型错误时尽早给出明确提示。"""

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError(
            "缺少 DATABASE_URL，请先启动 PostgreSQL 并在 .env 中配置连接地址"
        )
    if not database_url.startswith("postgresql"):
        raise RuntimeError("本项目仅支持 PostgreSQL DATABASE_URL")
    return database_url


@lru_cache(maxsize=8)
def get_engine(database_url: str) -> Engine:
    """为每个数据库地址创建并缓存一个 SQLAlchemy 连接池。"""

    # pool_pre_ping 会在复用连接前确认连接仍然有效；pool_recycle 防止长期空闲连接。
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
    )


def create_session_factory(database_url: str):
    """创建绑定到指定连接池的 Session 工厂。"""

    return sessionmaker(
        bind=get_engine(database_url),
        class_=Session,
        autoflush=False,
        expire_on_commit=False,
    )


def create_database_tables(database_url: str | None = None) -> None:
    """为教学和本地演示创建表；正式生产环境应改用 Alembic 迁移。"""

    url = database_url or configured_database_url()
    engine = get_engine(url)
    Base.metadata.create_all(engine)


@contextmanager
def session_scope(database_url: str | None = None) -> Iterator[Session]:
    """提供自动提交、异常回滚和关闭连接的事务上下文。"""

    factory = create_session_factory(database_url or configured_database_url())
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：每个 HTTP 请求获得一个独立数据库会话。"""

    factory = create_session_factory(configured_database_url())
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
