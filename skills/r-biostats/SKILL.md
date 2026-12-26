---
name: r-biostats
description: "用 R 完成生物统计清洗、描述、回归、生存、中介、Meta 分析、统计表和代码修复。未指定且无既定语言时默认使用；明确 Python 流程、研究设计或论文写作不触发。"
---

# R 生物统计执行

- 读取本轮必要输入；项目执行或正式发布时，再读取项目 `CLAUDE.md`、PROTOCOL、SAP、配置、方法决定与尚未解决且需要后续处理的事项。

- 多个产物共享变量但口径不同时，在当前计划或项目既有状态文件中列出每项产物的分析数据、缺失处理、关键方法参数和样本量呈现；用户纠正后先更新这份当前口径，再修改受影响代码。不得把一个产物的插补、完整病例或检验选择外推到另一个产物，也不为已有明确口径另建清单文件。
- 从最早输入核对字段、类型、键、重复、缺失、范围和逐步样本量。

按本轮实际方法读取对应参考。只要新增、修改或重构 R 代码，必须先读 [代码风格](references/code-style.md)，在编写过程中按其组织主线，并在运行前检查受影响脚本；这不是可跳过的格式建议。需要选择或替换 R 包、准备编写新的辅助函数，或发现同类实现重复时，必须先读 [包选择与复用](references/package-selection.md)。其他方法参考只在相应分析适用时读取：

- 描述统计：[references/descriptive.md](references/descriptive.md)
- 回归与诊断：[references/regression.md](references/regression.md)
- 生存分析：[references/survival.md](references/survival.md)
- 中介分析：[references/mediation.md](references/mediation.md)
- Meta 分析：[references/meta.md](references/meta.md)
- 预测模型：[references/prognostic-models.md](references/prognostic-models.md)

统计图转 `publication-figures`；其通用绘图实现说明见 [references/visualization.md](references/visualization.md)，但正式投稿格式以目标期刊当前官方要求为准。

- 沿用能够满足当前方法与输出要求的现有包、对象命名和脚本结构；需要新增实现时先核对成熟包的官方接口和当前项目版本。已有包能完整表达已确认口径时直接使用，只为路径、标签、格式或跨包衔接保留短小适配层，不重写包已经稳定提供的统计、整理或导出能力。

- 只有随机抽样、模拟、重采样、数据拆分或随机算法固定并记录种子。

- 多行代码写入 `.R` 文件。局部任务直接运行目标脚本；项目执行和正式发布通过 `run_pipeline.R` 从项目根启动新的 `Rscript --vanilla` 进程，并按明确清单和已确认顺序运行正式分析脚本。论文装配、长期检查和本次验收按各自职责单独运行，不因编号或可被调用而混入分析入口。
- 非机械修改 `.R` 后，先在新 R 进程执行 `parse(file = "<受影响脚本>")`，通过后再运行受影响的最小入口或总运行脚本。语法通过只是前置检查，不能替代实跑、样本量、估计、诊断和输出检查。
- 核对完整输出、样本量链、缺失、估计范围、区间、收敛、适用的模型假设和预期文件；warning、error、failed、nan 不得略过。

新清洗、改变规则或正式估计前执行[就绪检查](../biostat-principles/references/data-readiness.md)。方法选择和试验按 `biostat-principles` 对应分支，依赖缺失见[运行环境](../biostat-principles/references/runtime-dependencies.md)。正式结果用 `scripts/emit_summary.R` 的 `add_result()` 按[结果结构](../biostat-principles/references/result-summary-schema.md)记录生成来源和使用位置。核对本次运行记录与受影响文件一致。
