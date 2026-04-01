#!/usr/bin/env python3
"""
Enterprise Q&A Knowledge Base Search - Search markdown knowledge base by keywords.
Usage: python search_kb.py --query "年假 计算" [--top-k 3] [--doc hr_policies.md]
Output: JSON {"results": [{"file", "section", "content", "score"}]}
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

KB_PATH = os.environ.get(
    "ENTERPRISE_QA_KB_PATH",
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "knowledge")
)

# Topic keywords -> document file mapping
TOPIC_MAP = {
    "hr_policies.md": [
        "考勤", "迟到", "请假", "年假", "病假", "事假", "加班", "调休",
        "工作时间", "打卡", "婚假", "产假", "陪产假", "丧假", "弹性",
    ],
    "promotion_rules.md": [
        "晋升", "升职", "P4", "P5", "P6", "P7", "P8", "P9", "P10",
        "职级", "破格", "评定", "评级", "考核", "提名", "答辩",
    ],
    "finance_rules.md": [
        "报销", "差旅", "招待", "发票", "机票", "酒店", "餐补",
        "财务", "费用", "审批", "打款", "预算",
    ],
    "tech_docs.md": [
        "技术", "技术栈", "框架", "代码规范", "review", "测试覆盖",
        "开发流程", "构建", "前端", "后端", "Python", "Go", "React", "Vue",
    ],
    "faq.md": [
        "试用期", "五险一金", "工资", "远程", "停车位", "体检", "期权",
        "培训", "入职", "常见问题", "宵夜", "打车",
    ],
}

# Meeting notes are handled separately
MEETING_DIR = "meeting_notes"


def _extract_sections(content: str) -> list:
    """Split markdown content into sections by ## and ### headers.

    Returns list of (section_title, section_content) tuples.
    """
    sections = []
    current_title = "header"  # Content before first header
    current_lines = []

    for line in content.split("\n"):
        header_match = re.match(r"^(#{1,4})\s+(.+)$", line)
        if header_match:
            # Save previous section
            if current_lines:
                sections.append((current_title, "\n".join(current_lines).strip()))
            current_title = header_match.group(2).strip()
            current_lines = [line]
        else:
            current_lines.append(line)

    # Save last section
    if current_lines:
        sections.append((current_title, "\n".join(current_lines).strip()))

    return sections


def _score_section(section_title: str, section_content: str, tokens: list) -> float:
    """Score a section based on keyword matches.

    Title matches get 3x weight, content matches get 1x weight.
    """
    score = 0.0
    title_lower = section_title.lower()
    content_lower = section_content.lower()

    for token in tokens:
        token_lower = token.lower()
        # Title matches (3x weight)
        title_count = title_lower.count(token_lower)
        score += title_count * 3.0
        # Content matches
        content_count = content_lower.count(token_lower)
        score += content_count * 1.0

    return score


def search(query: str, top_k: int = 3, doc_filter: str = None) -> dict:
    """Search the knowledge base for relevant sections.

    Args:
        query: Space-separated keywords.
        top_k: Maximum number of results to return.
        doc_filter: Optional specific document filename to search.

    Returns:
        {"results": [{"file", "section", "content", "score"}]}
    """
    kb_root = Path(KB_PATH)
    if not kb_root.exists():
        return {"results": [], "error": f"知识库目录不存在：{KB_PATH}"}

    tokens = [t.strip() for t in re.split(r"[\s,，、]+", query) if t.strip()]
    if not tokens:
        return {"results": []}

    # Determine which docs to search
    candidate_docs = []

    if doc_filter:
        candidate_docs = [doc_filter]
    else:
        # Score each doc by topic map relevance
        doc_scores = {}
        for doc_file, keywords in TOPIC_MAP.items():
            score = sum(3.0 for kw in keywords for t in tokens if kw in t or t in kw)
            if score > 0:
                doc_scores[doc_file] = score

        # Also include meeting notes if query contains time/event keywords
        time_keywords = ["会议", "大会", "最近", "全员", "同步", "分享", "决议", "三月", "3月"]
        if any(tk in query for tk in time_keywords):
            # Add meeting note files
            meeting_dir = kb_root / MEETING_DIR
            if meeting_dir.exists():
                for f in meeting_dir.glob("*.md"):
                    doc_scores[f"{MEETING_DIR}/{f.name}"] = 2.0

        # If no specific doc matched, search all docs
        if not doc_scores:
            doc_scores = {f: 0 for f in TOPIC_MAP.keys()}
            meeting_dir = kb_root / MEETING_DIR
            if meeting_dir.exists():
                for f in meeting_dir.glob("*.md"):
                    doc_scores[f"{MEETING_DIR}/{f.name}"] = 0

        # Sort by score and take top candidates
        candidate_docs = sorted(doc_scores.keys(), key=lambda x: doc_scores[x], reverse=True)

    all_results = []

    for doc_file in candidate_docs:
        doc_path = kb_root / doc_file
        if not doc_path.exists():
            continue

        # Security: only read .md files, no path traversal
        if not doc_file.endswith(".md"):
            continue
        if ".." in doc_file or doc_file.startswith("/"):
            continue

        try:
            content = doc_path.read_text(encoding="utf-8")
        except Exception:
            continue

        sections = _extract_sections(content)
        for section_title, section_content in sections:
            score = _score_section(section_title, section_content, tokens)
            if score > 0:
                # Truncate long sections for output
                display_content = section_content[:800]
                if len(section_content) > 800:
                    display_content += "\n...(已截断)"

                all_results.append({
                    "file": doc_file,
                    "section": section_title,
                    "content": display_content,
                    "score": round(score, 2),
                })

    # Sort by score descending, take top_k
    all_results.sort(key=lambda x: x["score"], reverse=True)
    results = all_results[:top_k]

    return {"results": results, "total_matched": len(all_results)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Search knowledge base")
    parser.add_argument("--query", required=True, help="Search keywords")
    parser.add_argument("--top-k", type=int, default=3, help="Max results")
    parser.add_argument("--doc", default=None, help="Specific document to search")
    args = parser.parse_args()

    result = search(args.query, top_k=args.top_k, doc_filter=args.doc)
    print(json.dumps(result, ensure_ascii=False))
