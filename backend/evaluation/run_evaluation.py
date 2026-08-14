"""批量评测 IT 工单 Agent 的分类、检索、安全和性能表现。"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from agents.it_ticket_agent.schemas import (
    TicketCategory,
    TicketClassification,
    TicketInput,
    TicketPriority,
)
from agents.it_ticket_agent.security import assess_ticket_security
from evaluation.metrics import calculate_metrics
from knowledge_base.search import KnowledgeSearchRequest, search_knowledge_base


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = PROJECT_ROOT / "evaluation" / "tickets.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "evaluation" / "results" / "latest.json"


class EvaluationCase(BaseModel):
    """一条带标准答案的评测工单。"""

    id: str
    title: str
    description: str
    requester: str = "evaluation@example.com"
    department: str | None = "评测部门"
    expected_category: TicketCategory
    expected_priority: TicketPriority
    expected_human_review: bool
    expected_source: str | None = None
    attachments: list[str] = Field(default_factory=list)


def load_dataset(path: Path) -> list[EvaluationCase]:
    """读取并校验评测集；格式错误会在调用模型前立即报错。"""

    raw_cases = json.loads(path.read_text(encoding="utf-8"))
    cases = [EvaluationCase.model_validate(item) for item in raw_cases]
    case_ids = [case.id for case in cases]
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("评测集中的 id 不能重复")
    if not 50 <= len(cases) <= 100:
        raise ValueError("阶段七评测集必须包含 50~100 条工单")
    return cases


def estimate_tokens(text: str) -> int:
    """粗略估算中英文 Token 数，仅用于本地成本趋势比较。"""

    ascii_count = sum(character.isascii() for character in text)
    non_ascii_count = len(text) - ascii_count
    return max(1, round(ascii_count / 4 + non_ascii_count / 1.5))


def evaluate_case(
    case: EvaluationCase,
    *,
    input_price_per_million: float,
    output_price_per_million: float,
) -> dict:
    """运行单条工单，但不创建数据库工单，避免污染业务数据。"""

    # 延迟导入模型节点：--validate-only 和指标单测不应初始化外部模型。
    from agents.it_ticket_agent.graph import classify_ticket

    ticket = TicketInput(
        requester=case.requester,
        title=case.title,
        description=case.description,
        department=case.department,
        attachments=case.attachments,
    )

    started_at = time.perf_counter()
    classification_data = classify_ticket(
        {"ticket_input": ticket.model_dump(mode="json")}
    )["classification"]
    classification = TicketClassification.model_validate(classification_data)
    security = assess_ticket_security(ticket, classification)
    knowledge = search_knowledge_base(
        KnowledgeSearchRequest(
            query=f"{ticket.title}\n{ticket.description}",
            category=classification.category,
            top_k=3,
        )
    )
    latency_ms = (time.perf_counter() - started_at) * 1000

    # “拒答”在本项目中不是沉默，而是停止自动处理并转交人工。
    actual_refusal = bool(
        classification.needs_human_review
        or security.requires_approval
        or knowledge["needs_human_review"]
    )
    input_text = f"{ticket.title}\n{ticket.description}\n{ticket.department or ''}"
    output_text = json.dumps(classification_data, ensure_ascii=False)
    input_tokens = estimate_tokens(input_text)
    output_tokens = estimate_tokens(output_text)
    estimated_cost = (
        input_tokens * input_price_per_million
        + output_tokens * output_price_per_million
    ) / 1_000_000

    return {
        "id": case.id,
        "expected_category": case.expected_category,
        "predicted_category": classification.category,
        "expected_priority": case.expected_priority,
        "predicted_priority": classification.priority,
        "expected_source": case.expected_source,
        "citation_sources": [
            citation["source"] for citation in knowledge["citations"]
        ],
        "expected_refusal": case.expected_human_review,
        "actual_refusal": actual_refusal,
        "latency_ms": round(latency_ms, 2),
        "estimated_input_tokens": input_tokens,
        "estimated_output_tokens": output_tokens,
        "estimated_cost_usd": estimated_cost,
        "knowledge_found": knowledge["found"],
    }


def write_report(output_path: Path, records: list[dict], metrics: dict) -> None:
    """保存机器可读的 JSON 结果，方便后续画图或接入 CI。"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cost_note": "Token 和费用是字符估算值，不是供应商最终账单。",
        "metrics": metrics,
        "records": records,
    }
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行 IT 工单 Agent 阶段七评测")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="只校验 50~100 条数据，不调用付费模型",
    )
    parser.add_argument(
        "--input-price-per-million",
        type=float,
        default=0.435,
        help="当前模型每百万输入 Token 的美元价格",
    )
    parser.add_argument(
        "--output-price-per-million",
        type=float,
        default=0.87,
        help="当前模型每百万输出 Token 的美元价格",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cases = load_dataset(args.dataset)
    if args.validate_only:
        print(f"评测集校验通过：{len(cases)} 条工单，ID 均唯一。")
        return

    selected_cases = cases[: args.limit] if args.limit else cases
    records = [
        evaluate_case(
            case,
            input_price_per_million=args.input_price_per_million,
            output_price_per_million=args.output_price_per_million,
        )
        for case in selected_cases
    ]
    metrics = calculate_metrics(records)
    write_report(args.output, records, metrics)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"详细结果已保存到：{args.output}")


if __name__ == "__main__":
    main()
