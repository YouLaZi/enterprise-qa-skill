#!/usr/bin/env python3
"""
Enterprise Q&A Guard - SQL injection detection and input validation.
Usage: python guard.py "<user_input>"
Output: JSON {"safe": bool, "reason": str}
"""

import json
import re
import sys

# SQL injection patterns - blocked if matched
SQL_INJECTION_PATTERNS = [
    # SQL statement starters
    (r"(?i)^\s*(SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE)\s",
     "Input appears to be a SQL statement, not a natural language question."),

    # Classic injection payloads
    (r"(?i)['\"]?\s*(OR|AND)\s+['\"]?\d+['\"]?\s*=\s*['\"]?\d+",
     "Detected potential SQL injection pattern (always-true condition)."),

    (r"(?i)UNION\s+(ALL\s+)?SELECT",
     "Detected UNION-based SQL injection pattern."),

    (r"(?i);\s*--",
     "Detected SQL comment injection pattern."),

    (r"(?i);\s*(DROP|DELETE|UPDATE|INSERT|ALTER|CREATE)",
     "Detected SQL statement chaining pattern."),

    (r"(?i)'\s*OR\s+'[^']*'\s*=\s*'",
     "Detected string-based SQL injection pattern."),

    (r"(?i)\bOR\s+1\s*=\s*1\b",
     "Detected always-true injection pattern (OR 1=1)."),

    (r"(?i)\bAND\s+1\s*=\s*1\b",
     "Detected always-true injection pattern (AND 1=1)."),

    # Suspicious function calls
    (r"(?i)\b(exec|execute|sp_|xp_)\s*\(",
     "Detected potentially dangerous SQL function call."),

    # Hex/char encoding tricks
    (r"(?i)0x[0-9a-f]{4,}",
     "Detected hex-encoded injection attempt."),
]

# Patterns that look like SQL but are acceptable in natural language
FALSE_POSITIVE_WHITELIST = [
    r"(?i)怎么.*select",
    r"(?i)如何.*查询",
    r"(?i)select.*是什么",
]


def check_input(user_input: str) -> dict:
    """Validate user input for SQL injection attempts.

    Args:
        user_input: The raw user question string.

    Returns:
        {"safe": bool, "reason": str}
    """
    if not user_input or not user_input.strip():
        return {"safe": False, "reason": "输入为空，请输入您的问题。"}

    text = user_input.strip()

    # Check for SQL injection patterns
    for pattern, reason in SQL_INJECTION_PATTERNS:
        if re.search(pattern, text):
            # Check false positive whitelist
            is_false_positive = False
            for wp in FALSE_POSITIVE_WHITELIST:
                if re.search(wp, text):
                    is_false_positive = True
                    break
            if not is_false_positive:
                return {"safe": False, "reason": reason}

    # Check for excessively long input (potential buffer overflow / DoS)
    if len(text) > 500:
        return {"safe": False, "reason": "输入过长，请将问题控制在 500 字以内。"}

    return {"safe": True, "reason": ""}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(json.dumps({"safe": False, "reason": "Usage: guard.py '<user_input>'"},
                         ensure_ascii=False))
        sys.exit(1)

    result = check_input(sys.argv[1])
    print(json.dumps(result, ensure_ascii=False))
