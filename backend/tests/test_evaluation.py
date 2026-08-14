"""阶段七：评测集和指标统计测试。"""

import unittest

from evaluation.metrics import calculate_metrics
from evaluation.run_evaluation import DEFAULT_DATASET, load_dataset


class EvaluationTests(unittest.TestCase):
    def test_dataset_contains_50_to_100_unique_cases(self) -> None:
        cases = load_dataset(DEFAULT_DATASET)

        self.assertGreaterEqual(len(cases), 50)
        self.assertLessEqual(len(cases), 100)
        self.assertEqual(len({case.id for case in cases}), len(cases))

    def test_metrics_calculate_accuracy_latency_and_cost(self) -> None:
        records = [
            {
                "expected_category": "network",
                "predicted_category": "network",
                "expected_priority": "P2",
                "predicted_priority": "P2",
                "expected_source": "vpn-connection.md",
                "citation_sources": ["vpn-connection.md"],
                "expected_refusal": False,
                "actual_refusal": False,
                "latency_ms": 100.0,
                "estimated_input_tokens": 20,
                "estimated_output_tokens": 10,
                "estimated_cost_usd": 0.001,
            },
            {
                "expected_category": "other",
                "predicted_category": "software",
                "expected_priority": "P3",
                "predicted_priority": "P4",
                "expected_source": None,
                "citation_sources": [],
                "expected_refusal": True,
                "actual_refusal": True,
                "latency_ms": 300.0,
                "estimated_input_tokens": 30,
                "estimated_output_tokens": 15,
                "estimated_cost_usd": 0.002,
            },
        ]

        metrics = calculate_metrics(records)

        self.assertEqual(metrics["classification_accuracy"], 0.5)
        self.assertEqual(metrics["priority_accuracy"], 0.5)
        self.assertEqual(metrics["citation_accuracy"], 1.0)
        self.assertEqual(metrics["expected_refusal_recall"], 1.0)
        self.assertEqual(metrics["average_latency_ms"], 200.0)
        self.assertEqual(metrics["estimated_cost_usd"], 0.003)


if __name__ == "__main__":
    unittest.main()
