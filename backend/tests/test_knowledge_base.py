"""阶段 4：本地知识库索引和检索测试。"""

import tempfile
import unittest
from pathlib import Path

from knowledge_base.ingest import DOCUMENTS_PATH, build_index
from knowledge_base.search import KnowledgeSearchRequest, search_knowledge_base


class KnowledgeBaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.index_path = Path(cls.temp_directory.name) / "test_index.json"
        cls.index = build_index(DOCUMENTS_PATH, cls.index_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp_directory.cleanup()

    def _search(self, query: str, category: str) -> dict:
        return search_knowledge_base(
            KnowledgeSearchRequest(query=query, category=category),
            self.index_path,
        )

    def test_index_contains_at_least_ten_documents(self) -> None:
        self.assertGreaterEqual(self.index["document_count"], 10)

    def test_vpn_issue_returns_source_and_quote(self) -> None:
        result = self._search(
            "VPN 无法连接，客户端提示 VPN-1006，同事也遇到相同问题",
            "network",
        )

        self.assertTrue(result["found"])
        self.assertIn("vpn", result["citations"][0]["source"])
        self.assertTrue(result["citations"][0]["section"])
        self.assertTrue(result["citations"][0]["quote"])

    def test_account_lockout_returns_account_document(self) -> None:
        result = self._search(
            "连续输入错误密码后公司账号被锁定，无法登录邮箱",
            "account_access",
        )

        self.assertTrue(result["found"])
        self.assertEqual(result["citations"][0]["title"], "账号锁定处理 FAQ")

    def test_software_installation_returns_installation_document(self) -> None:
        result = self._search(
            "需要安装批准的软件，但是软件中心没有显示该应用",
            "software",
        )

        self.assertTrue(result["found"])
        self.assertIn("软件安装", result["citations"][0]["title"])

    def test_unknown_issue_requires_human_review(self) -> None:
        result = self._search(
            "火星殖民舱氧循环晶格发生相位漂移",
            "other",
        )

        self.assertFalse(result["found"])
        self.assertTrue(result["needs_human_review"])
        self.assertEqual(result["citations"], [])


if __name__ == "__main__":
    unittest.main()
