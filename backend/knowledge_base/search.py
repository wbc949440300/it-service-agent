"""为 IT 工单检索本地 SOP/FAQ，并返回可追溯引用。"""

import json
import math
from pathlib import Path

from pydantic import BaseModel, Field

from agents.it_ticket_agent.schemas import TicketCategory
from knowledge_base.ingest import INDEX_PATH, build_index, tokenize


class KnowledgeSearchRequest(BaseModel):
    """检索知识库时需要的参数。"""

    query: str = Field(min_length=1, description="工单标题和问题描述")
    category: TicketCategory | None = Field(
        default=None,
        description="阶段二得到的工单分类，用于提高同类文档的得分",
    )
    top_k: int = Field(default=3, ge=1, le=5)


def _load_index(index_path: Path) -> dict:
    if not index_path.exists():
        build_index(index_path=index_path)
    return json.loads(index_path.read_text(encoding="utf-8"))


def _bm25_score(query_tokens: list[str], chunk: dict, index: dict) -> float:
    """使用 BM25 计算查询和知识库章节的相关度。"""

    score = 0.0
    chunk_length = max(chunk["length"], 1)
    average_length = max(index["average_chunk_length"], 1.0)
    chunk_count = max(index["chunk_count"], 1)
    k1 = 1.5
    b = 0.75

    for token in set(query_tokens):
        term_frequency = chunk["token_counts"].get(token, 0)
        if term_frequency == 0:
            continue
        document_frequency = index["document_frequency"].get(token, 0)
        inverse_document_frequency = math.log(
            1 + (chunk_count - document_frequency + 0.5) / (document_frequency + 0.5)
        )
        denominator = term_frequency + k1 * (
            1 - b + b * chunk_length / average_length
        )
        score += inverse_document_frequency * (
            term_frequency * (k1 + 1) / denominator
        )
    return score

#类似于总结
def _quote(content: str, maximum_length: int = 240) -> str:
    compact_content = " ".join(content.split())
    if len(compact_content) <= maximum_length:
        return compact_content
    return f"{compact_content[:maximum_length].rstrip()}..."


def search_knowledge_base(
    request: KnowledgeSearchRequest,
    index_path: Path = INDEX_PATH,
) -> dict:
    """检索知识库；没有可靠证据时明确要求转人工处理。"""

    try:
        index = _load_index(index_path)
        query_tokens = tokenize(request.query)
        scored_chunks = []

        for chunk in index["chunks"]:
            score = _bm25_score(query_tokens, chunk, index)
            if request.category and chunk["category"] == request.category:
                score += 1.5
            if score > 0:
                scored_chunks.append((score, chunk))

        scored_chunks.sort(key=lambda item: item[0], reverse=True)
        # 分类加分本身不能算证据，因此至少还需要一定的文本匹配得分。
        reliable_chunks = [
            (score, chunk)
            for score, chunk in scored_chunks
            if score >= 2.5
        ][: request.top_k]

        if not reliable_chunks:
            return {
                "ok": True,
                "found": False,
                "needs_human_review": True,
                "recommendation": (
                    "知识库中没有找到足够可靠的处理依据，请转交人工支持人员，"
                    "不要让 Agent 猜测解决步骤。"
                ),
                "citations": [],
            }

        citations = [
            {
                "source": chunk["source"],
                "title": chunk["title"],
                "section": chunk["section"],
                "quote": _quote(chunk["content"]),
                "score": round(score, 3),
            }
            for score, chunk in reliable_chunks
        ]
        first_citation = citations[0]
        recommendation = (
            f"根据《{first_citation['title']}》的“{first_citation['section']}”章节，"
            f"建议先执行文档中的安全排查步骤；涉及权限、凭据或生产环境修改时必须转人工审批。"
        )
        return {
            "ok": True,
            "found": True,
            "needs_human_review": False,
            "recommendation": recommendation,
            "citations": citations,
        }
    except (OSError, ValueError, json.JSONDecodeError) as error:
        return {
            "ok": False,
            "found": False,
            "needs_human_review": True,
            "recommendation": "知识库暂时不可用，请转人工处理。",
            "citations": [],
            "error": f"知识库检索失败: {error}",
        }
