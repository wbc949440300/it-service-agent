"""阶段 2 的确定性业务规则测试，不调用大模型。"""

import unittest

from agents.it_ticket_agent.rules import get_assigned_team, needs_human_review
from agents.it_ticket_agent.schemas import TicketClassification, TicketInput


def make_result(category: str, priority: str, confidence: float) -> TicketClassification:
    """构造测试用的模型分类结果。"""

    return TicketClassification(
        category=category,
        priority=priority,
        confidence=confidence,
        assigned_team="模型生成的团队名称",
        summary="测试摘要",
        reply_draft="测试回复",
    )


class TicketRuleTests(unittest.TestCase):
    def test_network_has_fixed_team(self) -> None:
        self.assertEqual(get_assigned_team("network"), "网络与基础设施组")

    def test_account_access_requires_review(self) -> None:
        ticket = TicketInput(
            requester="lisi@example.com",
            title="账号被锁定",
            description="连续输入错误密码后无法登录。",
        )
        result = make_result("account_access", "P3", 0.95)
        self.assertTrue(needs_human_review(ticket, result))

    def test_low_confidence_requires_review(self) -> None:
        ticket = TicketInput(
            requester="zhangsan@example.com",
            title="VPN 问题",
            description="网络连接不稳定。",
        )
        result = make_result("network", "P3", 0.60)
        self.assertTrue(needs_human_review(ticket, result))

    def test_normal_network_ticket_skips_review(self) -> None:
        ticket = TicketInput(
            requester="zhangsan@example.com",
            title="VPN 无法连接",
            description="客户端提示 VPN-1006。",
        )
        result = make_result("network", "P3", 0.90)
        self.assertFalse(needs_human_review(ticket, result))


if __name__ == "__main__":
    unittest.main()
