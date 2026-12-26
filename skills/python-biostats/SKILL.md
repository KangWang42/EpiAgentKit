---
name: python-biostats
description: "用 Python 完成生物统计清洗、描述、回归、生存、预测验证、统计表和代码修复。仅在用户明确选 Python 或项目已有 Python 主流程时使用；不因 R 依赖缺失触发。"
---

# Python 生物统计执行

- 读取本轮必要输入；项目执行或正式发布时，再读取项目规则、PROTOCOL、SAP、配置、方法决定与尚未解决且需要后续处理的事项。

- 从最早输入核对字段、类型、键、重复、缺失、范围和逐步样本量。

可沿用项目已有的 pandas、polars、scipy、statsmodels、scikit-learn、lifelines 或 scikit-survival；这些是可能实现，不是强制依赖。统计图转 `publication-figures`。

- 新增、修改或重构 Python 代码前先读 [代码风格](references/code-style.md)，按其组织分析主线、读入类型、连接防错和结果提取；项目已有规范时沿用项目规范。

- 只有随机抽样、模拟、重采样、数据拆分或随机算法固定并记录种子。

- 多行分析写入 `.py`。局部任务运行目标脚本；项目执行和正式发布通过 `run_pipeline.py` 调用项目现有且版本兼容的 Python，启动独立进程并按已确认顺序运行全部相关脚本。
- 非机械修改 `.py` 后，先用项目现有 Python 执行 `python -m py_compile <受影响脚本>`，通过后再运行受影响的最小入口或总运行脚本。编译通过只是前置检查，不能替代实跑和科学结果检查。
- 核对完整 stdout/stderr、样本量链、缺失、估计范围、区间、收敛、适用的模型假设和预期文件；warning、traceback、failed、nan 不得略过。

新清洗、改变规则或正式估计前执行[就绪检查](../biostat-principles/references/data-readiness.md)。方法选择和试验按 `biostat-principles` 对应分支，依赖缺失见[运行环境](../biostat-principles/references/runtime-dependencies.md)。正式结果用 `scripts/emit_summary.py` 按[结果结构](../biostat-principles/references/result-summary-schema.md)记录生成来源和使用位置。核对本次运行记录与受影响文件一致。
