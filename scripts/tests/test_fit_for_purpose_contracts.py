from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class FitForPurposeContractsTests(unittest.TestCase):
    def test_scientific_defaults_have_one_owner(self):
        policy = read("skills/biostat-principles/SKILL.md")
        self.assertRegex(policy, r"阈值.*原量表标准")
        self.assertRegex(policy, r"样本量与事件数.*限制参数.*不追加逐步调整")
        self.assertRegex(policy, r"诊断只按预设.*实际异常.*明确需求")
        for owner in ("r-biostats", "python-biostats"):
            workflow = read(f"skills/{owner}/SKILL.md")
            self.assertIn("biostat-principles", workflow)
            self.assertIn("references/data-readiness.md", workflow)
        self.assertIn("不自动替换标准估计方法", read("skills/r-biostats/references/regression.md"))

    def test_merge_and_fast_meeting_preserve_the_selected_deck(self):
        self.assertIn("保留手改", read("CLAUDE.md"))
        self.assertIn("指定主稿", read("skills/academic-ppt/SKILL.md"))
        self.assertIn("不强制插入总思路概览页", read("skills/academic-ppt/references/meeting-and-journal-club.md"))
