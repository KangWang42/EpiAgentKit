#!/usr/bin/env python3
"""Synchronize selected EpiAgentKit rules, skills, and hooks to user homes."""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import uuid
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 compatibility
    tomllib = None

from config_core import (
    AGY_HOOK_NAME,
    CODEX_COMPATIBILITY_WARNING,
    HOOK_MANIFEST,
    INSTALL_MANIFEST,
    INSTALL_SCHEMA,
    LEGACY_HOOK_MANIFEST,
    LEGACY_INSTALL_MANIFEST,
    LEGACY_SKILL_MANIFEST,
    PROJECT_NAME,
    RULE_MANIFEST,
    SKILL_MANIFEST,
    SYNC_EXCLUDES,
    active_manifest,
    agy_skill_discovery_roots,
    csv_values,
    load_json,
    local_skill_excludes,
    preserve_global_rules,
    render_agy_rule_files,
    resolve_agy_home,
    resolve_codex_skill_dirs,
)
from hook_conflicts import reconcile_hook_conflicts
from skill_conflicts import report_skill_conflicts, remove_tree, scan_skill_conflicts

CODEX_EXCLUDES: set[str] = set()
AGY_EXCLUDES: set[str] = set()
LEGACY_SKILL_ALIASES = {"image-diagrams": "research-visuals"}
# Unmodified, manifest-owned trees from 5defbb0. Unknown revisions stay local.
RETIRED_SKILLS = {
    "consulting-delivery": "66ed99f0608be6c533c4fed424fdf64172f716b83cc1ad208674155cf63657a6",
    "git-commit-helper": "4371ff8333a6ca447b8319cd3a30fccb2fa0fadba86e445e64946134b5a156ad",
    "skill-creator": "5ff0cf7a030b538f03004af63342612d4f75ba264f702474907190e483e08502",
    "svg-diagrams": "ae82991bc81e2161ac146343c24aa8edaeee9e9ff9e876ecf4ce5781b5542cba",
    "sysu-master-thesis": "7c7066fa11d8cffb61a7640f5c26caa05db106019c23e49f69cfd242fd1b801d",
    "sysu-ppt": "1969151eccba0f1800023e60200a561345e82bdd399863503383bb6be325d463",
    "workflow-retrospective": "4a15ccffd7e4129d169fd62288bd71ed9d04ff682cc14fd232b0e7835d5c7c53"
}
COPY_IGNORES = {"__pycache__", ".DS_Store"}
VALID_COMPONENTS = {"rules", "skills", "hooks", "runtime"}
CODEX_LOGIN_SHELL_KEY = "allow_login_shell"
CODEX_LOGIN_SHELL_ASSIGNMENT = re.compile(
    r"(?m)^(?P<prefix>[ \t]*(?:allow_login_shell|\"allow_login_shell\"|"
    r"'allow_login_shell')[ \t]*=[ \t]*)(?P<value>true|false)"
    r"(?P<suffix>[ \t]*(?:#[^\r\n]*)?)(?P<ending>\r?\n|$)"
)
TOML_TABLE_HEADER = re.compile(r"(?m)^[ \t]*\[\[?")
MANAGED_HOOK_SCRIPTS = {
    "protect_rawdata.sh",
    "post_edit_checks.sh",
    "post_bash_checks.sh",
    "check_r_syntax.sh",
    "scan_ai_trace.sh",
    "fig_selfcheck.sh",
    "check_results_rds.sh",
}

HOOK_DEFINITIONS = {
    "PreToolUse": (
        (
            "edit",
            (
                ("protect_rawdata.sh", 15, "校验 rawdata 保护"),
            ),
        ),
    ),
    "PostToolUse": (
        (
            "edit",
            (
                ("post_edit_checks.sh", 45, "检查 R 语法与文本规范"),
            ),
        ),
        (
            "Bash",
            (
                ("post_bash_checks.sh", 40, "检查图件与结果格式"),
            ),
        ),
    ),
}

REGISTERED_HOOK_SCRIPTS = {
    script
    for definitions in HOOK_DEFINITIONS.values()
    for _matcher, scripts in definitions
    for script, _timeout, _status in scripts
}


