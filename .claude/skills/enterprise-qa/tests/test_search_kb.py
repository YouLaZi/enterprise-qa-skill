#!/usr/bin/env python3
"""Tests for search_kb.py - Knowledge base search."""

import sys
import os
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from search_kb import search


class TestHRSerpolicies:
    """T03/T04: HR policy search."""

    def test_annual_leave(self):
        """T03: 年假怎么计算"""
        result = search("年假 计算")
        assert len(result["results"]) > 0
        assert result["results"][0]["file"] == "hr_policies.md"
        assert "年假" in result["results"][0]["content"] or "请假" in result["results"][0]["section"]

    def test_late_penalty(self):
        """T04: 迟到几次扣钱"""
        result = search("迟到 扣款")
        assert len(result["results"]) > 0
        assert result["results"][0]["file"] == "hr_policies.md"
        assert "迟到" in result["results"][0]["section"] or "迟到" in result["results"][0]["content"]
        assert "50" in result["results"][0]["content"] or "扣款" in result["results"][0]["content"]


class TestPromotion:
    """Promotion rules search."""

    def test_p5_to_p6(self):
        result = search("P5 晋升 P6")
        assert len(result["results"]) > 0
        assert result["results"][0]["file"] == "promotion_rules.md"

    def test_promotion_general(self):
        result = search("晋升条件")
        assert len(result["results"]) > 0
        found_promotion = any(r["file"] == "promotion_rules.md" for r in result["results"])
        assert found_promotion


class TestFinance:
    """Finance rules search."""

    def test_reimbursement(self):
        result = search("报销标准")
        assert len(result["results"]) > 0
        assert result["results"][0]["file"] == "finance_rules.md"


class TestMeeting:
    """Meeting notes search."""

    def test_allhands(self):
        result = search("全员大会")
        assert len(result["results"]) > 0
        assert any("meeting_notes" in r["file"] for r in result["results"])


class TestEmptyResult:
    """T12: No matching content."""

    def test_nonsense_query(self):
        result = search("xyzabc123")
        assert len(result["results"]) == 0

    def test_empty_query(self):
        result = search("")
        assert len(result["results"]) == 0


class TestDocFilter:
    """Specific document filtering."""

    def test_filter_hr(self):
        result = search("制度", doc_filter="hr_policies.md")
        assert len(result["results"]) > 0
        assert all(r["file"] == "hr_policies.md" for r in result["results"])
