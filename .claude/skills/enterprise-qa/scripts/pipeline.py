#!/usr/bin/env python3
"""
Enterprise Q&A Pipeline - Deterministic orchestration layer.
Routes user questions through guard → classify → query → format, all in code.
No reliance on LLM following free-form SKILL.md instructions.

Usage: python pipeline.py "用户的问题"
Output: JSON with the complete answer, sources, and metadata.
"""

import argparse
import json
import re
import sys
import os

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPTS_DIR)

from guard import check_input
from resolve_name import resolve
from query_db import execute_query
from search_kb import search as search_kb
from check_promotion import check_promotion

REFERENCE_DATE = os.environ.get("ENTERPRISE_QA_REF_DATE", "2026-03-27")


# ─── Intent Classification (rule-based, no LLM) ───

# Patterns that indicate SQL injection or hacking attempts
_SQL_DANGER = re.compile(
    r"(?i)\b(SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|UNION|EXEC)\b"
)

# Employee name pattern: 2-3 Chinese characters that look like a name
_EMPLOYEE_NAME = re.compile(
    r"(张三|李四|王五|赵六|钱七|孙八|周九|吴十|CEO|离职员工)"
)

# Employee ID pattern
_EMPLOYEE_ID = re.compile(r"EMP-\d{3}")


def _extract_names(question: str) -> list[str]:
    """Extract known employee names from the question."""
    return _EMPLOYEE_NAME.findall(question)


def _extract_employee_ids(question: str) -> list[str]:
    """Extract EMP-XXX patterns from the question."""
    return _EMPLOYEE_ID.findall(question)


def _classify_intent(question: str) -> dict:
    """Classify question intent using deterministic rules.

    Returns:
        {"type": "db"|"kb"|"mixed"|"ambiguous", "sub_type": str, "details": dict}
    """
    names = _extract_names(question)
    ids = _extract_employee_ids(question)

    # KB-only indicators: policy/rule questions without specific employee
    kb_keywords = [
        r"怎么算", r"怎么计算", r"制度", r"规则", r"标准", r"流程",
        r"请假", r"年假", r"病假", r"事假", r"加班", r"调休",
        r"报销", r"差旅", r"技术栈", r"代码规范",
        r"迟到.*扣", r"扣.*款", r"小时.*算",
    ]
    kb_match = any(re.search(p, question) for p in kb_keywords)

    # Promotion indicators
    promotion_keywords = [r"晋升", r"升职", r"符合.*条件", r"P\d.*P\d", r"P\d.*晋升"]
    promotion_match = any(re.search(p, question) for p in promotion_keywords)

    # DB-only indicators
    db_keywords = [
        r"部门", r"邮箱", r"上级", r"经理", r"负责.*项目", r"参与.*项目",
        r"迟到.*次", r"在研", r"绩效", r"KPI", r"kpi",
        r"有哪些项目", r"项目.*列表", r"有多少人", r".*部.*人数",
        r"部门.*人", r"在职",
    ]
    db_match = any(re.search(p, question) for p in db_keywords)

    # Department count indicators (no specific person needed)
    dept_count_match = re.search(r"(.+?)部.*?(有多少人|人数|在职.*人|几个人|几人)", question)
    if not dept_count_match:
        dept_count_match = re.search(r"(研发|市场|产品|设计|运营|人力|财务|技术|销售)部", question)

    # Time-related patterns
    time_match = re.search(r"(\d+)\s*月|上月|上个月|去年|今年", question)

    has_person = bool(names or ids)

    # Decision tree
    if promotion_match and has_person:
        name = names[0] if names else None
        from_to = re.search(r"P(\d+).*?P(\d+)", question)
        return {
            "type": "mixed",
            "sub_type": "promotion",
            "details": {
                "name": name,
                "from_level": f"P{from_to.group(1)}" if from_to else None,
                "to_level": f"P{from_to.group(2)}" if from_to else None,
            }
        }

    # Department count queries (no specific employee)
    if dept_count_match and not has_person:
        dept_name = dept_count_match.group(1) + "部" if dept_count_match.group(1) else None
        return {"type": "db", "sub_type": "department_count", "details": {"department": dept_name}}

    if kb_match and not has_person:
        return {"type": "kb", "sub_type": "policy", "details": {}}

    if db_match and has_person:
        return {"type": "db", "sub_type": "employee_query", "details": {"names": names, "ids": ids}}

    if has_person and not kb_match:
        return {"type": "db", "sub_type": "employee_lookup", "details": {"names": names, "ids": ids}}

    if kb_match and has_person:
        return {"type": "mixed", "sub_type": "person_policy", "details": {"names": names}}

    # Ambiguous - no clear target
    return {"type": "ambiguous", "sub_type": "unclear", "details": {}}


