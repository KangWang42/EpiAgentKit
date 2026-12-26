---
name: academic-publishing
description: "起草或重写论文、投稿材料与审稿回复，核对返修。含中山大学（中大）硕士论文格式问答、送审、装订和校规报告。排除局部润色和开题。"
---

# 学术论文与投稿

中山大学硕士学位论文格式、送审、装订或明确沿用校规的结果报告先读[中大硕士规范](references/sysu-thesis.md)。单纯查规范按该分支回答，不启动写作。

## 确认材料及交付

采用与成功运行对应的正式结果、已验证表图、用户指定稿件或有身份、版本和授权的外部结果。逐项标明唯一来源及未核验范围。多版数字、分析集或方向冲突时停查。先自行取得同类论文、引文和期刊要求，再一次列出仍需作者提供的材料、用途与状态。确认正文来源格式、交付清单、模板、表图位置与文件验收，正文请求直接交稿，文件格式无法确定且会改变交付时询问，不默认 Word。

- 明确要大纲才交大纲。单个部件不建整篇约定，起草讨论等部件时读[章节功能](references/section-content-playbook.md)的相应部分，直接完成，核对数字、引文和交叉引用。新增引文、方法依据、报告要求用 `evidence-research`。
- “写论文”默认完整稿。完整原始研究或论文级结构性重写先读[稿件约定](references/manuscript-contract.md)，按“参考论文的使用方式”确定起草条件。用 `evidence-research` 验证既有证据和适用报告规范。跨命令传递约定才用任务 JSON 和 `scripts/validate_manuscript_contract.py`。
- 完整稿按[章节功能](references/section-content-playbook.md)逐部分列出问题、唯一依据、设计、estimand、方法、终点、表图、篇幅、依赖与验收，逐项生成、验证再装配。证据不足交部分草稿和缺口。论文、报告和内部核查按不同用途分别组织。
- 叙述性综述按模板或主题组织章节，列各章问题与文献依据，结尾总结与展望，不另设局限章，不套原始研究统计约定。跨轮、多人协作或净稿、标注稿和回复共用修改记录时按 `academic-humanizer` 的修订流程处理。

## 按实际内容选择

部件写作前按[材料取舍](../academic-humanizer/references/chinese-academic-style.md)确认允许的内容来源。量化估计、模型或定量综合读[统计报告](references/statistical-reporting.md)。
- 中文期刊稿：[中文期刊](references/chinese-paper.md)。
- 英文稿：[英文写作](references/english-writing.md) 和 [英文功能表达与证据约束](references/english-phrasebank.md)；后者用于时态、衔接、hedging 和模板痕迹审查，不复制套句。

- 实际采用 MCA 或 PCA：[MCA 与 PCA 报告要求](references/method-dimension-reduction.md)。
- 实际采用交互作用、效应修饰或亚组分析：[交互作用与亚组分析报告要求](references/method-interaction-subgroup.md)。
- 实际采用 Bootstrap 或其它重抽样估计：[Bootstrap 与重抽样报告要求](references/method-resampling.md)。
- 实际采用分位数回归：[分位数回归报告要求](references/method-quantile-regression.md)。
- 实际构建、验证或比较预后模型、风险评分或分期系统：[预后模型与风险分层稿件要求](references/method-prognostic-models.md)。
- 实际采用混合方法设计或包含质性访谈/文本分析部件：[混合方法与质性研究报告要求](references/method-mixed-methods.md)。
- 采用其它专项方法：使用相应分析 skill，并由 `evidence-research` 核验方法依据和适用报告规范；不得选择名称相近的上述分支代替。

- 中文学位论文：[references/chinese-thesis.md](references/chinese-thesis.md)
- 投稿材料：[references/submission-materials.md](references/submission-materials.md)
- 投稿前高风险问题：[references/review-killers.md](references/review-killers.md)
- 正式投稿、返修提交、外发或归档：[references/submission-signoff.md](references/submission-signoff.md)。它复用已经完成的研究事实、分析、引文、返修和文件证据，只形成一次投稿前确认结论；局部润色、单项修正和纯版式修改不触发。

方法写最终可追溯口径。结果按目的报告分母、估计与不确定性。涉及敏感性分析读[选择与篇幅](../biostat-principles/references/sensitivity-analysis.md)。讨论分清本研究发现、既有证据、解释与推测，结论不引入新结果。先查作者既往稿件、原始数据字段、问卷原文及核查记录，确实缺失再用 `[待补充：内容]`、`[待核验：内容]`、`[待补充引用]` 或 `[NEED CONFIRMATION: item]`。版本偏离须依据同语言原文并由作者确认。审稿回复按[投稿材料](references/submission-materials.md)执行。

两张及以上正式表图、已有稿件重排，或同一表图需要进入多种文件时，先完成 `manuscript-contract.md` 的表图与字段约定。分析内部结果 ID 与稿件展示编号分离；表格内部 `field_id` 必须唯一，显示标签单独保存。生成后按行键与 `field_id` 将结果来源和每种展示文件逐字段核对，不能用“关键数字出现过”或文件可打开替代列映射检查。

作者稿默认连续单栏、白底三线表，双栏仅在模板、期刊或用户要求时采用并检查阅读顺序。正文和长期装配脚本放 `paper/`。Word 交付读[文件装配](references/docx-assembly.md)，中文学位论文无完整校规读[默认排版](references/thesis-formatting.md)。逐部件用 `academic-humanizer` 审校，装配后跨部件终审，均完成才称完整稿。

## 正式提交

核对摘要、正文与表图、报告规范、期刊格式、声明和引用。运行 `python scripts/scan_placeholders.py <稿件>`，未清标记按未完成处理。

正式投稿、返修提交、外发或归档还必须按 `submission-signoff.md` 锁定唯一当前稿，确认研究事实和分析层级，复用适用的项目审查、引文核验、修订闭合和文件检查证据，并运行 `scripts/validate_manuscript_contract.py <稿件约定> --signoff --json`。返修同时运行 `../academic-humanizer/scripts/validate_revision_state.py <修订状态> --signoff --json`；前者判定整套稿件是否可以提交，后者只判定逐条意见是否闭合，二者不重复检查。正式项目用 `epi-project-audit` 核对数据链和结果来源；外部稿件没有项目级结果文件时使用已声明的只读证据映射，不为提交前确认补建结果文件。任何仍可能改变研究设计、样本、量表、方法、结果、结论或伦理合规的作者待确认事项均阻止“可提交”结论。

正式稿交付前运行 `python ../academic-humanizer/scripts/check_defensive_writing.py 文件 --json`，按 `academic-humanizer` 逐条改写或说明具体保留理由，未处置完不得交付。
