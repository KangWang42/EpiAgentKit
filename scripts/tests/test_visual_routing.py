from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from config_core import DEPENDENCIES, PRESETS, expand_dependencies
from sync_user_configs import LEGACY_SKILL_ALIASES


class VisualRoutingTests(unittest.TestCase):
    def test_visual_presets_install_imagegen_orchestration_and_svg_fallback(self) -> None:
        for preset in ("ppt", "writing"):
            expanded = expand_dependencies(PRESETS[preset])
            self.assertIn("research-visuals", expanded)
            self.assertTrue((ROOT / "skills/research-visuals/scripts/validate_svg.py").is_file())
        ppt = expand_dependencies(PRESETS["ppt"])
        self.assertIn("academic-ppt", ppt)
        self.assertIn("pptx", ppt)

    def test_legacy_image_diagrams_name_is_not_in_installer_contract(self) -> None:
        configured = set().union(*PRESETS.values(), DEPENDENCIES.keys())
        for companions in DEPENDENCIES.values():
            configured.update(companions)
        self.assertNotIn("image-diagrams", configured)
        self.assertEqual(LEGACY_SKILL_ALIASES["image-diagrams"], "research-visuals")

    def test_sysu_only_selection_installs_shared_presentation_content(self) -> None:
        expanded = expand_dependencies({"academic-ppt"})
        self.assertTrue({"academic-ppt", "pptx"}.issubset(expanded))
        shared_content = ROOT / "skills" / "academic-ppt"
        for relative in (
            "SKILL.md",
            "references/meeting-and-journal-club.md",
            "references/proposal-and-defense.md",
        ):
            self.assertTrue((shared_content / relative).is_file(), relative)

    def test_research_visuals_skill_has_required_progressive_disclosure_files(self) -> None:
        skill = ROOT / "skills" / "research-visuals"
        body = (skill / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("name: research-visuals", body)
        for relative in (
            "references/visual-strategy.md",
            "references/carrier-specs.md",
            "references/prompt-recipes.md",
            "references/research-figure-patterns.md",
            "references/computer-science-visuals.md",
            "references/figure-planning.md",
            "references/diagram-iconography.md",
            "references/edit-and-retry.md",
            "references/visual-and-text-rules.md",
            "references/external/SOURCE.md",
            "references/external/academic-figure-skill/figure-contract.md",
            "references/external/academic-figure-skill/multipanel-layout.md",
            "references/external/academic-figure-skill/LICENSE",
            "references/external/academic-figure-generator/academic-figure-prompt-upstream.md",
            "references/external/academic-figure-generator/LICENSE",
        ):
            self.assertTrue((skill / relative).is_file(), relative)


    def test_verified_counts_do_not_turn_structural_diagrams_into_statistical_plots(self) -> None:
        visual = (ROOT / "skills/research-visuals/SKILL.md").read_text(
            encoding="utf-8"
        )
        figures = (ROOT / "skills/publication-figures/SKILL.md").read_text(
            encoding="utf-8"
        )
        patterns = (
            ROOT
            / "skills/research-visuals/references/research-figure-patterns.md"
        ).read_text(encoding="utf-8")

        self.assertIn("通过坐标位置、长度、面积、角度、颜色、大小", figures)
        self.assertIn("样本量仍是结构图", visual)
        self.assertIn("病例筛选", figures)
        self.assertIn("节点含有真实样本量", figures)
        self.assertIn("分流依据是数字承担的表达功能", patterns)
        self.assertIn("逐字逐数逐箭头核对", patterns)
        self.assertNotIn("任何坐标、比例、效应值、置信区间、样本量或真实数据映射", visual)


    def test_deleted_figure_notes_are_not_moved_into_manuscript_automatically(self) -> None:
        body = (ROOT / "skills/research-visuals/SKILL.md").read_text(
            encoding="utf-8"
        )
        visual_rules = (
            ROOT / "skills/research-visuals/references/visual-and-text-rules.md"
        ).read_text(encoding="utf-8")
        planning = (
            ROOT / "skills/research-visuals/references/figure-planning.md"
        ).read_text(encoding="utf-8")

        self.assertIn("references/visual-and-text-rules.md", body)
        self.assertIn("不能因从图中删除就机械转移到图注或正文", visual_rules)
        self.assertIn("不把它自动转移到图注或正文", planning)
        for fragment in (
            "会改变科学解释的重要局限",
            "阴性或不利结果",
            "伦理合规披露",
            "期刊强制信息",
        ):
            self.assertIn(fragment, visual_rules)


    def test_vendored_figure_references_match_reviewed_snapshots(self) -> None:
        external = ROOT / "skills" / "research-visuals" / "references" / "external"
        expected = {
            "academic-figure-skill/figure-contract.md":
                "f67fab86c84069368988cf49b699b901758bc04dbc98a69d22fd62ee3e3692c6",
            "academic-figure-skill/multipanel-layout.md":
                "c6494e4e086ed006f379cc6f126514aba1ea6c4de3b10e98f55c280a2c57b1bc",
            "academic-figure-generator/academic-figure-prompt-upstream.md":
                "6d84103d20c43dbf46c97f0aea99867bd7675599885901390860da35a9033e47",
        }
        for relative, digest in expected.items():
            actual = hashlib.sha256((external / relative).read_bytes()).hexdigest()
            self.assertEqual(actual, digest, relative)

    def test_external_source_local_override_paths_exist(self) -> None:
        references = ROOT / "skills" / "research-visuals" / "references"
        source = (references / "external" / "SOURCE.md").read_text(encoding="utf-8")
        for filename in (
            "figure-planning.md",
            "research-figure-patterns.md",
            "prompt-recipes.md",
        ):
            self.assertIn(f"`../{filename}`", source)
            self.assertTrue((references / filename).is_file(), filename)


if __name__ == "__main__":
    unittest.main()
