"""用户注册、登录和当前身份接口。"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import User, utc_now
from app.db.session import get_db
from app.errors import AppError
from app.schemas.auth import TokenResponse, UserLogin, UserRegister, UserResponse
from app.security.auth import CurrentUser, create_access_token, hash_password, verify_password


router = APIRouter(prefix="/api/auth", tags=["身份认证"])
DatabaseSession = Annotated[Session, Depends(get_db)]
DUMMY_PASSWORD_HASH = hash_password("not-a-real-user-password-2026")


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="注册普通申请人账号",
)
def register(payload: UserRegister, session: DatabaseSession) -> User:
    email = str(payload.email).lower()
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise AppError(409, "email_already_registered", "该邮箱已经注册")
    user = User(
        id=str(uuid.uuid4()),
        email=email,
        full_name=payload.full_name.strip(),
        department=payload.department,
        password_hash=hash_password(payload.password),
        role="requester",
        is_active=True,
    )
    session.add(user)
    session.flush()
    return user


@router.post("/login", response_model=TokenResponse, summary="登录并获取访问令牌")
def login(payload: UserLogin, session: DatabaseSession) -> TokenResponse:
    email = str(payload.email).lower()
    user = session.scalar(select(User).where(User.email == email))
    candidate_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    password_matches = verify_password(payload.password, candidate_hash)
    if user is None or not password_matches:
        raise AppError(401, "invalid_credentials", "邮箱或密码错误")
    if not user.is_active:
        raise AppError(403, "inactive_user", "账号已停用")
    user.last_login_at = utc_now()
    token, expires_in = create_access_token(user)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse, summary="查询当前登录身份")
def me(user: CurrentUser) -> User:
    return user
