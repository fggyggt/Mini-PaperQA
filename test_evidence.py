"""离线验收，不需要 Gemini 密钥。"""
import json
import unittest
from unittest.mock import patch

from evidence import assess, gather_evidence
from ingestion import Chunk
from search import SearchHit


class EvidenceTests(unittest.TestCase):
    def test_retry_malformed_json_once(self):
        with patch("evidence.generate", side_effect=["{", '{"score": 3, "summary":"", "quote":""}']) as generate:
            row = assess(None, "测试问题", Chunk("doc", 1, "1", "hello"), "中文")
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(row.status, "低于门槛")

    def test_filter_verify_and_deduplicate(self):
        def respond(client, prompt, **kwargs):
            excerpt = json.loads(prompt.split("\n", 1)[1])["excerpt"]
            if excerpt == "broken":
                return '{"score": true}'
            score, quote = {
                "a shared\nquote": (10, "shared quote"),
                "shared quote b": (8, "shared quote"),
                "different": (9, "invented"),
                "unrelated": (2, ""),
            }[excerpt]
            return json.dumps({"score": score, "summary": "事实摘要", "quote": quote})

        texts = ["a shared\nquote", "shared quote b", "different", "unrelated", "broken"]
        hits = [SearchHit(Chunk("sample.txt", 1, str(i), t), 0, None) for i, t in enumerate(texts)]
        with patch("evidence.create_client"), patch("evidence.generate", side_effect=respond):
            rows = gather_evidence("测试问题", hits)
        self.assertEqual([r.score for r in rows], [10, 9, 8, 2, None])
        self.assertEqual([r.status for r in rows[:4]],
                         ["已保留", "引文未通过核对", "同页重复引文", "低于门槛"])
        self.assertEqual([r.evidence.quote for r in rows if r.evidence], ["shared\nquote"])

    def test_empty_pool(self):
        with patch("evidence.create_client") as client:
            self.assertEqual(gather_evidence("测试问题", []), [])
            client.assert_not_called()
