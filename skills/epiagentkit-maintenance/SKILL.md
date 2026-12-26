---
name: epiagentkit-maintenance
description: "维护 EpiAgentKit 规则、hooks、脚本、安装同步与文档，创建、修复、优化或打包 skill。项目现场复盘写 workflow.txt，仅交接。普通研究执行不触发。"
---

# 维护与现场复盘

先区分三个入口。项目现场只要求复盘、解释未遵循规范的原因或交接时，执行[现场复盘](references/retrospective.md)，只写 `workflow.txt` 后结束，不进入源仓库维护。独立 skill 创建、修订或打包只走下方技能制作。其余维护先确认 EpiAgentKit 源仓库或指定副本，普通项目不套用仓库流程。

## 源仓库维护

1. 读 `CLAUDE.md` 与 `AGENTS.md`。检查状态、差异、已有工具、目标目录、实际分支、直接调用者与测试。缺少工具说明影响，不在维护中安装。按仓库约定先写批次 `PLAN.md`。
2. 对照用户目标、原产物及当时规则，定位最早失效环节和同类问题。接收 `workflow.txt` 时先通读，分开已确认事实、原因推断、建议和未知项，再回源核对。记录真实缺口、必要旧行为、合法例外、最小调整、旧例和新失败例。无法复现时报告缺证，不把项目私密材料和单次偏好写进通用规则。
3. 跨任务约束归根规则，仓库约定归 AGENTS，安装清单归 `scripts/config_core.py`，面向用户的说明归 README。只改最早决定行为的位置，同时更新调用者、模板、测试和说明。机械操作用脚本，固定生命周期的高风险阻断用 hook。删除已被取代或不改变动作、例外和完成判定的要求。有规则却未执行时修调用或验收。源自具体成品的修正还须在授权范围内回查成品。
4. 跨客户端元数据、规则、工具或 hook 读[平台兼容性](references/platform-compatibility.md)，核实实际事件、命令、冲突和 Windows 路径。维护检索读[知识索引](references/knowledge-retrieval.md)，跨端历史定位可用 `scripts/history_index.py` 做本地脱敏增量检索。整库优化读[优化手册](references/optimization-playbook.md)并用 `python scripts/audit_skill_contracts.py --budget` 对比。

## 技能制作

- 仅新建时运行 `python skills/epiagentkit-maintenance/scripts/init_skill.py <skill-name> --path <parent>`，禁止重新初始化已有目录。名称小写连字符且与目录一致。保留许可、兼容性与调用模式，删除示例占位。`description` 写实际触发词和相邻排除条件。漏触发先修描述及正反例，执行缺失再检查适用细则与工具。
- `SKILL.md` 只留输入、选择、专业动作、必要配合和验收证据，顺序只约束有依赖的步骤。明确指向按条件读取的 `references/`，模板放 `assets/`。仅要求分发时运行 `python skills/epiagentkit-maintenance/scripts/package_skill.py <skill-folder> <output-directory>`。
- 运行 `python skills/epiagentkit-maintenance/scripts/quick_validate.py skills/<skill-name>`，核查引用并验证新旧场景、触发与排除。新建 skill 或用户明确要求成果审阅时，制作前读[成果审阅](references/review-artifacts.md)，按要求提供 `review/INDEX.md` 和至少两份独立真实成果，用户明确确认当前成果并同意提交后才提交。其余修订用定向实跑验收。

## 验证

检查受影响脚本语法（Python `py_compile`、Shell `bash -n`、R `parse`），用代表性输入实跑并运行对应测试。涉及根规则、分流、共享依赖、多技能、hooks 或安装同步时运行 `python -m unittest discover -s scripts/tests -v` 和 `python scripts/audit_workflow_contracts.py`。扫描完整输出 `error|warning|traceback|failed|nan` 并归因。检查失效引用、占位和差异，中文逐句核对，词面扫描仅定位。比较分流、越界、确认次数和实际产物，静态字符量不能证明行为改善。把执行证据、兼容性和未验证范围写入 `FINDINGS.md`，提交与同步按仓库约定。
