"""IT 工单分类、检索、建单和人工审批工作流。"""

from functools import lru_cache
from typing import TypedDict

from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph

from agents.it_ticket_agent.prompts import CLASSIFICATION_INSTRUCTIONS
from agents.it_ticket_agent.rules import get_assigned_team, needs_human_review
from agents.it_ticket_agent.schemas import TicketClassification, TicketInput
from agents.it_ticket_agent.security import (
    HumanApprovalResponse,
    assess_ticket_security,
    ensure_automated_tool_allowed,
)
from knowledge_base.search import KnowledgeSearchRequest, search_knowledge_base
from langgraph.types import interrupt

# 读取本地配置，但保留测试、Docker 和部署环境显式传入的环境变量。
load_dotenv(override=False)


class StateInput(TypedDict):
    ticket_input: dict


class State(StateInput):
    classification: dict
    security: dict
    knowledge: dict
    ticket: dict
    approval: dict


@lru_cache(maxsize=1)
def get_ticket_classifier():
    """首次真正分类时才初始化模型，导入模块和离线测试不会连接供应商。"""

    from utils.models import model

    return model.with_structured_output(
        TicketClassification,
        method="function_calling",
    )


def get_ticket_tools():
    """需要读写工单时才加载 PostgreSQL 工具，降低图导入和离线测试成本。"""

    from agents.it_ticket_agent import tools

    return tools


def classify_ticket(state: State) -> dict:
    """校验工单，调用模型分类，再应用确定性的业务规则。"""

    ticket = TicketInput.model_validate(state["ticket_input"])
    user_prompt = (
        f"Requester: {ticket.requester}\n"
        f"Department: {ticket.department or 'Unknown'}\n"
        f"Title: {ticket.title}\n"
        f"Description: {ticket.description}\n"
        f"Attachments: {', '.join(ticket.attachments) or 'None'}"
    )

    # 模型负责理解自然语言并给出初步分类。
    result = get_ticket_classifier().invoke(
        [
            {"role": "system", "content": CLASSIFICATION_INSTRUCTIONS},
            {"role": "user", "content": user_prompt},
        ]
    )
    classification = result.model_dump()

    # 不直接使用模型自由生成的团队和审核结论，改由代码强制控制。
    classification["assigned_team"] = get_assigned_team(result.category)
    classification["needs_human_review"] = needs_human_review(ticket, result)

    return {"classification": classification}


def create_ticket_from_classification(state: State) -> dict:
    """将分类结果转换为本地模拟工单。"""
    # 阶段五新添
    ensure_automated_tool_allowed("create_ticket")
    ticket_input = TicketInput.model_validate(state["ticket_input"])
    classification = TicketClassification.model_validate(state["classification"])

    tools = get_ticket_tools()
    request = tools.CreateTicketRequest(
        requester=ticket_input.requester,
        title=ticket_input.title,
        description=ticket_input.description,
        department=ticket_input.department,
        category=classification.category,
        priority=classification.priority,
        assigned_team=classification.assigned_team,
        needs_human_review=classification.needs_human_review,
        summary=classification.summary,
        attachments=ticket_input.attachments,
        knowledge=state.get("knowledge"),
    )
    return {"ticket": tools.create_ticket(request)}


