#!/usr/bin/env python3
"""
Enterprise Q&A Promotion Checker - Check employee promotion eligibility.
Usage: python check_promotion.py --name "王五" --to-level P6
Output: JSON with structured evaluation of each promotion criterion.
"""

import argparse
import json
import sqlite3
import sys
import os
from datetime import date

DB_PATH = os.environ.get(
    "ENTERPRISE_QA_DB_PATH",
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "enterprise.db")
)

KB_PATH = os.environ.get(
    "ENTERPRISE_QA_KB_PATH",
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "knowledge")
)

# Reference date for the exam
REFERENCE_DATE_STR = os.environ.get("ENTERPRISE_QA_REF_DATE", "2026-03-27")

# Map condition name keywords to check types
_CONDITION_TYPE_MAP = {
    "工作年限": "tenure_or_level_tenure",  # default, overridden by _detect_condition_type
    "绩效要求": "kpi_consecutive_or_avg",
    "项目经验": "project_count",
    "事故记录": "no_incidents",
    "技术贡献": "manual",
    "业务贡献": "manual",
    "影响力": "manual",
    "学习任务": "manual",
}


def _detect_condition_type(name: str, desc: str) -> str:
    """Detect condition check type from name + description patterns."""
    if "年限" in name or "年" in name:
        if "破格" in desc:
            return "level_tenure"
        if "6 个月" in desc or "半年" in desc:
            return "tenure_short"
        if "入职" in desc:
            return "tenure_or_level_tenure"
        if "满" in desc and "年" in desc:
            return "level_tenure"
        return "tenure_or_level_tenure"
    if "绩效" in name or "KPI" in name or "kpi" in name:
        if "连续 4" in desc:
            return "kpi_consecutive_4_or_s_count"
        if "连续 2 季度" in desc or "连续2季度" in desc:
            if "≥B" in desc:
                return "kpi_consecutive_grade"
            return "kpi_consecutive_or_avg"
        if "2 个 S" in desc:
            return "s_count_per_year"
        return "kpi_consecutive_or_avg"
    if "项目" in name:
        if "主导" in desc and "技术负责" in desc:
            return "lead_project_count"
        return "project_count"
    if "事故" in name:
        return "no_incidents"
    return "manual"


