"""工单工具在独立 PostgreSQL 测试库上的功能测试。"""

import unittest

from sqlalchemy import func, select

from tests.postgres_test_support import reset_database

from agents.it_ticket_agent import tools
from app.db.models import ToolLog
from app.db.session import session_scope


class TicketToolTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_database()

    def _create_ticket(self) -> str:
        result = tools.create_ticket(
            tools.CreateTicketRequest(
                requester="zhangsan@example.com",
                title="VPN 无法连接",
                description="客户端提示 VPN-1006。",
                department="研发部",
                category="network",
                priority="P2",
                assigned_team="网络与基础设施组",
                needs_human_review=False,
                summary="VPN 连接异常。",
            )
        )
        self.assertTrue(result["ok"])
        return result["ticket_id"]

    def test_create_ticket_returns_id_and_new_status(self) -> None:
        ticket_id = self._create_ticket()
        ticket = tools.get_ticket(ticket_id)

        self.assertTrue(ticket["ok"])
        self.assertEqual(ticket["ticket"]["status"], "new")
        self.assertEqual(ticket["ticket"]["department"], "研发部")
        self.assertEqual(ticket["ticket"]["assigned_team"], "网络与基础设施组")

    def test_human_review_ticket_waits_for_approval(self) -> None:
        result = tools.create_ticket(
            tools.CreateTicketRequest(
                requester="lisi@example.com",
                title="账号被锁定",
                description="无法登录公司邮箱。",
                category="account_access",
                priority="P3",
                assigned_team="身份与访问管理组",
                needs_human_review=True,
                summary="账号锁定。",
            )
        )
        ticket = tools.get_ticket(result["ticket_id"])

        self.assertEqual(ticket["ticket"]["status"], "waiting_approval")

    def test_update_assign_and_comment(self) -> None:
        ticket_id = self._create_ticket()

        update = tools.update_ticket(
            tools.UpdateTicketRequest(ticket_id=ticket_id, status="in_progress")
        )
        assign = tools.assign_ticket(
            tools.AssignTicketRequest(ticket_id=ticket_id, assigned_team="二线网络组")
        )
        comment = tools.add_ticket_comment(
            tools.AddTicketCommentRequest(
                ticket_id=ticket_id,
                author="it-agent",
                content="已转交二线网络组处理。",
            )
        )
        ticket = tools.get_ticket(ticket_id)

        self.assertTrue(update["ok"])
        self.assertTrue(assign["ok"])
        self.assertTrue(comment["ok"])
        self.assertEqual(ticket["ticket"]["status"], "in_progress")
        self.assertEqual(ticket["ticket"]["assigned_team"], "二线网络组")

    def test_every_write_tool_creates_a_log(self) -> None:
        ticket_id = self._create_ticket()
        tools.add_ticket_comment(
            tools.AddTicketCommentRequest(
                ticket_id=ticket_id,
                author="it-agent",
                content="测试日志。",
            )
        )

        with session_scope() as session:
            log_count = session.scalar(select(func.count()).select_from(ToolLog))

        self.assertEqual(log_count, 2)

    def test_update_rejects_invalid_status_transition(self) -> None:
        ticket_id = self._create_ticket()

        result = tools.update_ticket(
            tools.UpdateTicketRequest(ticket_id=ticket_id, status="resolved")
        )
        ticket = tools.get_ticket(ticket_id)

        self.assertFalse(result["ok"])
        self.assertEqual(ticket["ticket"]["status"], "new")


if __name__ == "__main__":
    unittest.main()