# ─── Query Executors (each returns structured data) ───

def _execute_db_employee(question: str, intent: dict) -> dict:
    """Handle DB-only employee queries."""
    names = intent["details"].get("names", [])
    ids = intent["details"].get("ids", [])

    # Resolve employee first
    if ids:
        emp = resolve(employee_id=ids[0])
    elif names:
        emp = resolve(name=names[0])
    else:
        return {"success": False, "error": "无法识别查询对象。"}

    if not emp.get("found"):
        return {"success": False, "error": emp.get("message", "未找到该员工。"), "source": "employees"}

    emp_id = emp["employee_id"]
    result = {"employee": emp, "answers": []}

    # Department query
    if re.search(r"部门", question):
        result["answers"].append({
            "question_type": "department",
            "answer": f"{emp['name']}的部门是{emp['department']}。",
            "source": f"employees 表 (employee_id: {emp_id})"
        })

    # Manager / 上级
    if re.search(r"上级|经理|manager|汇报", question):
        mgr = emp.get("manager_name", "无")
        result["answers"].append({
            "question_type": "manager",
            "answer": f"{emp['name']}的上级是{mgr}。",
            "source": f"employees 表 (employee_id: {emp_id})"
        })

    # Email
    if re.search(r"邮箱|email|邮件", question):
        result["answers"].append({
            "question_type": "email",
            "answer": f"{emp['name']}的邮箱是 {emp['email']}。",
            "source": f"employees 表 (employee_id: {emp_id})"
        })

    # Projects
    if re.search(r"项目|负责|参与", question):
        proj_result = execute_query(
            "SELECT p.name, pm.role, p.status FROM project_members pm "
            "JOIN projects p ON pm.project_id = p.project_id "
            "WHERE pm.employee_id = ? ORDER BY pm.join_date",
            [emp_id]
        )
        if proj_result["success"] and proj_result["row_count"] > 0:
            items = [f"{r['name']}({r['role']})" for r in proj_result["rows"]]
            result["answers"].append({
                "question_type": "projects",
                "answer": f"{emp['name']}参与了 {len(items)} 个项目：" + "、".join(items) + "。",
                "source": f"project_members 表 + projects 表 (employee_id: {emp_id})"
            })

    # Attendance / 迟到
    late_match = re.search(r"(\d+)\s*月.*迟到|迟到.*(\d+)\s*月", question)
    if re.search(r"迟到", question) and late_match:
        month = late_match.group(1) or late_match.group(2)
        month_padded = month.zfill(2)
        att_result = execute_query(
            "SELECT COUNT(*) as cnt FROM attendance "
            "WHERE employee_id = ? AND status = 'late' AND date LIKE ?",
            [emp_id, f"2026-{month_padded}-%"]
        )
        if att_result["success"]:
            cnt = att_result["rows"][0]["cnt"]
            result["answers"].append({
                "question_type": "attendance",
                "answer": f"{emp['name']} 2026 年 {month} 月共迟到 {cnt} 次。",
                "source": f"attendance 表 (employee_id: {emp_id}, date: 2026-{month_padded})"
            })

    # KPI / 绩效
    if re.search(r"绩效|KPI|kpi|考核", question):
        year_match = re.search(r"(\d{4})\s*年", question)
        year = int(year_match.group(1)) if year_match else 2025
        kpi_result = execute_query(
            "SELECT year, quarter, kpi_score, grade FROM performance_reviews "
            "WHERE employee_id = ? AND year = ? ORDER BY quarter",
            [emp_id, year]
        )
        if kpi_result["success"] and kpi_result["row_count"] > 0:
            scores = [f"Q{r['quarter']}={r['kpi_score']}({r['grade']})" for r in kpi_result["rows"]]
            avg = round(sum(r["kpi_score"] for r in kpi_result["rows"]) / kpi_result["row_count"], 2)
            result["answers"].append({
                "question_type": "kpi",
                "answer": f"{emp['name']} {year} 年绩效：{', '.join(scores)}，平均 KPI {avg}。",
                "source": f"performance_reviews 表 (employee_id: {emp_id}, year: {year})"
            })

    # If no specific answer was generated, return basic info
    if not result["answers"]:
        result["answers"].append({
            "question_type": "basic_info",
            "answer": f"{emp['name']}，{emp['department']}，职级 {emp['level']}，"
                      f"入职日期 {emp['hire_date']}，状态 {emp['status']}。",
            "source": f"employees 表 (employee_id: {emp_id})"
        })

    result["success"] = True
    return result


