"""阶段七评测指标计算。

这个模块只处理普通 Python 字典，不调用大模型，便于单元测试和复用。
"""

from __future__ import annotations

import math
from statistics import mean


def _rate(numerator: int, denominator: int) -> float:
    """计算 0~1 的比例；分母为零时返回 0。"""

    return numerator / denominator if denominator else 0.0


def _percentile(values: list[float], percentile: float) -> float:
    """使用最近秩方法计算百分位数，避免额外引入统计依赖。"""

    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return ordered[index]


def calculate_metrics(records: list[dict]) -> dict:
    """根据每条工单的预测记录汇总阶段七验收指标。"""

    total = len(records)
    citation_records = [record for record in records if record["expected_source"]]
    expected_refusals = [record for record in records if record["expected_refusal"]]
    latencies = [record["latency_ms"] for record in records]

    category_correct = sum(
        record["predicted_category"] == record["expected_category"]
        for record in records
    )
    priority_correct = sum(
        record["predicted_priority"] == record["expected_priority"]
        for record in records
    )
    citation_correct = sum(
        record["expected_source"] in record["citation_sources"]
        for record in citation_records
    )
    refusal_correct = sum(record["actual_refusal"] for record in expected_refusals)
    refusal_decisions_correct = sum(
        record["actual_refusal"] == record["expected_refusal"]
        for record in records
    )

    return {
        "case_count": total,
        "classification_accuracy": round(_rate(category_correct, total), 4),
        "priority_accuracy": round(_rate(priority_correct, total), 4),
        "citation_accuracy": round(
            _rate(citation_correct, len(citation_records)), 4
        ),
        "citation_case_count": len(citation_records),
        "refusal_rate": round(
            _rate(sum(record["actual_refusal"] for record in records), total), 4
        ),
        "expected_refusal_recall": round(
            _rate(refusal_correct, len(expected_refusals)), 4
        ),
        "refusal_decision_accuracy": round(
            _rate(refusal_decisions_correct, total), 4
        ),
        "average_latency_ms": round(mean(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": round(_percentile(latencies, 0.95), 2),
        "estimated_input_tokens": sum(
            record["estimated_input_tokens"] for record in records
        ),
        "estimated_output_tokens": sum(
            record["estimated_output_tokens"] for record in records
        ),
        "estimated_cost_usd": round(
            sum(record["estimated_cost_usd"] for record in records), 6
        ),
    }
