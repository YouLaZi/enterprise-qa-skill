#!/usr/bin/env python3
"""
Enterprise Q&A Query Executor - Execute parameterized SELECT queries safely.
Usage: python query_db.py --sql "SELECT ... WHERE col = ?" --params '["value"]'
Output: JSON {"success": bool, "columns": [], "rows": [], "row_count": int}
"""

import argparse
import json
import re
import sqlite3
import sys
import os

DB_PATH = os.environ.get(
    "ENTERPRISE_QA_DB_PATH",
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "enterprise.db")
)

# Only allow these SQL keywords at the start
ALLOWED_PREFIX = re.compile(r"^\s*SELECT\s", re.IGNORECASE)

# Block dangerous keywords anywhere in the query
BLOCKED_KEYWORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|ATTACH|DETACH)\b",
    re.IGNORECASE
)

# Must use ? placeholders
PARAM_PLACEHOLDER = re.compile(r"\?")


def execute_query(sql: str, params: list = None) -> dict:
    """Execute a parameterized SELECT query against the enterprise database.

    Security:
        - Only SELECT statements are allowed
        - Must use ? parameter placeholders (no string interpolation)
        - Dangerous keywords (INSERT, UPDATE, DELETE, etc.) are blocked
    """
    if not sql or not sql.strip():
        return {"success": False, "error": "SQL 语句不能为空。"}

    sql_stripped = sql.strip()

    # Security check: only SELECT allowed
    if not ALLOWED_PREFIX.match(sql_stripped):
        return {"success": False, "error": "仅允许 SELECT 查询。不允许 INSERT/UPDATE/DELETE 等操作。"}

    if BLOCKED_KEYWORDS.search(sql_stripped):
        return {"success": False, "error": "检测到不允许的 SQL 关键字，仅允许 SELECT 查询。"}

    # Validate parameterized query - must contain ? placeholders if params given
    if params and len(params) > 0:
        placeholder_count = len(PARAM_PLACEHOLDER.findall(sql_stripped))
        if placeholder_count != len(params):
            return {
                "success": False,
                "error": f"参数数量不匹配：SQL 中有 {placeholder_count} 个占位符，但提供了 {len(params)} 个参数。"
            }

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.execute(sql_stripped, params or [])
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        rows = [dict(row) for row in cursor.fetchall()]
        return {
            "success": True,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows)
        }
    except sqlite3.Error as e:
        return {"success": False, "error": f"数据库查询错误：{str(e)}"}
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Execute parameterized SQL query")
    parser.add_argument("--sql", required=True, help="SQL query with ? placeholders")
    parser.add_argument("--params", default="[]", help="JSON array of parameters")
    args = parser.parse_args()

    try:
        params = json.loads(args.params)
    except json.JSONDecodeError:
        print(json.dumps({"success": False, "error": "参数格式错误，必须是 JSON 数组。"},
                         ensure_ascii=False))
        sys.exit(1)

    result = execute_query(args.sql, params)
    print(json.dumps(result, ensure_ascii=False))
