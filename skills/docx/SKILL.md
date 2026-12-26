---
name: docx
description: "Read, create, edit, render or validate Word .docx files, including comments and tracked changes. Use for actual Word input or output, not prose-only requests."
license: Proprietary. LICENSE.txt has complete terms
---

# Word 文件

明确每份输入是内容来源、版式母版、兼有两者还是背景。同研究方案、报告或模板作为续写依据时默认继承内容和版式，内容专用文件除外。角色或当前版不唯一且影响成品时先问。现有文件决定重建版式时读[母版继承](references/layout-master-inheritance.md)。

## 读取和生成

旧 `.doc` 先用 `python scripts/office/soffice.py --headless --convert-to docx --outdir 输出目录 input.doc` 转换。用 `pandoc --track-changes=all` 提取文字，结构用 `scripts/office/unpack.py`。接受修订用 `python scripts/accept_changes.py input.docx output.docx --work-dir 09_backup/workbench/<batch>/runtime`，需已有 LibreOffice，禁止覆盖输入，残留修订、超时或输出已存在均失败。

新建、重建、严格格式或完整正式文件首次装配读[交付要求](references/delivery-requirements.md)。优先用已验证的项目生成器。选 JavaScript docx 时读[生成参考](references/docx-js-generation.md)。无母版按内容约定或白底黑字、白底表格、克制边框。连续黑白稿在要求中设 `allowed_text_colors: ["000000"]`，用 `scripts/audit_docx.py --requirements` 核对正文、超链接、题注、表格和页眉页脚的有效颜色。

## 编辑

多轮、多人或净稿与标注稿并行时按[修订流程](../academic-humanizer/references/revision-workflow.md)锁定授权。正文或单元格精确替换、净稿和标注稿、批注或修订读[局部修订](references/scoped-revision.md)。普通段落先用 `scripts/revise_docx.py`，优先 `w14:paraId`。目标缺失、重复、跨不兼容文本段或位于域和图形内，停下报告候选位置，禁止模糊全文替换。净稿与标注稿从同一精确记录生成，用 `scripts/compare_docx.py` 核对修改范围与可见等价，插段显式 `--allow-insert-after`。格式和内容分开验证。书签、域、既有修订、复杂混排或图形等脚本不支持的情形读[OOXML](references/ooxml-editing.md)。作者按授权指定，否则用 Reviewer 并说明。

## 验收和替换

转 PDF 用 `python scripts/office/soffice.py --headless --convert-to pdf --outdir 输出目录 input.docx`。两种转换都用空的隔离输出目录，保留原件。

在隔离 workbench 生成候选，运行 `scripts/office/validate.py` 并核对实际内容。涉及关系、域、批注、修订、隐藏或身份信息、图像、题注、样式或格式清单再用 `scripts/audit_docx.py`。普通精确替换已有结构与范围检查时不重复全面审计。重开并核对受影响部件。

只在影响分页或显示时检查页面，优先已安装的 LibreOffice，不默认尝试隐藏 Word COM。已有 Word 进程时禁启动 COM，不关闭用户会话。仅在明确要求、事前无 Word 运行且记录新 PID 并能超时只关该进程时用 Word 渲染。渲染不可用或超时要列明未验证的分页与显示项。全部适用检查通过后才同卷原子替换正式目标，锁定或失败时保留原件和候选，报告两条路径。
