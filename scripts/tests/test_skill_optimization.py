from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SkillOptimizationTests(unittest.TestCase):
    def test_cross_skill_contract_audit_passes(self) -> None:
        result = subprocess.run(
            [sys.executable, "scripts/audit_skill_contracts.py"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"\d+ public skills")
        self.assertIn("no dependency cycles", result.stdout)

    def test_skill_validator_checks_directory_links_and_placeholders(self) -> None:
        validator = ROOT / "skills/epiagentkit-maintenance/scripts/quick_validate.py"
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            mismatch = base / "actual-name"
            mismatch.mkdir()
            (mismatch / "SKILL.md").write_text(
                "---\nname: other-name\ndescription: test\n---\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(validator), str(mismatch)],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must match skill directory", result.stdout)

            broken = base / "broken-link"
            broken.mkdir()
            (broken / "SKILL.md").write_text(
                "---\nname: broken-link\ndescription: test\n---\n"
                "Read [missing](references/missing.md).\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(validator), str(broken)],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Missing local Markdown target", result.stdout)

            placeholder = base / "placeholder"
            (placeholder / "scripts").mkdir(parents=True)
            (placeholder / "SKILL.md").write_text(
                "---\nname: placeholder\ndescription: test\n---\n",
                encoding="utf-8",
            )
            (placeholder / "scripts/example.py").write_text(
                "# placeholder\n", encoding="utf-8"
            )
            result = subprocess.run(
                [sys.executable, str(validator), str(placeholder)],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Initializer placeholder", result.stdout)

    def test_python_result_helper_matches_shared_contract(self) -> None:
        helper = load_module(
            "python_emit_summary",
            ROOT / "skills/python-biostats/scripts/emit_summary.py",
        )
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            yaml_path = base / "results.yaml"
            md_path = base / "summary.md"
            rendered = helper.add_result(
                yaml_path,
                "exposure_hr",
                producer="02_code/03_main.py",
                source="model_main.params",
                input="01_data/rawdata/cohort.csv",
                analysis_set="primary_complete_case",
                run_id="20260802T121500+0800_ab12cd34",
                consumers=["03_tables/Table2_main.xlsx"],
                label="暴露与结局的关联",
                est=1.45,
                ci_low=1.12,
                ci_high=1.87,
                p=0.004,
                term_label="连续指标（每 10 单位）",
                short_label="连续指标\n（每 10 单位）",
                scale_label="每 10 单位",
            )
            self.assertEqual(rendered, "1.45（95% CI：1.12，1.87），P = 0.004")
            self.assertEqual(helper.val(yaml_path, "exposure_hr"), rendered)
            self.assertEqual(
                helper.val(yaml_path, "exposure_hr", "term_label"),
                "连续指标（每 10 单位）",
            )
            self.assertEqual(
                helper.val(yaml_path, "exposure_hr", "short_label"),
                "连续指标\n（每 10 单位）",
            )
            helper.render_summary_md(yaml_path, md_path)
            self.assertIn("暴露与结局的关联", md_path.read_text(encoding="utf-8"))
            payload = helper.yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["meta"]["schema_version"], 2)
            provenance = payload["results"]["exposure_hr"]["provenance"]
            self.assertEqual(provenance["producer"], "02_code/03_main.py")
            self.assertEqual(provenance["analysis_set"], "primary_complete_case")
            self.assertNotIn("interp", payload["results"]["exposure_hr"])

            with self.assertRaisesRegex(ValueError, "missing result provenance"):
                helper.add_result(
                    base / "invalid.yaml",
                    "missing_source",
                    producer="",
                    source="",
                    analysis_set="",
                    run_id="",
                )

            legacy = base / "legacy.yaml"
            legacy.write_text(
                "meta:\n  schema_version: 1\nresults:\n  old:\n    rendered:\n"
                "      full: legacy result\n",
                encoding="utf-8",
            )
            self.assertEqual(helper.val(legacy, "old"), "legacy result")
            with self.assertRaisesRegex(ValueError, "read-only"):
                helper.add_result(
                    legacy,
                    "new",
                    producer="02_code/new.py",
                    source="fit.params",
                    input_hash="sha256:test",
                    analysis_set="primary",
                    run_id="run-1",
                    consumers="03_tables/Table1.xlsx",
                )

    def test_project_initializer_supports_r_and_python_without_default_git(self) -> None:
        script = ROOT / "skills/project-init/scripts/init_project.R"
        body = script.read_text(encoding="utf-8")
        self.assertIn('language = c("r", "python")', body)
        self.assertIn("git = FALSE", body)
        self.assertIn('find_skill_file("python-biostats", "scripts/emit_summary.py")', body)
        self.assertIn('profile = c("analysis", "paper", "consulting", "teaching", "oneoff")', body)
        self.assertIn('"09_backup/archive", "09_backup/workbench"', body)
        self.assertIn('"/09_backup/"', body)

        rscript = shutil.which("Rscript")
        if rscript is None:
            self.skipTest("Rscript is unavailable; static initializer contract passed")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).as_posix()
            source = script.as_posix()
            test_script = Path(directory) / "test_init_project.R"
            test_script.write_text(
                "\n".join(
                    [
                        f'source("{source}", encoding="UTF-8")',
                        f'init_project("r_demo", root="{root}", profile="analysis", language="r", git=FALSE)',
                        f'init_project("py_demo", root="{root}", profile="paper", language="python", git=FALSE)',
                        f'init_project("consult_demo", root="{root}", profile="consulting", language="r", git=FALSE)',
                        f'init_project("teaching_demo", root="{root}", profile="teaching", language="r", git=FALSE)',
                        f'init_project("oneoff_demo", root="{root}", profile="oneoff", language="r", git=FALSE)',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            environment = dict(os.environ)
            environment["EPIAGENTKIT_SKILLS"] = str(ROOT / "skills")
            result = subprocess.run(
                [rscript, str(test_script)],
                cwd=ROOT,
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            r_project = Path(directory) / "r_demo"
            py_project = Path(directory) / "py_demo"
            self.assertTrue((r_project / "02_code/00_setup.R").is_file())
            self.assertFalse((r_project / "02_code/00_setup").exists())
            self.assertFalse((r_project / "02_code/config.R").exists())
            self.assertFalse((r_project / "02_code/conventions.R").exists())
            self.assertFalse((r_project / "02_code/utils.R").exists())
            self.assertTrue((r_project / "02_code/vendored/emit_summary.R").is_file())
            self.assertTrue((r_project / "02_code/vendored/data_readiness.R").is_file())
            self.assertTrue((r_project / "r_demo.Rproj").is_file())
            self.assertIn(
                "DATA_CONTRACT <- list(",
                (r_project / "02_code/00_setup.R").read_text(encoding="utf-8"),
            )
            self.assertTrue((py_project / "02_code/00_setup.py").is_file())
            self.assertFalse((py_project / "02_code/00_setup").exists())
            self.assertFalse((py_project / "02_code/config.py").exists())
            self.assertFalse((py_project / "02_code/conventions.py").exists())
            self.assertFalse((py_project / "02_code/utils.py").exists())
            self.assertTrue((py_project / "02_code/vendored/emit_summary.py").is_file())
            self.assertTrue((py_project / "02_code/vendored/data_readiness.py").is_file())
            self.assertTrue((py_project / "02_code/01_data_cleaning.py").is_file())
            self.assertIn(
                "DATA_CONTRACT =",
                (py_project / "02_code/00_setup.py").read_text(encoding="utf-8"),
            )
            self.assertTrue((py_project / "paper").is_dir())
            self.assertTrue((Path(directory) / "consult_demo/05_reports").is_dir())
            self.assertFalse((r_project / "paper").exists())
            self.assertFalse((py_project / "py_demo.Rproj").exists())
            self.assertFalse((r_project / ".git").exists())
            self.assertFalse((py_project / ".git").exists())
            for project in (r_project, py_project):
                manifest = json.loads(
                    (project / ".epiagentkit-layout.json").read_text(encoding="utf-8")
                )
                self.assertEqual(manifest["schema_version"], 2)
                self.assertEqual(manifest["policy"], "directory-and-artifact-types")
                declared = {entry["path"] for entry in manifest["categories"]}
                self.assertTrue({"01_data", "02_code", "results", "09_backup"}.issubset(declared))
                artifact_classes = {entry["class"] for entry in manifest["artifact_classes"]}
                self.assertIn("data_readiness", artifact_classes)
                self.assertTrue((project / "09_backup/archive").is_dir())
                self.assertTrue((project / "09_backup/workbench").is_dir())
                self.assertFalse((project / "09_backup/archive/.gitkeep").exists())
                self.assertFalse((project / "09_backup/workbench/.gitkeep").exists())
                self.assertIn(
                    "/09_backup/",
                    (project / ".gitignore").read_text(encoding="utf-8").splitlines(),
                )
                self.assertFalse((project / "results/results.yaml").exists())
                self.assertFalse((project / "SESSION_LOG.md").exists())
                self.assertFalse((project / "EXPERIMENTS.md").exists())
                checked = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "hooks/final_project_check.py"),
                        str(project),
                        "--json",
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                check_payload = json.loads(checked.stdout)
                self.assertFalse(
                    any(
                        item["check"].startswith("layout.")
                        for item in check_payload["findings"]
                    ),
                    check_payload["findings"],
                )
                self.assertFalse(
                    any(
                        item["check"] == "code.numbering_gap"
                        for item in check_payload["findings"]
                    ),
                    check_payload["findings"],
                )
            self.assertFalse((Path(directory) / "teaching_demo/.epiagentkit-layout.json").exists())
            self.assertFalse((Path(directory) / "oneoff_demo/09_backup").exists())

    def test_project_initializer_keeps_backup_out_of_git(self) -> None:
        rscript = shutil.which("Rscript")
        git = shutil.which("git")
        if rscript is None or git is None:
            self.skipTest("Rscript and Git are required for the Git ignore integration test")

        script = ROOT / "skills/project-init/scripts/init_project.R"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).as_posix()
            source = script.as_posix()
            test_script = Path(directory) / "test_backup_gitignore.R"
            test_script.write_text(
                "\n".join(
                    [
                        f'source("{source}", encoding="UTF-8")',
                        f'init_project("git_demo", root="{root}", profile="analysis", language="r", git=TRUE)',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            environment = dict(os.environ)
            environment["EPIAGENTKIT_SKILLS"] = str(ROOT / "skills")
            initialized = subprocess.run(
                [rscript, str(test_script)],
                cwd=ROOT,
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(
                initialized.returncode,
                0,
                initialized.stdout + initialized.stderr,
            )

            project = Path(directory) / "git_demo"
            archive_file = project / "09_backup/archive/old-report.docx"
            workbench_file = project / "09_backup/workbench/check/output.log"
            archive_file.write_text("archived\n", encoding="utf-8")
            workbench_file.parent.mkdir(parents=True)
            workbench_file.write_text("diagnostic\n", encoding="utf-8")

            for path in (archive_file, workbench_file):
                ignored = subprocess.run(
                    [git, "-C", str(project), "check-ignore", "-q", str(path)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(ignored.returncode, 0, path)

            status = subprocess.run(
                [git, "-C", str(project), "status", "--porcelain", "--untracked-files=all"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
            self.assertNotIn("09_backup", status.stdout.replace("\\", "/"))


    def test_shared_result_schema_separates_numbers_from_interpretation(self) -> None:
        schema = (
            ROOT / "skills/biostat-principles/references/result-summary-schema.md"
        ).read_text(encoding="utf-8")
        for fragment in (
            "schema_version: 2",
            "producer",
            "source",
            "input_hash",
            "analysis_set",
            "run_id",
            "consumers",
            "display.term_label",
            "display.short_label",
            "display.scale_label",
            "display.change_definition",
            'which="full"',
            "不保存解释、因果判断、显著性结论或跨结果总结",
            "旧版的 `raw` / `rendered` 字段",
        ):
            self.assertIn(fragment, schema)
        for removed in ("stale_interps", "confirm_interp", "set_conclusion"):
            self.assertNotIn(removed, schema)
        self.assertIn("面向研究者说明时写“结果使用位置”", schema)
        self.assertIn("不得把该字段译为“消费者”", schema)
        self.assertIn("原始数据或专业分类中确实表示人的 `consumer`", schema)
        consistency = load_module(
            "result_consistency",
            ROOT / "skills/epi-project-audit/scripts/check_consistency.py",
        )
        _est_ci, ci, p_values, displays = consistency.source_statistics(
            {
                "results": {
                    "effect": {
                        "display": {
                            "term_label": "连续指标（每 10 单位）",
                            "short_label": "连续指标\n（每 10 单位）",
                            "estimate": "1.45",
                            "interval": "（95% CI：1.12，1.87）",
                            "p_value": "P = 0.004",
                            "full": "1.45（95% CI：1.12，1.87），P = 0.004",
                        }
                    }
                }
            }
        )
        decimal = consistency.number
        self.assertEqual(ci, {(decimal("1.12"), decimal("1.87"))})
        self.assertEqual(p_values, {("=", decimal("0.004"))})
        self.assertFalse(any("连续指标" in value for value in displays["effect"]))
        report_helper = (
            ROOT / "skills/report-writing/references/build_report.py"
        ).read_text(encoding="utf-8")
        ppt_helper = (
            ROOT / "skills/academic-ppt/scripts/sysu_toolkit.R"
        ).read_text(encoding="utf-8")
        self.assertIn('res.get("display")', report_helper)
        self.assertIn('"P < 0.001"', report_helper)
        self.assertNotIn('("P", {"bold":', report_helper)
        self.assertIn("item$display", ppt_helper)
        self.assertIn('legacy_names <- c(estimate = "est"', ppt_helper)


    def test_moved_contract_references_are_current(self) -> None:
        migration = (ROOT / "docs/global-rule-migration.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("biostat-principles/references/result-summary-schema.md", migration)
        self.assertNotIn("r-biostats/references/result-summary-schema.md", migration)

        project_init = (ROOT / "skills/project-init/SKILL.md").read_text(
            encoding="utf-8"
        )
        figures = (ROOT / "skills/publication-figures/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("references/project-hygiene.md", project_init)
        self.assertIn("references/chart-gallery.md", figures)


    def test_publication_figures_has_correct_calibration_and_neutral_output(self) -> None:
        body = (ROOT / "skills/publication-figures/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("slope < 1：预测通常过于极端", body)
        self.assertIn("slope > 1：预测分布过窄、不够极端", body)
        self.assertIn("无目标期刊时生成中性工作稿", body)
        self.assertIn("期刊当前官方说明", body)
        self.assertNotIn("slope > 1 表示预测过于极端", body)

    def test_delivery_preserves_true_provenance(self) -> None:
        body = (ROOT / "skills/epi-project-audit/references/delivery.md").read_text(
            encoding="utf-8"
        )
        global_rules = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn(
            "从主项目实际生成结果的分析脚本和最近一次成功运行的记录整理交付内容",
            body,
        )
        self.assertIn("不得只改外发包而不回写主项目", body)
        self.assertIn("执行其成品视角与真实披露边界", body)
        self.assertIn("伦理、期刊、机构、合同或法规要求的真实披露不得隐去", global_rules)
        self.assertIn("没有明确数据分享授权时默认 `reference`", body)
        self.assertNotIn("`AI_assisted` → `研究者`", body)

    def test_r_delivery_pack_propagates_run_id_portably(self) -> None:
        rscript = shutil.which("Rscript")
        if rscript is None:
            self.skipTest("Rscript is unavailable")
        scaffold = ROOT / "skills/epi-project-audit/scripts/consulting_scaffold.R"
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            driver = base / "verify_delivery.R"
            driver.write_text(
                "\n".join(
                    [
                        f'source("{scaffold.as_posix()}", encoding="UTF-8")',
                        f'pack <- create_delivery_pack("r_reference", root="{base.as_posix()}", language="R", data_policy="reference")',
                        'writeLines(c("run_id <- Sys.getenv(\\\"EPI_RUN_ID\\\")", "stopifnot(nzchar(run_id))", "dir.create(\\\"outputs\\\", showWarnings = FALSE)", "writeLines(run_id, \\\"outputs/run_id.txt\\\")"), file.path(pack, "code/verify.R"), useBytes = TRUE)',
                        'writeLines("RUN_ORDER <- c(\\\"code/verify.R\\\")", file.path(pack, "code/run_order.R"), useBytes = TRUE)',
                        "verify_reproducibility(pack)",
                        'stopifnot(file.exists(file.path(pack, "outputs/run_id.txt")))',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            completed = subprocess.run(
                [rscript, "--vanilla", str(driver)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def test_r_project_pipeline_propagates_run_id_portably(self) -> None:
        rscript = shutil.which("Rscript")
        if rscript is None:
            self.skipTest("Rscript is unavailable")
        pipeline = ROOT / "skills/project-init/assets/run_pipeline.R"
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "02_code").mkdir()
            (project / "results/derived").mkdir(parents=True)
            shutil.copy2(pipeline, project / "run_pipeline.R")
            (project / "02_code/01_data_cleaning.R").write_text(
                "\n".join(
                    [
                        'run_id <- Sys.getenv("EPI_RUN_ID")',
                        "stopifnot(nzchar(run_id))",
                        'writeLines(run_id, "results/derived/run_id.txt")',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            completed = subprocess.run(
                [rscript, "--vanilla", "run_pipeline.R"],
                cwd=project,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            record = json.loads(
                (project / "results/runs/latest.json").read_text(encoding="utf-8")
            )
            recorded = (project / "results/derived/run_id.txt").read_text(
                encoding="utf-8"
            ).strip()
            self.assertEqual(record["status"], "success")
            self.assertEqual(recorded, record["run_id"])

    def test_python_data_readiness_rejects_pending_and_stale_inputs(self) -> None:
        helper = load_module(
            "data_readiness_helper",
            ROOT / "skills/biostat-principles/scripts/data_readiness.py",
        )
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "01_data").mkdir()
            (project / "02_code").mkdir()
            authoritative = project / "01_data/analysis.csv"
            producer = project / "02_code/01_data_cleaning.py"
            authoritative.write_text("id,value\n1,2\n", encoding="utf-8")
            producer.write_text("# test producer\n", encoding="utf-8")

            helper.write_data_readiness(
                status="pending_review",
                authoritative_input="01_data/analysis.csv",
                input_format="csv",
                input_locator="file",
                unresolved_issues=1,
                producer="02_code/01_data_cleaning.py",
                root=project,
            )
            with self.assertRaisesRegex(helper.DataReadinessError, "not analysis_ready"):
                helper.assert_data_readiness(root=project)

            helper.write_data_readiness(
                status="analysis_ready",
                authoritative_input="01_data/analysis.csv",
                input_format="csv",
                input_locator="file",
                unresolved_issues=0,
                producer="02_code/01_data_cleaning.py",
                run_id="run-1",
                root=project,
            )
            self.assertEqual(
                helper.analysis_input(root=project),
                authoritative,
            )
            self.assertEqual(helper.analysis_source(root=project)["locator"], "file")
            authoritative.write_text("id,value\n1,3\n", encoding="utf-8")
            with self.assertRaisesRegex(helper.DataReadinessError, "changed after readiness"):
                helper.assert_data_readiness(root=project)

    def test_r_pipeline_blocks_pending_data_before_analysis(self) -> None:
        rscript = shutil.which("Rscript")
        if rscript is None:
            self.skipTest("Rscript is unavailable")
        pipeline_source = ROOT / "skills/project-init/assets/run_pipeline.R"
        readiness_source = ROOT / "skills/biostat-principles/scripts/data_readiness.R"
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "02_code/vendored").mkdir(parents=True)
            (project / "results/derived").mkdir(parents=True)
            pipeline_text = pipeline_source.read_text(encoding="utf-8").replace(
                "analysis_scripts <- character()",
                'analysis_scripts <- c("02_code/02_analysis.R")',
            )
            (project / "run_pipeline.R").write_text(pipeline_text, encoding="utf-8")
            shutil.copy2(readiness_source, project / "02_code/vendored/data_readiness.R")
            (project / "02_code/01_data_cleaning.R").write_text(
                "\n".join(
                    [
                        'source("02_code/vendored/data_readiness.R", encoding = "UTF-8")',
                        'writeLines("id,value\\n1,2", "results/derived/analysis.csv")',
                        'ready <- identical(Sys.getenv("TEST_DATA_READY"), "yes")',
                        "write_data_readiness(",
                        '  status = if (ready) "analysis_ready" else "pending_review",',
                        '  authoritative_input = "results/derived/analysis.csv",',
                        '  input_format = "csv",',
                        '  input_locator = "file",',
                        "  unresolved_issues = if (ready) 0L else 1L,",
                        '  producer = "02_code/01_data_cleaning.R"',
                        ")",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (project / "02_code/02_analysis.R").write_text(
                'writeLines("ran", "results/derived/analysis-ran.txt")\n',
                encoding="utf-8",
            )
            pending_environment = dict(os.environ)
            pending_environment["TEST_DATA_READY"] = "no"
            pending = subprocess.run(
                [rscript, "--vanilla", "run_pipeline.R"],
                cwd=project,
                env=pending_environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertNotEqual(pending.returncode, 0, pending.stdout + pending.stderr)
            self.assertFalse((project / "results/derived/analysis-ran.txt").exists())
            pending_record = json.loads(
                (project / "results/runs/latest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(pending_record["status"], "failed")

            ready_environment = dict(os.environ)
            ready_environment["TEST_DATA_READY"] = "yes"
            ready = subprocess.run(
                [rscript, "--vanilla", "run_pipeline.R"],
                cwd=project,
                env=ready_environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(ready.returncode, 0, ready.stdout + ready.stderr)
            self.assertTrue((project / "results/derived/analysis-ran.txt").is_file())
            ready_record = json.loads(
                (project / "results/runs/latest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(ready_record["status"], "success")

    def test_audit_uses_design_specific_scientific_judgment(self) -> None:
        body = (ROOT / "skills/epi-project-audit/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("ERROR 只用于可能改变科学结论", body)
        self.assertIn("结构偏好一般是 WARN/INFO", body)
        self.assertIn("自动检查不替代设计", body)
        self.assertNotIn("事件数 ≥ 10×协变量数", body)
        self.assertNotIn("Reviewer: Agent", body)


if __name__ == "__main__":
    unittest.main()
