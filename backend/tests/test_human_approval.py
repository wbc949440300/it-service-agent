"""阶段 5：人工审批持久化和工单状态测试。"""

import os
import unittest
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, StateGraph
from langgraph.types import Command

from tests.postgres_test_support import reset_database

from agents.it_ticket_agent.graph import request_human_approval
from agents.it_ticket_agent import tools


class ApprovalGraphState(TypedDict):
    ticket: dict
    security: dict
    approval: dict


class HumanApprovalTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_database()

    def _create_pending_ticket(self) -> str:
        result = tools.create_ticket(
            tools.CreateTicketRequest(
                requester="lisi@example.com",
                title="申请管理员权限",
                description="需要增加管理员权限。",
                category="account_access",
                priority="P2",
                assigned_team="身份与访问管理组",
                needs_human_review=True,
                summary="管理员权限申请。",
            )
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "waiting_approval")
        return result["ticket_id"]

    def test_approved_ticket_enters_in_progress(self) -> None:
        ticket_id = self._create_pending_ticket()
        approval = tools.record_approval(
            tools.RecordApprovalRequest(
                ticket_id=ticket_id,
                reviewer="security-admin@example.com",
                decision="approve",
                comment="已核验申请人与审批单，同意进入人工处理。",
            )
        )
        ticket = tools.get_ticket(ticket_id)

        self.assertTrue(approval["ok"])
        self.assertEqual(ticket["ticket"]["status"], "in_progress")
        self.assertEqual(ticket["ticket"]["approvals"][0]["decision"], "approve")

    def test_rejected_ticket_is_closed_as_rejected(self) -> None:
        ticket_id = self._create_pending_ticket()
        approval = tools.record_approval(
            tools.RecordApprovalRequest(
                ticket_id=ticket_id,
                reviewer="security-admin@example.com",
                decision="reject",
                comment="缺少数据负责人审批，拒绝该请求。",
            )
        )
        ticket = tools.get_ticket(ticket_id)

        self.assertTrue(approval["ok"])
        self.assertEqual(ticket["ticket"]["status"], "rejected")
        self.assertEqual(ticket["ticket"]["approvals"][0]["reviewer"], "security-admin@example.com")

    def test_normal_ticket_cannot_be_approved(self) -> None:
        created = tools.create_ticket(
            tools.CreateTicketRequest(
                requester="wangwu@example.com",
                title="软件闪退",
                description="批准的软件启动后闪退。",
                category="software",
                priority="P3",
                assigned_team="应用支持组",
                needs_human_review=False,
                summary="软件启动异常。",
            )
        )
        result = tools.record_approval(
            tools.RecordApprovalRequest(
                ticket_id=created["ticket_id"],
                reviewer="reviewer@example.com",
                decision="approve",
                comment="测试非法审批。",
            )
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "工单当前不处于待审批状态")

    def test_langgraph_interrupt_can_resume_with_approval(self) -> None:
        # 单元测试只验证本地状态机，不向 LangSmith 上传追踪数据。
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        ticket_id = self._create_pending_ticket()
        workflow = StateGraph(ApprovalGraphState)
        workflow.add_node("request_human_approval", request_human_approval)
        workflow.add_edge(START, "request_human_approval")
        approval_graph = workflow.compile(checkpointer=InMemorySaver())
        config = {"configurable": {"thread_id": "approval-test-thread"}}

        interrupted = approval_graph.invoke(
            {
                "ticket": {"ok": True, "ticket_id": ticket_id},
                "security": {
                    "risk_level": "high",
                    "reasons": ["检测到高风险操作"],
                    "detected_operations": ["change_permission"],
                },
                "approval": {},
            },
            config=config,
        )
        self.assertIn("__interrupt__", interrupted)

        resumed = approval_graph.invoke(
            Command(
                resume={
                    "decision": "approve",
                    "reviewer": "security-admin@example.com",
                    "comment": "已核验审批单，同意进入人工处理。",
                }
            ),
            config=config,
        )

        self.assertTrue(resumed["approval"]["ok"])
        self.assertEqual(resumed["approval"]["status"], "in_progress")


if __name__ == "__main__":
    unittest.main()
