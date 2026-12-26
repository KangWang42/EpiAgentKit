import importlib.util
import re
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "scan_placeholders", ROOT / "skills/academic-publishing/scripts/scan_placeholders.py"
)
scan_placeholders = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = scan_placeholders
SPEC.loader.exec_module(scan_placeholders)


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def r_code(text: str) -> str:
    return "\n".join(re.findall(r"```r\n(.*?)```", text, flags=re.S))


class StatisticalReferenceTests(unittest.TestCase):
    def test_survival_reference_avoids_known_errors(self) -> None:
        survival = read("skills/r-biostats/references/survival.md")
        self.assertNotIn("P > 0.05 表示满足", survival)
        self.assertIn("plot(zph)", survival)
        self.assertIn("quantile(fit, probs = 0.5)", survival)
        self.assertNotIn('summary(fit)$table[, "median"]', survival)
        self.assertIn("tt = function(x, t, ...)", survival)
        self.assertIn("病因别 Cox", survival)
        self.assertIn("删失为第一水平", survival)

    def test_meta_reference_reports_heterogeneity_without_fixed_cutoffs(self) -> None:
        meta = read("skills/r-biostats/references/meta.md")
        self.assertNotRegex(meta, r"I²\s*>\s*50%\s*[:：]")
        self.assertIn("prediction = TRUE", meta)
        self.assertIn('method.random.ci = "HK"', meta)
        self.assertIn("k.min = 10", meta)

    def test_mediation_reference_states_identification_assumptions(self) -> None:
        mediation = read("skills/r-biostats/references/mediation.md")
        self.assertIn("无未测混杂", mediation)
        self.assertIn("exposure * mediator", mediation)
        self.assertIn("medsens", mediation)
        self.assertIn("方向相反", mediation)

    def test_prognostic_code_runs_with_required_arguments(self) -> None:
        code = r_code(read("skills/r-biostats/references/prognostic-models.md"))
        self.assertIn("x = TRUE", code)
        self.assertNotRegex(code, r"~\s*\.\s*,\s*data")
        self.assertNotIn("VIF>10", code)
        self.assertNotIn("win <- win", code)

    def test_regression_reference_distinguishes_or_from_rr(self) -> None:
        regression = read("skills/r-biostats/references/regression.md")
        self.assertIn('family = poisson(link = "log")', regression)
        self.assertIn("sandwich::vcovHC", regression)

    def test_visualization_uses_shared_figure_helpers(self) -> None:
        code = r_code(read("skills/r-biostats/references/visualization.md"))
        self.assertNotIn("geom_errorbarh(", code)
        self.assertIn('orientation = "y"', code)
        self.assertIn("theme_pub(", code)
        self.assertIn("ragg::agg_png", code)
        self.assertNotIn("theme_cn", code)


class CodeStyleTests(unittest.TestCase):
    def test_code_style_teaches_current_tidyverse_idioms(self) -> None:
        style = read("skills/r-biostats/references/code-style.md")
        for fragment in (
            "新脚本使用原生管道 `|>`",
            ".by = ",
            "list_rbind()",
            "possibly(",
            "pmap()",
            "nest(.by = ",
            "broom::tidy()",
            'relationship = "many-to-one"',
            'unmatched = c("error", "drop")',
            "col_types",
            "styler::style_file",
        ):
            self.assertIn(fragment, style)

    def test_left_join_unmatched_semantics_are_stated_correctly(self) -> None:
        style = read("skills/r-biostats/references/code-style.md")
        self.assertIn("`left_join()` 的 `unmatched = \"error\"` 检查的是查找表中未被使用的键", style)

    def test_code_examples_do_not_use_superseded_functions(self) -> None:
        code = r_code(read("skills/r-biostats/references/code-style.md"))
        for superseded in ("map_dfr(", "sapply(", "gather(", "spread(", "ifelse(", "%>%"):
            self.assertNotIn(superseded, code)


