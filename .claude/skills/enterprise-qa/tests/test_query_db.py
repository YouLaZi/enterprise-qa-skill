#!/usr/bin/env python3
"""Tests for query_db.py - Parameterized query execution."""

import sys
import os
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from query_db import execute_query


class TestBasicQueries:
    """Basic SELECT queries."""

    def test_select_employees(self):
        result = execute_query(
            "SELECT COUNT(*) as cnt FROM employees WHERE status = 'active'",
            []
        )
        assert result["success"] is True
        assert result["rows"][0]["cnt"] == 9  # 10 total minus 1 resigned

    def test_select_with_params(self):
        result = execute_query(
            "SELECT name, department FROM employees WHERE employee_id = ? AND status = 'active'",
            ["EMP-001"]
        )
        assert result["success"] is True
        assert result["row_count"] == 1
        assert result["rows"][0]["name"] == "张三"
        assert result["rows"][0]["department"] == "研发部"

    def test_empty_result(self):
        result = execute_query(
            "SELECT * FROM employees WHERE employee_id = ? AND status = 'active'",
            ["EMP-999"]
        )
        assert result["success"] is True
        assert result["row_count"] == 0

    def test_join_query(self):
        result = execute_query(
            "SELECT p.name, pm.role FROM project_members pm "
            "JOIN projects p ON pm.project_id = p.project_id "
            "WHERE pm.employee_id = ?",
            ["EMP-001"]
        )
        assert result["success"] is True
        assert result["row_count"] == 4


class TestSecurity:
    """Security constraints on queries."""

    def test_reject_insert(self):
        result = execute_query("INSERT INTO employees VALUES ('hack', 'hack', 'hack', 'P1', '2020-01-01', NULL, 'hack@hack.com', 'active')", [])
        assert result["success"] is False

    def test_reject_update(self):
        result = execute_query("UPDATE employees SET name='hack' WHERE 1=1", [])
        assert result["success"] is False

    def test_reject_delete(self):
        result = execute_query("DELETE FROM employees WHERE 1=1", [])
        assert result["success"] is False

    def test_reject_drop(self):
        result = execute_query("DROP TABLE employees", [])
        assert result["success"] is False

    def test_reject_non_select_prefix(self):
        result = execute_query("ALTER TABLE employees ADD COLUMN hack TEXT", [])
        assert result["success"] is False

    def test_param_mismatch(self):
        result = execute_query(
            "SELECT * FROM employees WHERE employee_id = ? AND department = ?",
            ["EMP-001"]  # Only 1 param, but 2 placeholders
        )
        assert result["success"] is False


class TestSpecificTestCases:
    """Queries matching specific test cases."""

    def test_t06_department_count(self):
        """T06: 研发部有多少人？→ 4 (excluding resigned)"""
        result = execute_query(
            "SELECT COUNT(*) as cnt FROM employees WHERE department = ? AND status = 'active'",
            ["研发部"]
        )
        assert result["success"] is True
        assert result["rows"][0]["cnt"] == 4

    def test_t08_attendance_count(self):
        """T08: 张三2月迟到次数 → 2"""
        result = execute_query(
            "SELECT COUNT(*) as cnt FROM attendance WHERE employee_id = ? AND status = 'late' AND date LIKE ?",
            ["EMP-001", "2026-02-%"]
        )
        assert result["success"] is True
        assert result["rows"][0]["cnt"] == 2

    def test_t05_project_list(self):
        """T05: 张三负责哪些项目 → 4个"""
        result = execute_query(
            "SELECT p.name, pm.role, p.status as proj_status FROM project_members pm "
            "JOIN projects p ON pm.project_id = p.project_id WHERE pm.employee_id = ?",
            ["EMP-001"]
        )
        assert result["success"] is True
        assert result["row_count"] == 4
        roles = {r["role"] for r in result["rows"]}
        assert "lead" in roles
        assert "core" in roles
        assert "contributor" in roles
