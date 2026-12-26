# OOXML 高级编辑参考

只有确定性局部修订脚本正确拒绝当前操作，且任务确实需要直接修改字段、书签、批注、既有修订、绘图或复杂混合格式时使用本参考。普通文字、图片或格式修改不加载本文件。

## 操作入口

先记录唯一定位与允许改动范围，使用项目 workbench 的隔离目录。保留输入包，关闭会改动无关内容的运行合并和修订简化：

```bash
python scripts/office/unpack.py document.docx isolated/unpacked/ --merge-runs false --simplify-redlines false
```

按定位执行结构化 XML 修改，不对全文使用正则替换。作者名称沿用用户或既有流程；缺省用 `Reviewer` 并说明，不使用助手或模型名称。

批注工具接收已转义的 XML 文本，创建部件后仍需按本参考补齐正文标记：

```bash
python scripts/comment.py isolated/unpacked/ 0 "Comment text with &amp; and &#x2019;" --author "Reviewer"
python scripts/comment.py isolated/unpacked/ 1 "Reply text" --parent 0
python scripts/office/pack.py isolated/unpacked/ output.docx --original document.docx
```

打包器执行验证并可修复超界 `durableId` 和缺失的 `xml:space="preserve"`；不能修复错误嵌套、关系缺失或任意 schema 违规。正式输出不跳过验证；修复后按原技能的范围和显示要求核验。

## 1. 结构要求

- `<w:pPr>` 中常用元素顺序为 `<w:pStyle>`、`<w:numPr>`、`<w:spacing>`、`<w:ind>`、`<w:jc>`，`<w:rPr>` 最后。
- 首尾含空格的 `<w:t>` 加 `xml:space="preserve"`。
- RSID 使用 8 位十六进制值，例如 `00AB1234`。
- 新增引号或撇号时使用智能引号字符或相应 XML 实体；不得让转义过程改变可见正文。

## 2. 修订标记

插入和删除是段落中的独立元素：

```xml
<w:ins w:id="1" w:author="Reviewer" w:date="2025-01-01T00:00:00Z">
  <w:r><w:t>inserted text</w:t></w:r>
</w:ins>
<w:del w:id="2" w:author="Reviewer" w:date="2025-01-01T00:00:00Z">
  <w:r><w:delText>deleted text</w:delText></w:r>
</w:del>
```

`<w:del>` 中使用 `<w:delText>`，删除字段指令时使用 `<w:delInstrText>`。只标记实际变化部分，并把原 `<w:rPr>` 复制到相应新 run：

```xml
<w:r><w:t>The term is </w:t></w:r>
<w:del w:id="1" w:author="Reviewer" w:date="...">
  <w:r><w:delText>30</w:delText></w:r>
</w:del>
<w:ins w:id="2" w:author="Reviewer" w:date="...">
  <w:r><w:t>60</w:t></w:r>
</w:ins>
<w:r><w:t> days.</w:t></w:r>
```

删除整段或整个列表项时，同时在段落标记的 `<w:pPr><w:rPr>` 中加入 `<w:del/>`，否则接受修订后会残留空段落：

```xml
<w:p>
  <w:pPr>
    <w:numPr>...</w:numPr>
    <w:rPr><w:del w:id="1" w:author="Reviewer" w:date="..."/></w:rPr>
  </w:pPr>
  <w:del w:id="2" w:author="Reviewer" w:date="...">
    <w:r><w:delText>Entire paragraph content</w:delText></w:r>
  </w:del>
</w:p>
```

拒绝另一作者的插入时，在其 `<w:ins>` 内加入当前作者的 `<w:del>`；恢复另一作者删除的文字时，保留原 `<w:del>`，在其后增加当前作者的 `<w:ins>`，不得改写原作者修订记录。

## 3. 批注

运行 `../scripts/comment.py` 建立批注部件后，在 `document.xml` 加定位标记。`<w:commentRangeStart>` 与 `<w:commentRangeEnd>` 是 `<w:r>` 的同级元素，不能放在 run 内：

```xml
<w:commentRangeStart w:id="0"/>
<w:r><w:t>commented text</w:t></w:r>
<w:commentRangeEnd w:id="0"/>
<w:r>
  <w:rPr><w:rStyle w:val="CommentReference"/></w:rPr>
  <w:commentReference w:id="0"/>
</w:r>
```

回复批注使用 `comment.py --parent` 创建，并把回复范围嵌在父批注范围内。每个批注引用 ID 必须与批注部件一致。

## 4. 图片关系

直接添加图片时必须同时完成四项：

1. 图片文件写入 `word/media/`。
2. 在 `word/_rels/document.xml.rels` 建立唯一关系，例如 `<Relationship Id="rId5" Type=".../image" Target="media/image1.png"/>`。
3. 在 `[Content_Types].xml` 声明图片扩展名。
4. 在 `document.xml` 以该关系 ID 引用，并设置显示尺寸；914400 EMU 等于 1 英寸。

```xml
<w:drawing>
  <wp:inline>
    <wp:extent cx="914400" cy="914400"/>
    <a:graphic>
      <a:graphicData uri=".../picture">
        <pic:pic><pic:blipFill><a:blip r:embed="rId5"/></pic:blipFill></pic:pic>
      </a:graphicData>
    </a:graphic>
  </wp:inline>
</w:drawing>
```

完成后运行包验证，并核对关系、内容类型、图片字节、替代文字、显示尺寸和受影响页面。不得用重新打包成功替代这些检查。

### 替换既有图片（含 WPS / Office 365 双媒体）与段落分页标记

- 用户经 WPS 或 Office 365 编辑保存后的 `.docx`，同一 `<w:drawing>` 常同时引用 `<a:blip r:embed="..."/>`（PNG 回退）与 `<asvg:svgBlip r:embed="..."/>`（矢量 SVG 主显示）。局部替换图片时必须先检查该绘图全部关系并**同步替换 PNG 与 SVG 对应媒体文件**（否则 WPS/Word 仍优先渲染旧 SVG），同时按新图真实宽高比更新 `<wp:extent>` 与 `<a:ext>` 的 `cy` 值，防止纵向拉伸变形。
- 直接打包修改后的 ZIP 部件时，以字符串文件名而非旧 `ZipInfo` 对象调用 `writestr(name, data)`，避免残留过期的长度、校验或标志位。
- 段落设置 `<w:keepNext/>` 会在 Word/WPS 开启“显示编辑标记（¶）”时在段落左侧显示黑色小方块（不随打印或 PDF 导出）。若用户要求彻底消除该编辑标记，可在保留其手工编辑的前提下移除 `<w:keepNext/>`，随后导出 PDF 逐页检查是否出现孤立页底小标题或跨页拆分的图题，并对确有孤立的标题在其前补入显式 `<w:br w:type="page"/>` 分页符。