def retrieve_knowledge(state: State) -> dict:
    """根据工单内容检索 SOP/FAQ，并在缺少证据时强制转人工。"""

    ensure_automated_tool_allowed("search_knowledge_base")
    ticket_input = TicketInput.model_validate(state["ticket_input"])
    classification = TicketClassification.model_validate(state["classification"])
    request = KnowledgeSearchRequest(
        query=(
            f"{ticket_input.title}\n{ticket_input.description}\n"
            f"分类: {classification.category}"
        ),
        category=classification.category,
        top_k=3,
    )
    knowledge = search_knowledge_base(request)
    # 阶段五7.知识库结果同步到安全状态
    # 检索失败或没有可靠文档时，后续创建的工单必须等待人工处理。
    updated_classification = classification.model_dump()
    updated_security = dict(state["security"])
    # 阶段五8.没有知识证据时要求审批
    if knowledge["needs_human_review"]:
        updated_classification["needs_human_review"] = True
        updated_security["requires_approval"] = True
        # 阶段五9.提高风险等级
        if updated_security["risk_level"] in {"low", "medium"}:
            updated_security["risk_level"] = "high"
            # 阶段五10.增加审核原因
        reasons = list(updated_security["reasons"])
        reasons.append("知识库没有找到可靠依据或检索不可用")
        updated_security["reasons"] = list(dict.fromkeys(reasons))
        # 阶段五 11.返回更新结果
    return {
        "classification": updated_classification,
        "security": updated_security,
        "knowledge": knowledge,
    }

    # 阶段五 12.定义节点


def assess_security(state: State) -> dict:
    """用确定性规则检查高风险操作、提示词注入和低置信度输入。"""
    # 阶段五 13.校验输入
    ticket_input = TicketInput.model_validate(state["ticket_input"])
    classification = TicketClassification.model_validate(state["classification"])
    # 阶段五14.执行安全评估
    security = assess_ticket_security(ticket_input, classification)
    # 阶段五15.更新分类结果 浅拷贝 对象->字典
    updated_classification = classification.model_dump()
    if security.requires_approval:
        updated_classification["needs_human_review"] = True
    # 阶段五16.返回安全结果
    return {
        "classification": updated_classification,
        "security": security.model_dump(),
    }

    # 阶段五17.定义路由

def route_after_ticket_creation(state: State) -> str:
    """创建工单后决定直接结束还是暂停等待人工审批。"""
    # 阶段五18. 创建工单失败时结束
    if not state["ticket"].get("ok", False):
        return END
    # 阶段五19.需要审核时进入审批节点
    if state["classification"]["needs_human_review"]:
        return "request_human_approval"
    return END


def request_human_approval(state: State) -> dict:
    """暂停工作流，等待人工批准或拒绝，并保存审批审计记录。"""

    approval_value = interrupt(
        {
            "type": "human_approval_required",
            "ticket_id": state["ticket"]["ticket_id"],
            "risk_level": state["security"]["risk_level"],
            "reasons": state["security"]["reasons"],
            "detected_operations": state["security"]["detected_operations"],
            "allowed_decisions": ["approve", "reject"],
            "required_fields": ["decision", "reviewer", "comment"],
        }
    )
    approval = HumanApprovalResponse.model_validate(approval_value)
    tools = get_ticket_tools()
    result = tools.record_approval(
        tools.RecordApprovalRequest(
            ticket_id=state["ticket"]["ticket_id"],
            reviewer=approval.reviewer,
            decision=approval.decision,
            comment=approval.comment,
        )
    )
    return {"approval": result}


workflow = StateGraph(State, input=StateInput)
workflow.add_node("classify_ticket", classify_ticket)
workflow.add_node("assess_security", assess_security)
workflow.add_node("retrieve_knowledge", retrieve_knowledge)
workflow.add_node("create_ticket", create_ticket_from_classification)
workflow.add_node("request_human_approval", request_human_approval)
workflow.add_edge(START, "classify_ticket")
workflow.add_edge("classify_ticket", "assess_security")
workflow.add_edge("assess_security", "retrieve_knowledge")
workflow.add_edge("retrieve_knowledge", "create_ticket")
workflow.add_conditional_edges(
    "create_ticket",
    route_after_ticket_creation,
    {
        "request_human_approval": "request_human_approval",
        END: END,
    },
)
workflow.add_edge("request_human_approval", END)


def build_graph(checkpointer=None):
    """编译工作流；FastAPI 会传入 PostgreSQL checkpointer。"""

    return workflow.compile(checkpointer=checkpointer)


# LangGraph Studio 仍可直接加载这个无持久化实例；FastAPI 使用 build_graph。
graph = build_graph()
