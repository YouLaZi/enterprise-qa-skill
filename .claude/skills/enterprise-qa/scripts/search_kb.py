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
        "扣款", "旷工", "请假", "假期", "上班", "下班",
    ],
    "promotion_rules.md": [
        "晋升", "升职", "P4", "P5", "P6", "P7", "P8", "P9", "P10",
        "职级", "破格", "评定", "评级", "考核", "提名", "答辩",
        "升级", "晋级", "升等", "条件",
    ],
    "finance_rules.md": [
        "报销", "差旅", "招待", "发票", "机票", "酒店", "餐补",
        "财务", "费用", "审批", "打款", "预算",
        "报账", "出差", "花销", "花费", "补贴", "差费",
    ],
    "tech_docs.md": [
        "技术", "技术栈", "框架", "代码规范", "review", "测试覆盖",
        "开发流程", "构建", "前端", "后端", "Python", "Go", "React", "Vue",
        "编程", "开发", "架构",
    ],
    "faq.md": [
        "试用期", "五险一金", "工资", "远程", "停车位", "体检", "期权",
        "培训", "入职", "常见问题", "宵夜", "打车",
        "社保", "公积金", "福利", "补贴",
    ],
}

# Synonym expansion: user term -> canonical terms for search
SYNONYMS = {
    # Time off
    "换假": ["调休"],
    "补休": ["调休"],
    "休息": ["调休", "请假", "休假"],
    "休假": ["年假", "请假", "调休"],
    "放假": ["年假", "请假", "假期"],
    "假期": ["年假", "请假", "病假", "事假"],
    # Finance
    "出差": ["差旅"],
    "报账": ["报销"],
    "花销": ["报销", "费用"],
    "花费": ["报销", "费用"],
    "补贴": ["餐补", "报销"],
    "差费": ["差旅", "报销"],
    # Career
    "升级": ["晋升", "职级"],
    "晋级": ["晋升"],
    "加薪": ["晋升", "工资"],
    "涨薪": ["晋升", "工资"],
    # Work
    "加班到很晚": ["加班", "调休"],
    "晚到": ["迟到"],
    "缺席": ["旷工", "请假"],
    # HR
    "社保": ["五险一金"],
    "公积金": ["五险一金"],
    "入职多久": ["试用期"],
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


def _tokenize_chinese(query: str) -> list[str]:
    """Tokenize Chinese text using known keywords as a dictionary.

    Greedy longest-match: scan the query and extract any known keyword
    from TOPIC_MAP and SYNONYMS, plus whitespace-split tokens.
    """
    all_keywords: set[str] = set()
    for keywords in TOPIC_MAP.values():
        all_keywords.update(keywords)
    for syns in SYNONYMS.values():
        all_keywords.update(syns)

    # Sort by length descending for greedy longest-match
    sorted_kw = sorted(all_keywords, key=len, reverse=True)

    found: list[str] = []
    remaining = query
    while remaining:
        matched = False
        for kw in sorted_kw:
            if remaining.startswith(kw):
                found.append(kw)
                remaining = remaining[len(kw):]
                matched = True
                break
        if not matched:
            remaining = remaining[1:]  # skip one character

    return found


def search(query: str, top_k: int = 3, doc_filter: str = None) -> dict:
    """Search the knowledge base for relevant sections.

    Args:
        query: Search query in natural language.
        top_k: Maximum number of results to return.
        doc_filter: Optional specific document filename to search.

    Returns:
        {"results": [{"file", "section", "content", "score"}]}
    """
    kb_root = Path(KB_PATH)
    if not kb_root.exists():
        return {"results": [], "error": f"知识库目录不存在：{KB_PATH}"}

    # Split on punctuation/whitespace first
    raw_tokens = [t.strip() for t in re.split(r"[\s,，、？?。.！!]+", query) if t.strip()]
    if not raw_tokens:
        return {"results": []}

    # For each raw token, extract known keywords via dictionary-based segmentation
    tokens: list[str] = []
    for t in raw_tokens:
        extracted = _tokenize_chinese(t)
        if extracted:
            tokens.extend(extracted)
        else:
            tokens.append(t)

    # Expand synonyms: each token may produce additional canonical terms
    expanded: list[str] = []
    for t in tokens:
        expanded.append(t)
        if t in SYNONYMS:
            expanded.extend(SYNONYMS[t])

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_tokens: list[str] = []
    for t in expanded:
        if t not in seen:
            seen.add(t)
            unique_tokens.append(t)
    tokens = unique_tokens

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
