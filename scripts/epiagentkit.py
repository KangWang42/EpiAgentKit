#!/usr/bin/env python3
"""Unified EpiAgentKit entry point for configuration and project checks."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import configure_user
import sync_user_configs
from config_core import (
    AGY_HOOK_NAME,
    AGY_RULE_MAX_BYTES,
    AGY_RULE_PREFIX,
    CODEX_COMPATIBILITY_WARNING,
    HOOK_MANIFEST,
    INSTALL_MANIFEST,
    INSTALL_SCHEMA,
    LEGACY_HOOK_MANIFEST,
    LEGACY_INSTALL_MANIFEST,
    LEGACY_SKILL_MANIFEST,
    PRESETS,
    PROJECT_NAME,
    RULE_MANIFEST,
    SKILL_MANIFEST,
    active_manifest,
    agy_skill_discovery_roots,
    available_skills,
    local_skill_excludes,
    load_json,
    preserve_global_rules,
    render_agy_rule_files,
    resolve_agy_home,
    resolve_codex_skill_dirs,
)


HELP = """EpiAgentKit multi-platform configuration manager (Claude Code, Codex, Antigravity)

Usage:
  python scripts/epiagentkit.py install [configure options]
  python scripts/epiagentkit.py sync [sync options]
  python scripts/epiagentkit.py doctor [doctor options]
  python scripts/epiagentkit.py check-project [project] [--release] [--json]
  python scripts/epiagentkit.py lookup [--root skills] search "query" [--skill name]
  python scripts/epiagentkit.py history [sync|summary|feedback|search|mark] [options]
  python scripts/epiagentkit.py list

