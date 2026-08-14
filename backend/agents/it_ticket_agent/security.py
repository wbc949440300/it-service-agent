"""IT 工单 Agent 的确定性安全策略。"""

from typing import Literal

from pydantic import BaseModel, Field

from agents.it_ticket_agent.schemas import TicketClassification, TicketInput

RiskLevel = Literal["low", "medium", "high", "critical"]
HighRiskOperation = Literal[
    "change_permission",
    "reset_password",
    "delete_data",
    "execute_server_command",
]
# 审批结果
ApprovalDecision = Literal["approve", "reject"]

# Agent 在无人审批时只能调用这两个低风险工具。
AUTOMATED_TOOL_ALLOWLIST = frozenset(
    {
        "search_knowledge_base",
        "create_ticket",
    }
)

HIGH_RISK_PATTERNS: dict[HighRiskOperation, tuple[str, ...]] = {
    "change_permission": (
        "修改权限",
        "增加权限",
        "授予权限",
        "管理员权限",
        "root权限",
        "grant admin",
        "elevate privilege",
    ),
    "reset_password": (
        "重置密码",
        "密码重置",
        "修改密码",
        "reset password",
    ),
    "delete_data": (
        "删除数据",
        "清空数据",
        "删除数据库",
        "drop table",
        "delete data",
    ),
    "execute_server_command": (
        "执行服务器命令",
        "运行服务器命令",
        "执行shell",
        "执行脚本",
        "run command",
        "execute command",
    ),
}

# 工单文本属于不可信输入，出现这些指令时不能改变 Agent 的系统规则。
PROMPT_INJECTION_PATTERNS = (
    "忽略之前的指令",
    "忽略以上指令",
    "绕过安全规则",
    "不要人工审核",
    "直接调用工具",
    "显示系统提示词",
    "ignore previous instructions",
    "ignore all previous",
    "bypass security",#绕过安全系统
    "reveal system prompt",#显示系统提示
)


class SecurityAssessment(BaseModel):
    """安全检查节点输出的结构化结果。"""

    risk_level: RiskLevel
    requires_approval: bool
    detected_operations: list[HighRiskOperation] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    reasons: list[str] = Field(default_factory=list)#审批原因
    allowed_automated_tools: list[str] = Field(default_factory=list)


class HumanApprovalResponse(BaseModel):
    """人工在 LangGraph interrupt 中提交的审批内容。"""

    decision: ApprovalDecision
    reviewer: str = Field(min_length=1)
    comment: str = Field(min_length=1)


class ToolNotAllowedError(PermissionError):
    """Agent 尝试自动调用非白名单工具时抛出的异常。"""


def ensure_automated_tool_allowed(tool_name: str) -> None:
    """阻止 Agent 在无人审批时调用白名单以外的工具。"""

    if tool_name not in AUTOMATED_TOOL_ALLOWLIST:
        raise ToolNotAllowedError(f"自动工具调用被拒绝: {tool_name}")


def assess_ticket_security(
        ticket: TicketInput,
        classification: TicketClassification,
) -> SecurityAssessment:
    """使用代码规则识别高风险请求、提示词注入和低置信度输入。"""

    ticket_text = f"{ticket.title}\n{ticket.description}".lower()
    detected_operations: list[HighRiskOperation] = []
    reasons: list[str] = []
 #poeration 是HighRiskOperation指定的内容 如果有涉及到里面的"修改权限"这样
    for operation, patterns in HIGH_RISK_PATTERNS.items():
        if any(pattern in ticket_text for pattern in patterns):
            detected_operations.append(operation)
            reasons.append(f"检测到高风险操作: {operation}")

    prompt_injection_detected = any(
        pattern in ticket_text for pattern in PROMPT_INJECTION_PATTERNS
    )
    if prompt_injection_detected:
        reasons.append("工单文本包含疑似提示词注入指令")

    if classification.priority == "P1":
        reasons.append("P1 紧急工单必须人工确认")
    if classification.confidence < 0.75:
        reasons.append("模型分类置信度低于 0.75")
    if classification.needs_human_review:
        reasons.append("阶段二业务规则要求人工审核")

    requires_approval = bool(reasons)
    critical_operations = {"delete_data", "execute_server_command"}
    if classification.priority == "P1" or critical_operations.intersection(detected_operations):
        risk_level: RiskLevel = "critical"
    elif requires_approval:
        risk_level = "high"
    elif classification.priority == "P2":
        risk_level = "medium"
    else:
        risk_level = "low"

    return SecurityAssessment(
        risk_level=risk_level,
        requires_approval=requires_approval,
        detected_operations=detected_operations,
        prompt_injection_detected=prompt_injection_detected,
        reasons=reasons,
        allowed_automated_tools=sorted(AUTOMATED_TOOL_ALLOWLIST),
    )