def remove_readonly(func, path: str, _exc_info) -> None:
    """Retry removal after clearing a Windows read-only attribute."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def same_path(left: Path, right: Path) -> bool:
    return left.expanduser().resolve() == right.expanduser().resolve()


def safe_remove(path: Path, parent: Path, dry_run: bool) -> None:
    resolved = path.expanduser().resolve()
    root = parent.expanduser().resolve()
    if resolved.parent != root:
        raise RuntimeError(f"Refusing to remove path outside target root: {resolved}")
    if path.name in RETIRED_SKILLS:
        backup_retired(path, dry_run)
    print(f"REMOVE {resolved}")
    if not dry_run:
        remove_tree(resolved)


def read_manifest(path: Path, legacy: Path | None = None) -> set[str]:
    selected = path if path.is_file() or legacy is None or not legacy.is_file() else legacy
    if not selected.exists():
        return set()
    data = json.loads(selected.read_text(encoding="utf-8"))
    return set(data.get("managed", []))


def write_manifest(
    path: Path, legacy: Path, values: list[str], dry_run: bool
) -> None:
    print(f"WRITE  {path}")
    if not dry_run:
        atomic_write_json(path, {"managed": values})
        if legacy.is_file():
            legacy.unlink()


def sync_file(source: Path, target: Path, dry_run: bool) -> None:
    if same_path(source, target):
        print(f"SOURCE {source} (already active)")
        return
    if target.is_file() and files_equal(source, target):
        print(f"SKIP   {target} (unchanged)")
        return
    print(f"COPY   {source} -> {target}")
    if not dry_run:
        atomic_copy_file(source, target)


def sync_agy_rules(source: Path, rules_dir: Path, dry_run: bool) -> None:
    """Split global rules into Antigravity modular always_on files within 24 KB each."""
    expected = render_agy_rule_files(source.read_text(encoding="utf-8-sig"))
    manifest = rules_dir / RULE_MANIFEST
    previous = read_manifest(manifest)
    if not dry_run:
        rules_dir.mkdir(parents=True, exist_ok=True)
    for stale in sorted(previous - set(expected)):
        stale_path = rules_dir / stale
        if stale_path.is_file():
            print(f"REMOVE {stale_path}")
            if not dry_run:
                stale_path.unlink()
    for name, content in expected.items():
        target = rules_dir / name
        encoded = content.encode("utf-8")
        if target.is_file() and target.read_bytes() == encoded:
            print(f"SKIP   {target} (unchanged)")
            continue
        print(f"WRITE  {target}")
        if not dry_run:
            atomic_write_bytes(target, encoded)
    print(f"WRITE  {manifest}")
    if not dry_run:
        atomic_write_json(manifest, {"managed": sorted(expected)})


def source_skills(
    root: Path, exclude: set[str], include: set[str] | None = None
) -> dict[str, Path]:
    result: dict[str, Path] = {}
    effective_excludes = exclude | SYNC_EXCLUDES | local_skill_excludes(root)
    for item in sorted((root / "skills").iterdir()):
        if (
            item.is_dir()
            and item.name not in effective_excludes
            and (include is None or item.name in include)
            and (item / "SKILL.md").is_file()
        ):
            result[item.name] = item
    return result


def ignored(path: Path) -> bool:
    return path.name in COPY_IGNORES or path.suffix == ".pyc"


def files_equal(source: Path, target: Path) -> bool:
    if not target.is_file() or source.stat().st_size != target.stat().st_size:
        return False
    return filecmp.cmp(source, target, shallow=False)


def atomic_copy_file(source: Path, target: Path) -> None:
    """Replace one file without exposing a missing-file window to watchers."""
    if files_equal(source, target):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".epi-{uuid.uuid4().hex[:8]}.tmp")
    try:
        # copy2 may inherit a read-only bit from bundled assets, which prevents
        # os.replace on Windows. Content parity matters here; timestamps do not.
        shutil.copyfile(source, temporary)
        if target.exists():
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            os.chmod(temporary, stat.S_IWRITE | stat.S_IREAD)
            temporary.unlink()


def atomic_write_json(path: Path, data: dict) -> None:
    """Write a JSON config without exposing a partial file to the client."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".epi-{uuid.uuid4().hex[:8]}.tmp")
    try:
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Replace one user config without exposing a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".epi-{uuid.uuid4().hex[:8]}.tmp")
    try:
        temporary.write_bytes(data)
        if path.exists():
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            os.chmod(temporary, stat.S_IWRITE | stat.S_IREAD)
            temporary.unlink()


def _load_codex_toml(text: str, path: Path) -> dict:
    """Read Codex TOML while keeping a safe Python 3.10 fallback."""
    if tomllib is not None:
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as error:
            raise ValueError(
                f"Cannot update invalid TOML config {path}: {error}"
            ) from error
        if not isinstance(data, dict):
            raise ValueError(f"Config root must be a TOML document: {path}")
        return data

    if "'''" in text or '"""' in text:
        raise ValueError(
            f"Cannot safely inspect multiline TOML on Python 3.10: {path}; "
            "use Python 3.11 or later for this configuration update"
        )
    top_level = TOML_TABLE_HEADER.split(text, maxsplit=1)[0]
    matches = list(CODEX_LOGIN_SHELL_ASSIGNMENT.finditer(top_level))
    if len(matches) > 1:
        raise ValueError(
            f"Duplicate top-level {CODEX_LOGIN_SHELL_KEY} settings in {path}"
        )
    if not matches:
        return {}
    return {
        CODEX_LOGIN_SHELL_KEY: matches[0].group("value") == "true",
    }