Run a subcommand with --help for details.
"""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_map(root: Path) -> dict[str, str]:
    if not root.is_dir():
        return {}
    return {
        item.relative_to(root).as_posix(): digest(item)
        for item in root.rglob("*")
        if item.is_file()
        and "__pycache__" not in item.parts
        and item.suffix != ".pyc"
        and item.name
        not in {
            SKILL_MANIFEST,
            HOOK_MANIFEST,
            LEGACY_SKILL_MANIFEST,
            LEGACY_HOOK_MANIFEST,
        }
    }


def tree_matches(source: Path, target: Path) -> bool:
    """Require every managed source file while allowing unrelated target files."""
    expected = tree_map(source)
    actual = tree_map(target)
    return all(actual.get(relative) == checksum for relative, checksum in expected.items())


def probe_windows_hook_launcher(wrapper: Path) -> tuple[bool, str]:
    """Run a minimal hook through the installed Windows launcher."""
    if os.name != "nt":
        return True, f"{wrapper} (Windows runtime probe not required)"
    if not wrapper.is_file():
        return False, f"missing {wrapper}"
    try:
        with tempfile.TemporaryDirectory(prefix="epiagentkit_hook_probe_") as directory:
            probe = Path(directory) / "probe.sh"
            probe.write_bytes(b"exit 0\n")
            result = subprocess.run(
                f'cmd.exe /d /s /c call "{wrapper}" "{probe}" "doctor"',
                cwd=directory,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
    except OSError as error:
        return False, f"{wrapper}: {error}"
    if result.returncode:
        message = (result.stderr or result.stdout).strip()
        detail = f"{wrapper}: exit {result.returncode}"
        if message:
            detail += f"; {message[:300]}"
        return False, detail
    return True, str(wrapper)


def codex_skill_duplicates(home: Path, codex_home: Path) -> dict[str, list[Path]]:
    """Find same-named skills visible from both Codex discovery roots."""
    roots = [home / ".agents" / "skills", codex_home / "skills"]
    locations: dict[str, list[Path]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for item in root.iterdir():
            if item.is_dir() and (item / "SKILL.md").is_file():
                locations.setdefault(item.name, []).append(item)
    return {name: paths for name, paths in locations.items() if len(paths) > 1}


def agy_skill_duplicates(home: Path, agy_home: Path) -> dict[str, list[Path]]:
    """Find same-named skills visible across Antigravity global discovery roots."""
    locations: dict[str, list[Path]] = {}
    for root in agy_skill_discovery_roots(home, agy_home):
        if not root.is_dir():
            continue
        for item in root.iterdir():
            if item.is_dir() and (item / "SKILL.md").is_file():
                locations.setdefault(item.name, []).append(item)
    return {name: paths for name, paths in locations.items() if len(paths) > 1}


def agy_rules_match(root: Path, rules_dir: Path, *, require_manifest: bool = True) -> tuple[bool, str]:
    """Verify Antigravity modular always_on rule files match CLAUDE.md and stay <= 24 KB."""
    source_rule = root / "CLAUDE.md"
    if not source_rule.is_file():
        return False, f"missing source {source_rule}"
    expected = render_agy_rule_files(source_rule.read_text(encoding="utf-8-sig"))
    if not rules_dir.is_dir():
        return False, f"missing {rules_dir}"
    if require_manifest:
        manifest_path = rules_dir / RULE_MANIFEST
        try:
            managed = load_json(manifest_path).get("managed", [])
        except (OSError, ValueError, json.JSONDecodeError) as error:
            return False, f"{manifest_path}: {error}"
        if not isinstance(managed, list) or sorted(managed) != sorted(expected):
            return False, f"{manifest_path}: managed rule list mismatch"
    existing_prefixed = {
        item.name
        for item in rules_dir.iterdir()
        if item.is_file() and item.name.startswith(AGY_RULE_PREFIX) and item.suffix == ".md"
    }
    if existing_prefixed != set(expected):
        return False, f"{rules_dir}: expected {sorted(expected)}, found {sorted(existing_prefixed)}"
    for name, content in expected.items():
        target = rules_dir / name
        raw = target.read_bytes()
        if len(raw) > AGY_RULE_MAX_BYTES:
            return False, f"{target}: {len(raw)} bytes exceeds {AGY_RULE_MAX_BYTES}"
        if raw != content.encode("utf-8"):
            return False, f"{target}: content differs from repository CLAUDE.md"
    return True, f"{rules_dir} ({len(expected)} file(s), <= {AGY_RULE_MAX_BYTES} B each)"


def doctor_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=f"{Path(sys.argv[0]).name} doctor",
        description="Verify an installed Claude Code, Codex, and Antigravity configuration.",
    )
    parser.add_argument("--target", choices=("claude", "codex", "agy", "all"), default="all")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--claude-home", type=Path)
    parser.add_argument("--codex-home", type=Path)
    parser.add_argument("--agy-home", type=Path)
    parser.add_argument("--codex-skills-dir", type=Path, action="append")
    parser.add_argument(
        "--codex-layout",
        choices=("auto", "agents", "codex", "both"),
        default="auto",
    )
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def check_platform(
    platform: str,
    root: Path,
    platform_home: Path,
    fallback_skill_dirs: list[Path],
) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []

    def record(ok: bool, item: str, detail: str) -> None:
        checks.append({"status": "PASS" if ok else "FAIL", "item": item, "detail": detail})

    manifest_path = active_manifest(
        platform_home, INSTALL_MANIFEST, LEGACY_INSTALL_MANIFEST
    )
    try:
        manifest = load_json(manifest_path)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        record(False, f"{platform}.manifest", str(error))
        return checks
    if not manifest:
        record(False, f"{platform}.manifest", f"missing {manifest_path}")
        return checks
    valid_project = manifest.get("project") == PROJECT_NAME or (
        manifest_path.name == LEGACY_INSTALL_MANIFEST
        and manifest.get("project") == "EpiClaude"
    )
    record(
        manifest.get("schema") == INSTALL_SCHEMA
        and valid_project
        and manifest.get("platform") == platform,
        f"{platform}.manifest",
        str(manifest_path),
    )
    components = set(manifest.get("components", []))

    if "rules" in components:
        if platform == "agy":
            ok, detail = agy_rules_match(root, platform_home / "rules", require_manifest=True)
            record(ok, "agy.rules", detail)
        else:
            target_rule = platform_home / ("CLAUDE.md" if platform == "claude" else "AGENTS.md")
            source_rule = root / "CLAUDE.md"
            ok = target_rule.is_file() and digest(target_rule) == digest(source_rule)
            record(ok, f"{platform}.rules", str(target_rule))
    elif preserve_global_rules(root):
        if platform == "agy":
            rules_dir = platform_home / "rules"
            matches, _detail = agy_rules_match(root, rules_dir, require_manifest=False)
            checks.append({
                "status": "PASS" if matches else "WARN",
                "item": "agy.rules.preserved",
                "detail": (
                    f"{rules_dir}: preserved rules match the repository"
                    if matches else
                    f"{rules_dir}: rules are preserved by local policy and differ or are missing; "
                    "new repository rules are not confirmed active"
                ),
            })
        else:
            target_rule = platform_home / ("CLAUDE.md" if platform == "claude" else "AGENTS.md")
            source_rule = root / "CLAUDE.md"
            matches = target_rule.is_file() and source_rule.is_file() and digest(target_rule) == digest(source_rule)
            checks.append({
                "status": "PASS" if matches else "WARN",
                "item": f"{platform}.rules.preserved",
                "detail": (
                    f"{target_rule}: preserved rules match the repository"
                    if matches else
                    f"{target_rule}: rules are preserved by local policy and differ or are missing; "
                    "new repository rules are not confirmed active"
                ),
            })

    if platform == "codex" and ({"rules", "runtime"} & components):
        config_path = platform_home / "config.toml"
        try:
            login_shell = sync_user_configs.read_codex_login_shell_setting(
                config_path
            )
        except (OSError, ValueError) as error:
            record(False, "codex.runtime.allow_login_shell", str(error))
        else:
            detail = (
                f"{config_path}: false"
                if login_shell is False
                else f"{config_path}: missing or not false"
            )
            record(
                login_shell is False,
                "codex.runtime.allow_login_shell",
                detail,
            )

    if "skills" in components:
        skill_dirs = [Path(value) for value in manifest.get("skill_dirs", [])] or fallback_skill_dirs
        expected = set(manifest.get("skills", []))
        for skill_dir in skill_dirs:
            if sync_user_configs.same_path(root / "skills", skill_dir):
                managed = set(available_skills(root))
                detail = f"{skill_dir} (repository source is active)"
                record(expected <= managed, f"{platform}.skills.manifest", detail)
            else:
                try:
                    manifest_path = active_manifest(
                        skill_dir, SKILL_MANIFEST, LEGACY_SKILL_MANIFEST
                    )
                    managed = set(load_json(manifest_path).get("managed", []))
                    record(expected <= managed, f"{platform}.skills.manifest", str(skill_dir))
                except (OSError, ValueError, json.JSONDecodeError) as error:
                    record(False, f"{platform}.skills.manifest", str(error))
                    continue
            for name in sorted(expected):
                source = root / "skills" / name
                target = skill_dir / name
                record(
                    source.is_dir() and tree_map(source) == tree_map(target),
                    f"{platform}.skill.{name}",
                    str(target),
                )

    if "hooks" in components:
        hook_dir = platform_home / "hooks"
        record(tree_matches(root / "hooks", hook_dir), f"{platform}.hooks", str(hook_dir))
        runtime_ok, runtime_detail = probe_windows_hook_launcher(
            hook_dir / "run_hook.cmd"
        )
        record(runtime_ok, f"{platform}.hook_runtime", runtime_detail)
        config_path = platform_home / ("settings.json" if platform == "claude" else "hooks.json")
        try:
            config = load_json(config_path)
            if platform == "agy":
                named = config.get(AGY_HOOK_NAME)
                handlers = [
                    hook
                    for groups in (named.values() if isinstance(named, dict) else [])
                    if isinstance(groups, list)
                    for group in groups
                    if isinstance(group, dict)
                    for hook in group.get("hooks", [])
                    if isinstance(hook, dict)
                ]
                commands = [str(hook.get("command", "")) for hook in handlers]
                unsupported_fields = any(
                    "statusMessage" in hook or "shell" in hook for hook in handlers
                )
            else:
                commands = [
                    str(hook.get("command", ""))
                    for groups in config.get("hooks", {}).values()
                    for group in groups
                    if isinstance(group, dict)
                    for hook in group.get("hooks", [])
                    if isinstance(hook, dict)
                ]
                unsupported_fields = False
            counts = {
                name: sum(name in command for command in commands)
                for name in sync_user_configs.REGISTERED_HOOK_SCRIPTS
            }
            legacy = (
                sync_user_configs.MANAGED_HOOK_SCRIPTS
                - sync_user_configs.REGISTERED_HOOK_SCRIPTS
            )
            ok = (
                all(value == 1 for value in counts.values())
                and not any(name in command for name in legacy for command in commands)
                and not unsupported_fields
            )
            record(ok, f"{platform}.hook_config", str(config_path))
            if platform == "codex":
                checks.append({
                    "status": "INFO",
                    "item": "codex.hook_activation",
                    "detail": "Registration and launcher checks do not verify session activation. "
                    "Review new or changed non-managed hooks with /hooks; local command hooks "
                    "require a supported local orchestration runtime.",
                })
            elif platform == "agy":
                checks.append({
                    "status": "INFO",
                    "item": "agy.hook_activation",
                    "detail": "Registration and launcher checks do not verify session activation. "
                    "Inspect active hooks with /hooks in Antigravity CLI or Customizations > Hooks "
                    "in Antigravity App/IDE.",
                })
        except (OSError, ValueError, json.JSONDecodeError) as error:
            record(False, f"{platform}.hook_config", str(error))
    return checks


def run_doctor(argv: list[str]) -> int:
    args = doctor_parser().parse_args(argv)
    root = args.repo_root.expanduser().resolve()
    home = args.home.expanduser().resolve()
    claude_home = (args.claude_home or home / ".claude").expanduser().resolve()
    codex_home = (args.codex_home or home / ".codex").expanduser().resolve()
    agy_home = resolve_agy_home(home, args.agy_home)
    codex_dirs = resolve_codex_skill_dirs(
        home,
        codex_home,
        explicit=args.codex_skills_dir,
        layout=args.codex_layout,
    )
    checks: list[dict[str, str]] = []
    excluded = local_skill_excludes(root)
    if excluded:
        checks.append({
            "status": "INFO",
            "item": "skills.local_exclusions",
            "detail": "Not synchronized by local policy: " + ", ".join(sorted(excluded)),
        })
    if args.target in {"claude", "all"}:
        checks.extend(check_platform("claude", root, claude_home, [claude_home / "skills"]))
    if args.target in {"codex", "all"}:
        checks.extend(check_platform("codex", root, codex_home, codex_dirs))
        duplicates = codex_skill_duplicates(home, codex_home)
        if duplicates:
            detail = "; ".join(
                f"{name}: {', '.join(map(str, paths))}"
                for name, paths in sorted(duplicates.items())
            )
            compatibility_mode = bool(args.codex_skills_dir) or args.codex_layout in {
                "codex",
                "both",
            }
            checks.append(
                {
                    "status": "WARN" if compatibility_mode else "FAIL",
                    "item": "codex.skills.duplicate_roots",
                    "detail": detail,
                }
            )
        else:
            checks.append(
                {
                    "status": "PASS",
                    "item": "codex.skills.duplicate_roots",
                    "detail": "no duplicate skill names across discovery roots",
                }
            )
        if args.codex_layout in {"codex", "both"}:
            checks.append(
                {
                    "status": "WARN",
                    "item": "codex.skills.compatibility_layout",
                    "detail": CODEX_COMPATIBILITY_WARNING,
                }
            )
    if args.target in {"agy", "all"}:
        checks.extend(check_platform("agy", root, agy_home, [agy_home / "skills"]))
        agy_duplicates = agy_skill_duplicates(home, agy_home)
        if agy_duplicates:
            detail = "; ".join(
                f"{name}: {', '.join(map(str, paths))}"
                for name, paths in sorted(agy_duplicates.items())
            )
            checks.append(
                {
                    "status": "FAIL",
                    "item": "agy.skills.duplicate_roots",
                    "detail": detail,
                }
            )
        else:
            checks.append(
                {
                    "status": "PASS",
                    "item": "agy.skills.duplicate_roots",
                    "detail": "no duplicate skill names across discovery roots",
                }
            )
    failed = [check for check in checks if check["status"] == "FAIL"]
    if args.as_json:
        print(json.dumps({"ok": not failed, "checks": checks}, ensure_ascii=False, indent=2))
    else:
        for check in checks:
            print(f'[{check["status"]}] {check["item"]}: {check["detail"]}')
        print(f"Doctor {'passed' if not failed else 'failed'}: {len(checks) - len(failed)}/{len(checks)} checks")
    return 1 if failed else 0


def show_list(root: Path) -> int:
    print("Presets:")
    for name, skills in PRESETS.items():
        print(f"  {name}: {', '.join(sorted(skills))}")
    print("Skills:")
    print("  " + ", ".join(available_skills(root)))
    return 0


def run_check_project(argv: list[str]) -> int:
    checker = Path(__file__).resolve().parents[1] / "hooks" / "final_project_check.py"
    result = subprocess.run([sys.executable, str(checker), *argv])
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print(HELP)
        return 0
    command, rest = args[0], args[1:]
    if command == "install":
        return configure_user.main(rest, prog=f"{Path(sys.argv[0]).name} install")
    if command == "sync":
        sync_user_configs.main(rest, prog=f"{Path(sys.argv[0]).name} sync")
        return 0
    if command == "doctor":
        return run_doctor(rest)
    if command == "check-project":
        return run_check_project(rest)
    if command == "lookup":
        helper = Path(__file__).resolve().parents[1] / "skills" / "epiagentkit-maintenance" / "scripts" / "knowledge_index.py"
        return subprocess.run([sys.executable, str(helper), *rest]).returncode
    if command == "history":
        helper = Path(__file__).resolve().parents[1] / "skills" / "epiagentkit-maintenance" / "scripts" / "history_index.py"
        return subprocess.run([sys.executable, str(helper), *rest]).returncode
    if command == "list":
        return show_list(Path(__file__).resolve().parents[1])
    raise SystemExit(f"Unknown command: {command}\n\n{HELP}")


if __name__ == "__main__":
    raise SystemExit(main())
