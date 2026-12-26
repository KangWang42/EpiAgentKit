---
name: project-init
description: "按明确请求初始化分析、论文、咨询、教学或单次任务的最小项目结构。已有项目分析、简单作业和快速核验不触发；不自动启用 Git。"
---

# 项目初始化

## 选择项目类型

| `profile` 参数 | 适用场景 | 初始化内容 |
| --- | --- | --- |
| `analysis` | 正式研究设计与统计分析 | 数据、代码、结果、表图、PROTOCOL、SAP、方法决策、后续待解决事项、总运行脚本和环境说明 |
| `paper` | 分析与论文在同一项目 | `analysis` 核心加 `paper/`，不预建投稿版本 |
| `consulting` | 分析完成后需要客户交付 | `analysis` 核心加 `05_reports/`，不预建空交付包或论文目录 |
| `teaching` | 教学示例或课程材料 | `data/`、`code/`、`output/` 与 README，无正式研究记录文件 |
| `oneoff` | 用户明确要求建立可保存的单次任务目录 | `input/`、`code/`、`output/` 与 README，不创建正式项目的结果文件、表图编号表或管理文件 |

## 初始化

从本 skill 的 `scripts/init_project.R` 加载函数：

```r
source("<project-init>/scripts/init_project.R", encoding = "UTF-8")
init_project(
  "cohort_example",
  profile = "analysis",
  type = 1,
  language = "r",
  root = ".",
  git = FALSE
)
```

- `type` 支持 cohort、case_control、cross_sectional、rct、meta、rwd、methodology 的序号或名称。

- `git=TRUE` 仅在用户明确启用且 Git 已存在时初始化；生成的 `.gitignore` 忽略整个 `09_backup/`，不安装 Git，不自动 push。旧项目中已经被 Git 跟踪的备份内容不自动移除，先由用户确认迁移范围。
- 旧调用的 `mode="research"|"consulting"` 仅用于兼容已有代码；新文档和新模板统一使用 `profile` 参数。

数据下载、数据接口同步或其它外部获取代码按是否需要持续复现判断：只用一次且不承担正式来源复现时放入 workbench；仍用于更新数据、重建原始输入或证明数据来源时，可在 `00_setup.R|py` 中定义为明确命名的函数，但读取设置文件时不得自动下载，也不默认在每次统计分析中执行。函数体较长但属于同一稳定获取流程时可以保留；不要为了合并文件把执行条件写成多层分支。

首次生成清洗数据前，把权威分析输入的相对路径、格式、工作表或对象、用途和其它镜像角色写入项目设置与数据说明，不把 `data_neat` 等简称自行解释为目录。正式数据准备按[分析就绪要求](../biostat-principles/references/data-readiness.md)生成 `results/derived/data-readiness.json`；项目模板提供 `02_code/vendored/data_readiness.R|py`，但不预设所有项目都使用 Excel、RDS 或同一文件名。

总运行脚本使用明确的脚本清单和研究顺序，不按编号通配符自动发现文件。数据准备脚本与正式分析脚本分别列出；只有存在正式分析步骤时，才在第一项统计分析前验证数据状态、权威输入、哈希、未决项和本次运行编号。新增正式分析步骤时同时审查其职责、把路径加入正确清单并验证；论文装配、发布验收和一次性检查使用各自命令，不混入总分析入口。`paper/`、`tests/` 或 `checks/` 只在项目实际需要时创建，不为目录完整性预建空文件。

初始化时不创建空的 `results/results.yaml`。第一次正式分析由实际生成结果的脚本调用随项目保存的 `emit_summary` 函数创建该文件。文件内容和旧项目读取方式见 [结果结构](../biostat-principles/references/result-summary-schema.md)。

`.epiagentkit-layout.json` 只说明当前使用的目录及正式产物类型，不逐文件登记。分析脚本负责生成结果文件，表图编号表负责表图顺序，咨询包的内容说明负责外发文件。详细规则见 [项目目录与归档](references/project-hygiene.md)，表图编号规则见 [表图编号表](references/registry.md)。

## 验证与完成

初始化后核对：

- 所选项目类型之外的目录和占位文件未创建；
- 原始数据保护文件存在，且未写入原始数据内容；
- `.epiagentkit-layout.json` 只说明目录和正式产物类型，不逐文件列举；
- 正式研究项目的总运行脚本、配置和所选语言的结果写入函数可以解析；
- 总运行脚本分别显式列出数据准备与正式分析步骤，未自动发现编号脚本；存在正式分析步骤时，分析就绪检查不能被绕过；论文、验收和一次性代码未混入 `02_code/`；
- `results/results.yaml`、`SESSION_LOG.md` 和 `EXPERIMENTS.md` 未被提前创建；
- 权威分析输入路径与格式保留为空待确认，不擅自创建 `data_neat` 目录或选择 Excel/RDS；
- Git 状态与用户选择一致；正式项目的 `.gitignore` 忽略整个 `09_backup/`，该目录下没有用于纳入 Git 的 `.gitkeep`。

正式分析代码和 vendored 放 `02_code/`，论文和装配放 `paper/`，长期检查放 `tests/` 或 `checks/`。初始化仅建立结构，不代表完成分析。
