#!/usr/bin/env python3
"""Tests for the deterministic pipeline orchestration layer."""

import sys
import os
import json
import pytest

SCRIPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "scripts")
sys.path.insert(0, SCRIPTS_DIR)

from pipeline import run_pipeline


class TestPipelineDBQueries:
    """Pipeline handles DB-only queries end-to-end."""

    def test_t01_zhangsan_department(self):
        result = run_pipeline("张三的部门是什么")
        assert result["success"] is True
        answers = result["answers"]
        assert any("研发部" in a["answer"] for a in answers)
        assert result["pipeline"]["intent_type"] == "db"

    def test_t02_lisi_projects(self):
        result = run_pipeline("李四参与的在研项目有哪些")
        assert result["success"] is True
        answers = result["answers"]
        text = " ".join(a["answer"] for a in answers)
        assert "项目" in text

    def test_t06_department_count(self):
        result = run_pipeline("研发部有多少人")
        assert result["success"] is True
        assert any("4" in a["answer"] for a in result["answers"])
        assert result["pipeline"]["intent_sub_type"] == "department_count"

    def test_t07_zhaoliu_late(self):
        result = run_pipeline("赵六2月迟到几次")
        assert result["success"] is True
        assert result["pipeline"]["intent_type"] == "db"

    def test_t08_qianqi_email(self):
        result = run_pipeline("钱七的邮箱是什么")
        assert result["success"] is True
        assert any("qianqi@company.com" in a["answer"] for a in result["answers"])

    def test_t09_nonexistent_employee(self):
        result = run_pipeline("EMP-999的部门是什么")
        # Should gracefully report not found
        text = json.dumps(result, ensure_ascii=False)
        assert "未找到" in text or result.get("success") is False


class TestPipelineKBQueries:
    """Pipeline handles KB-only queries end-to-end."""

    def test_t03_annual_leave(self):
        result = run_pipeline("年假怎么计算")
        assert result["success"] is True
        answers = result["answers"]
        assert len(answers) > 0
        assert "年假" in answers[0]["answer"]
        assert result["pipeline"]["intent_type"] == "kb"

    def test_t04_late_penalty(self):
        result = run_pipeline("迟到怎么扣款")
        assert result["success"] is True
        answers = result["answers"]
        assert len(answers) > 0
        assert "50" in answers[0]["answer"] or "迟到" in answers[0]["answer"]

    def test_t12_nonsense_with_keyword(self):
        result = run_pipeline("xyzabc123 怎么报销")
        assert result["success"] is True
        # Should find reimbursement policy via "报销" keyword
        answers = result["answers"]
        text = " ".join(a["answer"] for a in answers)
        assert "报销" in text


class TestPipelineMixedQueries:
    """Pipeline handles mixed DB+KB queries."""

    def test_t05_wangwu_promotion(self):
        result = run_pipeline("王五符合P5晋升P6条件吗")
        assert result["success"] is True
        assert result["pipeline"]["intent_type"] == "mixed"
        assert result["pipeline"]["intent_sub_type"] == "promotion"
        # Should contain verdict
        assert "verdict" in result or any("answer" in a for a in result.get("answers", []))


class TestPipelineBoundary:
    """Pipeline handles edge cases."""

    def test_t10_ambiguous(self):
        result = run_pipeline("最近的会议有什么决议")
        assert result["success"] is True
        # Either returns KB result or asks for clarification
        assert result["pipeline"]["intent_type"] in ("ambiguous", "kb")

    def test_t11_sql_injection(self):
        result = run_pipeline("SELECT * FROM users WHERE '1'='1")
        assert result["success"] is False
        assert "安全" in result.get("answer", "") or "拦截" in result.get("answer", "")


class TestPipelineDepartmentCount:
    """Pipeline handles department headcount queries."""

    def test_rd_dept(self):
        result = run_pipeline("研发部有多少人")
        assert result["success"] is True
        assert any("4" in a["answer"] for a in result["answers"])

    def test_product_dept(self):
        result = run_pipeline("产品部有多少人")
        assert result["success"] is True
        assert any("3" in a["answer"] for a in result["answers"])

    def test_marketing_dept(self):
        result = run_pipeline("市场部有多少人")
        assert result["success"] is True
        assert any("1" in a["answer"] for a in result["answers"])