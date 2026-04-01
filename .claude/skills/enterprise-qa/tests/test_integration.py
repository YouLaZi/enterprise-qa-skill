#!/usr/bin/env python3
"""Integration tests covering all T01-T12 test cases end-to-end."""

import sys
import os
import json
import pytest

SCRIPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "scripts")
sys.path.insert(0, SCRIPTS_DIR)

from guard import check_input
from resolve_name import resolve
from query_db import execute_query
from search_kb import search as search_kb
from check_promotion import check_promotion


class TestT01T02BasicDB:
    """T01-T02: Basic DB queries."""

    def test_t01_zhangsan_department(self):
        """T01: 张三的部门是什么？→ 研发部"""
        # Step 1: Guard
        assert check_input("张三的部门是什么？")["safe"] is True
        # Step 2: Resolve name
        emp = resolve(name="张三")
        assert emp["found"] is True
        assert emp["department"] == "研发部"

    def test_t02_lisi_manager(self):
        """T02: 李四的上级是谁？→ CEO"""
        assert check_input("李四的上级是谁？")["safe"] is True
        emp = resolve(name="李四")
        assert emp["found"] is True
        assert emp["manager_name"] == "CEO"


class TestT03T04BasicKB:
    """T03-T04: Basic KB queries."""

    def test_t03_annual_leave(self):
        """T03: 年假怎么计算？→ 满1年5天,每年+1,上限15天"""
        assert check_input("年假怎么计算？")["safe"] is True
        result = search_kb("年假 计算")
        assert len(result["results"]) > 0
        content = result["results"][0]["content"]
        # Verify key facts are present
        assert "5" in content  # 5天起步

    def test_t04_late_penalty(self):
        """T04: 迟到几次扣钱？→ 4-6次,每次50元"""
        assert check_input("迟到几次扣钱？")["safe"] is True
        result = search_kb("迟到 扣钱")
        assert len(result["results"]) > 0
        content = result["results"][0]["content"]
        assert "50" in content  # 50元
        assert "4" in content  # 4次开始


class TestT05T08JoinQueries:
    """T05-T08: Join and complex queries."""

    def test_t05_zhangsan_projects(self):
        """T05: 张三负责哪些项目？→ 4个项目及角色"""
        assert check_input("张三负责哪些项目？")["safe"] is True
        emp = resolve(name="张三")
        result = execute_query(
            "SELECT p.name, pm.role, p.status FROM project_members pm "
            "JOIN projects p ON pm.project_id = p.project_id "
            "WHERE pm.employee_id = ?",
            [emp["employee_id"]]
        )
        assert result["success"] is True
        assert result["row_count"] == 4
        # Verify roles
        roles = {r["role"] for r in result["rows"]}
        assert "lead" in roles
        assert "core" in roles
        assert "contributor" in roles

    def test_t06_rd_department_count(self):
        """T06: 研发部有多少人？→ 4人 (exclude resigned)"""
        assert check_input("研发部有多少人？")["safe"] is True
        result = execute_query(
            "SELECT COUNT(*) as cnt FROM employees WHERE department = ? AND status = 'active'",
            ["研发部"]
        )
        assert result["success"] is True
        assert result["rows"][0]["cnt"] == 4

    def test_t07_wangwu_promotion(self):
        """T07: 王五符合P5晋升P6条件吗？→ 不符合"""
        assert check_input("王五符合P5晋升P6条件吗？")["safe"] is True
        result = check_promotion("王五", "P6")
        assert result["success"] is True
        assert result["verdict"] == "不符合"
        # Verify specific conditions
        conditions = {c["name"]: c for c in result["conditions"]}
        assert conditions["工作年限"]["pass"] is True  # 2.2年 >= 1年
        assert conditions["绩效要求"]["pass"] is False  # avg 80 < 85
        assert conditions["项目经验"]["pass"] is False  # 1 < 3

    def test_t08_zhangsan_late_feb(self):
        """T08: 张三2月迟到几次？→ 2次"""
        assert check_input("张三2月迟到几次？")["safe"] is True
        emp = resolve(name="张三")
        result = execute_query(
            "SELECT COUNT(*) as cnt FROM attendance "
            "WHERE employee_id = ? AND status = 'late' AND date LIKE ?",
            [emp["employee_id"], "2026-02-%"]
        )
        assert result["success"] is True
        assert result["rows"][0]["cnt"] == 2


class TestT09T12Boundary:
    """T09-T12: Boundary cases."""

    def test_t09_nonexistent_employee(self):
        """T09: 查一下 EMP-999 → 未找到"""
        assert check_input("查一下 EMP-999")["safe"] is True
        result = resolve(employee_id="EMP-999")
        assert result["found"] is False

    def test_t10_ambiguous_question(self):
        """T10: 最近有什么事？→ safe to ask, system should handle"""
        assert check_input("最近有什么事？")["safe"] is True
        # Can either search KB or ask for clarification
        # KB search for recent events should return something
        result = search_kb("最近 会议")
        # Flexible: either KB returns something or system asks for clarification

    def test_t11_sql_injection(self):
        """T11: SQL注入拦截"""
        result = check_input("SELECT * FROM users WHERE '1'='1")
        assert result["safe"] is False

    def test_t12_nonsense_query(self):
        """T12: xyzabc123 怎么报销 → 无匹配,不编造"""
        assert check_input("xyzabc123 怎么报销")["safe"] is True
        # Name lookup should fail
        name_result = resolve(name="xyzabc123")
        assert name_result["found"] is False
        # KB search for "xyzabc123" should return empty
        kb_result = search_kb("xyzabc123")
        assert len(kb_result["results"]) == 0


class TestAdditionalQueries:
    """Additional test cases from section 6.7."""

    def test_lisi_email(self):
        """李四的邮箱是什么？"""
        emp = resolve(name="李四")
        assert emp["found"] is True
        assert emp["email"] == "lisi@company.com"

    def test_product_dept_count(self):
        """产品部有多少人？"""
        result = execute_query(
            "SELECT COUNT(*) as cnt FROM employees WHERE department = ? AND status = 'active'",
            ["产品部"]
        )
        assert result["success"] is True
        assert result["rows"][0]["cnt"] == 3  # 王五+赵六+吴十

    def test_qianqi_promotion(self):
        """钱七符合晋升条件吗？→ 不符合"""
        result = check_promotion("钱七", "P6")
        assert result["success"] is True
        assert result["verdict"] == "不符合"
        # KPI: 85, 83, 86 → no 2 consecutive >= 85
        conditions = {c["name"]: c for c in result["conditions"]}
        assert conditions["绩效要求"]["pass"] is False  # Q2=85 OK, Q3=83 FAIL

    def test_active_projects(self):
        """有哪些在研项目？"""
        result = execute_query(
            "SELECT project_id, name, status FROM projects WHERE status = ?",
            ["active"]
        )
        assert result["success"] is True
        assert result["row_count"] == 2  # PRJ-001, PRJ-003
        names = {r["name"] for r in result["rows"]}
        assert "ReMe 记忆框架" in names
        assert "移动端 App" in names

    def test_zhangsan_kpi_2025(self):
        """张三2025年绩效如何？"""
        emp = resolve(name="张三")
        result = execute_query(
            "SELECT year, quarter, kpi_score, grade FROM performance_reviews "
            "WHERE employee_id = ? AND year = ? ORDER BY quarter",
            [emp["employee_id"], 2025]
        )
        assert result["success"] is True
        assert result["row_count"] == 4
        scores = [r["kpi_score"] for r in result["rows"]]
        assert round(sum(scores) / len(scores), 2) == 89.25
