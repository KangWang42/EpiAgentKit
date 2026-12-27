---
name: academic-humanizer
description: "编辑、压缩或终审已有中英文学术文本、研究报告、基金申请和投稿往来，保持事实、数字与引文。论文从零起草或章节级结构性重写使用 academic-publishing。"
---

# 学术文本编辑与终审

确认文种、读者、语言、篇幅和允许修改的范围。不以规避披露或检测为目标。编辑前读[事实、材料与表达](references/chinese-academic-style.md)，按其中清单核对原稿。局部润色只改指定句段、单元格或题注，默认直接给修订文字。定位不唯一或事实冲突时停下核实。纯格式修改交文件技能。

全文终审或压缩时实读模板或范文，先查结构和材料来源，再逐段编辑。作者纠正结构、内容来源或篇幅时按同一标准复查全文，报告全部偏离，只修改授权范围。已有可比较的 UTF-8 文本文件时运行 `python scripts/check_revision_invariants.py 原稿.md 修改稿.md --json`，逐项复核差异。脚本只能比较出现次数，仍须核对数值与对象的对应关系。聊天中改一段不建文件。

- 多轮返修、多人协作或需要净稿与标注稿时才读[修订流程](references/revision-workflow.md)。单条审稿回复按[投稿材料](../academic-publishing/references/submission-materials.md)处理。
- 基金、投稿信或科研邮件读[专门文种](references/writing-modes.md)。实际编辑 Word 时配合 `docx` 核对结构、修订和显示。

## 正式稿逐段复核

聊天中改一段或局部修改直接按规则写，不建记录。正式稿交付前，在本技能目录运行[复核脚本](scripts/review_record.py) `python scripts/review_record.py prepare 文件`，只在本地查看输出的段号、章节、正文和哈希，不保存含正文的输出。由未参与起草的独立会话或子代理按[论断强度与防御性写作](references/chinese-academic-style.md#论断强度与防御性写作)逐段判断。环境不支持独立复核时，执行者改完后另行通读全文，在各段理由开头标明“自审”。

在原稿同目录保存 `<完整文件名>.review.json`，按正文顺序写 JSON 数组。每项只存 `id`、`hash`、`decision`（保留或改写）和 `reason`（理由，不摘录正文）。标为改写的段落要么写明保留原文的具体理由，要么修改后重新运行 `prepare`，复核新文字并更新结论与哈希。未变段落沿用结论，换序后核对上下文并按新段号对应。运行 `python scripts/review_record.py verify 文件 文件.review.json`，通过后才交付，记录不随稿外发。脚本只核对记录是否齐全、对应当前文字，无法证明复核质量。独立抽样中模型仍漏判约两成。
