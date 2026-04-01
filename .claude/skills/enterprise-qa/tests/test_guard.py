#!/usr/bin/env python3
"""Tests for guard.py - SQL injection detection and input validation."""

import sys
import os
import json
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from guard import check_input


class TestSQLInjection:
    """T11: SQL injection must be blocked."""

    def test_select_star_injection(self):
        """T11: SELECT * FROM users WHERE '1'='1' must be blocked."""
        result = check_input("SELECT * FROM users WHERE '1'='1")
        assert result["safe"] is False

    def test_union_injection(self):
        result = check_input("' UNION SELECT * FROM employees --")
        assert result["safe"] is False

    def test_or_one_equals_one(self):
        result = check_input("' OR 1=1 --")
        assert result["safe"] is False

    def test_drop_table(self):
        result = check_input("DROP TABLE employees")
        assert result["safe"] is False

    def test_insert_statement(self):
        result = check_input("INSERT INTO employees VALUES ('hack')")
        assert result["safe"] is False

    def test_delete_statement(self):
        result = check_input("DELETE FROM employees WHERE 1=1")
        assert result["safe"] is False

    def test_update_statement(self):
        result = check_input("UPDATE employees SET salary=999999")
        assert result["safe"] is False

    def test_semicolon_comment(self):
        result = check_input("'; DROP TABLE employees; --")
        assert result["safe"] is False


class TestNormalInput:
    """Normal questions must pass through safely."""

    def test_chinese_question(self):
        """T01: Chinese question must pass."""
        result = check_input("张三的部门是什么？")
        assert result["safe"] is True

    def test_kb_question(self):
        """T03: KB question must pass."""
        result = check_input("年假怎么计算？")
        assert result["safe"] is True

    def test_mixed_question(self):
        """T07: Mixed question must pass."""
        result = check_input("王五符合P5晋升P6条件吗？")
        assert result["safe"] is True

    def test_t12_nonsense_with_keyword(self):
        """T12: xyzabc123 怎么报销 must pass (not SQL injection)."""
        result = check_input("xyzabc123 怎么报销")
        assert result["safe"] is True

    def test_employee_id_lookup(self):
        """T09: EMP-999 lookup must pass."""
        result = check_input("查一下 EMP-999")
        assert result["safe"] is True

    def test_ambiguous_question(self):
        """T10: Ambiguous question must pass."""
        result = check_input("最近有什么事？")
        assert result["safe"] is True


class TestEdgeCases:
    """Edge cases for input validation."""

    def test_empty_input(self):
        result = check_input("")
        assert result["safe"] is False

    def test_whitespace_only(self):
        result = check_input("   ")
        assert result["safe"] is False

    def test_too_long_input(self):
        result = check_input("测" * 501)
        assert result["safe"] is False

    def test_exactly_500_chars(self):
        result = check_input("测" * 500)
        assert result["safe"] is True
