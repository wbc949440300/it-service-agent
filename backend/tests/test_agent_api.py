"""统一 Agent 受理接口和 PostgreSQL 工作流恢复测试。"""

import os
import unittest
from unittest.mock import Mock, patch

# 测试必须在导入图之前关闭远程追踪，避免发送测试工单。
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["JWT_SECRET"] = "test-only-jwt-secret-that-is-longer-than-32-characters"
os.environ["RATE_LIMIT_ENABLED"] = "false"

from fastapi.testclient import TestClient

from agents.it_ticket_agent.schemas import TicketClassification
from app.db.session import create_session_factory, get_db
from app.main import app
from app.services.agent_workflow import setup_checkpoint_tables
from tests.postgres_test_support import TEST_DATABASE_URL, reset_database
from tests.api_test_support import create_user_headers


def _classification(*, category: str, priority: str) -> TicketClassification:
    return TicketClassification(
        category=category,
        priority=priority,
        confidence=0.96,
        assigned_team="该字段会由服务端规则覆盖",
        summary="Agent 自动分类摘要",
        suggested_actions=["按照知识库继续排查"],
        needs_human_review=False,
        reply_draft="已收到您的问题。",
    )


def _classifier(result: TicketClassification) -> Mock:
    classifier = Mock()
    classifier.invoke.return_value = result
    return classifier


def _knowledge(source: str) -> dict:
    return {
        "ok": True,
        "found": True,
        "needs_human_review": False,
        "recommendation": "按照知识库步骤处理。",
        "citations": [
            {
                "source": source,
                "title": "测试 SOP",
                "section": "处理步骤",
                "quote": "测试引用",
                "score": 5.0,
            }
        ],
    }


class AgentApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        setup_checkpoint_tables(TEST_DATABASE_URL)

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
        self.requester_headers = create_user_headers(
            self.session_factory,
            role="requester",
            email="zhangsan@example.com",
            full_name="张三",
        )
        self.approver_headers = create_user_headers(
            self.session_factory,
            role="approver",
            email="security-admin@example.com",
            full_name="安全审批人",
        )

    def tearDown(self) -> None:
        self.client.close()
        app.dependency_overrides.clear()

    @staticmethod
    def _payload(**overrides) -> dict:
        payload = {
            "title": "VPN 无法连接",
            "description": "客户端提示 VPN-1006，无法访问内部 Git。",
            "department": "研发部",
            "attachments": [],
        }
        payload.update(overrides)
        return payload

    def test_raw_ticket_runs_agent_and_creates_ticket(self) -> None:
        with (
            patch(
                "agents.it_ticket_agent.graph.get_ticket_classifier",
                return_value=_classifier(
                    _classification(category="network", priority="P3")
                ),
            ),
            patch(
                "agents.it_ticket_agent.graph.search_knowledge_base",
                return_value=_knowledge("vpn-connection.md"),
            ),
        ):
            response = self.client.post(
                "/api/agent/tickets",
                json=self._payload(),
                headers=self.requester_headers,
            )

        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["classification"]["category"], "network")
        self.assertIsNotNone(body["ticket_id"])
        self.assertIsNone(body["interrupt"])

    def test_pending_approval_can_resume_from_postgres_checkpoint(self) -> None:
        with (
            patch(
                "agents.it_ticket_agent.graph.get_ticket_classifier",
                return_value=_classifier(
                    _classification(category="account_access", priority="P2")
                ),
            ),
            patch(
                "agents.it_ticket_agent.graph.search_knowledge_base",
                return_value=_knowledge("password-reset.md"),
            ),
        ):
            created = self.client.post(
                "/api/agent/tickets",
                json=self._payload(
                    title="重置管理员密码",
                    description="请重置管理员密码并恢复管理员账号访问。",
                ),
                headers=self.requester_headers,
            )

        self.assertEqual(created.status_code, 201, created.text)
        pending = created.json()
        self.assertEqual(pending["status"], "waiting_approval")
        self.assertEqual(pending["interrupt"]["type"], "human_approval_required")

        approval_list = self.client.get(
            "/api/agent/approvals", headers=self.approver_headers
        ).json()
        self.assertEqual(approval_list["total"], 1)
        self.assertEqual(approval_list["items"][0]["thread_id"], pending["thread_id"])

        wrong_run = self.client.post(
            f"/api/agent/approvals/{pending['thread_id']}/resume",
            json={
                "run_id": "00000000-0000-0000-0000-000000000000",
                "decision": "approve",
                "comment": "使用错误运行标识的审批。",
            },
            headers=self.approver_headers,
        )
        self.assertEqual(wrong_run.status_code, 409)
        self.assertEqual(wrong_run.json()["error"]["code"], "run_id_mismatch")

        # resume_workflow 会重新创建图和数据库连接，模拟服务重启后的恢复路径。
        resumed = self.client.post(
            f"/api/agent/approvals/{pending['thread_id']}/resume",
            json={
                "run_id": pending["run_id"],
                "decision": "approve",
                "comment": "已核验申请，批准进入处理。",
            },
            headers=self.approver_headers,
        )

        self.assertEqual(resumed.status_code, 200, resumed.text)
        self.assertEqual(resumed.json()["status"], "completed")
        self.assertEqual(resumed.json()["approval"]["status"], "in_progress")
        self.assertEqual(
            resumed.json()["approval"]["reviewer"], "security-admin@example.com"
        )
        self.assertEqual(
            self.client.get(
                "/api/agent/approvals", headers=self.approver_headers
            ).json()["total"],
            0,
        )

    def test_resume_rejects_unknown_thread_id(self) -> None:
        response = self.client.post(
            "/api/agent/approvals/not-found/resume",
            json={
                "run_id": "00000000-0000-0000-0000-000000000000",
                "decision": "approve",
                "comment": "测试审批。",
            },
            headers=self.approver_headers,
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "workflow_not_found")


if __name__ == "__main__":
    unittest.main()
