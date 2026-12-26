---
name: academic-humanizer
description: "编辑、压缩或终审已有中英文学术文本、研究报告、基金申请和投稿往来，保持事实、数字与引文。论文从零起草或章节级结构性重写使用 academic-publishing。"
---

# 学术文本编辑与终审

确认文种、读者、语言、篇幅和允许修改的范围。不以规避披露或检测为目标。编辑前读[事实、材料与表达](references/chinese-academic-style.md)，按其中清单核对原稿。局部润色只改指定句段、单元格或题注，默认直接给修订文字。定位不唯一或事实冲突时停下核实。纯格式修改交文件技能。

全文终审或压缩时实读模板或范文，先查结构和材料来源，再逐段编辑。作者纠正结构、内容来源或篇幅时按同一标准复查全文，报告全部偏离，只修改授权范围。已有可比较的 UTF-8 文本文件时运行 `python scripts/check_revision_invariants.py 原稿.md 修改稿.md --json`，逐项复核差异。脚本只能比较出现次数，仍须核对数值与对象的对应关系。聊天中改一段不建文件。

- 多轮返修、多人协作或需要净稿与标注稿时才读[修订流程](references/revision-workflow.md)。单条审稿回复按[投稿材料](../academic-publishing/references/submission-materials.md)处理。
- 基金、投稿信或科研邮件读[专门文种](references/writing-modes.md)。实际编辑 Word 时配合 `docx` 核对结构、修订和显示。

正式稿交付前运行 `python scripts/check_defensive_writing.py 文件 --json`。每条候选都要改写后复查或写明具体保留理由，尚有未处置项就不交付。脚本按行或段及句序定位 md、txt、docx，不判断正误。`--waivers 理由.json` 接受当前候选 ID 到理由的映射。脚本按文件名或标题识别审稿回复、操作指南和受托报告，跳过过程类筛查。无文种标识时可加 `--service`。人工核实理由与事实，保留必要限定。
