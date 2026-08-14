"""密码哈希、JWT 签发和 FastAPI RBAC 依赖。"""

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app.db.models import User
from app.db.session import get_db
from app.errors import AppError


logger = logging.getLogger(__name__)
password_hash = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
JWT_ISSUER = "it-service-agent"
JWT_AUDIENCE = "it-service-agent-api"


@lru_cache(maxsize=1)
def jwt_secret() -> str:
    """生产环境必须显式配置；本地开发使用进程级随机密钥。"""

    configured = os.getenv("JWT_SECRET")
    if configured:
        if len(configured) < 32:
            raise RuntimeError("JWT_SECRET 至少需要 32 个字符")
        return configured
    if os.getenv("APP_ENV", "development") == "production":
        raise RuntimeError("生产环境缺少 JWT_SECRET")
    logger.warning("未配置 JWT_SECRET，本次开发进程重启后登录状态会失效")
    return secrets.token_urlsafe(48)


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


def create_access_token(user: User) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    expires_in = ACCESS_TOKEN_EXPIRE_MINUTES * 60
    token = jwt.encode(
        {
            "sub": user.id,
            "role": user.role,
            "iat": now,
            "exp": now + timedelta(seconds=expires_in),
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
        },
        jwt_secret(),
        algorithm="HS256",
    )
    return token, expires_in


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[Session, Depends(get_db)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(401, "authentication_required", "请先登录", {"scheme": "Bearer"})
    try:
        payload = jwt.decode(
            credentials.credentials,
            jwt_secret(),
            algorithms=["HS256"],
            audience=JWT_AUDIENCE,
            issuer=JWT_ISSUER,
        )
        user_id = payload.get("sub")
    except InvalidTokenError as error:
        raise AppError(401, "invalid_token", "登录凭证无效或已过期") from error
    if not isinstance(user_id, str):
        raise AppError(401, "invalid_token", "登录凭证缺少用户标识")
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError(401, "inactive_user", "用户不存在或已停用")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed_roles: str):
    """生成角色依赖，类似 Java/Spring 的方法级权限注解。"""

    def check_role(user: CurrentUser) -> User:
        if user.role not in allowed_roles:
            raise AppError(403, "permission_denied", "当前账号没有执行该操作的权限")
        return user

    return check_role