class RevisionInvariantTests(unittest.TestCase):
    def test_added_causal_wording_requires_review_but_weakening_passes(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "check_revision_invariants", ROOT / "skills/academic-humanizer/scripts/check_revision_invariants.py"
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        related = "吸烟与死亡风险相关（HR 1.45）。Smoking was associated with mortality."
        causal = "吸烟导致死亡风险升高（HR 1.45）。Smoking leads to mortality."
        strengthened = module.compare_texts(related, causal)
        self.assertEqual(strengthened["status"], "REVIEW_REQUIRED")
        added = {item["value"] for item in strengthened["categories"]["claim_strength"]["added"]}
        self.assertEqual(added, {"导致", "leads to"})
        self.assertEqual(module.compare_texts(causal, related)["status"], "PASS")


class PythonAndDesignTests(unittest.TestCase):
    def test_python_code_style_is_linked_and_guards_merges(self) -> None:
        self.assertIn("references/code-style.md", read("skills/python-biostats/SKILL.md"))
        style = read("skills/python-biostats/references/code-style.md")
        for fragment in ('validate="many_to_one"', "indicator=True", "observed=True", 'cov_type="HC0"', "dtype="):
            self.assertIn(fragment, style)

    def test_study_design_covers_target_trial_and_dag(self) -> None:
        self.assertIn("观察性研究的因果设计", read("skills/epi-study-design/SKILL.md"))
        spec = read("skills/epi-study-design/references/protocol-sap-specification.md")
        for fragment in ("目标试验", "永恒时间偏倚", "新用户设计", "DAG", "E 值"):
            self.assertIn(fragment, spec)


class SensitivityAnalysisProportionTests(unittest.TestCase):
    REFERENCE = "skills/biostat-principles/references/sensitivity-analysis.md"

    def test_selection_and_space_rules_have_single_source(self) -> None:
        reference = read(self.REFERENCE)
        for fragment in (
            "能否指出被检验的假设",
            "是否回答同一个问题",
            "结果是否可能不同",
            "结果不同时是否难以取舍",
            "不是每篇论文的必备部分",
            "结果不一致时必须展开",
            "10.1186/1471-2288-14-11",
        ):
            self.assertIn(fragment, reference)
        self.assertIn("references/sensitivity-analysis.md", read("skills/biostat-principles/SKILL.md"))

    def test_callers_link_the_source_and_links_resolve(self) -> None:
        for relative in (
            "skills/epi-study-design/SKILL.md",
            "skills/epi-study-design/references/protocol-sap-specification.md",
            "skills/academic-publishing/SKILL.md",
            "skills/academic-publishing/references/section-content-playbook.md",
            "skills/academic-publishing/references/statistical-reporting.md",
            "skills/graduate-opening-report/SKILL.md",
            "skills/graduate-opening-report/references/full-report-blueprint.md",
            "skills/manuscript-peer-review/references/review-criteria.md",
        ):
            path = ROOT / relative
            links = re.findall(r"[(`]((?:\.\./)+biostat-principles/references/sensitivity-analysis\.md)[)`]", read(relative))
            self.assertTrue(links, relative)
            for link in links:
                self.assertTrue((path.parent / link).resolve().is_file(), f"{relative}: {link}")

    def test_sensitivity_analysis_is_not_a_mandatory_section(self) -> None:
        self.assertNotIn(
            "敏感性和稳健性分析", read("skills/epi-study-design/references/protocol-sap-specification.md")
        )
        self.assertNotIn("缺失与敏感性分析", read("skills/graduate-opening-report/SKILL.md"))
        blueprint = read("skills/graduate-opening-report/references/full-report-blueprint.md")
        self.assertNotIn("缺失与敏感性约", blueprint)
        self.assertIn("不单设小节", blueprint)

    def test_discordant_results_still_reach_the_main_text(self) -> None:
        for relative in (
            "skills/academic-publishing/references/section-content-playbook.md",
            "skills/academic-publishing/references/statistical-reporting.md",
        ):
            self.assertRegex(read(relative), r"与主分析不一致的(项目|敏感性分析结果)", relative)
        self.assertIn(
            "预设了敏感性分析时，其结果不改变方向和大致大小",
            read("skills/epi-project-audit/references/claim-calibration.md"),
        )


class FileSkillEntryTests(unittest.TestCase):
    def test_pptx_exposes_editing_and_rendering_tools(self) -> None:
        pptx = read("skills/pptx/SKILL.md")
        for fragment in ("editing.md", "render_slides.ps1", "add_slide.py", "clean.py"):
            self.assertIn(fragment, pptx)
        editing = read("skills/pptx/editing.md")
        self.assertNotIn("USE VARIED LAYOUTS", editing)
        self.assertNotIn("Use the Edit tool", editing)

    def test_xlsx_is_not_triggered_by_reading_analysis_csv(self) -> None:
        self.assertIn("统计分析中读入 CSV 数据不触发", read("skills/xlsx/SKILL.md"))

    def test_orphan_resources_have_workflow_entries(self) -> None:
        self.assertIn("thesis-formatting.md", read("skills/academic-publishing/SKILL.md"))
        self.assertIn("(templates.md)", read("skills/epi-project-audit/references/delivery.md"))
        self.assertIn("archive_deliverables.py", read("skills/project-init/references/project-hygiene.md"))
        self.assertIn("scripts/fig_setup.R", read("skills/publication-figures/SKILL.md"))


class PlaceholderScanTests(unittest.TestCase):
    def test_scan_finds_current_and_legacy_markers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            draft = Path(temporary) / "draft.md"
            draft.write_text(
                "伦理 [待补充：批号]\n引文[待补充引用]\n[待核验：方向]\n旧 [待确认] [ref] TODO\n"
                "IRB [NEED CONFIRMATION: number]\n正常引用 [1]\n",
                encoding="utf-8",
            )
            findings, errors = scan_placeholders.scan([draft])
        self.assertEqual(errors, [])
        kinds = [item["kind"] for item in findings]
        self.assertEqual(
            kinds,
            ["missing_info", "pending_citation", "unverified", "unverified", "legacy_ref", "todo", "need_confirmation"],
        )

    def test_scan_reads_docx_text(self) -> None:
        import zipfile

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "paper.docx"
            body = (
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>基金 [待补充：基金号]</w:t></w:r></w:p></w:body></w:document>"
            )
            with zipfile.ZipFile(path, "w") as package:
                package.writestr("word/document.xml", body)
            findings, errors = scan_placeholders.scan([path])
        self.assertEqual(errors, [])
        self.assertEqual([item["marker"] for item in findings], ["[待补充：基金号]"])

    def test_placeholder_convention_has_single_definition(self) -> None:
        publishing = read("skills/academic-publishing/SKILL.md")
        self.assertIn("`[待补充：内容]`", publishing)
        self.assertIn("scripts/scan_placeholders.py", publishing)
        for relative in (
            "skills/academic-publishing/references/chinese-thesis.md",
            "skills/academic-publishing/references/statistical-reporting.md",
            "skills/academic-publishing/references/review-killers.md",
        ):
            body = read(relative)
            self.assertNotIn("[ref]", body, relative)
            self.assertNotIn("[待确认]", body, relative)


class MixedMethodsAndRevisionHardeningTests(unittest.TestCase):
    def test_mixed_methods_reference_is_conditionally_linked_and_complete(self) -> None:
        publishing = read("skills/academic-publishing/SKILL.md")
        self.assertIn("references/method-mixed-methods.md", publishing)
        mm = read("skills/academic-publishing/references/method-mixed-methods.md")
        for fragment in (
            "GRAMMS",
            "COREQ",
            "聚敛式",
            "解释性序列",
            "质性受访者一般资料表",
            "直接引语",
            "Joint Display",
            "证据空缺",
        ):
            self.assertIn(fragment, mm)

    def test_timeline_omnibus_and_concise_rebuttal_rules_exist(self) -> None:
        killers = read("skills/academic-publishing/references/review-killers.md")
        self.assertIn("伦理审批时间与资料收集时序", killers)
        self.assertIn("资料收集结束后才发表的文献", killers)
        self.assertIn("测量构念及统计口径", killers)

        stats = read("skills/academic-publishing/references/statistical-reporting.md")
        self.assertIn("总体检验", stats)
        self.assertIn("单个哑变量的", stats)
        self.assertIn("效应最强", stats)
        self.assertIn("唯一取数问卷", stats)

        sub = read("skills/academic-publishing/references/submission-materials.md")
        self.assertIn("one compact paragraph per reviewer point", sub)
        self.assertIn("hidden-comments rendered print view", sub)


if __name__ == "__main__":
    unittest.main()