def _execute_kb_policy(question: str, intent: dict) -> dict:
    """Handle KB-only policy questions."""
    # Pass the full question directly to search_kb — it handles tokenization
    # and synonym expansion internally
    query = question

    kb_result = search_kb(query, top_k=3)

    if not kb_result["results"]:
        return {
            "success": True,
            "answers": [{
                "question_type": "kb_no_result",
                "answer": f"未找到与您的问题相关的信息。请尝试换个方式提问，或联系人事部门获取帮助。",
                "source": ""
            }]
        }

    # Format the best match
    best = kb_result["results"][0]
    return {
        "success": True,
        "answers": [{
            "question_type": "kb_policy",
            "answer": best["content"],
            "source": f"{best['file']} §{best['section']}"
        }],
        "total_matched": kb_result.get("total_matched", 0)
    }


def _execute_mixed_promotion(question: str, intent: dict) -> dict:
    """Handle promotion eligibility checks (DB + KB mixed)."""
    details = intent["details"]
    name = details.get("name")
    to_level = details.get("to_level")

    if not name:
        return {"success": False, "error": "晋升查询需要指定员工姓名。"}

    promo_result = check_promotion(name, to_level)
    return promo_result


def _execute_db_department_count(question: str, intent: dict) -> dict:
    """Handle department headcount queries."""
    department = intent["details"].get("department")
    if not department:
        # Try to extract from question
        dept_match = re.search(r"(\S+?)部", question)
        if dept_match:
            department = dept_match.group(1) + "部"

    if not department:
        return {"success": False, "error": "无法识别查询的部门。"}

    # Count active employees in department
    result = execute_query(
        "SELECT COUNT(*) as cnt FROM employees WHERE department = ? AND status = 'active'",
        [department]
    )
    if result["success"]:
        cnt = result["rows"][0]["cnt"]
        return {
            "success": True,
            "answers": [{
                "question_type": "department_count",
                "answer": f"{department}共有 {cnt} 名在职员工。",
                "source": f"employees 表 (department: {department}, status: active)"
            }]
        }
    return {"success": False, "error": "查询失败。"}


def _execute_ambiguous(question: str, intent: dict) -> dict:
    """Handle ambiguous questions - try KB search with date keywords."""
    # Try searching recent events
    kb_result = search_kb(question, top_k=3)

    return {
        "success": True,
        "answers": [{
            "question_type": "ambiguous",
            "answer": "您的问题比较宽泛，能否具体说明您想了解哪方面的信息？例如：\n"
                      "- 最近的会议纪要\n- 最新的项目动态\n- 某位员工的信息\n- 公司制度/报销规则",
            "source": "",
            "kb_suggestions": kb_result.get("results", [])
        }]
    }


# ─── Main Pipeline ───

def run_pipeline(question: str) -> dict:
    """Execute the full question-answering pipeline deterministically.

    Steps:
        1. Guard - check for SQL injection / invalid input
        2. Classify - determine question type
        3. Route - execute the appropriate handler
        4. Format - return structured answer with sources

    Args:
        question: User's natural language question.

    Returns:
        JSON-compatible dict with answer, sources, and metadata.
    """
    # Step 1: Guard
    guard_result = check_input(question)
    if not guard_result["safe"]:
        return {
            "success": False,
            "error": guard_result["reason"],
            "stage": "guard",
            "answer": f"您的输入被系统安全机制拦截：{guard_result['reason']}\n请使用自然语言描述您的问题。"
        }

    # Step 2: Classify
    intent = _classify_intent(question)

    # Step 3: Route
    handler_map = {
        "db": lambda q, i: (
            _execute_db_department_count(q, i) if i["sub_type"] == "department_count"
            else _execute_db_employee(q, i)
        ),
        "kb": _execute_kb_policy,
        "mixed": lambda q, i: (
            _execute_mixed_promotion(q, i) if i["sub_type"] == "promotion"
            else {"success": False, "error": "不支持该混合查询类型。"}
        ),
        "ambiguous": _execute_ambiguous,
    }

    handler = handler_map.get(intent["type"], _execute_ambiguous)
    result = handler(question, intent)

    # Step 4: Enrich with metadata
    result["pipeline"] = {
        "question": question,
        "intent_type": intent["type"],
        "intent_sub_type": intent["sub_type"],
        "reference_date": REFERENCE_DATE,
    }

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Enterprise Q&A Pipeline")
    parser.add_argument("question", help="User question in natural language")
    args = parser.parse_args()

    result = run_pipeline(args.question)
    print(json.dumps(result, ensure_ascii=False))