def read_codex_login_shell_setting(config_path: Path) -> bool | None:
    """Return only the managed Codex setting without exposing other config values."""
    if not config_path.is_file():
        return None
    try:
        text = config_path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(
            f"Cannot decode Codex TOML config {config_path} as UTF-8"
        ) from error
    current = _load_codex_toml(text, config_path)
    value = current.get(CODEX_LOGIN_SHELL_KEY)
    if value is None:
        return None
    if not isinstance(value, bool):
        raise ValueError(
            f"Top-level {CODEX_LOGIN_SHELL_KEY} must be a boolean in {config_path}"
        )
    return value


def sync_codex_runtime_settings(config_path: Path, dry_run: bool) -> None:
    """Disable login-shell semantics while preserving unrelated Codex TOML text."""
    existed = config_path.is_file()
    if existed:
        try:
            raw = config_path.read_bytes()
            has_bom = raw.startswith(b"\xef\xbb\xbf")
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError(
                f"Cannot decode Codex TOML config {config_path} as UTF-8"
            ) from error
    else:
        has_bom = False
        text = ""

    current = _load_codex_toml(text, config_path)
    value = current.get(CODEX_LOGIN_SHELL_KEY)
    if value is not None and not isinstance(value, bool):
        raise ValueError(
            f"Top-level {CODEX_LOGIN_SHELL_KEY} must be a boolean in {config_path}"
        )

    if value is None:
        newline = "\r\n" if "\r\n" in text else "\n"
        updated = f"{CODEX_LOGIN_SHELL_KEY} = false{newline}"
        if text:
            updated += newline if not text.startswith(("\r", "\n")) else ""
            updated += text
    else:
        top_level = TOML_TABLE_HEADER.split(text, maxsplit=1)[0]
        matches = list(CODEX_LOGIN_SHELL_ASSIGNMENT.finditer(top_level))
        if len(matches) != 1:
            raise ValueError(
                f"Cannot safely locate the top-level {CODEX_LOGIN_SHELL_KEY} "
                f"assignment in {config_path}"
            )
        match = matches[0]
        updated = (
            text[: match.start("value")]
            + "false"
            + text[match.end("value") :]
        )

    verified = _load_codex_toml(updated, config_path).get(CODEX_LOGIN_SHELL_KEY)
    if verified is not False:
        raise ValueError(
            f"Failed to prepare {CODEX_LOGIN_SHELL_KEY}=false for {config_path}"
        )
    if updated == text:
        print(
            f"SKIP   {config_path} "
            f"({CODEX_LOGIN_SHELL_KEY} already false)"
        )
        return

    print(
        f"MERGE  Codex setting {CODEX_LOGIN_SHELL_KEY}=false -> {config_path}"
    )
    if dry_run:
        return
    backup = config_path.with_name(f"{config_path.name}.epiagentkit.bak")
    if existed and not backup.exists():
        print(f"BACKUP {config_path} -> {backup}")
        atomic_copy_file(config_path, backup)
    payload = updated.encode("utf-8")
    if has_bom:
        payload = b"\xef\xbb\xbf" + payload
    atomic_write_bytes(config_path, payload)


def mirror_tree(source: Path, target: Path) -> None:
    """Mirror a skill in place while keeping SKILL.md continuously readable."""
    target.mkdir(parents=True, exist_ok=True)

    source_items = [item for item in source.rglob("*") if not ignored(item)]
    for item in sorted(source_items, key=lambda value: (not value.is_dir(), len(value.parts))):
        relative = item.relative_to(source)
        destination = target / relative
        if item.is_dir():
            if destination.is_file() or destination.is_symlink():
                destination.unlink()
            destination.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            if destination.is_dir():
                shutil.rmtree(destination, onerror=remove_readonly)
            atomic_copy_file(item, destination)

    for item in sorted(target.rglob("*"), key=lambda value: len(value.parts), reverse=True):
        relative = item.relative_to(target)
        source_item = source / relative
        if ignored(item) or not source_item.exists():
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item, onerror=remove_readonly)
            else:
                os.chmod(item, stat.S_IWRITE | stat.S_IREAD)
                item.unlink()


def trees_equal(source: Path, target: Path) -> bool:
    """Compare two managed skill trees without reading unrelated sibling content."""
    if not source.is_dir() or not target.is_dir():
        return False
    source_files = {
        item.relative_to(source): item
        for item in source.rglob("*")
        if item.is_file() and not ignored(item)
    }
    target_files = {
        item.relative_to(target): item
        for item in target.rglob("*")
        if item.is_file() and not ignored(item)
    }
    return source_files.keys() == target_files.keys() and all(
        files_equal(source_files[relative], target_files[relative])
        for relative in source_files
    )


