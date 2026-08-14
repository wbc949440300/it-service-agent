"""身份认证、RBAC、请求监控与限流测试。"""

import os
import unittest

from fastapi.testclient import TestClient

from app.db.session import create_session_factory, get_db
from app.main import app
from tests.api_test_support import TEST_PASSWORD, create_user_headers
from tests.postgres_test_support import TEST_DATABASE_URL, reset_database


class AuthAndObservabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_database()
        self.session_factory = create_session_factory(TEST_DATABASE_URL)

        def override_get_db():
            session = self.session_factory()
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self) -> None:
        os.environ["RATE_LIMIT_ENABLED"] = "false"
        self.client.close()
        app.dependency_overrides.clear()

    def test_register_login_and_me(self) -> None:
        registered = self.client.post(
            "/api/auth/register",
            json={
                "email": "employee@example.com",
                "password": TEST_PASSWORD,
                "full_name": "普通员工",
                "department": "研发部",
            },
        )
        self.assertEqual(registered.status_code, 201, registered.text)
        self.assertEqual(registered.json()["role"], "requester")

        logged_in = self.client.post(
            "/api/auth/login",
            json={"email": "employee@example.com", "password": TEST_PASSWORD},
        )
        self.assertEqual(logged_in.status_code, 200, logged_in.text)
        token = logged_in.json()["access_token"]
        me = self.client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        self.assertEqual(me.json()["email"], "employee@example.com")

    def test_protected_endpoint_requires_login_and_role(self) -> None:
        anonymous = self.client.get("/api/tickets")
        self.assertEqual(anonymous.status_code, 401)
        requester = create_user_headers(
            self.session_factory,
            role="requester",
            email="employee@example.com",
        )
        forbidden = self.client.get("/api/agent/approvals", headers=requester)
        self.assertEqual(forbidden.status_code, 403)

    def test_requester_cannot_read_another_users_ticket(self) -> None:
        staff = create_user_headers(
            self.session_factory,
            role="support_agent",
            email="support@example.com",
        )
        other_user = create_user_headers(
            self.session_factory,
            role="requester",
            email="other@example.com",
        )
        created = self.client.post(
            "/api/tickets",
            headers=staff,
            json={
                "requester": "owner@example.com",
                "title": "内部系统异常",
                "description": "无法打开内部系统。",
                "category": "software",
                "priority": "P3",
                "assigned_team": "应用支持组",
                "needs_human_review": False,
                "summary": "内部系统无法访问。",
                "attachments": [],
            },
        ).json()
        hidden = self.client.get(f"/api/tickets/{created['id']}", headers=other_user)
        self.assertEqual(hidden.status_code, 404)

    def test_metrics_and_request_id_are_exposed(self) -> None:
        health = self.client.get("/health", headers={"X-Request-ID": "test-request-1234"})
        self.assertEqual(health.headers["X-Request-ID"], "test-request-1234")
        metrics = self.client.get("/metrics")
        self.assertEqual(metrics.status_code, 200)
        self.assertIn("it_agent_http_requests_total", metrics.text)

    def test_login_rate_limit_returns_429(self) -> None:
        os.environ["RATE_LIMIT_ENABLED"] = "true"
        responses = [
            self.client.post(
                "/api/auth/login",
                json={"email": "missing@example.com", "password": "wrong"},
            )
            for _ in range(11)
        ]
        self.assertEqual(responses[-1].status_code, 429)
        self.assertEqual(responses[-1].json()["error"]["code"], "rate_limit_exceeded")
        self.assertIn("Retry-After", responses[-1].headers)


if __name__ == "__main__":
    unittest.main()
