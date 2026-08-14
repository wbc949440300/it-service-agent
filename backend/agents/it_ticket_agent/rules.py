"""IT 工单的确定性业务规则。

模型擅长理解自然语言；团队分派和高风险拦截必须由代码强制执行。
"""

from agents.it_ticket_agent.schemas import TicketCategory, TicketClassification, TicketInput


# 分类到支持团队的固定映射。后续接入数据库时可以迁移为配置表。
TEAM_BY_CATEGORY: dict[TicketCategory, str] = {
    "account_access": "身份与访问管理组",
    "network": "网络与基础设施组",
    "software": "应用支持组",
    "hardware": "桌面支持组",
    "data_access": "数据平台与访问管理组",
    "other": "IT 服务台人工队列",
}

# 这些请求即使模型很自信，也必须交给人工审核。
HIGH_RISK_KEYWORDS = (
    "权限",
    "授权",
    "密码重置",
    "重置密码",
    "解锁",
    "删除",
    "清除",
    "生产环境",
    "服务器命令",
)


def get_assigned_team(category: TicketCategory) -> str:
    """根据分类返回固定的支持小组。"""

    return TEAM_BY_CATEGORY[category]


def needs_human_review(ticket: TicketInput, result: TicketClassification) -> bool:
    """根据安全规则决定工单是否必须人工审核。"""

    ticket_text = f"{ticket.title} {ticket.description}".lower()
    contains_high_risk_request = any(
        keyword in ticket_text for keyword in HIGH_RISK_KEYWORDS
    )

    return (
        result.confidence < 0.75
        or result.priority == "P1"
        or result.category in {"account_access", "data_access", "other"}
        or contains_high_risk_request
    )