def linked(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def retirement_digest(directory: Path) -> str:
    """Hash every relative path and file, tolerating checkout EOL conversion only."""
    if linked(directory):
        return ""
    digest = hashlib.sha256()
    for item in sorted(directory.rglob("*"), key=lambda p: p.relative_to(directory).as_posix()):
        if linked(item):
            return ""
        if item.is_dir():
            continue
        data = item.read_bytes()
        if item.suffix.lower() in {".md", ".py", ".r", ".txt", ".yaml", ".svg"}:
            data = data.replace(b"\r\n", b"\n")
        digest.update(item.relative_to(directory).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()


def backup_retired(path: Path, dry_run: bool) -> None:
    """Preserve verified managed originals outside skill discovery before pruning."""
    expected = RETIRED_SKILLS[path.name]
    directory = path.parent.resolve().parent / ".epiagentkit-retired"
    backup = directory / "5defbb0" / path.name
    if any(linked(p) for p in (directory, backup.parent, backup)):
        raise ValueError(f"Unsafe retirement backup path: {backup}")
    if retirement_digest(path) != expected:
        raise ValueError(f"Retired skill changed: {path}")
    print(f"BACKUP {path} -> {backup}")
    if not dry_run and not backup.exists():
        shutil.copytree(path, backup)
    if (not dry_run or backup.exists()) and (
        not backup.is_dir() or retirement_digest(backup) != expected or not trees_equal(path, backup)
    ):
        raise ValueError(f"Retirement backup mismatch: {backup}")


def migrate_codex_compatibility_skills(
    root: Path, compatibility: Path, dry_run: bool
) -> None:
    """Remove only verified EpiAgentKit copies from the legacy Codex skill root."""
    manifest = compatibility / SKILL_MANIFEST
    legacy_manifest = compatibility / LEGACY_SKILL_MANIFEST
    selected_manifest = active_manifest(manifest.parent, manifest.name, legacy_manifest.name)
    if not selected_manifest.is_file():
        return

    managed = read_manifest(manifest, legacy_manifest)
    if not managed:
        return
    print("MIGRATE Codex compatibility skills: " + ", ".join(sorted(managed)))
    remaining = set(managed)
    for name in sorted(managed):
        source = root / "skills" / name
        duplicate = compatibility / name
        if not duplicate.exists():
            remaining.discard(name)
            continue
        if name in RETIRED_SKILLS:
            if retirement_digest(duplicate) != RETIRED_SKILLS[name]:
                print(f"KEEP   {duplicate} (unverified retired skill)")
                continue
        elif linked(duplicate) or not source.is_dir() or not trees_equal(source, duplicate):
            print(f"KEEP   {duplicate} (not identical to repository source)")
            continue
        safe_remove(duplicate, compatibility, dry_run)
        remaining.discard(name)

    if remaining:
        write_manifest(manifest, legacy_manifest, sorted(remaining), dry_run)
        return
    for path in (manifest, legacy_manifest):
        if path.is_file():
            print(f"REMOVE {path}")
            if not dry_run:
                path.unlink()


def sync_skills(
    root: Path,
    target: Path,
    exclude: set[str],
    dry_run: bool,
    include: set[str] | None = None,
    prune_stale: bool = True,
    prune_codex_bundled: bool = False,
    codex_home: Path | None = None,
) -> None:
    source = root / "skills"
    if same_path(source, target):
        print(f"SOURCE {source} (already active)")
        legacy_manifest = target / LEGACY_SKILL_MANIFEST
        if legacy_manifest.is_file():
            print(f"REMOVE {legacy_manifest}")
            if not dry_run:
                legacy_manifest.unlink()
        return
    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)

    available = source_skills(root, exclude)
    if include is not None:
        requested = set(include)
        local_only = requested & (SYNC_EXCLUDES | local_skill_excludes(root))
        if local_only:
            raise ValueError(
                "Local-only skills are not distributable: "
                + ", ".join(sorted(local_only))
            )
        bundled = requested & exclude
        if bundled:
            print("SKIP   bundled skills: " + ", ".join(sorted(bundled)))
        requested -= exclude
        unknown = requested - set(available)
        if unknown:
            raise ValueError("Unknown or unavailable skills: " + ", ".join(sorted(unknown)))
        skills = {name: available[name] for name in sorted(requested)}
    else:
        skills = available
    manifest = target / SKILL_MANIFEST
    legacy_manifest = target / LEGACY_SKILL_MANIFEST
    previous = read_manifest(manifest, legacy_manifest)
    for name, origin in skills.items():
        destination = target / name
        if linked(destination) or (destination.exists() and name not in previous
                                   and not trees_equal(origin, destination)):
            raise ValueError(f"Refusing to overwrite unmanaged skill: {destination}")
    if prune_stale:
        for stale in sorted(previous - set(skills)):
            stale_path = target / stale
            if not stale_path.is_dir():
                continue
            if linked(stale_path) or stale_path.resolve().parent != target.resolve():
                raise ValueError(f"Unsafe managed skill path: {stale_path}")
            if stale in RETIRED_SKILLS and retirement_digest(stale_path) != RETIRED_SKILLS[stale]:
                print(f"KEEP   {stale_path} (unverified retired skill, relinquishing ownership)")
                continue
            if stale not in RETIRED_SKILLS and not (source / stale).is_dir():
                print(f"KEEP   {stale_path} (unknown origin)")
                continue
            safe_remove(stale_path, target, dry_run)

    for name, skill in skills.items():
        destination = target / name
        print(f"SYNC   {skill} -> {destination}")
        if not dry_run:
            mirror_tree(skill, destination)

    if prune_codex_bundled and codex_home is not None:
        for name in sorted(exclude):
            duplicate = target / name
            bundled = codex_home / "skills" / ".system" / name / "SKILL.md"
            if name in previous and name not in RETIRED_SKILLS and duplicate.is_dir() and bundled.is_file():
                safe_remove(duplicate, target, dry_run)

    managed = set(skills) if prune_stale else previous | set(skills)
    write_manifest(manifest, legacy_manifest, sorted(managed), dry_run)


def sync_hooks(source: Path, target: Path, dry_run: bool) -> None:
    if same_path(source, target):
        print(f"SOURCE {source} (already active)")
        legacy_manifest = target / LEGACY_HOOK_MANIFEST
        if legacy_manifest.is_file():
            print(f"REMOVE {legacy_manifest}")
            if not dry_run:
                legacy_manifest.unlink()
        return
    if not dry_run:
        target.mkdir(parents=True, exist_ok=True)

    files = {
        item.name: item
        for item in source.iterdir()
        if item.is_file()
        and item.name not in {HOOK_MANIFEST, LEGACY_HOOK_MANIFEST}
    }
    manifest = target / HOOK_MANIFEST
    legacy_manifest = target / LEGACY_HOOK_MANIFEST
    previous = read_manifest(manifest, legacy_manifest)
    for stale in sorted(previous - set(files)):
        stale_path = target / stale
        if stale_path.is_file():
            print(f"REMOVE {stale_path}")
            if not dry_run:
                stale_path.unlink()
    for name, item in files.items():
        sync_file(item, target / name, dry_run)
    write_manifest(manifest, legacy_manifest, sorted(files), dry_run)


def hook_command(
    hooks_dir: Path,
    script: str,
    client: str = "claude",
    windows: bool | None = None,
) -> str:
    """Return the hook command for the shell that the client uses to run it.

    Claude Code runs Windows hooks in Git Bash (pinned with ``"shell": "bash"``), where
    MSYS path conversion rewrites ``cmd.exe /d /s /c`` and breaks the cmd launcher, so
    Claude gets a plain bash command. Codex and Antigravity run Windows command hooks
    through cmd.exe, so both use the cmd launcher, which also works when bash is absent
    from PATH.
    """
    windows = os.name == "nt" if windows is None else windows
    script_path = hooks_dir / script
    if windows and client == "claude":
        return (
            f"EPIAGENTKIT_HOOK_CLIENT={shlex.quote(client)} PYTHONUTF8=1 "
            f"bash {shlex.quote(script_path.as_posix())}"
        )
    if windows:
        wrapper = (hooks_dir / "run_hook.cmd").as_posix()
        return (
            f'cmd.exe /d /s /c call "{wrapper}" '
            f'"{script_path.as_posix()}" "{client}"'
        )
    return f"EPIAGENTKIT_HOOK_CLIENT={shlex.quote(client)} bash {shlex.quote(str(script_path))}"


def hook_groups(
    platform: str, hooks_dir: Path, windows: bool | None = None
) -> dict[str, list[dict]]:
    if platform == "claude":
        edit_matcher = "Write|Edit|MultiEdit"
        shell_matcher = "Bash"
    elif platform == "agy":
        edit_matcher = (
            "write_file|edit_file|write_to_file|"
            "replace_file_content|multi_replace_file_content"
        )
        shell_matcher = "run_command"
    else:
        edit_matcher = "Edit|Write|apply_patch"
        shell_matcher = "Bash"
    windows = os.name == "nt" if windows is None else windows
    shell = {"shell": "bash"} if platform == "claude" and windows else {}
    groups: dict[str, list[dict]] = {}
    for event, definitions in HOOK_DEFINITIONS.items():
        groups[event] = []
        for matcher, scripts in definitions:
            resolved_matcher = (
                edit_matcher
                if matcher == "edit"
                else shell_matcher if matcher == "Bash" else matcher
            )
            handlers = []
            for script, timeout, status in scripts:
                entry: dict[str, object] = {
                    "type": "command",
                    "command": hook_command(
                        hooks_dir, script, client=platform, windows=windows
                    ),
                    "timeout": timeout,
                }
                if platform != "agy":
                    entry["statusMessage"] = status
                    entry.update(shell)
                handlers.append(entry)
            groups[event].append(
                {
                    "matcher": resolved_matcher,
                    "hooks": handlers,
                }
            )
    return groups


def _strip_managed_from_events(hooks: dict) -> bool:
    """Remove EpiAgentKit-managed hook commands from an event map; return whether any were removed."""
    removed = False
    for event, groups in tuple(hooks.items()):
        if not isinstance(groups, list):
            continue
        retained_groups = []
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                retained_groups.append(group)
                continue
            retained_commands = []
            for item in group["hooks"]:
                command = item.get("command", "") if isinstance(item, dict) else ""
                if any(name in str(command) for name in MANAGED_HOOK_SCRIPTS):
                    removed = True
                else:
                    retained_commands.append(item)
            if retained_commands:
                preserved = dict(group)
                preserved["hooks"] = retained_commands
                retained_groups.append(preserved)
        hooks[event] = retained_groups
    return removed


def remove_managed_hook_commands(config: dict, *, platform: str = "") -> None:
    """Remove prior EpiAgentKit hook commands while preserving unrelated hooks."""
    if platform == "agy":
        for name, spec in tuple(config.items()):
            if not isinstance(spec, dict):
                continue
            removed = _strip_managed_from_events(spec)
            if name == AGY_HOOK_NAME:
                del config[name]
            elif removed:
                for event in tuple(spec):
                    if isinstance(spec[event], list) and not spec[event]:
                        del spec[event]
                if not any(isinstance(value, list) for value in spec.values()):
                    del config[name]
        return
    hooks = config.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("Existing 'hooks' setting must be a JSON object")
    _strip_managed_from_events(hooks)


def sync_hook_config(
    platform: str,
    config_path: Path,
    hooks_dir: Path,
    dry_run: bool,
    windows: bool | None = None,
) -> None:
    """Merge EpiAgentKit hooks into a client config without touching other settings."""
    if config_path.exists():
        try:
            current = json.loads(config_path.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError(f"Cannot update invalid JSON config {config_path}: {error}") from error
        if not isinstance(current, dict):
            raise ValueError(f"Config root must be a JSON object: {config_path}")
    else:
        current = {}

    backup = config_path.with_name(f"{config_path.name}.epiagentkit.bak")
    legacy_backup = config_path.with_name(f"{config_path.name}.epiclaude.bak")
    if legacy_backup.is_file() and not backup.exists():
        print(f"RENAME {legacy_backup} -> {backup}")
        if not dry_run:
            legacy_backup.replace(backup)

    updated = json.loads(json.dumps(current))
    remove_managed_hook_commands(updated, platform=platform)
    generated = hook_groups(platform, hooks_dir, windows)
    if platform == "agy":
        updated[AGY_HOOK_NAME] = generated
    else:
        hooks = updated.setdefault("hooks", {})
        for event, groups in generated.items():
            hooks.setdefault(event, []).extend(groups)

    if updated == current:
        print(f"SKIP   {config_path} (hook config unchanged)")
        return
    print(f"MERGE  EpiAgentKit hooks -> {config_path}")
    if dry_run:
        return
    if config_path.exists() and not backup.exists():
        print(f"BACKUP {config_path} -> {backup}")
        atomic_copy_file(config_path, backup)
    atomic_write_json(config_path, updated)


def update_install_manifest(
    platform: str,
    platform_home: Path,
    root: Path,
    components: set[str],
    skill_dirs: list[Path],
    dry_run: bool,
    unmanaged_components: set[str] | None = None,
) -> None:
    path = platform_home / INSTALL_MANIFEST
    legacy_path = platform_home / LEGACY_INSTALL_MANIFEST
    print(f"WRITE  install manifest -> {path}")
    if dry_run:
        return

    current = load_json(path if path.is_file() or not legacy_path.is_file() else legacy_path)
    installed_components = (
        set(current.get("components", [])) | components
    ) - set(unmanaged_components or set())
    installed_skills = set(current.get("skills", []))
    installed_dirs = [Path(value) for value in current.get("skill_dirs", [])]
    if "skills" in components:
        installed_dirs = skill_dirs
        exclude = (
            CODEX_EXCLUDES
            if platform == "codex"
            else AGY_EXCLUDES if platform == "agy" else set()
        )
        managed_sets = [
            set(source_skills(root, exclude))
            if same_path(root / "skills", directory)
            else read_manifest(
                directory / SKILL_MANIFEST,
                directory / LEGACY_SKILL_MANIFEST,
            )
            for directory in skill_dirs
        ]
        installed_skills = set.intersection(*managed_sets) if managed_sets else set()
    rule_file = (
        "CLAUDE.md"
        if platform == "claude"
        else "rules/" if platform == "agy" else "AGENTS.md"
    )
    payload = {
        "schema": INSTALL_SCHEMA,
        "project": PROJECT_NAME,
        "platform": platform,
        "source": str(root),
        "components": sorted(installed_components),
        "skills": sorted(installed_skills),
        "skill_dirs": [str(path) for path in dict.fromkeys(installed_dirs)],
        "rule_file": rule_file,
        "hook_config": "settings.json" if platform == "claude" else "hooks.json",
    }
    atomic_write_json(path, payload)
    if legacy_path.is_file():
        legacy_path.unlink()


def migrate_legacy_state(home: Path, dry_run: bool) -> None:
    legacy = home / ".epiclaude"
    current = home / ".epiagentkit"
    if legacy.is_dir() and not current.exists():
        print(f"RENAME {legacy} -> {current}")
        if not dry_run:
            legacy.rename(current)


def parse_args(
    argv: list[str] | None = None, prog: str | None = None
) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=prog, description=__doc__)
    parser.add_argument(
        "--target", choices=("all", "claude", "codex", "agy"), default="all"
    )
    parser.add_argument(
        "--components",
        action="append",
        help=(
            "Comma-separated subset of rules,skills,hooks,runtime; "
            "runtime manages safe Codex process settings."
        ),
    )
    parser.add_argument(
        "--skills",
        action="append",
        help="Comma-separated skill names. Omit to synchronize every repository skill.",
    )
    parser.add_argument("--list-skills", action="store_true")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--home", type=Path, default=Path.home(), help="User home; useful for tests")
    parser.add_argument("--claude-home", type=Path)
    parser.add_argument("--codex-home", type=Path)
    parser.add_argument("--agy-home", type=Path)
    parser.add_argument("--codex-skills-dir", type=Path, action="append")
    parser.add_argument(
        "--codex-layout",
        choices=("auto", "agents", "codex", "both"),
        default="auto",
    )
    parser.add_argument("--skip-hooks", action="store_true")
    parser.add_argument("--prune-codex-bundled", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, prog: str | None = None) -> None:
    args = parse_args(argv, prog)
    root = args.repo_root.expanduser().resolve()
    home = args.home.expanduser().resolve()
    claude_home = (args.claude_home or home / ".claude").expanduser().resolve()
    codex_home = (args.codex_home or home / ".codex").expanduser().resolve()
    agy_home = resolve_agy_home(home, args.agy_home)
    if args.codex_layout in {"codex", "both"}:
        print(CODEX_COMPATIBILITY_WARNING)
    codex_skill_dirs = resolve_codex_skill_dirs(
        home,
        codex_home,
        explicit=args.codex_skills_dir,
        layout=args.codex_layout,
    )

    required = (root / "CLAUDE.md", root / "skills", root / "hooks")
    if not all(path.exists() for path in required):
        raise FileNotFoundError(f"Not an EpiAgentKit repository: {root}")

    if args.list_skills:
        for name in source_skills(root, set()):
            print(name)
        return

    migrate_legacy_state(home, args.dry_run)

    components = csv_values(args.components) or {"rules", "skills", "hooks"}
    unknown_components = components - VALID_COMPONENTS
    if unknown_components:
        raise ValueError("Unknown components: " + ", ".join(sorted(unknown_components)))
    if args.target in {"claude", "agy"} and "runtime" in components:
        raise ValueError("The runtime component applies only to Codex")
    if args.target in {"all", "codex"} and "rules" in components:
        components.add("runtime")
    if args.skip_hooks:
        components.discard("hooks")
    keep_local_rules = preserve_global_rules(root)
    if keep_local_rules and "rules" in components:
        components.discard("rules")
        print(
            "SKIP   global rule files "
            "(.epiagentkit-preserve-global-rules keeps this machine's files unmanaged)"
        )
    selected_skills = csv_values(args.skills) or None
    if selected_skills is not None and "skills" not in components:
        raise ValueError("--skills requires --components skills")
    prune_stale = selected_skills is None

    if "skills" in components:
        conflicts = []
        if args.target in {"all", "claude"}:
            claude_incoming = set(source_skills(root, set(), selected_skills))
            conflicts.extend(
                scan_skill_conflicts(
                    platform="claude",
                    source_root=root,
                    incoming=claude_incoming,
                    discovery_roots=[claude_home / "skills"],
                    target_roots=[claude_home / "skills"],
                )
            )
        if args.target in {"all", "codex"}:
            codex_incoming = set(source_skills(root, CODEX_EXCLUDES, selected_skills))
            conflicts.extend(
                scan_skill_conflicts(
                    platform="codex",
                    source_root=root,
                    incoming=codex_incoming,
                    discovery_roots=[
                        home / ".agents" / "skills",
                        codex_home / "skills",
                        *codex_skill_dirs,
                    ],
                    target_roots=codex_skill_dirs,
                )
            )
        if args.target in {"all", "agy"}:
            agy_incoming = set(source_skills(root, AGY_EXCLUDES, selected_skills))
            conflicts.extend(
                scan_skill_conflicts(
                    platform="agy",
                    source_root=root,
                    incoming=agy_incoming,
                    discovery_roots=agy_skill_discovery_roots(home, agy_home),
                    target_roots=[agy_home / "skills"],
                )
            )
        # A normal update or a verified retirement is not a user-skill conflict.
        local_conflicts = []
        for conflict in conflicts:
            path = Path(conflict.local_path)
            managed = read_manifest(path.parent / SKILL_MANIFEST, path.parent / LEGACY_SKILL_MANIFEST)
            if conflict.target_root and path.name in managed:
                if conflict.kind == "exact_name":
                    continue
                if (prune_stale and path.name in RETIRED_SKILLS
                        and retirement_digest(path) == RETIRED_SKILLS[path.name]):
                    continue
            local_conflicts.append(conflict)
        report_skill_conflicts(
            local_conflicts,
            home=home,
            source_root=root,
            dry_run=args.dry_run,
        )

    if args.target in {"all", "claude"}:
        claude_components = components - {"runtime"}
        print("\n[Claude Code]")
        if "rules" in claude_components:
            sync_file(root / "CLAUDE.md", claude_home / "CLAUDE.md", args.dry_run)
        if "skills" in claude_components:
            sync_skills(
                root,
                claude_home / "skills",
                set(),
                args.dry_run,
                include=selected_skills,
                prune_stale=prune_stale,
            )
        if "hooks" in claude_components:
            reconcile_hook_conflicts(
                platform="claude",
                json_config=claude_home / "settings.json",
                hooks_dir=claude_home / "hooks",
                home=home,
                protected_names={item.name for item in (root / "hooks").iterdir()},
                dry_run=args.dry_run,
            )
            sync_hooks(root / "hooks", claude_home / "hooks", args.dry_run)
            sync_hook_config(
                "claude",
                claude_home / "settings.json",
                claude_home / "hooks",
                args.dry_run,
            )
        update_install_manifest(
            "claude",
            claude_home,
            root,
            claude_components,
            [claude_home / "skills"] if "skills" in claude_components else [],
            dry_run=args.dry_run,
            unmanaged_components={"rules"} if keep_local_rules else set(),
        )

    if args.target in {"all", "codex"}:
        print("\n[Codex]")
        if "runtime" in components:
            sync_codex_runtime_settings(codex_home / "config.toml", args.dry_run)
        if "rules" in components:
            sync_file(root / "CLAUDE.md", codex_home / "AGENTS.md", args.dry_run)
        if "skills" in components:
            for codex_skills in codex_skill_dirs:
                sync_skills(
                    root,
                    codex_skills,
                    CODEX_EXCLUDES,
                    args.dry_run,
                    include=selected_skills,
                    prune_stale=prune_stale,
                    prune_codex_bundled=args.prune_codex_bundled,
                    codex_home=codex_home,
                )
            if not args.codex_skills_dir and args.codex_layout in {"auto", "agents"}:
                migrate_codex_compatibility_skills(
                    root, codex_home / "skills", args.dry_run
                )
        if "hooks" in components:
            reconcile_hook_conflicts(
                platform="codex",
                json_config=codex_home / "hooks.json",
                inline_config=codex_home / "config.toml",
                hooks_dir=codex_home / "hooks",
                home=home,
                protected_names={item.name for item in (root / "hooks").iterdir()},
                dry_run=args.dry_run,
            )
            sync_hooks(root / "hooks", codex_home / "hooks", args.dry_run)
            sync_hook_config(
                "codex",
                codex_home / "hooks.json",
                codex_home / "hooks",
                args.dry_run,
            )
        update_install_manifest(
            "codex",
            codex_home,
            root,
            components,
            codex_skill_dirs if "skills" in components else [],
            dry_run=args.dry_run,
            unmanaged_components={"rules"} if keep_local_rules else set(),
        )

    if args.target in {"all", "agy"}:
        agy_components = components - {"runtime"}
        print("\n[Antigravity (agy)]")
        if "rules" in agy_components:
            sync_agy_rules(root / "CLAUDE.md", agy_home / "rules", args.dry_run)
        if "skills" in agy_components:
            sync_skills(
                root,
                agy_home / "skills",
                AGY_EXCLUDES,
                args.dry_run,
                include=selected_skills,
                prune_stale=prune_stale,
            )
        if "hooks" in agy_components:
            reconcile_hook_conflicts(
                platform="agy",
                json_config=agy_home / "hooks.json",
                hooks_dir=agy_home / "hooks",
                home=home,
                protected_names={item.name for item in (root / "hooks").iterdir()},
                dry_run=args.dry_run,
            )
            sync_hooks(root / "hooks", agy_home / "hooks", args.dry_run)
            sync_hook_config(
                "agy",
                agy_home / "hooks.json",
                agy_home / "hooks",
                args.dry_run,
            )
        update_install_manifest(
            "agy",
            agy_home,
            root,
            agy_components,
            [agy_home / "skills"] if "skills" in agy_components else [],
            dry_run=args.dry_run,
            unmanaged_components={"rules"} if keep_local_rules else set(),
        )

    print("\nSync complete. Restart the client if changed skills are not visible.")


if __name__ == "__main__":
    main()
