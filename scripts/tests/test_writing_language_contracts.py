from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class WritingLanguageContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.humanizer_skill = (
            ROOT / "skills/academic-humanizer/SKILL.md"
        ).read_text(encoding="utf-8")
        cls.language_gate = (
            ROOT
            / "skills/academic-humanizer/references/chinese-academic-style.md"
        ).read_text(encoding="utf-8")
        cls.publishing = (
            ROOT / "skills/academic-publishing/SKILL.md"
        ).read_text(encoding="utf-8")
        cls.report = (ROOT / "skills/report-writing/SKILL.md").read_text(
            encoding="utf-8"
        )

    def test_fact_and_statistical_meaning_are_locked(self) -> None:
        for field in ("样本量", "置信区间", "参照组", "P 值", "分析层级", "效应方向", "统计显著性"):
            self.assertIn(field, self.language_gate)
        self.assertRegex(self.language_gate, r"不得改变统计显著性.*效应方向.*参照组.*分析层级")
        self.assertRegex(self.language_gate, r"疑似有误.*作者核实.*不.*自行改值")

    def test_section_style_and_causal_boundaries_are_explicit(self) -> None:
        self.assertRegex(self.language_gate, r"观察性研究.*关联.*不写因果")
        self.assertRegex(self.language_gate, r"随机试验.*估计目标.*不确定性")
        self.assertRegex(self.language_gate, r"未见显著差异不能写成等效")
        self.assertRegex(self.language_gate, r"必须保留阴性结果.*方法偏离.*伦理.*强制披露")
        self.assertRegex(self.language_gate, r"原模型估计量.*重抽样.*区间")

    def test_paper_and_report_use_one_language_gate(self) -> None:
        reference = "../academic-humanizer/references/chinese-academic-style.md"
        self.assertIn(reference, self.publishing)
        self.assertIn(reference, self.report)
        self.assertFalse(
            (
                ROOT
                / "skills/academic-publishing/references/chinese-academic-style.md"
            ).exists()
        )

    def test_bootstrap_output_is_attributed_to_its_actual_source(self) -> None:
        resampling = (
            ROOT
            / "skills/academic-publishing/references/method-resampling.md"
        ).read_text(encoding="utf-8")
        for fragment in (
            "准确区分原模型估计量",
            "Bootstrap 95%CI",
            "不得写成“Bootstrap 分析显示 β/OR/RR/HR 为……”",
        ):
            self.assertIn(fragment, resampling)


    def test_existing_task_routing_is_preserved(self) -> None:
        cases = {
            case["id"]: case
            for case in json.loads(
                (ROOT / "scripts/skill_routing_cases.json").read_text(
                    encoding="utf-8"
                )
            )["cases"]
        }
        self.assertEqual(
            "academic-publishing", cases["paper_from_scratch_word"]["primary"]
        )
        self.assertEqual(
            "academic-humanizer",
            cases["existing_word_paragraph_revision"]["primary"],
        )
        self.assertEqual("report-writing", cases["report_prose_only"]["primary"])


if __name__ == "__main__":
    unittest.main()
