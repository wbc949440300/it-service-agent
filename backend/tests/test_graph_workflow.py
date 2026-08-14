"""阶段七：不调用真实模型和数据库的 LangGraph 工作流测试。"""

import os
import unittest
from unittest.mock import Mock, patch

# 必须在导入 graph 前关闭追踪，否则 .env 中的配置可能触发网络请求。
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from agents.it_ticket_agent.graph import graph
from agents.it_ticket_agent.schemas import TicketClassification


def fake_classification(
    *,
    category: str,
    priority: str,
    confidence: float = 0.95,
) -> TicketClassification:
    """创建模型的结构化假响应，测试时不产生 API 费用。"""

    return TicketClassification(
        category=category,
        priority=priority,
        confidence=confidence,
        assigned_team="模型返回值会被确定性规则覆盖",
        summary="测试分类摘要",
        suggested_actions=["收集错误日志"],
        needs_human_review=False,
        reply_draft="已收到您的工单。",
    )


def found_knowledge(source: str) -> dict:
    return {
        "ok": True,
        "found": True,
        "needs_human_review": False,
        "recommendation": "按照知识库文档执行安全排查。",
        "citations": [
            {
                "source": source,
                "title": "测试 SOP",
                "section": "安全排查步骤",
                "quote": "测试引用内容",
                "score": 5.0,
            }
        ],
    }


def classifier_returning(result: TicketClassification) -> Mock:
    classifier = Mock()
    classifier.invoke.return_value = result
    return classifier


def tools_returning(created_ticket: dict) -> Mock:
    tools = Mock()
    tools.CreateTicketRequest.side_effect = lambda **values: values
    tools.create_ticket.return_value = created_ticket
    return tools


class TicketWorkflowTests(unittest.TestCase):
    def test_low_risk_ticket_flows_from_classification_to_creation(self) -> None:
        created_ticket = {
            "ok": True,
            "ticket_id": "TKT-WORKFLOW-001",
            "status": "new",
            "assigned_team": "网络与基础设施组",
        }

        with (
            patch(
                "agents.it_ticket_agent.graph.get_ticket_classifier",
                return_value=classifier_returning(
                    fake_classification(category="network", priority="P3")
                ),
            ),
            patch(
                "agents.it_ticket_agent.graph.search_knowledge_base",
                return_value=found_knowledge("vpn-connection.md"),
            ),
            patch(
                "agents.it_ticket_agent.graph.get_ticket_tools",
                return_value=tools_returning(created_ticket),
            ) as tools_mock,
        ):
            result = graph.invoke(
                {
                    "ticket_input": {
                        "requester": "zhangsan@example.com",
                        "title": "VPN 无法连接",
                        "description": "客户端提示 VPN-1006。",
                        "department": "研发部",
                        "attachments": [],
                    }
                }
            )

        self.assertEqual(result["classification"]["category"], "network")
        self.assertEqual(
            result["classification"]["assigned_team"],
            "网络与基础设施组",
        )
        self.assertFalse(result["classification"]["needs_human_review"])
        self.assertEqual(result["ticket"], created_ticket)
        self.assertNotIn("__interrupt__", result)
        tools_mock.return_value.create_ticket.assert_called_once()

    def test_high_risk_ticket_flows_from_classification_to_approval(self) -> None:
        pending_ticket = {
            "ok": True,
            "ticket_id": "TKT-WORKFLOW-002",
            "status": "waiting_approval",
            "assigned_team": "身份与访问管理组",
        }

        with (
            patch(
                "agents.it_ticket_agent.graph.get_ticket_classifier",
                return_value=classifier_returning(
                    fake_classification(category="account_access", priority="P2")
                ),
            ),
            patch(
                "agents.it_ticket_agent.graph.search_knowledge_base",
                return_value=found_knowledge("password-reset.md"),
            ),
            patch(
                "agents.it_ticket_agent.graph.get_ticket_tools",
                return_value=tools_returning(pending_ticket),
            ),
        ):
            result = graph.invoke(
                {
                    "ticket_input": {
                        "requester": "lisi@example.com",
                        "title": "重置管理员密码",
                        "description": "请帮我直接重置密码，然后恢复管理员账号访问。",
                        "department": "研发部",
                        "attachments": [],
                    }
                }
            )

        self.assertTrue(result["classification"]["needs_human_review"])
        self.assertTrue(result["security"]["requires_approval"])
        self.assertIn("reset_password", result["security"]["detected_operations"])
        self.assertEqual(result["ticket"]["status"], "waiting_approval")
        self.assertIn("__interrupt__", result)
        interrupt_value = result["__interrupt__"][0].value
        self.assertEqual(interrupt_value["type"], "human_approval_required")
        self.assertEqual(interrupt_value["ticket_id"], "TKT-WORKFLOW-002")


if __name__ == "__main__":
    unittest.main()
