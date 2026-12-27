---
name: pptx
description: "Read, create, edit, render or validate .pptx files, including templates, layouts, notes and comments. Use for actual presentation files, not talk planning alone."
license: Proprietary. LICENSE.txt has complete terms
---

# PPTX 文件处理

- **L 局部修改**：已有文件中指定页面、对象、文字、备注或媒体的修改。完整读取 [局部修改与模板编辑](editing.md) 中的局部修改流程，按其步骤只改授权部件。局部修改不触发模板重新匹配、整套页面重排或完整渲染，也不重复询问模板来源。
- **P 新建或重建**：新建文件，或改变页面顺序、母版、版式、主题、字体、共享资源或多个页面。检查所有受影响页面和共享对象。

## 模板

新建学术汇报按 `academic-ppt` 确定来源，含中大模板分支。

| 来源 | 操作 |
| --- | --- |
| 用户提供的模板 | 以该文件为准，保留母版、版式、主题、品牌和固定组件；按 [editing.md](editing.md) 中的模板编辑流程进行，不改走从零生成流程 |
| 无模板 | 学术内容加载 `academic-ppt`；完整读取 [中性设计参考](design-reference.md)，从零生成时按项目已有环境选 officer、python-pptx 或 [pptxgenjs](pptxgenjs.md)，缺少 pptxgenjs 时用已有工具，不停工、不安装。 |

模板派生的文件完成后确认：模板仍可见，版式关系和品牌资源没有丢失，没有残留占位文字。

内容流程指定的局部强调使用原生文本段落中的加粗文本片段，保留周围文字及模板字体；不要把 Markdown 的 `**` 写成幻灯片可见字符。需要表格时优先使用原生或生成工具支持的可编辑表格，按内容维度设置列宽与对齐，不用逐个文本框拼成难以维护的表。

## 工具

所有脚本只处理 `.pptx`，输出默认不覆盖已有文件，失败时不替换原文件。

| 操作 | 命令 |
| --- | --- |
| 提取文字 | `python -m markitdown presentation.pptx` |
| 模板缩略图（选版式用） | `python scripts/thumbnail.py presentation.pptx [前缀] [--cols N]` |
| 解包 / 打包 / 校验 | `python scripts/office/unpack.py in.pptx unpacked/`；`python scripts/office/pack.py unpacked/ out.pptx --original in.pptx`；`python scripts/office/validate.py out.pptx` |
| 复制页面或从版式新建页面 | `python scripts/add_slide.py unpacked/ slide2.xml` 或 `slideLayout2.xml` |
| 删除页面后清理孤立部件 | `python scripts/clean.py unpacked/` |
| 逐页渲染 PNG（Windows，已安装 PowerPoint） | `powershell -NoProfile -File scripts/render_slides.ps1 -InputPath out.pptx -OutputDir 空目录` |

渲染优先使用已安装的 Microsoft PowerPoint；`render_slides.ps1` 要求 PowerPoint 当前未运行，避免影响用户已打开的文件。没有 PowerPoint 时，只有在 LibreOffice（`soffice`）已经安装的情况下才用它转 PDF 再转图片。

## 检查

**内容**：用 `markitdown` 提取输出文字，核对完整性、顺序、术语、数字和题注；模板任务确认 `xxxx`、`lorem` 等占位文字不存在。

**强调与表格**：纯文字提取不能证明加粗已生效。涉及强调时检查文本片段格式及实际显示，确认重点与内容流程一致；涉及表格时核对行列顺序、单元格内容、表头、单位和注释，渲染检查换行、裁切、列宽及可读性。局部改动只核对受影响的文本片段、表格和页面。

**视觉**：只在本次修改可能影响页面显示、任务为新建或重建、或属于 R 时渲染。检查重叠、裁切、溢出、边距、对齐、对比度、题注与来源碰撞以及占位内容，只报告实际看到的问题。局部修改只渲染改动页面，以及实际使用了已改变共享对象的页面；视觉检查不是所有局部修改的前置条件。没有可用渲染器时完成包结构和文字检查，并说明视觉检查未完成，不把结构检查称为视觉验收。
