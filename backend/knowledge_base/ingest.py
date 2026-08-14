"""把 Markdown 格式的 IT SOP/FAQ 构建为本地检索索引。"""

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


KNOWLEDGE_BASE_PATH = Path(__file__).resolve().parent
DOCUMENTS_PATH = KNOWLEDGE_BASE_PATH / "documents"
INDEX_PATH = KNOWLEDGE_BASE_PATH / "index.json"

# 这些词在大量 IT 文档中都会出现，区分问题的能力较弱。
STOP_WORDS = {
    "问题",
    "用户",
    "公司",
    "进行",
    "需要",
    "处理",
    "确认",
    "如果",
    "可以",
    "系统",
    "错误",
    "提示",
    "相关",
}


def tokenize(text: str) -> list[str]:
    """同时提取英文单词和中文二元词，便于处理中英文混合的 IT 工单。"""

    normalized = text.lower()
    tokens = re.findall(r"[a-z0-9][a-z0-9._-]*", normalized)

    for chinese_text in re.findall(r"[\u4e00-\u9fff]+", normalized):
        if len(chinese_text) == 1:
            tokens.append(chinese_text)
            continue
        tokens.extend(
            chinese_text[index : index + 2]
            for index in range(len(chinese_text) - 1)
        )

    return [token for token in tokens if token not in STOP_WORDS]


def _parse_document(path: Path) -> list[dict]:
    """将一篇 Markdown 文档按二级标题拆成多个可引用章节。"""

    lines = path.read_text(encoding="utf-8").splitlines()
    title = path.stem
    category = "other"
    sections: list[dict] = []
    section_name = "概述"
    section_lines: list[str] = []

    for line in lines:
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("- category:"):
            category = line.split(":", 1)[1].strip()
        elif line.startswith("## "):
            if section_lines:
                content = "\n".join(section_lines).strip()
                if content:
                    sections.append({"section": section_name, "content": content})
            section_name = line[3:].strip()
            section_lines = []
        elif not line.startswith("- updated_at:"):
            section_lines.append(line)

    if section_lines:
        content = "\n".join(section_lines).strip()
        if content:
            sections.append({"section": section_name, "content": content})

    chunks = []
    for number, section in enumerate(sections, start=1):
        searchable_text = f"{title}\n{section['section']}\n{section['content']}"
        token_counts = Counter(tokenize(searchable_text))
        chunks.append(
            {
                "chunk_id": f"{path.stem}-{number}",
                "source": f"documents/{path.name}",
                "title": title,
                "section": section["section"],
                "category": category,
                "content": section["content"],
                "token_counts": dict(token_counts),
                "length": sum(token_counts.values()),
            }
        )
    return chunks


def build_index(
    documents_path: Path = DOCUMENTS_PATH,
    index_path: Path = INDEX_PATH,
) -> dict:
    """读取所有 Markdown 文档并生成包含词频统计的 JSON 索引。"""

    markdown_files = sorted(documents_path.glob("*.md"))
    if not markdown_files:
        raise FileNotFoundError(f"知识库目录中没有 Markdown 文档: {documents_path}")

    chunks: list[dict] = []
    for markdown_file in markdown_files:
        chunks.extend(_parse_document(markdown_file))

    document_frequency: Counter[str] = Counter()
    for chunk in chunks:
        document_frequency.update(chunk["token_counts"].keys())

    index = {
        "version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "document_count": len(markdown_files),
        "chunk_count": len(chunks),
        "average_chunk_length": (
            sum(chunk["length"] for chunk in chunks) / len(chunks)
        ),
        "document_frequency": dict(document_frequency),
        "chunks": chunks,
    }

    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(
        json.dumps(index, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return index


def main() -> None:
    parser = argparse.ArgumentParser(description="构建 IT 知识库本地检索索引")
    parser.add_argument("--documents", type=Path, default=DOCUMENTS_PATH)
    parser.add_argument("--output", type=Path, default=INDEX_PATH)
    arguments = parser.parse_args()

    index = build_index(arguments.documents, arguments.output)
    print(
        f"索引构建完成: {index['document_count']} 篇文档, "
        f"{index['chunk_count']} 个章节 -> {arguments.output}"
    )


if __name__ == "__main__":
    main()