def _parse_promotion_rules(md_path: str) -> dict:
    """Parse promotion rules from markdown knowledge base file.

    Reads the ## 晋升条件 section and extracts per-level-pair conditions.
    """
    from pathlib import Path
    import re as _re

    path = Path(md_path)
    if not path.exists():
        return {}

    content = path.read_text(encoding="utf-8")

    rules = {}
    # Match ### P4 → P5 style headers
    section_pattern = _re.compile(r"###\s+(P\d+)\s*→\s*(P\d+)")
    # Match table rows: | 条件 | 要求 | 说明 |
    row_pattern = _re.compile(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|")

    current_key = None
    conditions = []

    for line in content.split("\n"):
        header = section_pattern.match(line.strip())
        if header:
            # Save previous section
            if current_key and conditions:
                rules[current_key] = {
                    "label": f"{current_key[0]} → {current_key[1]}",
                    "conditions": conditions,
                }
            current_key = (header.group(1), header.group(2))
            conditions = []
            continue

        if current_key:
            row = row_pattern.match(line.strip())
            if row:
                name = row.group(1).strip()
                req = row.group(2).strip()
                note = row.group(3).strip()
                # Skip header rows
                if name == "条件" or name.startswith("---"):
                    continue
                cond_type = _detect_condition_type(name, f"{req} {note}")
                conditions.append({
                    "name": name,
                    "desc": f"{req}（{note}）" if note and note != "-" else req,
                    "type": cond_type,
                })

    # Save last section
    if current_key and conditions:
        rules[current_key] = {
            "label": f"{current_key[0]} → {current_key[1]}",
            "conditions": conditions,
        }

    return rules


# Lazy-load rules from markdown on first access
_PROMOTION_RULES_CACHE = None


def _get_promotion_rules() -> dict:
    global _PROMOTION_RULES_CACHE
    if _PROMOTION_RULES_CACHE is None:
        md_path = os.path.join(KB_PATH, "promotion_rules.md")
        _PROMOTION_RULES_CACHE = _parse_promotion_rules(md_path)
    return _PROMOTION_RULES_CACHE


def _get_employee(conn, name: str) -> dict:
    """Look up employee by name."""
    row = conn.execute(
        "SELECT employee_id, name, department, level, hire_date, status "
        "FROM employees WHERE name = ?",
        (name,)
    ).fetchone()
    if not row:
        return None
    return dict(row)


def _get_projects(conn, employee_id: str) -> list:
    """Get all project memberships for an employee."""
    rows = conn.execute(
        "SELECT p.name, p.project_id, pm.role, p.status, p.start_date, p.end_date "
        "FROM project_members pm "
        "JOIN projects p ON pm.project_id = p.project_id "
        "WHERE pm.employee_id = ? "
        "ORDER BY pm.join_date",
        (employee_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def _get_kpi_history(conn, employee_id: str) -> list:
    """Get all performance review records for an employee."""
    rows = conn.execute(
        "SELECT year, quarter, kpi_score, grade "
        "FROM performance_reviews "
        "WHERE employee_id = ? "
        "ORDER BY year, quarter",
        (employee_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def _calc_tenure_years(hire_date_str: str, ref_date: date) -> float:
    """Calculate tenure in years from hire date to reference date."""
    hire = date.fromisoformat(hire_date_str)
    days = (ref_date - hire).days
    return round(days / 365.25, 2)


def _check_condition(cond_type: str, employee: dict, projects: list,
                     kpi_history: list, ref_date: date) -> dict:
    """Evaluate a single promotion condition.

    Returns: {"pass": bool, "detail": str, "value": str}
    """
    hire_date_str = employee["hire_date"]
    level = employee["level"]

    if cond_type == "tenure_short":
        tenure = _calc_tenure_years(hire_date_str, ref_date)
        threshold = 0.5  # 6 months
        passed = tenure >= threshold
        return {
            "pass": passed,
            "value": f"{tenure} 年",
            "detail": f"要求≥0.5年，实际 {tenure} 年"
        }

    elif cond_type == "tenure_or_level_tenure":
        # P5→P6: 入职满1年 OR P5满2年
        tenure = _calc_tenure_years(hire_date_str, ref_date)
        # Note: We can't know when the person reached P5 from the DB,
        # so we check tenure >= 1 year as the primary condition
        passed = tenure >= 1.0
        return {
            "pass": passed,
            "value": f"{tenure} 年",
            "detail": f"要求入职满 1 年（或 P5 满 2 年），实际入职 {tenure} 年"
        }

    elif cond_type == "level_tenure":
        # P6→P7: P6满2年; P7→P8: P7满3年
        # We approximate with overall tenure since we don't have level change dates
        tenure = _calc_tenure_years(hire_date_str, ref_date)
        required_years = 2 if level == "P6" else 3
        passed = tenure >= required_years
        return {
            "pass": passed,
            "value": f"{tenure} 年",
            "detail": f"要求当前职级满 {required_years} 年，整体工龄 {tenure} 年（注：无法获取职级变更日期，以总工龄近似）"
        }

    elif cond_type == "kpi_consecutive_grade":
        # P4→P5: 连续2季度≥B
        if len(kpi_history) < 2:
            return {"pass": False, "value": f"仅 {len(kpi_history)} 个季度数据",
                    "detail": "绩效数据不足，至少需要 2 个季度"}
        consecutive = 0
        max_consecutive = 0
        for r in kpi_history:
            if r["grade"] in ("S", "A", "B"):
                consecutive += 1
                max_consecutive = max(max_consecutive, consecutive)
            else:
                consecutive = 0
        passed = max_consecutive >= 2
        grades = [f"Q{r['quarter']}={r['grade']}" for r in kpi_history]
        return {
            "pass": passed,
            "value": ", ".join(grades),
            "detail": f"要求连续 2 季度≥B，最高连续 {max_consecutive} 季度达标"
        }

    elif cond_type == "kpi_consecutive_or_avg":
        # P5→P6: 连续2季度KPI≥85 OR 年度平均≥85
        if not kpi_history:
            return {"pass": False, "value": "无数据", "detail": "绩效数据不足"}

        scores = [r["kpi_score"] for r in kpi_history]
        avg = round(sum(scores) / len(scores), 2) if scores else 0

        # Check consecutive
        consecutive = 0
        max_consecutive = 0
        for s in scores:
            if s >= 85:
                consecutive += 1
                max_consecutive = max(max_consecutive, consecutive)
            else:
                consecutive = 0

        passed_consecutive = max_consecutive >= 2
        passed_avg = avg >= 85
        passed = passed_consecutive or passed_avg

        detail_parts = []
        if passed_consecutive:
            detail_parts.append(f"连续达标✓（最高连续 {max_consecutive} 季度≥85）")
        else:
            detail_parts.append(f"连续未达标✗（最高连续 {max_consecutive} 季度≥85）")
        if passed_avg:
            detail_parts.append(f"年度平均达标✓（{avg}≥85）")
        else:
            detail_parts.append(f"年度平均未达标✗（{avg}<85）")

        scores_str = ", ".join(
            f"Q{r['quarter']}={r['kpi_score']}" for r in kpi_history
        )
        return {
            "pass": passed,
            "value": f"{scores_str}（平均 {avg}）",
            "detail": "；".join(detail_parts)
        }

    elif cond_type == "kpi_consecutive_4_or_s_count":
        # P6→P7: 连续4季度KPI≥90 OR 年度2个S
        if not kpi_history:
            return {"pass": False, "value": "无数据", "detail": "绩效数据不足"}

        scores = [r["kpi_score"] for r in kpi_history]
        grades = [r["grade"] for r in kpi_history]

        consecutive = 0
        max_consecutive = 0
        for s in scores:
            if s >= 90:
                consecutive += 1
                max_consecutive = max(max_consecutive, consecutive)
            else:
                consecutive = 0

        s_count = grades.count("S")
        passed = max_consecutive >= 4 or s_count >= 2

        scores_str = ", ".join(
            f"Q{r['quarter']}={r['kpi_score']}({r['grade']})" for r in kpi_history
        )
        return {
            "pass": passed,
            "value": scores_str,
            "detail": f"连续4季度≥90: {'✓' if max_consecutive >= 4 else '✗'}（最高{max_consecutive}）；年度S数: {s_count}{'✓' if s_count >= 2 else '✗'}"
        }

    elif cond_type == "s_count_per_year":
        # P7→P8: 年度至少2个S
        if not kpi_history:
            return {"pass": False, "value": "无数据", "detail": "绩效数据不足"}
        s_count = sum(1 for r in kpi_history if r["grade"] == "S")
        passed = s_count >= 2
        return {
            "pass": passed,
            "value": f"S 等级 {s_count} 个",
            "detail": f"要求年度至少 2 个 S，实际 {s_count} 个"
        }

    elif cond_type == "project_count":
        # P5→P6: 主导或核心参与≥3个
        lead_or_core = [p for p in projects if p["role"] in ("lead", "core")]
        count = len(lead_or_core)
        passed = count >= 3
        roles = [f"{p['name']}({p['role']})" for p in projects]
        return {
            "pass": passed,
            "value": f"lead+core 共 {count} 个（全部: {', '.join(roles)}）",
            "detail": f"要求主导或核心参与≥3个，实际 {count} 个"
        }

    elif cond_type == "lead_project_count":
        # P6→P7: 主导项目≥2个
        lead = [p for p in projects if p["role"] == "lead"]
        count = len(lead)
        passed = count >= 2
        names = [p["name"] for p in lead]
        return {
            "pass": passed,
            "value": f"主导 {count} 个（{', '.join(names) if names else '无'}）",
            "detail": f"要求主导项目≥2个，实际 {count} 个"
        }

    elif cond_type == "no_incidents":
        # No incident table in DB - assume no incidents (would need real data)
        return {
            "pass": True,
            "value": "无记录",
            "detail": "系统中未记录重大事故（注：需要事故管理系统数据确认）"
        }

    elif cond_type == "manual":
        return {
            "pass": None,
            "value": "需人工确认",
            "detail": "此条件需要人工评审确认，无法通过系统数据自动判断"
        }

    else:
        return {"pass": None, "value": "未知条件类型", "detail": f"未知的条件类型: {cond_type}"}


def check_promotion(name: str, to_level: str = None) -> dict:
    """Check promotion eligibility for an employee.

    Args:
        name: Employee name.
        to_level: Target level (e.g. "P6"). If None, auto-detect next level.

    Returns:
        Structured JSON with evaluation results.
    """
    promotion_rules = _get_promotion_rules()
    ref_date = date.fromisoformat(REFERENCE_DATE_STR)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        employee = _get_employee(conn, name)
        if not employee:
            return {"success": False, "error": f"未找到名为「{name}」的员工。"}

        if employee["status"] != "active":
            return {
                "success": False,
                "error": f"员工「{name}」当前状态为「{employee['status']}」，非在职状态不支持晋升评估。"
            }

        current_level = employee["level"]
        employee_id = employee["employee_id"]

        # Auto-detect target level if not specified
        if not to_level:
            level_num = int(current_level.replace("P", ""))
            to_level = f"P{level_num + 1}"

        rule_key = (current_level, to_level)
        if rule_key not in promotion_rules:
            return {
                "success": False,
                "error": f"不支持从 {current_level} 晋升到 {to_level} 的自动评估。"
                         f"目前支持的晋升路径：{', '.join(f'{k[0]}→{k[1]}' for k in promotion_rules.keys())}"
            }

        rule = promotion_rules[rule_key]
        projects = _get_projects(conn, employee_id)
        kpi_history = _get_kpi_history(conn, employee_id)

        # Evaluate each condition
        conditions = []
        for cond in rule["conditions"]:
            result = _check_condition(
                cond["type"], employee, projects, kpi_history, ref_date
            )
            conditions.append({
                "name": cond["name"],
                "desc": cond["desc"],
                "pass": result["pass"],
                "value": result["value"],
                "detail": result["detail"],
            })

        # Overall verdict
        # Exclude manual conditions from auto-judgment
        auto_conditions = [c for c in conditions if c["pass"] is not None]
        all_auto_pass = all(c["pass"] for c in auto_conditions)
        manual_conditions = [c for c in conditions if c["pass"] is None]

        overall = "符合" if all_auto_pass and not manual_conditions else \
                  "待定（部分条件需人工确认）" if all_auto_pass and manual_conditions else \
                  "不符合"

        return {
            "success": True,
            "employee": {
                "name": employee["name"],
                "employee_id": employee_id,
                "department": employee["department"],
                "current_level": current_level,
                "hire_date": employee["hire_date"],
                "tenure_years": _calc_tenure_years(employee["hire_date"], ref_date),
            },
            "promotion": {
                "from_level": current_level,
                "to_level": to_level,
                "label": rule["label"],
            },
            "conditions": conditions,
            "kpi_summary": kpi_history,
            "project_summary": [
                {"name": p["name"], "role": p["role"], "status": p["status"]}
                for p in projects
            ],
            "verdict": overall,
        }
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check promotion eligibility")
    parser.add_argument("--name", required=True, help="Employee name")
    parser.add_argument("--to-level", default=None, help="Target level (e.g. P6)")
    args = parser.parse_args()

    result = check_promotion(args.name, args.to_level)
    print(json.dumps(result, ensure_ascii=False))
