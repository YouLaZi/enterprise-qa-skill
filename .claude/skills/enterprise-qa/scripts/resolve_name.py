#!/usr/bin/env python3
"""
Enterprise Q&A Name Resolver - Resolve employee name/ID to employee info.
Usage: python resolve_name.py --name "张三"  OR  python resolve_name.py --id "EMP-001"
Output: JSON with employee details or {"found": false}
"""

import argparse
import json
import sqlite3
import sys
import os

DB_PATH = os.environ.get(
    "ENTERPRISE_QA_DB_PATH",
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "enterprise.db")
)


def resolve(name: str = None, employee_id: str = None) -> dict:
    """Look up an employee by name or ID.

    Returns full employee info including status so the caller knows
    whether the employee is active, on leave, or resigned.
    """
    if not name and not employee_id:
        return {"found": False, "message": "请提供 --name 或 --id 参数。"}

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        if employee_id:
            # Match EMP-XXX pattern
            row = conn.execute(
                "SELECT employee_id, name, department, level, hire_date, manager_id, email, status "
                "FROM employees WHERE employee_id = ?",
                (employee_id,)
            ).fetchone()
        else:
            # Search by name (may return multiple)
            rows = conn.execute(
                "SELECT employee_id, name, department, level, hire_date, manager_id, email, status "
                "FROM employees WHERE name = ?",
                (name,)
            ).fetchall()
            if len(rows) == 0:
                return {"found": False, "message": f"未找到名为「{name}」的员工。"}
            if len(rows) > 1:
                # Multiple matches - return list for disambiguation
                return {
                    "found": True,
                    "ambiguous": True,
                    "matches": [dict(r) for r in rows],
                    "message": f"找到 {len(rows)} 位名为「{name}」的员工，请进一步确认。"
                }
            row = rows[0]

        if not row:
            return {"found": False, "message": f"未找到员工编号为「{employee_id}」的记录。"}

        result = {
            "found": True,
            "ambiguous": False,
            "employee_id": row["employee_id"],
            "name": row["name"],
            "department": row["department"],
            "level": row["level"],
            "hire_date": row["hire_date"],
            "email": row["email"],
            "status": row["status"],
        }

        # Resolve manager name (don't expose raw manager_id)
        if row["manager_id"]:
            mgr = conn.execute(
                "SELECT name FROM employees WHERE employee_id = ?",
                (row["manager_id"],)
            ).fetchone()
            result["manager_name"] = mgr["name"] if mgr else None

        return result
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Resolve employee name or ID")
    parser.add_argument("--name", help="Employee name to look up")
    parser.add_argument("--id", help="Employee ID to look up (e.g. EMP-001)")
    args = parser.parse_args()

    result = resolve(name=args.name, employee_id=args.id)
    print(json.dumps(result, ensure_ascii=False))
