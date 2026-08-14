"""API 测试共用的登录身份构造工具。"""

import uuid

from app.db.models import User
from app.security.auth import create_access_token, hash_password


TEST_PASSWORD = "Strong-Test-Password-2026"
TEST_PASSWORD_HASH = hash_password(TEST_PASSWORD)


def create_user_headers(
    session_factory,
    *,
    role: str,
    email: str,
    full_name: str = "测试用户",
    department: str = "研发部",
) -> dict[str, str]:
    with session_factory() as session:
        user = User(
            id=str(uuid.uuid4()),
            email=email,
            full_name=full_name,
            department=department,
            password_hash=TEST_PASSWORD_HASH,
            role=role,
            is_active=True,
        )
        session.add(user)
        session.commit()
        token, _ = create_access_token(user)
    return {"Authorization": f"Bearer {token}"}
