# SVG 图解

用户提供图片时先判定其角色。待修改原图要求保留其中已确认的视觉特征，只修用户允许的部分；内容来源图只提供事实、文字与关系，先转写为节点表和关系表，再从空白画布重构，不沿用原图的区域、比例、卡片、颜色或阅读路径。用户已经否定原图审美、要求“重构布局”或“重新组织内容”时，必须采用内容来源图路线。

## 必读资源

- 每次生成或重绘前完整阅读 `design-system.md`。
- 使用层级汇聚、证据谱系或嵌套样本结构时，再读 `layout-recipes.md` 对应 A、B、C 章节。
- 内容尚未结构化时，用 `request-template.md` 整理，不向图中补写来源没有的信息。
- 生成队列筛选或末端结局分支时，分别从 `../assets/journal-flow-screening.svg` 或 `../assets/journal-flow-branching.svg` 的几何结构起步；替换内容并按实际信息量重算画布和坐标，不原样套用示例数字。

## 制作与验收

1. 写明最终用途和语言，列出节点、层级和关系，核对模板约束。页面已有标题时图内不再重复。
2. 选择视觉配置：队列筛选、样本纳排、CONSORT 或病例流转使用 `journal-flow`；概念机制、技术路线、层级结构、包含关系、时间轴、矩阵和系统架构使用 `editorial`。不得把多色概念卡片用于研究对象筛选流程，也不得把任何固定配色和框形机械套到其它图类。
3. 计算自然几何：先记录各区域适合横向、纵向、近方形、回环还是多输入汇聚，再确定画布、边距、轨道、节点宽高、连线通道和连接点。不同形状不能在一排等宽栏中成立时，改用双行主链、大小不同的编辑分区、分区组合图或总览与详图；不得通过超宽画布、窄字、压扁图元或高窄卡片维持单行。`data-layer` 只表示语义层，只有应当等尺寸的同类节点才共享 `data-size-group`。
4. 生成 SVG：使用原生元素和可编辑文字。节点写入唯一 `data-node-id`；直接表达事实关系的连线写入 `data-source`、`data-target` 和 `data-relation`，分叉前共用的无箭头干线按 [布局参考](layout-recipes.md) 写为 `branch-trunk`；两个 assets 模板已带完整标注，可作为写法示例；视觉样式元素同时写入 `data-role`、`data-category`、`data-tone` 和 `data-layer`。避免 `foreignObject`、外部 CSS、网络字体和滤镜。
5. 导出预览：SVG 是当前源文件，同时生成同名 PNG，按主流程核验清晰度；记录实际像素、目标毫米宽度、有效 ppi 和 DPI 元数据。仅改写 DPI 元数据或插值放大不计为达到印刷清晰度。期刊要求 PDF/EMF 时从 SVG 派生，不反向从 PNG 描摹。
6. 按范围验证：P/R 按视觉配置运行 `../scripts/validate_svg.py --profile journal-flow|editorial`。内容精确图同时传入全部必需节点、必需边和 `--require-semantic-graph`；独立单标题图加入 `--single-title`；论文或报告 PNG 预览加入 `--preview-png`、`--target-width-mm` 与 `--target-ppi`。L 只使用能够发现本次修改错误的参数，并核对目标变化、未授权文字和关系未变、实际使用该图的论文页、报告、PPT 或网页已更新；不重复与本次修改无关的完整语义图、分辨率或全图样式检查。随后在最终嵌入尺寸检查受影响位置，修复后只重新验证该问题和实际受其影响的成品。

队列筛选和样本纳排不是 A 型概念汇聚图。它们采用一条居中的纵向主路径，排除项在侧栏以灰框接出，末端按结局或分析集分支。

## 语义元数据

对新生成图使用以下属性：

- 画布：`data-role="canvas"`
- 图内唯一标题：`data-role="figure-title"`
- 卡片或嵌套层：`data-role="card|nested-layer" data-node-id="..." data-category="..." data-tone="primary|secondary|critical|neutral" data-layer="..."`；只有确实应等尺寸的同类节点再使用相同 `data-size-group`
- 期刊研究流程：`data-role="flow-main|flow-exclusion|flow-terminal" data-layer="..."`
- 标题与副标题：`data-role="node-title|node-subtitle" data-category="..." data-tone="primary|secondary|critical|neutral"`
- 事实关系连线：`data-role="connector" data-source="..." data-target="..." data-relation="..." data-arrow="true|false"`
- 主轴与刻度：`data-role="axis|axis-tick"`
- 可选 PPT 装饰：`data-role="decoration"`；论文图禁止该角色。

语义类别固定为 `biology`、`exposure`、`covariate`、`risk`、`outcome`、`nonlinear`，用于机器识别内容类别；外观颜色由 `data-tone` 的阅读角色决定，不按类别自动分色。具体颜色见设计系统。

- 论文和报告保留 SVG 源文件与同名 PNG；Word 不直接支持时嵌入 PNG，但不得丢失 SVG 源。
- PPT 优先直接嵌入 SVG；若当前生成库不能嵌入，则使用同名 PNG，并在源目录保留 SVG。
- 混合图先分别生成统计子图和 SVG 图解子图，再按共同字体、配色和边距组合。

- [ ] 必需节点与必需边已由语义图校验逐项确认，连线端点均引用真实节点
- [ ] PNG 实际像素、目标毫米宽度、有效 ppi 与 DPI 元数据同时达到约定；未以改元数据或插值冒充清晰度
