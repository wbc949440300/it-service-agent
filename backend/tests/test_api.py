"""阶段 6：FastAPI 工单接口和统一错误响应测试。"""

import unittest

from fastapi.testclient import TestClient

from tests.postgres_test_support import TEST_DATABASE_URL, reset_database

from app.db.session import create_session_factory, get_db
from app.main import app
from tests.api_test_support import create_user_headers


class TicketApiTests(unittest.TestCase):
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
        self.staff_headers = create_user_headers(
            self.session_factory,
            role="support_agent",
            email="support@example.com",
        )

    def tearDown(self) -> None:
        self.client.close()
        app.dependency_overrides.clear()

    @staticmethod
    def _payload(**overrides) -> dict:
        payload = {
            "requester": "zhangsan@example.com",
            "title": "VPN 无法连接",
            "description": "客户端提示 VPN-1006，无法访问内部 Git。",
            "department": "研发部",
            "category": "network",
            "priority": "P2",
            "assigned_team": "网络与基础设施组",
            "needs_human_review": False,
            "summary": "用户无法连接公司 VPN。",
            "attachments": ["vpn-error-1006.png"],
        }
        payload.update(overrides)
        return payload

    def _create_ticket(self, **overrides) -> dict:
        response = self.client.post(
            "/api/tickets",
            json=self._payload(**overrides),
            headers=self.staff_headers,
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_health_check_includes_database(self) -> None:
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "connected"})

    def test_create_and_get_ticket(self) -> None:
        created = self._create_ticket()
        response = self.client.get(
            f"/api/tickets/{created['id']}", headers=self.staff_headers
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(created["status"], "new")
        self.assertEqual(response.json()["department"], "研发部")
        self.assertEqual(response.json()["assigned_team"], "网络与基础设施组")

    def test_review_ticket_starts_waiting_for_approval(self) -> None:
        created = self._create_ticket(needs_human_review=True)

        self.assertEqual(created["status"], "waiting_approval")

    def test_server_enforces_team_and_review_rules(self) -> None:
        created = self._create_ticket(
            category="account_access",
            assigned_team="错误的客户端分组",
            needs_human_review=False,
        )

        self.assertEqual(created["assigned_team"], "身份与访问管理组")
        self.assertTrue(created["needs_human_review"])
        self.assertEqual(created["status"], "waiting_approval")

    def test_list_supports_filters_and_pagination_metadata(self) -> None:
        self._create_ticket()
        self._create_ticket(
            requester="lisi@example.com",
            title="软件闪退",
            category="software",
            priority="P3",
            assigned_team="应用支持组",
            summary="应用启动异常。",
        )
        response = self.client.get(
            "/api/tickets?priority=P2&limit=10&offset=0",
            headers=self.staff_headers,
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["items"][0]["priority"], "P2")
        self.assertEqual(body["limit"], 10)

    def test_patch_updates_only_provided_fields(self) -> None:
        created = self._create_ticket()
        response = self.client.patch(
            f"/api/tickets/{created['id']}",
            json={"status": "in_progress", "assigned_team": "二线网络组"},
            headers=self.staff_headers,
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "in_progress")
        self.assertEqual(body["assigned_team"], "二线网络组")
        self.assertEqual(body["priority"], "P2")

    def test_errors_have_one_consistent_shape(self) -> None:
        not_found = self.client.get(
            "/api/tickets/TKT-NOT-FOUND", headers=self.staff_headers
        )
        invalid = self.client.post(
            "/api/tickets", json={}, headers=self.staff_headers
        )

        self.assertEqual(not_found.status_code, 404)
        self.assertEqual(not_found.json()["error"]["code"], "ticket_not_found")
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["error"]["code"], "validation_error")

    def test_patch_rejects_explicit_null(self) -> None:
        created = self._create_ticket()

        response = self.client.patch(
            f"/api/tickets/{created['id']}",
            json={"status": None},
            headers=self.staff_headers,
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "validation_error")

    def test_patch_cannot_bypass_human_approval(self) -> None:
        created = self._create_ticket(needs_human_review=True)

        response = self.client.patch(
            f"/api/tickets/{created['id']}",
            json={"status": "resolved"},
            headers=self.staff_headers,
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["error"]["code"],
            "invalid_status_transition",
        )

    def test_patch_rejects_security_control_field(self) -> None:
        created = self._create_ticket(needs_human_review=True)

        response = self.client.patch(
            f"/api/tickets/{created['id']}",
            json={"needs_human_review": False},
            headers=self.staff_headers,
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "validation_error")


if __name__ == "__main__":
    unittest.main()
