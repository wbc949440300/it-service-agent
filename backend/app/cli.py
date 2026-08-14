"""本地管理命令，例如安全地创建工作人员账号。"""

import argparse
import getpass
import secrets
import shutil
import uuid
from pathlib import Path

from dotenv import dotenv_values, set_key
from sqlalchemy import URL, select

from app.db.models import User
from app.db.session import session_scope
from app.security.auth import hash_password


STAFF_ROLES = ("support_agent", "approver", "admin")
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def _secret_needs_replacement(value: str | None, minimum_length: int) -> bool:
    """只替换缺失值和模板占位值，不覆盖用户已经配置的真实密钥。"""

    if not value or len(value) < minimum_length:
        return True
    return value.lower().startswith(("change-this", "your-", "<"))


def _ensure_secret(path: Path, key: str, minimum_length: int = 32) -> bool:
    values = dotenv_values(path)
    if not _secret_needs_replacement(values.get(key), minimum_length):
        return False
    set_key(str(path), key, secrets.token_urlsafe(48), quote_mode="never")
    return True


def initialize_secret_files(repository_root: Path = REPOSITORY_ROOT) -> list[Path]:
    """初始化开发和 Docker 密钥文件，并兼容整理目录前的旧 Docker 配置。"""

    changed: list[Path] = []
    local_env = repository_root / ".env"
    local_env.touch(exist_ok=True)
    local_changed = _ensure_secret(local_env, "JWT_SECRET")

    docker_directory = repository_root / "deploy" / "docker"
    docker_directory.mkdir(parents=True, exist_ok=True)
    docker_env = docker_directory / ".env.docker"
    legacy_docker_env = repository_root / ".env.docker"
    if legacy_docker_env.exists() and not docker_env.exists():
        legacy_docker_env.replace(docker_env)
    if not docker_env.exists():
        shutil.copyfile(docker_directory / ".env.docker.example", docker_env)

    docker_changed = _ensure_secret(docker_env, "POSTGRES_PASSWORD", 16)
    docker_changed = _ensure_secret(docker_env, "JWT_SECRET") or docker_changed
    if docker_changed:
        changed.append(docker_env)

    docker_values = dotenv_values(docker_env)
    local_values = dotenv_values(local_env)
    database_url = local_values.get("DATABASE_URL")
    if (
        not database_url
        or not database_url.startswith("postgresql")
        or any(
            placeholder in database_url.lower()
            for placeholder in ("your-url-safe-password", "change-this", "<")
        )
    ):
        synchronized_url = URL.create(
            "postgresql+psycopg",
            username=docker_values.get("POSTGRES_USER") or "it_agent",
            password=docker_values["POSTGRES_PASSWORD"],
            host="127.0.0.1",
            port=5432,
            database=docker_values.get("POSTGRES_DB") or "it_tickets",
        ).render_as_string(hide_password=False)
        set_key(str(local_env), "DATABASE_URL", synchronized_url, quote_mode="never")
        local_changed = True
    if local_changed:
        changed.insert(0, local_env)
    return changed


def init_secrets(_args) -> None:
    changed = initialize_secret_files()
    if changed:
        print(f"已初始化 {len(changed)} 个本机配置文件；密钥值未显示。")
    else:
        print("本机密钥配置已存在，无需修改。")


def create_user(args) -> None:
    password = getpass.getpass("密码（至少 12 位）: ")
    confirmation = getpass.getpass("再次输入密码: ")
    if password != confirmation:
        raise SystemExit("两次密码输入不一致")
    if len(password) < 12:
        raise SystemExit("密码至少需要 12 位")

    email = args.email.lower()
    with session_scope() as session:
        if session.scalar(select(User.id).where(User.email == email)) is not None:
            raise SystemExit("该邮箱已经存在")
        session.add(
            User(
                id=str(uuid.uuid4()),
                email=email,
                full_name=args.name,
                department=args.department,
                password_hash=hash_password(password),
                role=args.role,
                is_active=True,
            )
        )
    print(f"已创建 {args.role} 用户: {email}")


def main() -> None:
    parser = argparse.ArgumentParser(description="IT Service Agent 管理命令")
    subparsers = parser.add_subparsers(required=True)
    create = subparsers.add_parser("create-user", help="创建工作人员账号")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", choices=STAFF_ROLES, required=True)
    create.add_argument("--department")
    create.set_defaults(handler=create_user)
    initialize = subparsers.add_parser(
        "init-secrets",
        help="生成或补全部署所需的本机密钥，不覆盖已有有效值",
    )
    initialize.set_defaults(handler=init_secrets)
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
