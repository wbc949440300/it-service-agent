"""阶段七：输入、分类和优先级的数据校验测试。"""

import unittest

from pydantic import ValidationError

from agents.it_ticket_agent.schemas import TicketClassification, TicketInput


class TicketSchemaTests(unittest.TestCase):
    def test_ticket_input_accepts_valid_payload(self) -> None:
        ticket = TicketInput(
            requester="zhangsan@example.com",
            title="VPN 无法连接",
            description="客户端提示 VPN-1006。",
        )

        self.assertEqual(ticket.attachments, [])
        self.assertIsNone(ticket.department)

    def test_ticket_input_rejects_missing_required_fields(self) -> None:
        with self.assertRaises(ValidationError) as context:
            TicketInput.model_validate({"requester": "zhangsan@example.com"})

        error_fields = {error["loc"][0] for error in context.exception.errors()}
        self.assertEqual(error_fields, {"title", "description"})

    def test_ticket_input_rejects_empty_text(self) -> None:
        with self.assertRaises(ValidationError):
            TicketInput(requester="", title="", description="")

    def test_classification_rejects_unknown_category(self) -> None:
        with self.assertRaises(ValidationError):
            TicketClassification(
                category="finance",
                priority="P3",
                confidence=0.9,
                assigned_team="测试组",
                summary="测试",
                reply_draft="测试",
            )

    def test_classification_rejects_invalid_priority(self) -> None:
        with self.assertRaises(ValidationError):
            TicketClassification(
                category="network",
                priority="P0",
                confidence=0.9,
                assigned_team="网络与基础设施组",
                summary="测试",
                reply_draft="测试",
            )

    def test_classification_rejects_confidence_outside_range(self) -> None:
        with self.assertRaises(ValidationError):
            TicketClassification(
                category="network",
                priority="P3",
                confidence=1.5,
                assigned_team="网络与基础设施组",
                summary="测试",
                reply_draft="测试",
            )


if __name__ == "__main__":
    unittest.main()
