"""为单元测试创建独立的 PostgreSQL 测试数据库。"""

import atexit
import os
import re
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import URL, create_engine, text


PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = PROJECT_ROOT.parent
# 优先使用环境变量；本地测试继续兼容仓库根目录原有的 .env.docker。
docker_env_path = next(
    (
        path
        for path in (
            PROJECT_ROOT / ".env.docker",
            REPOSITORY_ROOT / ".env.docker",
            REPOSITORY_ROOT / "deploy" / "docker" / ".env.docker",
        )
        if path.exists()
    ),
    REPOSITORY_ROOT / "deploy" / "docker" / ".env.docker",
)
docker_env = dotenv_values(docker_env_path)

POSTGRES_USER = os.getenv("POSTGRES_USER") or docker_env.get("POSTGRES_USER", "it_agent")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD") or docker_env.get("POSTGRES_PASSWORD")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "127.0.0.1")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
TEST_DATABASE_NAME = "it_tickets_test"

if not POSTGRES_PASSWORD:
    raise RuntimeError("测试需要 .env.docker 中的 POSTGRES_PASSWORD")
if not re.fullmatch(r"[a-z0-9_]+_test", TEST_DATABASE_NAME):
    raise RuntimeError("测试数据库名称必须以 _test 结尾")

admin_url = URL.create(
    "postgresql+psycopg",
    username=POSTGRES_USER,
    password=POSTGRES_PASSWORD,
    host=POSTGRES_HOST,
    port=POSTGRES_PORT,
    database="postgres",
)
test_url = admin_url.set(database=TEST_DATABASE_NAME)
TEST_DATABASE_URL = test_url.render_as_string(hide_password=False)


def _run_admin_sql(statement: str) -> None:
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            connection.execute(text(statement))
    finally:
        engine.dispose()


def _create_test_database() -> None:
    _run_admin_sql(f'CREATE DATABASE "{TEST_DATABASE_NAME}"')


def _drop_test_database() -> None:
    _run_admin_sql(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        f"WHERE datname = '{TEST_DATABASE_NAME}' AND pid <> pg_backend_pid()"
    )
    _run_admin_sql(f'DROP DATABASE IF EXISTS "{TEST_DATABASE_NAME}"')


_drop_test_database()
_create_test_database()
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret-that-is-longer-than-32-characters")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")


def reset_database() -> None:
    """清空并重建测试表，保证每个测试互不影响。"""

    from app.db.models import Base
    from app.db.session import get_engine

    engine = get_engine(TEST_DATABASE_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


atexit.register(_drop_test_database)
