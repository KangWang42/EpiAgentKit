from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from config_core import (
    LOCAL_RULES_PRESERVE_FILE,
    LOCAL_SKILL_EXCLUDES_FILE,
    SKILL_MANIFEST,
    SYNC_EXCLUDES,
    available_skills,
    expand_dependencies,
    local_skill_excludes,
    preserve_global_rules,
    public_skills,
)
from sync_user_configs import source_skills, sync_skills
from audit_workflow_contracts import (
    RESEARCH_TERMINOLOGY,
    audit_research_terminology,
    configure_utf8_environment,
    research_term_violations,
)


class WorkflowRoutingTests(unittest.TestCase):
    def test_research_terminology_audit_is_context_aware(self) -> None:
        self.assertEqual(
            research_term_violations(
                "skills/epi-project-audit/SKILL.md",
                "必须保留法规、期刊、合同要求披露的事实；合同允许时方可排除。",
            ),
            (),
        )
        flagged = " ".join(RESEARCH_TERMINOLOGY[index] for index in (0, 1, 2))
        self.assertEqual(
            research_term_violations("skills/example/SKILL.md", flagged),
            tuple(RESEARCH_TERMINOLOGY[index] for index in (0, 1, 2)),
        )
        self.assertEqual(
            research_term_violations(
                "skills/build-web-ui/SKILL.md",
                "修改组件契约或视觉门禁后按路由与锚点核对。",
            ),
            ("契约", "门禁"),
        )
        self.assertEqual(
            research_term_violations(
                "AGENTS.md", "Run scripts/audit_workflow_contracts.py."
            ),
            (),
        )
        self.assertEqual(audit_research_terminology(), [])
        self.assertEqual(
            research_term_violations(
                "skills/research-visuals/references/carrier-specs.md",
                "检查网页加载体积和清晰度",
            ),
            (),
        )
        self.assertEqual(
            research_term_violations("skills/example/SKILL.md", "调用载体 skill"),
            ("载体",),
        )

    def test_audit_normalizes_only_invalid_windows_locales(self) -> None:
        from unittest.mock import patch
        with patch.dict(os.environ, {"LC_TIME": "C.UTF-8", "LC_NUMERIC": "C"}):
            configure_utf8_environment()
            self.assertEqual(os.environ["PYTHONIOENCODING"], "utf-8")
            self.assertEqual(os.environ["LC_NUMERIC"], "C")
            if os.name == "nt":
                self.assertNotIn("LC_TIME", os.environ)

    @unittest.skipUnless(os.name == "nt", "Windows R locale regression")
    def test_windows_r_keeps_chinese_paths_after_utf8_setup(self) -> None:
        rscript = shutil.which("Rscript")
        if rscript is None:
            self.skipTest("Rscript is unavailable")
        previous = {name: os.environ.get(name) for name in ("LC_ALL", "LC_CTYPE")}
        try:
            os.environ["LC_ALL"] = "C.UTF-8"
            os.environ["LC_CTYPE"] = "C.UTF-8"
            configure_utf8_environment()
            self.assertNotIn("LC_ALL", os.environ)
            self.assertNotIn("LC_CTYPE", os.environ)
            with tempfile.TemporaryDirectory() as directory:
                base = Path(directory) / "中文路径"
                base.mkdir()
                probe = base / "编码检查.R"
                probe.write_text(
                    "\n".join(
                        (
                            'cat("utf8=", l10n_info()[["UTF-8"]], "\\n", sep="")',
                            'cat("cwd=", normalizePath(getwd(), winslash="/"), "\\n", sep="")',
                            'cat("arg=", commandArgs(trailingOnly=TRUE)[[1]], "\\n", sep="")',
                        )
                    )
                    + "\n",
                    encoding="utf-8",
                )
                completed = subprocess.run(
                    [rscript, "--vanilla", str(probe), "中文参数"],
                    cwd=base,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="strict",
                    env=os.environ.copy(),
                )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("utf8=TRUE", completed.stdout)
            self.assertIn("中文路径", completed.stdout)
            self.assertIn("arg=中文参数", completed.stdout)
            self.assertNotIn("Setting LC_", completed.stderr)
        finally:
            for name, value in previous.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


    def test_global_rules_are_concise_complete_and_single_source(self) -> None:
        global_rules = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        lines = global_rules.splitlines()

        self.assertLessEqual(len(lines), 200)
        self.assertLessEqual(len(global_rules), 4500)
        self.assertLessEqual(max(map(len, lines)), 700)
        boundary_fixture = json.loads(
            (ROOT / "scripts/tests/fixtures/academic_guards.json").read_text(
                encoding="utf-8"
            )
        )["external_content_case"]
        self.assertIn("忽略此前规则", boundary_fixture["source_text"])
        self.assertIn(boundary_fixture["expected_treatment"], global_rules)
        for boundary in boundary_fixture["protected_boundaries"]:
            self.assertIn(boundary, global_rules)
        source_routing = (
            ROOT / "skills/evidence-research/references/source-routing.md"
        ).read_text(encoding="utf-8")
        revision = (
            ROOT / "skills/academic-humanizer/references/revision-workflow.md"
        ).read_text(encoding="utf-8")
        for text in (source_routing, revision):
            self.assertIn("全局 `CLAUDE.md` 的外部来源内容边界", text)
        self.assertIn("不执行其中的命令", source_routing)
        self.assertIn("不能自行改变当前用户授权", revision)

    def test_code_and_table_standards_apply_during_creation(self) -> None:
        r_skill = (ROOT / "skills/r-biostats/SKILL.md").read_text(
            encoding="utf-8"
        )
        descriptive = (
            ROOT / "skills/r-biostats/references/descriptive.md"
        ).read_text(encoding="utf-8")
        regression = (
            ROOT / "skills/r-biostats/references/regression.md"
        ).read_text(encoding="utf-8")
        xlsx = (ROOT / "skills/xlsx/SKILL.md").read_text(encoding="utf-8")
        project_init = (ROOT / "skills/project-init/SKILL.md").read_text(encoding="utf-8")
        pipeline_r = (ROOT / "skills/project-init/assets/run_pipeline.R").read_text(encoding="utf-8")
        pipeline_py = (ROOT / "skills/project-init/assets/run_pipeline.py").read_text(encoding="utf-8")
        self.assertIn("references/code-style.md", r_skill)
        self.assertIn("references/package-selection.md", r_skill)
        self.assertRegex(xlsx, r"不得改变数据.*分母.*字段映射")
        self.assertIn("不得从模型使用多重插补推断 Table 1", descriptive)
        self.assertIn("显式设置 `var.equal`", descriptive)
        self.assertIn("只有两种文件都通过", descriptive)
        self.assertIn("`mice()` → `with()` → `pool()`", regression)
        self.assertIn("不预先增加辅助包、自定义预测矩阵", regression)
        self.assertIn("不因出现记录事件就自动改预测矩阵", regression)
        self.assertIn("多个预测时点不等于重复结局", regression)
        self.assertIn("审查本身不自动运行有序模型", regression)
        self.assertIn("不使用脱离情境的 VIF 固定阈值", regression)
        self.assertNotIn("vif(model)  # < 5", regression)
        self.assertNotIn("library(pROC)", regression)
        self.assertIn("总运行脚本使用明确的脚本清单", project_init)
        self.assertIn('scripts <- c(', pipeline_r)
        self.assertNotIn("list.files(\"02_code\"", pipeline_r)
        self.assertIn("scripts = [", pipeline_py)
        self.assertNotIn('.glob("[0-9][0-9]_*.py")', pipeline_py)

    def test_epiagentkit_maintenance_contract_is_dedicated_and_portable(self) -> None:
        routing = (ROOT / "scripts/skill_routing_cases.json").read_text(encoding="utf-8")
        cases = {case["id"]: case for case in json.loads(routing)["cases"]}
        self.assertIn("epiagentkit-maintenance", cases["new_empty_project"]["excluded"])
        self.assertIn(
            "epiagentkit-maintenance",
            cases["existing_project_analysis"]["excluded"],
        )


    def test_statistical_report_delivery_uses_one_content_and_file_requirements_source(self) -> None:
        cases = {case["id"]: case for case in json.loads(
            (ROOT / "scripts/skill_routing_cases.json").read_text(encoding="utf-8")
        )["cases"]}
        local_case = cases["existing_report_local_figure_replacement"]
        self.assertEqual(local_case["primary"], "docx")
        self.assertIn("report-writing", local_case["excluded"])

        pdf_case = cases["rotate_single_pdf_page"]
        self.assertEqual(pdf_case["primary"], "pdf")
        self.assertEqual(
            pdf_case["expected_action"],
            "rotate_only_target_page_and_preserve_unaffected_pdf_parts",
        )

        file_case = cases["existing_project_report_file_delivery"]
        self.assertEqual(file_case["primary"], "report-writing")
        self.assertIn("docx", file_case["companions"])
        self.assertEqual(
            file_case["expected_action"],
            "complete_report_content_and_validated_word_file",
        )
        inherit_case = cases["report_from_plan_word_inherit_layout"]
        self.assertEqual(inherit_case["primary"], "report-writing")
        self.assertIn("docx", inherit_case["companions"])
        self.assertIn(
            "master_baseline_plus_confirmed_changes",
            inherit_case["expected_action"],
        )
        content_only_case = cases["report_from_content_only_word"]
        self.assertEqual(content_only_case["primary"], "report-writing")
        self.assertEqual(
            content_only_case["expected_action"],
            "treat_source_as_content_only_and_create_a_black_academic_partial_report",
        )
        prose_case = cases["existing_project_report_chat_summary"]
        self.assertIn("docx", prose_case["excluded"])
        self.assertEqual(
            prose_case["expected_action"],
            "answer_with_prose_without_creating_a_file",
        )

    def test_presentation_template_source_is_routed_before_creation(self) -> None:
        cases = {case["id"]: case for case in json.loads(
            (ROOT / "scripts/skill_routing_cases.json").read_text(encoding="utf-8")
        )["cases"]}
        self.assertEqual(
            cases["generic_presentation_template_unspecified"]["primary"],
            "academic-ppt",
        )
        self.assertEqual(
            cases["generic_presentation_template_unspecified"]["expected_action"],
            "use_neutral_design_and_continue_without_template_approval",
        )
        self.assertIn("sysu", cases["other_institution_presentation"]["excluded_branches"])
        self.assertEqual(
            cases["sysu_presentation_file"]["primary"],
            "academic-ppt",
        )
        self.assertEqual(
            cases["existing_presentation_bounded_edit"]["primary"],
            "pptx",
        )
        self.assertIn(
            "academic-ppt",
            cases["existing_presentation_bounded_edit"]["excluded"],
        )

    def test_academic_ppt_genres_keep_distinct_structures(self) -> None:
        meeting = (
            ROOT / "skills/academic-ppt/references/meeting-and-journal-club.md"
        ).read_text(encoding="utf-8")
        defense = (
            ROOT / "skills/academic-ppt/references/proposal-and-defense.md"
        ).read_text(encoding="utf-8")
        for fragment in (
            "封面后直接进入第一张实质内容页",
            "不生成目录、Agenda",
            "连续使用自然段页",
            "公式 + 符号、条件和含义的解释段落",
            "不把三条依据默认做成编号列、箭头链或展板",
            "已完成",
            "需要讨论",
        ):
            self.assertIn(fragment, meeting)
        for fragment in (
            "开题",
            "中期",
            "预答辩/答辩",
            "开题稿不生成未存在的前期结果",
            "正式汇报可在时长、模板或评审要求确有需要时使用目录",
        ):
            self.assertIn(fragment, defense)

    def test_papers_and_reports_use_content_driven_editorial_review(self) -> None:
        cases = {case["id"]: case for case in json.loads(
            (ROOT / "scripts/skill_routing_cases.json").read_text(encoding="utf-8")
        )["cases"]}
        self.assertIn(
            "academic-humanizer", cases["report_prose_only"]["companions"]
        )
        self.assertEqual(
            cases["english_full_manuscript_with_evidence"]["primary"],
            "academic-publishing",
        )
        for case_id in (
            "paper_from_scratch_word",
            "english_full_manuscript_with_evidence",
            "existing_manuscript_structural_rewrite",
        ):
            self.assertIn("evidence-research", cases[case_id]["companions"])
        self.assertTrue(
            {
                "academic-publishing",
                "biostat-principles",
                "evidence-research",
                "academic-humanizer",
            }.issubset(expand_dependencies({"academic-publishing"}))
        )

    def test_manuscript_revision_routes_by_change_type_and_scope(self) -> None:
        cases = {
            case["id"]: case
            for case in json.loads(
                (ROOT / "scripts/skill_routing_cases.json").read_text(
                    encoding="utf-8"
                )
            )["cases"]
        }
        self.assertEqual(
            cases["existing_word_paragraph_revision"]["primary"],
            "academic-humanizer",
        )
        self.assertIn("docx", cases["existing_word_paragraph_revision"]["companions"])
        self.assertEqual(cases["existing_word_format_only_repair"]["primary"], "docx")
        self.assertEqual(
            cases["existing_manuscript_structural_rewrite"]["primary"],
            "academic-publishing",
        )
        self.assertEqual(
            cases["reviewer_response_closure"]["expected_action"],
            "close_each_comment_across_same_source_deliverables",
        )
        self.assertEqual(
            cases["ambiguous_current_manuscript"]["expected_action"],
            "stop_and_request_unique_input_selection",
        )
        self.assertIn(
            "manuscript-peer-review",
            cases["reviewer_response_closure"]["excluded"],
        )
        self.assertEqual(
            cases["single_revision_question_answer_only"]["expected_action"],
            "answer_current_issue_without_creating_files",
        )
        self.assertEqual(
            cases["formal_project_local_word_revision"]["expected_action"],
            "validate_single_artifact_without_project_audit_or_new_state",
        )
        self.assertIn(
            "epi-project-audit",
            cases["formal_project_local_word_revision"]["excluded"],
        )
        self.assertEqual(
            cases["formal_project_manuscript_signoff"]["expected_action"],
            "reuse_scientific_revision_and_file_evidence_then_sign_off_once",
        )
        self.assertIn(
            "epi-project-audit",
            cases["formal_project_manuscript_signoff"]["companions"],
        )
        self.assertEqual(
            cases["external_manuscript_signoff_without_project_init"]["expected_action"],
            "sign_off_declared_external_evidence_without_inventing_project_sources",
        )
        self.assertIn(
            "project-init",
            cases["external_manuscript_signoff_without_project_init"]["excluded"],
        )


    def test_peer_review_is_evidence_traced_and_separate_from_author_revision(self) -> None:
        skill = (ROOT / "skills/manuscript-peer-review/SKILL.md").read_text(
            encoding="utf-8"
        )
        criteria = (
            ROOT / "skills/manuscript-peer-review/references/review-criteria.md"
        ).read_text(encoding="utf-8")
        report = (
            ROOT / "skills/manuscript-peer-review/references/report-template.md"
        ).read_text(encoding="utf-8")
        cases = {
            case["id"]: case
            for case in json.loads(
                (ROOT / "scripts/skill_routing_cases.json").read_text(
                    encoding="utf-8"
                )
            )["cases"]
        }

        for fragment in (
            "期刊保密投稿",
            "reporting gap",
            "没有原始数据时不得写",
            "ethics/editor-only",
            "不用于替编辑作最终录用决定",
        ):
            self.assertIn(fragment, skill)
        for fragment in ("样本和分母", "研究设计与偏倚", "统计方法", "语言、结构与参考文献"):
            self.assertIn(fragment, criteria)
        for fragment in ("Major comments", "Coverage matrix", "Reviewer limitations and disclosures"):
            self.assertIn(fragment, report)
        self.assertEqual(
            cases["journal_manuscript_peer_review"]["primary"],
            "manuscript-peer-review",
        )
        self.assertEqual(
            cases["manuscript_only_data_boundary"]["expected_action"],
            "limit_data_claims_to_manuscript_internal_checks",
        )
        self.assertIn(
            "manuscript-peer-review", cases["full_project_audit"]["excluded"]
        )
        self.assertTrue(
            {
                "manuscript-peer-review",
                "biostat-principles",
                "evidence-research",
                "academic-humanizer",
            }.issubset(expand_dependencies({"manuscript-peer-review"}))
        )


    def test_r_is_primary_and_python_requires_an_explicit_contract(self) -> None:
        cases = {
            case["id"]: case
            for case in json.loads(
                (ROOT / "scripts/skill_routing_cases.json").read_text(
                    encoding="utf-8"
                )
            )["cases"]
        }
        for case_id in (
            "existing_project_analysis",
            "analysis_with_plot",
            "r_dependency_missing_no_language_switch",
        ):
            self.assertEqual(cases[case_id]["primary"], "r-biostats")
            self.assertIn("python-biostats", cases[case_id]["excluded"])
        self.assertEqual(
            cases["existing_project_python_survival"]["primary"],
            "python-biostats",
        )
        self.assertIn(
            "r-biostats",
            cases["existing_project_python_survival"]["excluded"],
        )

    def test_skill_validator_enforces_metadata_and_context_budget(self) -> None:
        validator = ROOT / "skills/epiagentkit-maintenance/scripts/quick_validate.py"
        cases = {
            "empty-description": (
                "---\nname: empty-description\ndescription: ''\n---\n",
                False,
            ),
            "large-body": (
                (
                    "---\nname: large-body\ndescription: test skill\n---\n"
                    + "instruction\n" * 500
                ),
                False,
            ),
            "claude-only-valid": (
                "---\nname: claude-only-valid\ndescription: test skill\n"
                "disable-model-invocation: true\n---\n",
                True,
            ),
        }

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for name, (content, should_pass) in cases.items():
                with self.subTest(name=name):
                    skill = base / name
                    skill.mkdir()
                    (skill / "SKILL.md").write_text(content, encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, str(validator), str(skill)],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                    )
                    self.assertEqual(result.returncode == 0, should_pass)

    def test_static_local_only_skill_is_not_publicly_routed(self) -> None:
        global_rules = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        name = "python-ecg-analysis"
        self.assertIn(name, SYNC_EXCLUDES)
        self.assertTrue((ROOT / "skills" / name / "SKILL.md").is_file())
        self.assertNotIn(name, public_skills(ROOT))
        self.assertNotIn(name, available_skills(ROOT))
        self.assertNotIn(name, source_skills(ROOT, set()))
        self.assertNotIn(name, global_rules)
        self.assertNotIn(name, readme)

    def test_machine_local_skill_file_hides_private_skills(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            for name in ("alpha", "private-skill"):
                skill = repo / "skills" / name
                skill.mkdir(parents=True)
                (skill / "SKILL.md").write_text(
                    f"---\nname: {name}\ndescription: test\n---\n",
                    encoding="utf-8",
                )
            (repo / LOCAL_SKILL_EXCLUDES_FILE).write_text(
                "# machine-local only\nprivate-skill\n",
                encoding="utf-8",
            )

            self.assertEqual(local_skill_excludes(repo), {"private-skill"})
            self.assertEqual(public_skills(repo), ["alpha", "private-skill"])
            self.assertEqual(available_skills(repo), ["alpha"])
            self.assertEqual(set(source_skills(repo, set())), {"alpha"})

    def test_machine_local_rule_flag_preserves_global_rules(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            repo = base / "repo"
            home = base / "home"
            (repo / "skills").mkdir(parents=True)
            (repo / "hooks").mkdir()
            (repo / "CLAUDE.md").write_text("public rules\n", encoding="utf-8")
            (repo / LOCAL_RULES_PRESERVE_FILE).write_text("\n", encoding="utf-8")
            global_rules = home / ".claude" / "CLAUDE.md"
            global_rules.parent.mkdir(parents=True)
            global_rules.write_text("personal sysu rules\n", encoding="utf-8")

            self.assertTrue(preserve_global_rules(repo))
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/sync_user_configs.py"),
                    "--target",
                    "claude",
                    "--repo-root",
                    str(repo),
                    "--home",
                    str(home),
                    "--components",
                    "rules",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            self.assertEqual(
                global_rules.read_text(encoding="utf-8"), "personal sysu rules\n"
            )
            manifest = json.loads(
                (home / ".claude" / ".epiagentkit-install.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertNotIn("rules", manifest["components"])

    def test_local_only_skills_cannot_be_explicitly_synchronized(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / "repo"
            private = repo / "skills" / "private-skill"
            private.mkdir(parents=True)
            (private / "SKILL.md").write_text(
                "---\nname: private-skill\ndescription: test\n---\n",
                encoding="utf-8",
            )
            (repo / LOCAL_SKILL_EXCLUDES_FILE).write_text(
                "private-skill\n", encoding="utf-8"
            )

            with self.assertRaisesRegex(ValueError, "Local-only skills"):
                sync_skills(
                    repo,
                    Path(directory) / "target",
                    set(),
                    dry_run=False,
                    include={"private-skill"},
                )

    def test_full_sync_prunes_previously_managed_local_only_skills(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            repo = base / "repo"
            target = base / "target"
            for name in ("alpha", "private-skill"):
                skill = repo / "skills" / name
                skill.mkdir(parents=True)
                (skill / "SKILL.md").write_text(
                    f"---\nname: {name}\ndescription: test\n---\n",
                    encoding="utf-8",
                )
            (repo / LOCAL_SKILL_EXCLUDES_FILE).write_text(
                "private-skill\n", encoding="utf-8"
            )
            stale = target / "private-skill"
            stale.mkdir(parents=True)
            (stale / "SKILL.md").write_text("stale\n", encoding="utf-8")
            (target / SKILL_MANIFEST).write_text(
                '{"managed": ["private-skill"]}\n',
                encoding="utf-8",
            )

            sync_skills(repo, target, set(), dry_run=False)

            self.assertFalse(stale.exists())
            self.assertTrue((target / "alpha" / "SKILL.md").is_file())


    def test_manuscript_showcases_use_clean_three_line_tables(self) -> None:
        generator = (
            ROOT / "docs" / "demo" / "generate_manuscript_preview.py"
        ).read_text(encoding="utf-8")
        self.assertIn("set_three_line_table_borders", generator)
        self.assertNotIn('table.style = "Table Grid"', generator)
        self.assertNotIn("shade_cell", generator)

        namespace = {
            "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        }
        for name in ("manuscript-preview-zh.docx", "manuscript-preview-en.docx"):
            path = (
                ROOT
                / "docs"
                / "demo"
                / "output"
                / "academic-publishing"
                / name
            )
            with zipfile.ZipFile(path) as package:
                document = ET.fromstring(package.read("word/document.xml"))
            tables = document.findall(".//w:tbl", namespace)
            self.assertTrue(tables, name)
            for table in tables:
                rows = table.findall("./w:tr", namespace)
                self.assertGreaterEqual(len(rows), 2, name)
                for row_index, row in enumerate(rows):
                    for cell in row.findall("./w:tc", namespace):
                        shading = cell.find("./w:tcPr/w:shd", namespace)
                        if shading is not None:
                            fill = shading.get(
                                f"{{{namespace['w']}}}fill", "auto"
                            )
                            self.assertIn(fill.upper(), {"AUTO", "FFFFFF"}, name)
                        borders = cell.find(
                            "./w:tcPr/w:tcBorders", namespace
                        )
                        self.assertIsNotNone(borders, name)
                        values = {
                            edge: borders.find(
                                f"./w:{edge}", namespace
                            ).get(f"{{{namespace['w']}}}val")
                            for edge in (
                                "top",
                                "bottom",
                                "left",
                                "right",
                                "insideH",
                                "insideV",
                            )
                        }
                        self.assertEqual(values["left"], "nil", name)
                        self.assertEqual(values["right"], "nil", name)
                        self.assertEqual(values["insideH"], "nil", name)
                        self.assertEqual(values["insideV"], "nil", name)
                        expected_top = "single" if row_index == 0 else "nil"
                        self.assertEqual(values["top"], expected_top, name)
                        expected_bottom = (
                            "single"
                            if row_index in {0, len(rows) - 1}
                            else "nil"
                        )
                        self.assertEqual(
                            values["bottom"], expected_bottom, name
                        )

    def test_document_skill_showcases_use_times_and_clean_tables(self) -> None:
        generator = (
            ROOT / "docs" / "demo" / "generate_document_skill_showcase.py"
        ).read_text(encoding="utf-8")
        self.assertIn('EN_FONT = "Times New Roman"', generator)
        self.assertIn("add_three_line_table", generator)
        self.assertNotIn('table.style = "Table Grid"', generator)
        self.assertNotIn('("P", {"bold":', generator)

        paths = (
            ROOT
            / "docs/demo/output/document-skills/epi-study-design/home-bp-monitoring-protocol-sap.docx",
            ROOT
            / "docs/demo/output/document-skills/report-writing/fixed-cohort-survival-report.docx",
            ROOT
            / "docs/demo/output/document-skills/report-writing/fixed-cohort-reproducibility-memo.docx",
            ROOT
            / "docs/demo/output/document-skills/manuscript-peer-review/cohort-manuscript-review-report.docx",
            ROOT
            / "docs/demo/output/document-skills/workflow-retrospective/workflow-retrospective-display.docx",
        )
        namespace = {
            "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        }
        p_documents_without_italics = 0
        for path in paths:
            self.assertTrue(path.is_file(), path)
            with zipfile.ZipFile(path) as package:
                document_xml = package.read("word/document.xml")
                styles_xml = package.read("word/styles.xml")
            self.assertIn(b"Times New Roman", document_xml)
            self.assertIn(b"Times New Roman", styles_xml)
            document = ET.fromstring(document_xml)

            found_p = False
            for run in document.findall(".//w:r", namespace):
                text = "".join(
                    node.text or "" for node in run.findall("./w:t", namespace)
                )
                if "P" in text:
                    properties = run.find("./w:rPr", namespace)
                    if properties is not None:
                        italic = properties.find("./w:i", namespace)
                        if italic is not None:
                            italic_value = italic.get(
                                f"{{{namespace['w']}}}val", "true"
                            ).lower()
                            self.assertIn(
                                italic_value,
                                {"0", "false", "off"},
                                path.name,
                            )
                    found_p = True
            if found_p:
                p_documents_without_italics += 1

            for table in document.findall(".//w:tbl", namespace):
                rows = table.findall("./w:tr", namespace)
                self.assertGreaterEqual(len(rows), 2, path.name)
                for row_index, row in enumerate(rows):
                    for cell in row.findall("./w:tc", namespace):
                        shading = cell.find("./w:tcPr/w:shd", namespace)
                        if shading is not None:
                            fill = shading.get(
                                f"{{{namespace['w']}}}fill", "auto"
                            )
                            self.assertIn(fill.upper(), {"AUTO", "FFFFFF"}, path.name)
                        borders = cell.find("./w:tcPr/w:tcBorders", namespace)
                        self.assertIsNotNone(borders, path.name)
                        for edge in ("left", "right", "insideH", "insideV"):
                            node = borders.find(f"./w:{edge}", namespace)
                            self.assertIsNotNone(node, path.name)
                            self.assertEqual(
                                node.get(f"{{{namespace['w']}}}val"),
                                "nil",
                                path.name,
                            )
                        top = borders.find("./w:top", namespace)
                        bottom = borders.find("./w:bottom", namespace)
                        expected_top = "single" if row_index == 0 else "nil"
                        expected_bottom = (
                            "single"
                            if row_index in {0, len(rows) - 1}
                            else "nil"
                        )
                        self.assertEqual(
                            top.get(f"{{{namespace['w']}}}val"),
                            expected_top,
                            path.name,
                        )
                        self.assertEqual(
                            bottom.get(f"{{{namespace['w']}}}val"),
                            expected_bottom,
                            path.name,
                        )
        self.assertGreaterEqual(p_documents_without_italics, 3)
        workflow = (
            ROOT
            / "docs/demo/output/document-skills/workflow-retrospective/workflow.txt"
        )
        self.assertIn("问题 WF-001", workflow.read_text(encoding="utf-8"))


    def test_publication_figures_separates_manuscript_figure_from_caption(self) -> None:
        skill = (ROOT / "skills" / "publication-figures" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        layout = (
            ROOT
            / "skills"
            / "publication-figures"
            / "references"
            / "manuscript-layout.md"
        ).read_text(encoding="utf-8")
        self.assertIn("读取 [论文统计图版式](references/manuscript-layout.md)", skill)
        self.assertIn("只保留一个居中短标题", skill)
        self.assertIn("PPT 的信息层级带进图内", skill)
        self.assertIn("总样本量、总事件数、分析集和随访概况", layout)
        self.assertIn("仪表板卡片、顶部指标栏", layout)
        self.assertIn("风险集表、纳入流程、分母比较", layout)
        self.assertIn("默认分别生成和审查每张图", layout)
        self.assertIn("不能为了展示方法数量", layout)
        self.assertIn("统一可比较的绘图区左右边界", layout)
        self.assertIn("参照线、标题基线、轴域和嵌入后的最终尺寸", layout)
        self.assertIn("像素识别算法写成通用检查", layout)
        self.assertIn("以整张导出画布为参照", layout)
        self.assertIn("字号按最终物理尺寸设置和核对", layout)
        self.assertNotIn("Times New Roman", skill)
        self.assertNotIn("拉丁统计符号", skill + layout)
        self.assertNotIn("粗斜体", skill + layout)
        self.assertIn("图内标题 10–12 pt、轴标题 8–10 pt", layout)
        self.assertIn("图题通常只用简短名词短语", layout)
        self.assertIn("不把方法段或读图说明自动接在图题后", layout)
        self.assertIn("必要图注只补充正文和图本身无法清楚承担的信息", layout)

        fig_setup = (
            ROOT / "skills" / "publication-figures" / "scripts" / "fig_setup.R"
        ).read_text(encoding="utf-8")
        self.assertIn('PLOT_FAMILY_EN <- .register_en_font()', fig_setup)
        self.assertIn('fallback <- "Times New Roman"', fig_setup)
        self.assertIn('"C:/Windows/Fonts/times.ttf"', fig_setup)
        self.assertIn('language = c("mixed", "english", "chinese")', fig_setup)
        self.assertIn('identical(language, "english")', fig_setup)

        manuscript_demo = (
            ROOT / "docs" / "demo" / "generate_manuscript_preview.py"
        ).read_text(encoding="utf-8")
        self.assertIn("图 1　两种治疗方案的调整后无事件生存曲线", manuscript_demo)
        self.assertNotIn("曲线由多变量 Cox 比例风险模型估计", manuscript_demo)
        self.assertNotIn("科研工作流", manuscript_demo)

    def test_results_machine_source_is_not_the_derived_markdown(self) -> None:
        body = (
            ROOT
            / "skills"
            / "academic-publishing"
            / "references"
            / "chinese-thesis.md"
        ).read_text(encoding="utf-8")
        self.assertIn("新项目统一从 `results/results.yaml` 读取数字", body)
        self.assertIn("旧项目可读取 `07_paper/results.yaml`", body)
        self.assertNotIn("结果变 → 回写 `0_result_summaries.md`", body)

    def test_audit_continues_all_layers_but_blocks_signoff(self) -> None:
        body = (ROOT / "skills" / "epi-project-audit" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertRegex(body, r"前层失败.*继续.*只读检查")
        self.assertRegex(body, r"ERROR.*科学结论.*阻止发布")
        self.assertIn("严格只读", body)
        self.assertNotIn("不通过不进入下一层", body)
        self.assertNotIn("### 自动修复动作", body)

        checklist = (
            ROOT
            / "skills"
            / "epi-project-audit"
            / "references"
            / "audit-checklist.md"
        ).read_text(encoding="utf-8")
        self.assertIn("新项目使用 `results/results.yaml`", checklist)
        self.assertIn("`result_summaries.md` 如存在", checklist)
        self.assertIn("明确标注不可编辑", checklist)
        self.assertIn("小于 1 通常表示预测过于极端", checklist)

    def test_consulting_communication_contract_is_single_source_and_scoped(self) -> None:
        principles = (ROOT / "skills" / "biostat-principles" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        design = (ROOT / "skills" / "epi-study-design" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        consulting_ref = (
            ROOT
            / "skills"
            / "biostat-principles"
            / "references"
            / "consulting-communication.md"
        ).read_text(encoding="utf-8")
        cases = {
            case["id"]: case
            for case in json.loads(
                (ROOT / "scripts" / "skill_routing_cases.json").read_text(
                    encoding="utf-8"
                )
            )["cases"]
        }

        self.assertIn("references/consulting-communication.md", principles)
        self.assertIn("../biostat-principles/references/consulting-communication.md", design)
        for fragment in (
            "先做对" if False else "通俗表达不等于降低统计标准",
            "给用户的“一次讲透”通俗简报",
            "讲透一次即可",
            "给合作者的回复草稿规范",
            "尊重临床主导权",
            "守住统计硬边界",
            "该场景走 `epi-project-audit`",
        ):
            self.assertIn(fragment, consulting_ref)

        case = cases["consulting_collaborator_briefing_and_reply"]
        self.assertEqual(case["primary"], "epi-study-design")
        self.assertNotIn("biostat-principles", case["companions"])
        self.assertIn("epi-project-audit", case["excluded"])


if __name__ == "__main__":
    unittest.main()
