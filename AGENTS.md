# EpiAgentKit repository

## Skill Maintenance

Read `CLAUDE.md` and use `epiagentkit-maintenance` for repository rules, skills, hooks, installer, tests and documentation. That skill owns the change, review and verification workflow. `scripts/config_core.py` defines the installation bundles. The root `.gitignore` is an allowlist. Never use private research data as fixtures.

Keep experiments in `09_backup/workbench/YYYY-MM-DD_HHMM_<topic>_<purpose>/` with `PLAN.md` before execution and `FINDINGS.md` afterwards. Run tests with `TEMP`, `TMP` and `TMPDIR` set to the batch's `runtime/`, then remove only that cache. `09_backup/INDEX.md` indexes archive batches only. No public links to private batches.

Use four spaces in Python, two in R, portable Bash with LF and `#!/usr/bin/env bash`. Include verification commands and compatibility effects in pull requests. After each commit run `python scripts/epiagentkit.py sync --target all` followed by `python scripts/epiagentkit.py doctor --target all` unless the user excludes runtime changes.
