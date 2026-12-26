#!/usr/bin/env python3
"""Audit cross-skill workflow contracts that are easy to regress."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import string
import subprocess
import sys
import tempfile
from pathlib import Path

from config_core import (
    LEGACY_HOOK_MANIFEST,
    LEGACY_INSTALL_MANIFEST,
    LEGACY_SKILL_MANIFEST,
    public_skills,
)
from sync_user_configs import (
    HOOK_DEFINITIONS,
    MANAGED_HOOK_SCRIPTS,
    REGISTERED_HOOK_SCRIPTS,
    SKILL_MANIFEST,
    hook_command,
    mirror_tree,
    read_codex_login_shell_setting,
    sync_hook_config,
    sync_skills,
)


ROOT = Path(__file__).resolve().parents[1]
LINE_BUDGET = 200
RESEARCH_TERMINOLOGY = (
    "契约",
    "门禁",
    "视觉合同",
    "组件合同",
    "页面合同",
    "依赖合同",
    "技术合同",
    "配色合同",
    "表面合同",
    "纯色合同",
    "DPI 合同",
    "数据合同",
    "输入合同",
    "输出合同",
    "行为合同",
    "展示合同",
    "共同合同",
    "分流合同",
    "项目级合同",
    "真源",
    "单源",
    "闭环",
    "路由",
    "签发",
    "声纹",
    "证据指针",
    "来源指针",
    "设计契约",
    "账本",
    "运行凭证",
    "稳定键",
    "历史配方",
    "官方机制",
    "兼容解释器",
    "多面板",
    "内容拓扑",
    "信息拓扑",
    "母图",
    "调用线",
    "锚点",
    "锚定",
    "治理与报告",
    "项目卫生",
    "发布前卫生",
    "当前项目映射",
    "来源章节映射",
    "主题映射",
    "闭合到",
    "载体",
)
RESEARCH_TEXT_SUFFIXES = {".md", ".py", ".R", ".json", ".txt"}
RESEARCH_TEXT_EXCLUDED_PREFIXES = (
    "skills/research-visuals/references/external/academic-figure-skill/",
    "skills/research-visuals/references/external/academic-figure-generator/",
)
RESEARCH_PREFIX_TERM_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "skills/build-web-ui/": ("路由", "锚点", "锚定"),
}
RESEARCH_TERM_ALLOWLIST: dict[tuple[str, str], tuple[str, ...]] = {
    (
        "skills/research-visuals/references/carrier-specs.md",
        "载体",
    ): ("加载体积",),
    (
        "skills/research-visuals/references/computer-science-visuals.md",
        "路由",
    ): ("条件路由", "路由操作"),
}


def configure_utf8_environment() -> None:
    """Keep Python diagnostics and Windows R child paths UTF-8 safe."""
    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.environ["PYTHONUTF8"] = "1"
    if os.name == "nt":
        for name, value in tuple(os.environ.items()):
            normalized = value.strip().lower().replace("-", "").replace(".", "")
            if name.upper().startswith("LC_") and normalized == "cutf8":
                os.environ.pop(name, None)
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def research_term_violations(relative: str, line: str) -> tuple[str, ...]:
    """Find high-confidence wording clues; contextual Chinese review remains required."""
    prefix_allowed: set[str] = set()
    for prefix, allowed_terms in RESEARCH_PREFIX_TERM_ALLOWLIST.items():
        if relative.startswith(prefix):
            prefix_allowed.update(allowed_terms)
    checked = line
    for term in RESEARCH_TERMINOLOGY:
        for allowed in RESEARCH_TERM_ALLOWLIST.get((relative, term), ()):
            checked = checked.replace(allowed, "")
    return tuple(
        term
        for term in RESEARCH_TERMINOLOGY
        if term not in prefix_allowed and term in checked
    )


def research_text_files() -> list[Path]:
    candidates = [ROOT / name for name in ("CLAUDE.md", "AGENTS.md", "README.md")]
    docs = ROOT / "docs"
    if docs.exists():
        candidates.extend(
            path
            for path in docs.rglob("*")
            if path.is_file() and path.suffix in RESEARCH_TEXT_SUFFIXES
        )
    for name in public_skills(ROOT):
        skill_dir = ROOT / "skills" / name
        candidates.extend(
            path
            for path in skill_dir.rglob("*")
            if path.is_file() and path.suffix in RESEARCH_TEXT_SUFFIXES
        )
    return sorted(set(candidates))


def audit_research_terminology() -> list[str]:
    """Audit researcher-facing rules, skills, templates and helper messages."""
    findings: list[str] = []
    for path in research_text_files():
        relative = path.relative_to(ROOT).as_posix()
        if relative.startswith(RESEARCH_TEXT_EXCLUDED_PREFIXES):
            continue
        for line_number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            terms = research_term_violations(relative, line)
            if terms:
                findings.append(
                    f"{relative}:{line_number}: researcher-facing terminology uses "
                    + ", ".join(terms)
                )
    return findings


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snapshot_tree(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def run_epiagentkit(args: list[str]) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/epiagentkit.py"), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=environment,
    )


def run_hook_script(
    script: Path,
    cwd: Path,
    payload: str = "{}",
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if environment:
        env.update(environment)
    if os.name == "nt":
        wrapper = ROOT / "hooks" / "run_hook.cmd"
        command: str | list[str] = (
            f'cmd.exe /d /s /c call "{wrapper}" "{script}" "claude"'
        )
    else:
        command = ["bash", str(script)]
        env["EPIAGENTKIT_HOOK_CLIENT"] = "claude"
    return subprocess.run(
        command,
        cwd=cwd,
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def main() -> int:
    problems: list[str] = []

    if "Stop" in HOOK_DEFINITIONS:
        problems.append(
            "default hook config must not auto-continue from Stop; support is not "
            "verified consistently across both clients"
        )

    for relative in ("CLAUDE.md", "AGENTS.md"):
        count = len(read(relative).splitlines())
        if count > LINE_BUDGET:
            problems.append(f"{relative}: {count} lines exceeds {LINE_BUDGET}")

    problems.extend(audit_research_terminology())

    obsolete_file_skill_paths = (
        "skills/pptx/html2pptx.md",
        "skills/pptx/ooxml.md",
        "skills/pptx/ooxml",
        "skills/pptx/scripts/html2pptx.js",
        "skills/pptx/scripts/inventory.py",
        "skills/pptx/scripts/rearrange.py",
        "skills/pptx/scripts/replace.py",
        "skills/xlsx/recalc.py",
        "skills/xlsx/scripts/office",
    )
    for relative in obsolete_file_skill_paths:
        if (ROOT / relative).exists():
            problems.append(f"obsolete file-skill path remains: {relative}")

    validator = ROOT / "skills/epiagentkit-maintenance/scripts/quick_validate.py"
    skill_names = {
        item.name
        for item in (ROOT / "skills").iterdir()
        if item.is_dir() and (item / "SKILL.md").is_file()
    }
    for skill_dir in sorted((ROOT / "skills").iterdir()):
        if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").exists():
            continue
        result = subprocess.run(
            [sys.executable, str(validator), str(skill_dir)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode:
            detail = (result.stdout + result.stderr).strip()
            problems.append(f"{skill_dir.name}: quick_validate failed: {detail}")

    evidence_tests = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "skills/evidence-research/tests",
            "-p",
            "test_*.py",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if evidence_tests.returncode:
        problems.append(
            "evidence-research offline tests failed: "
            + (evidence_tests.stdout + evidence_tests.stderr).strip()
        )

    installer_tests = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "scripts/tests",
            "-p",
            "test_*.py",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if installer_tests.returncode:
        problems.append(
            "installer conflict tests failed: "
            + (installer_tests.stdout + installer_tests.stderr).strip()
        )

    routing_path = ROOT / "scripts/skill_routing_cases.json"
    try:
        routing_contract = json.loads(routing_path.read_text(encoding="utf-8"))
        cases = routing_contract.get("cases", [])
        if "do not simulate model semantic routing" not in routing_contract.get("scope", ""):
            problems.append("routing cases must state their metadata-only validation scope")
        if not cases:
            problems.append("routing cases are empty")
        for case in cases:
            identity = case.get("id", "<missing>")
            routed = {
                case.get("primary"),
                *case.get("companions", []),
                *case.get("excluded", []),
            }
            unknown = {name for name in routed if name and name not in skill_names and name != "CLAUDE.md"}
            if not case.get("prompt") or not case.get("primary"):
                problems.append(f"routing case {identity}: missing prompt or primary skill")
            if unknown:
                problems.append(
                    f"routing case {identity}: unknown skills: {', '.join(sorted(unknown))}"
                )
            expected = {case.get("primary"), *case.get("companions", [])}
            overlap = expected & set(case.get("excluded", []))
            if overlap:
                problems.append(
                    f"routing case {identity}: expected and excluded overlap: "
                    + ", ".join(sorted(overlap))
                )
        if not any(case.get("companions") for case in cases):
            problems.append("routing cases lack multi-skill composition examples")
        if not any(case.get("excluded") for case in cases):
            problems.append("routing cases lack negative examples")
    except (OSError, json.JSONDecodeError, TypeError) as error:
        problems.append(f"routing cases could not be validated: {error}")

    # Keep prohibitions with safety or routing impact. Positive policies are
    # checked at their owner in test_safety.py, run by discovery above.
    forbidden = {
        "AGENTS.md": ("commit and normally push",),
        "CLAUDE.md": (
            "提交并正常推送",
            "commit and push without asking again",
            "sysu-ppt",
            "<EpiAgentKit仓库>/scripts/epiagentkit.py check-project",
            "\u95e8\u7981",
            "\u6273\u673a",
            "Skill 优化不是只增不减",
            "epiagentkit-maintenance",
            "sync --target all",
            "doctor --target all",
            "一次性隔离子代理",
            "data URL",
            "base64",
            "修改会话 JSONL",
            "拉丁统计符号（如",
        ),
        "README.md": (
            '审查只看代码即可通过',
        ),
        "docs/release-1.4-usage.md": (
            "SHA-256",
            "Get-FileHash",
        ),
        "skills/project-init/references/project-hygiene.md": (
            "<EpiAgentKit仓库>/scripts/epiagentkit.py check-project",
        ),
        "skills/research-visuals/SKILL.md": (
            "优先生成无文字视觉层",
            "加确定性文字覆盖",
            "minimum 500 words",
            "User Confirms",
            "Copy the ENTIRE script",
            "新图与重生成使用纯文本调用",
            "最多连续两次纯文本重生成",
            "参考图条件生成超时不能据此判定 imagegen 不可用",
            "单一修改 / 必须保持 / 允许变化 / 禁止变化",
        ),
        "skills/research-visuals/references/prompt-recipes.md": (
            "minimum 500 words",
            "等待用户选择后",
            "Do not use or condition on any reference image",
            "最多连续两次纯文本整图重生成",
            "Preserve exactly:",
            "No watermark, logo, pseudo-text, random interface copy, decorative formulas",
        ),
        "skills/research-visuals/references/figure-planning.md": (
            "禁止为全新生成、根据参考图重绘或失败后重生成设置",
            "不随新图或重生成的 imagegen 调用上传",
        ),
        "skills/academic-ppt/references/sysu.md": (
            "优先生成无文字视觉层",
            "再在 PPT 中用原生文本框和连接线叠加",
        ),
        "skills/project-init/scripts/init_project.R": (
            'system2("git", c("add"',
            'c("commit", "-m"',
            "Table0_flowchart",
            "有远端才正常 push",
        ),
        "skills/project-init/SKILL.md": (
            "开始新的数据分析任务",
            "自动 commit + push",
            "有远端才正常 push",
        ),
        "skills/r-biostats/SKILL.md": ('source("../skills/',),
        "skills/biostat-principles/SKILL.md": (
            "CLAUDE.md 的 CRITICAL 条款",
            "所有执行 skill 冲突时，本文件优先级更高",
            "提交前征询用户",
            "09_backup/<YYYY-MM-DD>_<主题>/",
        ),
        "skills/academic-publishing/SKILL.md": (
            "生成或润色任一部件",
            "批准→下一部件",
            "09_backup/<日期>_scripts_oneoff/",
            "拉丁统计符号（如",
        ),
        "skills/academic-publishing/references/statistical-reporting.md": (
            "拉丁统计符号（如",
        ),
        "skills/academic-publishing/references/review-killers.md": (
            "粗斜体",
            "加粗正体",
        ),
        "skills/academic-humanizer/SKILL.md": (
            "拉丁统计符号（如",
        ),
        "skills/report-writing/SKILL.md": (
            "拉丁统计符号（如",
        ),
        "skills/report-writing/references/build_report.py": (
            "P 粗斜体",
            "统计符号使用正体",
        ),
        "skills/docx/references/scoped-revision.md": (
            "bold-italic `P`",
            "italic `t`/`F`/`z`/`r`/`R`",
        ),
        "skills/graduate-opening-report/references/full-report-blueprint.md": (
            "英文和统计符号字体",
        ),
        "skills/academic-publishing/references/chinese-thesis.md": (
            "数字唯一来源 = `0_result_summaries.md`",
            "结果变 → 回写 `0_result_summaries.md`",
        ),
        "skills/publication-figures/SKILL.md": (
            "用户要求出图、画图、做图、生成 Fig",
            "多结局图含全部结局",
            "拉丁统计符号（如",
        ),
        "skills/publication-figures/references/manuscript-layout.md": (
            "Times New Roman 粗斜体",
            "其它拉丁统计符号",
            "统计符号和必要图内标题默认使用 Times New Roman",
        ),
        "skills/epi-project-audit/SKILL.md": (
            "python <EpiAgentKit仓库>/scripts/epiagentkit.py check-project",
            "不通过不进入下一层",
            "文件命名不规范（重命名）",
            "散落临时文件（移入对应目录）",
            "### 自动修复动作",
        ),
        "hooks/final_project_check.py": (
            "results.source_older_than_outputs",
        ),
        "skills/python-ecg-analysis/SKILL.md": (
            "对拟运行入口执行 `python <script> --help`",
        ),
        "skills/biostat-principles/references/result-summary-schema.md": (
            'source("../skills/',
        ),
        "skills/epi-project-audit/scripts/consulting_scaffold.R": (
            '"06_results"',
        ),
        "skills/epi-project-audit/references/templates.md": (
            'write_xlsx(tbl, "tables/Table1',
        ),
        "skills/epi-project-audit/references/delivery.md": (
            "每个新版本用新日期建新包",
            "旧包移 `09_backup/` 或保留原位",
            "系统创建的隔离临时目录",
        ),
        "skills/docx/SKILL.md": ("Install: `npm install -g docx`",),
        "skills/pptx/SKILL.md": (
            '`pip install "markitdown[pptx]"`',
            "`pip install Pillow`",
            "`npm install -g pptxgenjs`",
        ),
        "skills/pptx/pptxgenjs.md": (
            "Install: `npm install -g react-icons react react-dom sharp`",
        ),
        "skills/pdf/SKILL.md": ("# Requires: pip install pytesseract pdf2image",),
        "skills/xlsx/SKILL.md": ("You can assume LibreOffice is installed",),
        "skills/epi-project-audit/scripts/check_consistency.py": (
            "pip install pyyaml",
        ),
        "scripts/sync_user_configs.py": (
            "safe_remove(destination, target, dry_run)",
            "shutil.copytree(skill, destination)",
        ),
        "hooks/fig_selfcheck.sh": ("-newermt",),
        "hooks/check_results_rds.sh": ("-newermt",),
        "scripts/configure_user.py": (
            "PRESETS = {",
            "DEPENDENCIES = {",
            "def csv_values(",
        ),
        "skills/academic-ppt/references/figure_snippets.R": (
            "flow_box <- function",
            "make_decision <- function",
        ),
        "skills/academic-ppt/references/deck_skeleton.R": (
            'ppt <- sysu_add_section(',
            'sysu_add_text(ppt, "目录"',
            'genre = "formal"',
        ),
    }
    for relative, fragments in forbidden.items():
        body = read(relative)
        if relative == "CLAUDE.md":
            # The optional lookup helper does not invoke repository maintenance.
            body = body.replace("epiagentkit-maintenance/scripts/knowledge_index.py", "knowledge_index.py")
        for fragment in fragments:
            if fragment in body:
                problems.append(f"{relative}: forbidden workflow fragment {fragment!r}")

    with tempfile.TemporaryDirectory(prefix="epiagentkit_sync_audit_") as directory:
        test_root = Path(directory)
        source = test_root / "source"
        target = test_root / "target"
        (source / "assets").mkdir(parents=True)
        (target / "assets").mkdir(parents=True)
        (source / "SKILL.md").write_text("new skill\n", encoding="utf-8")
        (source / "assets/template.pptx").write_bytes(b"new asset")
        (target / "SKILL.md").write_text("old skill\n", encoding="utf-8")
        old_asset = target / "assets/template.pptx"
        old_asset.write_bytes(b"old asset")
        old_asset.chmod(0o444)
        (target / "stale.txt").write_text("stale\n", encoding="utf-8")
        try:
            mirror_tree(source, target)
            if (target / "SKILL.md").read_text(encoding="utf-8") != "new skill\n":
                problems.append("sync mirror self-test: SKILL.md was not replaced")
            if old_asset.read_bytes() != b"new asset":
                problems.append("sync mirror self-test: read-only asset was not replaced")
            if (target / "stale.txt").exists():
                problems.append("sync mirror self-test: stale file was not removed")
            if list(target.rglob(".epi-*.tmp")):
                problems.append("sync mirror self-test: temporary files remain")
        except OSError as error:
            problems.append(f"sync mirror self-test failed: {error}")

    with tempfile.TemporaryDirectory(prefix="epiagentkit_partial_sync_") as directory:
        test_root = Path(directory)
        repo = test_root / "repo"
        target = test_root / "target"
        for name in ("alpha", "beta"):
            skill = repo / "skills" / name
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: test\n---\n", encoding="utf-8"
            )
        target.mkdir(parents=True)
        (target / "alpha").mkdir()
        (target / "alpha" / "SKILL.md").write_text("existing\n", encoding="utf-8")
        (target / LEGACY_SKILL_MANIFEST).write_text(
            '{"managed": ["alpha"]}\n', encoding="utf-8"
        )
        try:
            sync_skills(
                repo,
                target,
                exclude=set(),
                dry_run=False,
                include={"beta"},
                prune_stale=False,
            )
            managed = set(
                json.loads(
                    (target / SKILL_MANIFEST).read_text(encoding="utf-8")
                )["managed"]
            )
            if managed != {"alpha", "beta"}:
                problems.append("partial sync self-test: managed manifest was not merged")
            if (target / LEGACY_SKILL_MANIFEST).exists():
                problems.append("partial sync self-test: legacy manifest was not migrated")
            if not (target / "alpha" / "SKILL.md").is_file():
                problems.append("partial sync self-test: existing managed skill was removed")
        except OSError as error:
            problems.append(f"partial sync self-test failed: {error}")

    with tempfile.TemporaryDirectory(prefix="epiagentkit_hook_sync_") as directory:
        test_root = Path(directory)
        hooks_dir = test_root / ".claude" / "hooks"
        config_path = test_root / ".claude" / "settings.json"
        hooks_dir.mkdir(parents=True)
        original = {
            "model": "custom-model",
            "hooks": {
                "PostToolUse": [
                    {
                        "matcher": "Bash",
                        "hooks": [
                            {
                                "type": "command",
                                "command": "custom-quality-check",
                            },
                            {
                                "type": "command",
                                "command": "bash ~/.claude/hooks/fig_selfcheck.sh",
                            },
                        ],
                    }
                ]
            },
        }
        config_path.write_text(
            json.dumps(original, ensure_ascii=False), encoding="utf-8"
        )
        try:
            sync_hook_config(
                "claude", config_path, hooks_dir, dry_run=False, windows=True
            )
            first = json.loads(config_path.read_text(encoding="utf-8"))
            sync_hook_config(
                "claude", config_path, hooks_dir, dry_run=False, windows=True
            )
            second = json.loads(config_path.read_text(encoding="utf-8"))
            commands = [
                hook.get("command", "")
                for groups in second.get("hooks", {}).values()
                for group in groups
                if isinstance(group, dict)
                for hook in group.get("hooks", [])
                if isinstance(hook, dict)
            ]
            managed = [
                command
                for command in commands
                if any(name in command for name in MANAGED_HOOK_SCRIPTS)
            ]
            registered = [
                command
                for command in commands
                if any(name in command for name in REGISTERED_HOOK_SCRIPTS)
            ]
            legacy = MANAGED_HOOK_SCRIPTS - REGISTERED_HOOK_SCRIPTS
            if first != second:
                problems.append("hook sync self-test: repeated install is not idempotent")
            if second.get("model") != "custom-model" or "custom-quality-check" not in commands:
                problems.append("hook sync self-test: unrelated settings were not preserved")
            if len(managed) != len(REGISTERED_HOOK_SCRIPTS):
                problems.append("hook sync self-test: managed hook count is incorrect")
            if len(registered) != len(REGISTERED_HOOK_SCRIPTS):
                problems.append("hook sync self-test: registered hook count is incorrect")
            if any(any(name in command for name in legacy) for command in commands):
                problems.append("hook sync self-test: legacy checks remain separately registered")
            managed_entries = [
                hook
                for groups in second.get("hooks", {}).values()
                for group in groups
                if isinstance(group, dict)
                for hook in group.get("hooks", [])
                if isinstance(hook, dict)
                and any(name in hook.get("command", "") for name in MANAGED_HOOK_SCRIPTS)
            ]
            # Claude Code runs Windows hooks in Git Bash, where MSYS rewrites `cmd.exe /d /s /c`.
            if any(hook.get("shell") != "bash" for hook in managed_entries):
                problems.append("hook sync self-test: Claude Windows hook does not pin shell bash")
            if any("cmd.exe" in command or "run_hook.cmd" in command for command in managed):
                problems.append("hook sync self-test: Claude Windows hook routes through cmd")
            if any(not command.startswith("EPIAGENTKIT_HOOK_CLIENT=claude PYTHONUTF8=1 bash ") for command in managed):
                problems.append("hook sync self-test: client identity or UTF-8 mode is not forwarded")
            codex_command = hook_command(hooks_dir, "fig_selfcheck.sh", client="codex", windows=True)
            if not codex_command.startswith("cmd.exe /d /s /c call ") or "run_hook.cmd" not in codex_command:
                problems.append("hook sync self-test: Codex Windows hook bypasses run_hook.cmd")
            bash = shutil.which("bash")
            if os.name == "nt" and bash:
                # Execute the generated Claude command the way Claude Code does: through Git Bash.
                for script in ("post_bash_checks.sh", "post_edit_checks.sh", "protect_rawdata.sh"):
                    live = subprocess.run(
                        [bash, "-c", hook_command(ROOT / "hooks", script, client="claude", windows=True)],
                        cwd=ROOT, input="{}", capture_output=True, text=True,
                        encoding="utf-8", errors="replace",
                    )
                    if live.returncode != 0 or re.search(
                        r"not recognized|不是内部或外部命令|can't open file|No such file", live.stderr
                    ):
                        problems.append(
                            f"hook sync self-test: Claude command fails under Git Bash ({script}): "
                            f"rc={live.returncode} {live.stderr.strip()[:200]}"
                        )
            if not config_path.with_name("settings.json.epiagentkit.bak").is_file():
                problems.append("hook sync self-test: config backup was not created")
            if not hook_command(hooks_dir, "fig_selfcheck.sh", windows=False).startswith(
                "EPIAGENTKIT_HOOK_CLIENT=claude bash "
            ):
                problems.append("hook sync self-test: POSIX command does not use bash")
        except (OSError, ValueError) as error:
            problems.append(f"hook sync self-test failed: {error}")

    with tempfile.TemporaryDirectory(prefix="epiagentkit_install_audit_") as directory:
        home = Path(directory)
        test_repo = home / "source-repo"
        (test_repo / "skills").mkdir(parents=True)
        for name in ("CLAUDE.md", "AGENTS.md"):
            shutil.copy2(ROOT / name, test_repo / name)
        shutil.copytree(
            ROOT / "scripts",
            test_repo / "scripts",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copytree(ROOT / "hooks", test_repo / "hooks")
        shutil.copytree(
            ROOT / "skills" / "academic-humanizer",
            test_repo / "skills" / "academic-humanizer",
        )
        (home / ".epiclaude").mkdir()
        (home / ".epiclaude/state").write_text("legacy\n", encoding="utf-8")
        for platform, config_name in ((".claude", "settings.json"), (".codex", "hooks.json")):
            platform_home = home / platform
            (platform_home / "hooks").mkdir(parents=True)
            config_path = platform_home / config_name
            config_path.write_text(
                json.dumps({"model": "personal-model"}), encoding="utf-8"
            )
            config_path.with_name(f"{config_name}.epiclaude.bak").write_text(
                "legacy backup\n", encoding="utf-8"
            )
            (platform_home / "hooks" / "custom.sh").write_text(
                "#!/usr/bin/env bash\n", encoding="utf-8"
            )
            (platform_home / LEGACY_INSTALL_MANIFEST).write_text(
                '{"components": [], "skills": [], "skill_dirs": []}\n',
                encoding="utf-8",
            )
            (platform_home / "hooks" / LEGACY_HOOK_MANIFEST).write_text(
                '{"managed": []}\n', encoding="utf-8"
            )

        inline_conflict = home / ".codex/hooks/legacy_r_check.py"
        inline_conflict.write_text("Rscript -e 'parse(file=x)'\n", encoding="utf-8")
        codex_inline = home / ".codex/config.toml"
        codex_inline.write_text(
            "model = 'personal-model'\n\n"
            "[[hooks.PostToolUse]]\n"
            "matcher = 'apply_patch'\n"
            "[[hooks.PostToolUse.hooks]]\n"
            "type = 'command'\n"
            f"command = 'python \"{inline_conflict}\"'\n"
            "[[hooks.PostToolUse.hooks]]\n"
            "type = 'command'\n"
            "command = 'custom-quality-check'\n",
            encoding="utf-8",
        )

        compatibility = home / ".codex/skills"
        managed_duplicate = compatibility / "academic-humanizer"
        mirror_tree(ROOT / "skills/academic-humanizer", managed_duplicate)
        (compatibility / SKILL_MANIFEST).write_text(
            '{"managed": ["academic-humanizer"]}\n', encoding="utf-8"
        )
        personal_skill = compatibility / "personal-skill/SKILL.md"
        personal_skill.parent.mkdir(parents=True)
        personal_skill.write_text("personal skill\n", encoding="utf-8")
        system_skill = compatibility / ".system/system-skill/SKILL.md"
        system_skill.parent.mkdir(parents=True)
        system_skill.write_text("system skill\n", encoding="utf-8")

        install = [
            "install",
            "--target",
            "all",
            "--preset",
            "custom",
            "--skills",
            "academic-humanizer",
            "--with-rules",
            "--with-hooks",
            "--yes",
            "--repo-root",
            str(test_repo),
            "--home",
            str(home),
        ]

        before_dry_run = snapshot_tree(home)
        dry_run = run_epiagentkit([*install, "--dry-run"])
        if dry_run.returncode:
            problems.append(
                "Codex compatibility migration dry-run failed: "
                + (dry_run.stdout + dry_run.stderr).strip()
            )
        elif snapshot_tree(home) != before_dry_run:
            problems.append("Codex compatibility migration dry-run changed files")
        elif "MIGRATE Codex compatibility skills: academic-humanizer" not in dry_run.stdout:
            problems.append("Codex compatibility migration dry-run omitted the managed skill name")

        compatibility_mode = run_epiagentkit(
            [
                "sync",
                "--target",
                "codex",
                "--components",
                "skills",
                "--repo-root",
                str(test_repo),
                "--home",
                str(home),
                "--codex-layout",
                "both",
                "--dry-run",
            ]
        )
        if (
            compatibility_mode.returncode
            or "compatibility mode" not in compatibility_mode.stdout
        ):
            problems.append("Codex compatibility layout did not emit a warning")

        first = run_epiagentkit(install)
        if first.returncode:
            problems.append(
                "dual-platform install self-test failed: "
                + (first.stdout + first.stderr).strip()
            )
        else:
            expected_paths = (
                home / ".claude/CLAUDE.md",
                home / ".codex/AGENTS.md",
                home / ".gemini/config/rules/epiagentkit-rules-01.md",
                home / ".claude/skills/academic-humanizer/SKILL.md",
                home / ".agents/skills/academic-humanizer/SKILL.md",
                home / ".gemini/config/skills/academic-humanizer/SKILL.md",
                home / ".claude/.epiagentkit-install.json",
                home / ".codex/.epiagentkit-install.json",
                home / ".gemini/config/.epiagentkit-install.json",
                home / ".gemini/config/hooks.json",
                home / ".epiagentkit/state",
                home / ".claude/settings.json.epiagentkit.bak",
                home / ".codex/hooks.json.epiagentkit.bak",
                home / ".codex/config.toml.epiagentkit.bak",
            )
            missing = [str(path) for path in expected_paths if not path.is_file()]
            if missing:
                problems.append(
                    "dual-platform install self-test: missing files: " + ", ".join(missing)
                )
            if managed_duplicate.exists() or (compatibility / SKILL_MANIFEST).exists():
                problems.append(
                    "Codex compatibility migration left a verified managed duplicate"
                )
            if not personal_skill.is_file() or not system_skill.is_file():
                problems.append(
                    "Codex compatibility migration removed unmanaged or .system content"
                )
            legacy = [
                path
                for platform in (home / ".claude", home / ".codex")
                for path in (
                    platform / LEGACY_INSTALL_MANIFEST,
                    platform / "hooks" / LEGACY_HOOK_MANIFEST,
                )
                if path.exists()
            ]
            legacy.extend(home.glob("*/**/*.epiclaude.bak"))
            if (home / ".epiclaude").exists():
                legacy.append(home / ".epiclaude")
            if legacy:
                problems.append(
                    "dual-platform install self-test: legacy manifests remain: "
                    + ", ".join(map(str, legacy))
                )

            for config_path in (home / ".claude/settings.json", home / ".codex/hooks.json"):
                config = json.loads(config_path.read_text(encoding="utf-8"))
                if config.get("model") != "personal-model":
                    problems.append(
                        f"dual-platform install self-test: personal config changed: {config_path}"
                    )
            codex_hooks = json.loads(
                (home / ".codex/hooks.json").read_text(encoding="utf-8")
            )
            codex_commands = [
                handler.get("command", "")
                for groups in codex_hooks.get("hooks", {}).values()
                for group in groups
                for handler in group.get("hooks", [])
                if isinstance(handler, dict)
            ]
            if inline_conflict.exists() or "custom-quality-check" not in codex_commands:
                problems.append(
                    "hook conflict self-test: conflict was not deleted or custom hook was lost"
                )
            if "[[hooks." in codex_inline.read_text(encoding="utf-8"):
                problems.append("hook conflict self-test: Codex inline hooks were not migrated")
            try:
                login_shell = read_codex_login_shell_setting(codex_inline)
            except (OSError, ValueError) as error:
                problems.append(
                    "Codex runtime setting self-test could not read managed key: "
                    + str(error)
                )
            else:
                if login_shell is not False:
                    problems.append(
                        "Codex runtime setting self-test did not disable login-shell semantics"
                    )
            inline_text = codex_inline.read_text(encoding="utf-8")
            if "model = 'personal-model'" not in inline_text:
                problems.append(
                    "Codex runtime setting self-test changed unrelated personal TOML"
                )
            if any(
                line.strip().startswith("shell =")
                for line in inline_text.splitlines()
            ):
                problems.append(
                    "Codex runtime setting self-test wrote an unsupported shell key"
                )
            reports = list((home / ".epiagentkit/hook-conflict-reports").glob("*/manifest.json"))
            if len(reports) != 1:
                problems.append("hook conflict self-test: deletion report count is incorrect")

            before = snapshot_tree(home)
            second = run_epiagentkit(install)
            if second.returncode:
                problems.append(
                    "dual-platform reinstall self-test failed: "
                    + (second.stdout + second.stderr).strip()
                )
            elif snapshot_tree(home) != before:
                problems.append("dual-platform reinstall self-test: install is not idempotent")

            doctor = run_epiagentkit(
                [
                    "doctor",
                    "--target",
                    "all",
                    "--repo-root",
                    str(test_repo),
                    "--home",
                    str(home),
                    "--json",
                ]
            )
            try:
                doctor_payload = json.loads(doctor.stdout)
            except json.JSONDecodeError:
                doctor_payload = {}
            if doctor.returncode or not doctor_payload.get("ok"):
                problems.append(
                    "dual-platform doctor self-test failed: "
                    + (doctor.stdout + doctor.stderr).strip()
                )
            runtime_checks = {
                check.get("item")
                for check in doctor_payload.get("checks", [])
                if check.get("status") == "PASS"
            }
            if not {"claude.hook_runtime", "codex.hook_runtime", "agy.hook_runtime"} <= runtime_checks:
                problems.append(
                    "multi-platform doctor self-test did not execute all Windows hook launchers"
                )
            if not {"agy.rules", "agy.hook_config", "agy.skills.duplicate_roots"} <= runtime_checks:
                problems.append(
                    "multi-platform doctor self-test did not verify Antigravity rules, hooks, and duplicate roots"
                )
            if "codex.runtime.allow_login_shell" not in runtime_checks:
                problems.append(
                    "dual-platform doctor self-test did not verify the Codex runtime setting"
                )

            mirror_tree(
                ROOT / "skills/academic-humanizer",
                compatibility / "academic-humanizer",
            )
            duplicate_doctor = run_epiagentkit(
                [
                    "doctor",
                    "--target",
                    "codex",
                    "--repo-root",
                    str(test_repo),
                    "--home",
                    str(home),
                    "--json",
                ]
            )
            try:
                duplicate_payload = json.loads(duplicate_doctor.stdout)
            except json.JSONDecodeError:
                duplicate_payload = {}
            duplicate_checks = duplicate_payload.get("checks", [])
            if duplicate_doctor.returncode != 1 or not any(
                check.get("item") == "codex.skills.duplicate_roots"
                and check.get("status") == "FAIL"
                for check in duplicate_checks
            ):
                problems.append("Codex duplicate-root doctor self-test did not fail")

    with tempfile.TemporaryDirectory(prefix="epiagentkit_python_delivery_") as directory:
        delivery_root = Path(directory) / "reports"
        driver = Path(directory) / "create_python_delivery.R"
        scaffold = (ROOT / "skills/epi-project-audit/scripts/consulting_scaffold.R").as_posix()
        root_value = delivery_root.as_posix()
        driver.write_text(
            f'source("{scaffold}", encoding = "UTF-8")\n'
            f'create_delivery_pack("分析结果包", root = "{root_value}", '
            'language = "python")\n',
            encoding="utf-8",
        )
        delivery = subprocess.run(
            ["Rscript", str(driver)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        pack = delivery_root / "分析结果包"
        expected_python_pack = (
            pack / "run_pipeline.py",
            pack / "code/run_order.py",
            pack / "README.md",
            pack / "DELIVERY_CONTENTS.md",
        )
        expected_python_dirs = (pack / "outputs", pack / "run_records")
        if (
            delivery.returncode
            or not all(path.is_file() for path in expected_python_pack)
            or not all(path.is_dir() for path in expected_python_dirs)
        ):
            problems.append(
                "Python consulting scaffold self-test failed: "
                + (delivery.stdout + delivery.stderr).strip()
            )
        if (pack / "run_pipeline.R").exists():
            problems.append("Python consulting scaffold emitted an R entry point")

    notice_helper = ROOT / "hooks" / "_emit_notice.py"
    for client, expected_key in (("claude", "hookSpecificOutput"), ("codex", "systemMessage")):
        environment = os.environ.copy()
        environment["EPIAGENTKIT_HOOK_CLIENT"] = client
        result = subprocess.run(
            [sys.executable, str(notice_helper)],
            input="quality reminder",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
        )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            payload = {}
        if result.returncode or expected_key not in payload:
            problems.append(f"hook notice self-test: invalid {client} success payload")
    agy_env = os.environ.copy()
    agy_env["EPIAGENTKIT_HOOK_CLIENT"] = "agy"
    agy_notice = subprocess.run(
        [sys.executable, str(notice_helper)],
        input="quality reminder",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=agy_env,
    )
    try:
        agy_payload = json.loads(agy_notice.stdout)
    except json.JSONDecodeError:
        agy_payload = None
    if agy_notice.returncode or agy_payload != {} or "quality reminder" not in agy_notice.stderr:
        problems.append("hook notice self-test: invalid agy PostToolUse payload")

    with tempfile.TemporaryDirectory(prefix="epiagentkit_raw_guard_") as directory:
        project = Path(directory) / "project"
        (project / "01_data/rawdata").mkdir(parents=True)
        (project / "外部原始数据").mkdir()
        (project / "folder/供应方 原始导出").mkdir(parents=True)
        (project / "06_results").mkdir()
        (project / ".epiagentkit-raw-roots").write_text(
            "外部原始数据\nfolder/供应方 原始导出\n", encoding="utf-8"
        )
        raw_hook = ROOT / "hooks" / "protect_rawdata.sh"

        def raw_payload(path: str) -> str:
            return json.dumps({"tool_input": {"file_path": path}}, ensure_ascii=False)

        protected_paths = (
            "01_data/rawdata/record.csv",
            r"01_data\rawdata\record.csv",
            "外部原始数据/record.csv",
            r"folder\供应方 原始导出\record.csv",
            "../project/外部原始数据/record.csv",
            "06_results/../01_data/rawdata/record.csv",
            (project / "folder/供应方 原始导出/record.csv").as_posix(),
        )
        for path in protected_paths:
            result = run_hook_script(raw_hook, project, raw_payload(path))
            try:
                decision = json.loads(result.stdout)["hookSpecificOutput"][
                    "permissionDecision"
                ]
            except (json.JSONDecodeError, KeyError, TypeError):
                decision = ""
            if result.returncode or decision != "deny":
                problems.append(f"raw guard self-test did not deny canonical path: {path}")

        patch_payload = json.dumps(
            {
                "tool_input": {
                    "command": "*** Begin Patch\n"
                    "*** Update File: 外部原始数据/record.csv\n"
                    "*** End Patch"
                }
            },
            ensure_ascii=False,
        )
        patch_result = run_hook_script(raw_hook, project, patch_payload)
        if '"permissionDecision":"deny"' not in patch_result.stdout:
            problems.append("raw guard self-test did not inspect apply_patch paths")

        escaped_patch_payload = json.dumps(
            {
                "tool_input": {
                    "command": "*** Begin Patch\n"
                    "*** Update File: 06_results/../01_data/rawdata/record.csv\n"
                    "*** End Patch"
                }
            }
        )
        escaped_patch = run_hook_script(raw_hook, project, escaped_patch_payload)
        if '"permissionDecision":"deny"' not in escaped_patch.stdout:
            problems.append("raw guard self-test missed apply_patch path escape")

        opaque_commands = (
            "Set-Content -LiteralPath '01_data/rawdata/record.csv' -Value x",
            "python -c \"from pathlib import Path; Path('01_data/rawdata/record.csv').write_text('x')\"",
        )
        for command in opaque_commands:
            result = run_hook_script(
                raw_hook,
                project,
                json.dumps({"tool_input": {"command": command}}),
            )
            if result.returncode or result.stdout.strip() or result.stderr.strip():
                problems.append(
                    "raw guard self-test: early validation claimed to parse opaque shell writes"
                )

        for path in (
            "06_results/output.xlsx",
            "外部原始数据/../06_results/output.xlsx",
        ):
            result = run_hook_script(raw_hook, project, raw_payload(path))
            if result.returncode or result.stdout.strip() or result.stderr.strip():
                problems.append(f"raw guard self-test blocked derived path: {path}")

    with tempfile.TemporaryDirectory(prefix="epiagentkit_text_scan_") as directory:
        project = Path(directory)
        allowed = project / "report.md"
        backlog = project / "BACKLOG.md"
        bad_emoji = project / "bad_emoji.md"
        bad_backlog = project / "bad_backlog.md"
        bad_trace = project / "bad_trace.md"
        allowed.write_text("A → B ↔ C ↑ ↓；1±2；2×3；x≥y≤z；37℃\n", encoding="utf-8")
        checkmark = chr(0x2705)
        backlog.write_text(
            "| 待完善内容 | 完善方式 | 重要性 | 状态 |\n"
            f"| 【分析】复核 | 人工 | 建议 | {checkmark} 2026-07-13 |\n",
            encoding="utf-8",
        )
        bad_emoji.write_text("status " + chr(0x1F600) + "\n", encoding="utf-8")
        bad_backlog.write_text(
            "| 待完善内容 | 完善方式 | 重要性 | 状态 |\n"
            f"| {checkmark} 错列 | 人工 | 建议 | 完成 |\n",
            encoding="utf-8",
        )
        bad_trace.write_text("作为" + "AI助手，我为你生成了以下报告。\n", encoding="utf-8")
        scan_hook = ROOT / "hooks" / "scan_ai_trace.sh"
        for path in (allowed, backlog):
            result = run_hook_script(
                scan_hook, project, raw_payload(path.relative_to(project).as_posix())
            )
            if result.returncode or result.stdout.strip() or result.stderr.strip():
                problems.append(f"text scan self-test rejected allowed symbols: {path.name}")
        for path in (bad_emoji, bad_backlog, bad_trace):
            result = run_hook_script(
                scan_hook, project, raw_payload(path.relative_to(project).as_posix())
            )
            if result.returncode != 2:
                problems.append(f"text scan self-test allowed forbidden content: {path.name}")

    file_state = load_module("epiagentkit_file_state", ROOT / "hooks" / "_file_state.py")
    with tempfile.TemporaryDirectory(prefix="epiagentkit_file_state_") as directory:
        invalid_state = Path(directory) / "invalid.json"
        invalid_state.write_text("{}\n", encoding="utf-8")
        invalid_files, invalid_baseline = file_state.load_previous(invalid_state)
        if invalid_files or not invalid_baseline:
            problems.append("file state self-test: incomplete state was not reset to baseline")
        path = Path(directory) / "Fig1_test.png"
        base_ns = 1_700_000_000_000_000_000
        path.write_bytes(b"first")
        os.utime(path, ns=(base_ns, base_ns))
        calls: list[Path] = []

        def counted_digest(target: Path) -> str:
            calls.append(target)
            return hashlib.sha256(target.read_bytes()).hexdigest()

        files = {"04_figures/Fig1_test.png": path}
        first_state, first_changed = file_state.update_fingerprints(
            files, {}, True, counted_digest
        )
        if first_changed or len(calls) != 1:
            problems.append("file state self-test: baseline was not silent and complete")
        calls.clear()
        _, unchanged = file_state.update_fingerprints(
            files, first_state, False, counted_digest
        )
        if unchanged or calls:
            problems.append("file state self-test: unchanged stat triggered hashing")
        path.write_bytes(b"first")
        os.utime(path, ns=(base_ns + 2_000_000_000, base_ns + 2_000_000_000))
        calls.clear()
        second_state, same_content = file_state.update_fingerprints(
            files, first_state, False, counted_digest
        )
        if same_content or len(calls) != 1:
            problems.append("file state self-test: stat candidate was not hash-checked")
        path.write_bytes(b"other")
        os.utime(path, ns=(base_ns + 4_000_000_000, base_ns + 4_000_000_000))
        calls.clear()
        _, content_changed = file_state.update_fingerprints(
            files, second_state, False, counted_digest
        )
        if content_changed != ["04_figures/Fig1_test.png"] or len(calls) != 1:
            problems.append("file state self-test: changed candidate was not reported")

    with tempfile.TemporaryDirectory(prefix="epiagentkit_hook_aggregate_") as directory:
        project = Path(directory) / "project"
        state = Path(directory) / "state"
        code = project / "02_code"
        figures = project / "04_figures"
        results = project / "06_results"
        code.mkdir(parents=True)
        figures.mkdir()
        results.mkdir()
        good_r = code / "01_good.R"
        bad_r = code / "02_bad.R"
        bad_text = project / "report.md"
        good_r.write_text("x <- 1\n", encoding="utf-8")
        bad_r.write_text("x <-\n", encoding="utf-8")
        bad_text.write_text("作为" + "AI助手，我为你生成了以下报告。\n", encoding="utf-8")
        figure = figures / "Fig1_test.png"
        figure.write_bytes(b"png fixture")
        os.utime(figure, (1, 1))
        (results / "model.rds").write_bytes(b"rds fixture")

        edit_hook = ROOT / "hooks" / "post_edit_checks.sh"
        bash_hook = ROOT / "hooks" / "post_bash_checks.sh"

        def edit_payload(path: Path) -> str:
            return json.dumps(
                {"tool_input": {"file_path": path.relative_to(project).as_posix()}}
            )

        good = run_hook_script(edit_hook, project, edit_payload(good_r))
        bad_syntax = run_hook_script(edit_hook, project, edit_payload(bad_r))
        bad_trace = run_hook_script(edit_hook, project, edit_payload(bad_text))
        if good.returncode or good.stdout.strip() or good.stderr.strip():
            problems.append("aggregate edit hook self-test: valid R file did not pass cleanly")
        if bad_syntax.returncode != 2 or "R 语法检查未过" not in bad_syntax.stderr:
            problems.append("aggregate edit hook self-test: R syntax failure was not preserved")
        if bad_trace.returncode != 2 or "助手口吻、过程痕迹或禁止字符" not in bad_trace.stderr:
            problems.append("aggregate edit hook self-test: text trace failure was not preserved")

        hook_env = {"EPIAGENTKIT_STATE_HOME": str(state)}
        baseline = run_hook_script(bash_hook, project, environment=hook_env)
        if baseline.returncode or baseline.stdout.strip() or baseline.stderr.strip():
            problems.append("aggregate Bash hook self-test: first baseline reported old files")

        figure.write_bytes(b"png fixture changed")
        (results / "model.rds").write_bytes(b"rds fixture changed")
        combined = run_hook_script(bash_hook, project, environment=hook_env)
        repeated = run_hook_script(bash_hook, project, environment=hook_env)
        try:
            combined_payload = json.loads(combined.stdout)
            combined_message = combined_payload["hookSpecificOutput"]["additionalContext"]
        except (json.JSONDecodeError, KeyError, TypeError):
            combined_message = ""
        if (
            combined.returncode
            or "检测到新生成/修改的图" not in combined_message
            or "检测到 06_results/ 新写入 .rds" not in combined_message
        ):
            problems.append("aggregate Bash hook self-test: combined notice lost a check")
        if repeated.returncode or repeated.stdout.strip() or repeated.stderr.strip():
            problems.append("aggregate Bash hook self-test: repeated notice was not deduplicated")

        figure.write_bytes(b"changed png content with a different size")
        os.utime(figure, (1, 1))
        changed = run_hook_script(bash_hook, project, environment=hook_env)
        try:
            changed_message = json.loads(changed.stdout)["hookSpecificOutput"][
                "additionalContext"
            ]
        except (json.JSONDecodeError, KeyError, TypeError):
            changed_message = ""
        if changed.returncode or "Fig1_test.png" not in changed_message:
            problems.append(
                "aggregate Bash hook self-test: candidate content change was missed"
            )

        second_project = Path(directory) / "second_project"
        second_figure = second_project / "04_figures/Fig1_test.png"
        second_figure.parent.mkdir(parents=True)
        second_figure.write_bytes(b"png fixture")
        second_baseline = run_hook_script(bash_hook, second_project, environment=hook_env)
        second_figure.write_bytes(b"png fixture changed")
        same_name = run_hook_script(bash_hook, second_project, environment=hook_env)
        same_name_repeat = run_hook_script(bash_hook, second_project, environment=hook_env)
        try:
            same_name_message = json.loads(same_name.stdout)["hookSpecificOutput"][
                "additionalContext"
            ]
        except (json.JSONDecodeError, KeyError, TypeError):
            same_name_message = ""
        if (
            second_baseline.returncode
            or second_baseline.stdout.strip()
            or second_baseline.stderr.strip()
            or same_name.returncode
            or "Fig1_test.png" not in same_name_message
        ):
            problems.append(
                "aggregate Bash hook self-test: project-scoped state collided on same Fig name"
            )
        if (
            same_name_repeat.returncode
            or same_name_repeat.stdout.strip()
            or same_name_repeat.stderr.strip()
        ):
            problems.append(
                "aggregate Bash hook self-test: second project notice was not deduplicated"
            )

    with tempfile.TemporaryDirectory(prefix="epiagentkit_final_check_") as directory:
        root = Path(directory)
        check_command = ROOT / "scripts" / "epiagentkit.py"

        missing_result = run_epiagentkit(
            ["check-project", str(root / "missing"), "--json"]
        )
        try:
            missing_payload = json.loads(missing_result.stdout)
        except json.JSONDecodeError:
            missing_payload = {}
        if missing_result.returncode != 1 or "project.not_directory" not in {
            item.get("check") for item in missing_payload.get("findings", [])
        }:
            problems.append("final project check self-test accepted a missing project root")

        good = root / "good"
        (good / "01_data/rawdata").mkdir(parents=True)
        (good / "02_code").mkdir(parents=True)
        (good / "02_code/vendored").mkdir()
        (good / "02_code/lib").mkdir()
        (good / "03_tables").mkdir()
        (good / "04_figures").mkdir()
        (good / "07_paper").mkdir()
        (good / "09_backup").mkdir()
        (good / "node_modules").mkdir()
        (good / "01_data/rawdata/secret.env").write_text(
            "api_key = should_never_be_scanned\n", encoding="utf-8"
        )
        (good / "09_backup/report_final.md").write_text("old\n", encoding="utf-8")
        (good / "node_modules/cache.log").write_text(
            "WARNING should be pruned\n", encoding="utf-8"
        )
        (good / "02_code/01_clean.R").write_text("x <- 1\n", encoding="utf-8")
        (good / "02_code/00_setup.R").write_text("VALUE <- 1\n", encoding="utf-8")
        for helper in (
            "config.py",
            "registry.py",
            "conventions.py",
            "lib.py",
            "modelling.py",
            "custom_helper.py",
        ):
            (good / "02_code" / helper).write_text("VALUE = 1\n", encoding="utf-8")
        (good / "02_code/vendored/helper.py").write_text("VALUE = 1\n", encoding="utf-8")
        (good / ".epiagentkit-check.json").write_text(
            json.dumps({"code_helper_files": ["custom_helper.py"]}), encoding="utf-8"
        )
        table = good / "03_tables/Table1_baseline.xlsx"
        chart_png = good / "04_figures/Fig1_flow.png"
        chart_pdf = good / "04_figures/Fig1_flow.pdf"
        source = good / "07_paper/results.yaml"
        summary = good / "07_paper/0_result_summaries.md"
        table.write_bytes(b"xlsx")
        chart_png.write_bytes(b"png")
        chart_pdf.write_bytes(b"pdf")
        source.write_text("schema_version: 1\n", encoding="utf-8")
        summary.write_text("summary\n", encoding="utf-8")
        os.utime(source, (1, 1))
        os.utime(table, (2, 2))
        os.utime(chart_png, (2, 2))
        os.utime(chart_pdf, (2, 2))
        os.utime(summary, (3, 3))
        (good / "identifiers.md").write_text(
            "sha256:" + "a" * 64 + "\n"
            "10.1234/abcdefghijklmnopqrstuvwxyz123456789\n"
            "https://example.org/path/abcdefghijklmnopqrstuvwxyz123456789\n"
            "123e4567-e89b-12d3-a456-426614174000\n",
            encoding="utf-8",
        )
        (good / "settings.py").write_text(
            'api_key = os.getenv("API_KEY")\n'
            'password = "replace_me"\n'
            "this_is_a_long_descriptive_runtime_identifier_without_a_secret = True\n",
            encoding="utf-8",
        )
        (good / "package-lock.json").write_text(
            '{"integrity":"sha512-AbCdEfGhIjKlMnOpQrStUvWxYz0123456789+/="}\n',
            encoding="utf-8",
        )
        good_result = subprocess.run(
            [sys.executable, str(check_command), "check-project", str(good), "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            good_payload = json.loads(good_result.stdout)
        except json.JSONDecodeError:
            good_payload = {}
        if good_result.returncode or not good_payload.get("ok"):
            problems.append("final project check self-test rejected a valid fixture")
        good_findings = good_payload.get("findings", [])
        good_errors = [item for item in good_findings if item.get("level") == "ERROR"]
        good_checks = {item.get("check") for item in good_findings}
        if good_errors:
            problems.append("final project check self-test emitted errors for legal helpers/formats")
        if "figures.duplicate_number" in good_checks:
            problems.append("final project check self-test rejected PNG/PDF with same Fig stem")
        if not {
            "results.source_mtime_older_than_outputs",
            "provenance.receipt_missing",
        } <= good_checks:
            problems.append("final project check self-test did not downgrade mtime to warnings")
        if {"secrets.named_credential", "secrets.high_entropy", "naming.legacy_version"} & good_checks:
            problems.append("final project check self-test failed pruning or benign-token filters")

        escape = good / ".epiagentkit-check.json"
        escape.write_text(
            json.dumps({"provenance_receipt": "../outside-receipt.json"}),
            encoding="utf-8",
        )
        escape_result = run_epiagentkit(["check-project", str(good), "--json"])
        try:
            escape_payload = json.loads(escape_result.stdout)
        except json.JSONDecodeError:
            escape_payload = {}
        if escape_result.returncode != 1 or "contract.invalid" not in {
            item.get("check") for item in escape_payload.get("findings", [])
        }:
            problems.append("final project check self-test allowed provenance path escape")
        escape.write_text(
            json.dumps({"code_helper_files": ["custom_helper.py"]}),
            encoding="utf-8",
        )

        receipt_bad = root / "receipt_bad"
        (receipt_bad / "07_paper").mkdir(parents=True)
        receipt_source = receipt_bad / "07_paper/results.yaml"
        receipt_summary = receipt_bad / "07_paper/0_result_summaries.md"
        receipt_source.write_text("schema_version: 1\n", encoding="utf-8")
        receipt_summary.write_text("summary\n", encoding="utf-8")
        (receipt_bad / "07_paper/results.provenance.json").write_text(
            json.dumps(
                {
                    "files": {
                        "07_paper/results.yaml": "0" * 64,
                        "07_paper/0_result_summaries.md": hashlib.sha256(
                            receipt_summary.read_bytes()
                        ).hexdigest(),
                    }
                }
            ),
            encoding="utf-8",
        )
        receipt_result = run_epiagentkit(
            ["check-project", str(receipt_bad), "--json"]
        )
        try:
            receipt_payload = json.loads(receipt_result.stdout)
        except json.JSONDecodeError:
            receipt_payload = {}
        if receipt_result.returncode != 1 or "provenance.hash_mismatch" not in {
            item.get("check") for item in receipt_payload.get("findings", [])
        }:
            problems.append("final project check self-test missed provenance hash mismatch")

        bad = root / "bad"
        (bad / "01_data/rawdata").mkdir(parents=True)
        (bad / "02_code").mkdir()
        (bad / "03_tables").mkdir()
        (bad / "04_figures").mkdir()
        (bad / "07_paper").mkdir()
        (bad / "01_data/rawdata/source.csv").write_text("id\n1\n", encoding="utf-8")
        (bad / "02_code/01_clean.R").write_text("x <- 1\n", encoding="utf-8")
        (bad / "02_code/03_model.R").write_text("x <- 2\n", encoding="utf-8")
        (bad / "02_code/unexpected.py").write_text("VALUE = 1\n", encoding="utf-8")
        bad_table = bad / "03_tables/Table1_result.xlsx"
        (bad / "04_figures/Fig1_flow.png").write_bytes(b"png")
        (bad / "04_figures/Fig1_other.pdf").write_bytes(b"pdf")
        bad_source = bad / "07_paper/results.yaml"
        bad_summary = bad / "07_paper/0_result_summaries.md"
        bad_table.write_bytes(b"xlsx")
        bad_source.write_text("schema_version: 1\n", encoding="utf-8")
        bad_summary.write_text("summary\n", encoding="utf-8")
        os.utime(bad_source, (1, 1))
        os.utime(bad_table, (2, 2))
        os.utime(bad_summary, (3, 3))
        (bad / "report_final.md").write_text("report\n", encoding="utf-8")
        (bad / "run.log").write_text("WARNING detected\n", encoding="utf-8")
        alphabet = string.ascii_letters + string.digits
        secret_value = "".join(alphabet[(index * 17) % len(alphabet)] for index in range(48))
        (bad / "config.toml").write_text(
            "api_key = \"" + secret_value + "\"\n", encoding="utf-8"
        )
        subprocess.run(
            ["git", "init", "-q"],
            cwd=bad,
            capture_output=True,
            check=True,
        )
        subprocess.run(
            ["git", "add", "01_data/rawdata/source.csv"],
            cwd=bad,
            capture_output=True,
            check=True,
        )
        bad_result = subprocess.run(
            [sys.executable, str(check_command), "check-project", str(bad), "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            bad_payload = json.loads(bad_result.stdout)
        except json.JSONDecodeError:
            bad_payload = {}
        checks = {item.get("check") for item in bad_payload.get("findings", [])}
        required_checks = {
            "rawdata.worktree_modified",
            "code.numbering_gap",
            "code.unnumbered_script",
            "figures.duplicate_number",
            "naming.legacy_version",
            "logs.abnormal_term",
            "secrets.named_credential",
            "secrets.high_entropy",
        }
        if bad_result.returncode != 1 or not required_checks <= checks:
            problems.append("final project check self-test missed a required failure class")
        if secret_value in bad_result.stdout or secret_value in bad_result.stderr:
            problems.append("final project check self-test exposed a credential value")
        named_secret = [
            item
            for item in bad_payload.get("findings", [])
            if item.get("check") == "secrets.named_credential"
        ]
        if not named_secret or not all(
            item.get("path") and item.get("key") and "@" in item["key"]
            for item in named_secret
        ):
            problems.append("final project check self-test omitted secret path/key/line")

    for skill_dir in (ROOT / "skills").iterdir():
        if not skill_dir.is_dir():
            continue
        for directory in (item for item in skill_dir.rglob("*") if item.is_dir()):
            if directory.parent != skill_dir and directory.name == directory.parent.name:
                problems.append(
                    "skill path audit: redundant repeated directory lengthens Windows path: "
                    + str(directory.relative_to(ROOT))
                )

    cmd_bytes = (ROOT / "hooks" / "run_hook.cmd").read_bytes()
    if b"\r\n" not in cmd_bytes or b"\n" in cmd_bytes.replace(b"\r\n", b""):
        problems.append("hook path audit: run_hook.cmd must use CRLF line endings")
    cmd_text = cmd_bytes.decode("utf-8", errors="replace").lower()
    if "where bash.exe" in cmd_text:
        problems.append("hook path audit: run_hook.cmd must not resolve WSL bash.exe")
    if "where git.exe" not in cmd_text:
        problems.append("hook path audit: run_hook.cmd must resolve Git for Windows first")

    if os.name == "nt":
        with tempfile.TemporaryDirectory(prefix="epiagentkit_bash_priority_") as directory:
            fixture = Path(directory)
            wsl_dir = fixture / "Windows WSL"
            git_cmd = fixture / "Portable Git" / "cmd"
            git_bin = fixture / "Portable Git" / "bin"
            wsl_dir.mkdir(parents=True)
            git_cmd.mkdir(parents=True)
            git_bin.mkdir(parents=True)
            system32 = Path(os.environ["SystemRoot"]) / "System32"
            shutil.copy2(system32 / "where.exe", wsl_dir / "bash.exe")
            shutil.copy2(system32 / "where.exe", git_cmd / "git.exe")
            shutil.copy2(system32 / "more.com", git_bin / "bash.exe")
            probe = fixture / "probe.sh"
            probe.write_bytes(b"GIT_BASH_SELECTED\n")
            env = os.environ.copy()
            env["PATH"] = os.pathsep.join((str(wsl_dir), str(git_cmd), str(system32)))
            wrapper = ROOT / "hooks" / "run_hook.cmd"
            result = subprocess.run(
                f'cmd.exe /d /s /c call "{wrapper}" "{probe}" "audit"',
                cwd=fixture,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
            if result.returncode or "GIT_BASH_SELECTED" not in result.stdout:
                problems.append(
                    "Windows hook launcher self-test did not prefer Git Bash over WSL bash.exe"
                )

    if problems:
        print("Workflow contract audit failed:")
        for problem in problems:
            print(f"- {problem}")
        return 1

    print("Workflow contract audit passed.")
    return 0


if __name__ == "__main__":
    configure_utf8_environment()
    raise SystemExit(main())
