"""验证循环的停止、重试和预算规则；不调用外部模型。"""
import unittest
from unittest.mock import patch

from agent import Coverage, run_agent


class AgentTests(unittest.TestCase):
    def test_missing_stops_on_repeated_material(self):
        missing = [Coverage("依据是什么？", "missing", (), "没有直接证据")]
        with patch("agent.paper_search", return_value=[]), patch("agent.plan", return_value=["依据是什么？"]), \
             patch("agent.check_coverage", side_effect=[(missing, "other terms"), (missing, "more terms")]):
            state = run_agent("问题", [])
        self.assertEqual(len(state.queries), 2)
        self.assertEqual(state.reason, "重复命中，未增加覆盖")
        self.assertEqual(state.claims, [])
        self.assertEqual(state.coverage, missing)

    def test_retry_uses_budget_and_reserves_answer(self):
        with patch("agent.paper_search", side_effect=TimeoutError) as search:
            state = run_agent("问题", [], max_steps=3)
        self.assertEqual(search.call_count, 2)
        self.assertEqual(state.steps, 3)
        self.assertTrue(state.errors)
        self.assertIn("paper_search 失败", state.reason)

    def test_budget_stops_before_another_call(self):
        with patch("agent.paper_search", return_value=[]), patch("agent.plan") as plan:
            state = run_agent("问题", [], max_steps=2)
        plan.assert_not_called()
        self.assertEqual(state.steps, 2)
        self.assertEqual(state.reason, "达到工具步数上限")

    def test_unknown_evidence_id_rejected(self):
        from agent import SessionState, check_coverage
        data = {"points": [{"status": "covered", "ids": [1], "gap": ""}], "query": ""}
        with patch("agent.structured", return_value=data), self.assertRaises(ValueError):
            check_coverage(SessionState("问题", points=["问题"]), "中文")
