---
name: build-web-ui
description: "创建、改版、修复或美化真实网页与 Web UI，完成响应式布局、交互和浏览器验收。适用于静态站、Quarto 和 Web 应用；不用于单独后端、原生应用或独立图片。"
---

# 构建网页与 Web UI

## 按范围与页面类型读取

- 先区分局部修改、改版、新建和跨页面重构。局部文案、间距或单组件修复只处理受影响角色，不重建整站设计系统。
- 新站、整页改版或跨页面系统重构必读 [site-archetypes.md](references/site-archetypes.md)，区分科研结果/操作、非科研任务界面与表达型页面；混合站逐页分流，不因作者从事科研或名称含“管理台”就继承科研工具风格。
- 确定风格、排版、密度或去 AI 感时读 [design-playbook.md](references/design-playbook.md)；整体美化、主题重构或配色决定整页身份时同读 [color-systems.md](references/color-systems.md)。
- 新建或重构复合组件、表格/筛选、导航、弹窗、标签页、轮播、拖拽或动效时读 [interaction-components.md](references/interaction-components.md)。
- 个人生活、作品集、艺术文化或活动站必读 [personal-cultural-sites.md](references/personal-cultural-sites.md)；参考既有网页选择设计语言时读 [local-reference-patterns.md](references/local-reference-patterns.md)。
- 用户要求外部案例、开源仓库、可能新增依赖，或只给出“美观、现代、高级、有趣”等抽象目标且无锁定设计稿时读 [external-design-research.md](references/external-design-research.md)。
- 涉及性能、SEO、无障碍实现或交付前验证时必读 [quality-gates.md](references/quality-gates.md)。
- 登录后显示服务器数据并自动/按变更刷新，或用户反映读取、切换、刷新、滚动、保存或发布慢时，必读 [data-fluency.md](references/data-fluency.md)，先测量时间分布再决定改哪一层。

审计脚本：静态产物运行 `python scripts/audit_static_html.py <html-or-directory> [--root <site-root>]`；需桌面/手机浏览器证据且本机已有 Chromium 时运行 `python scripts/audit_browser.py <url...> --output <directory>`（CDP 真实布局视口，不自行安装浏览器，不评价审美）。

- 读取工作区入口、路由、样式、组件、构建命令和已有测试；保留来源不明的改动，不读取或回显 `.env`、凭证与私密配置。识别读者、核心任务、真实内容量、公开/登录状态和目标设备；仅在会显著改变架构、技术栈或品牌方向且无法推断时询问。
- 建立页面清单，区分公开页、登录/账户页、后台/任务页和共享组件，列明真实长内容、适用状态、目标视口与验收路径；不得只改公开首页而默认后台已一致。
沿用既有框架和依赖，外部组件核对来源、许可、增量和测试。

- 复合组件写明数据源、实际需要的状态、键盘/触控路径、失败恢复、减少动效与无 JS 基线；外部参考记录来源、许可、迁移模式与取舍理由。

- 先排任务与信息再选组件：公开首屏回答“是什么、给谁用、下一步做什么”，任务页先给当前对象、状态与动作。按页面类型覆盖核心路径（营销/电商/内容知识/管理台/账户权限），使用真实内容长度与字段，不编造评价、客户、数字或功能状态。
- 公开内容提供稳定 URL、可抓取文本与清晰层级；应用界面覆盖适用的默认、悬停、聚焦、按下、选中、禁用、加载、空、成功、错误与权限状态。
- 桌面、窄屏和触控各自成立，不把桌面版等比缩小；从 `viewport → page shell → section → content column → component` 建骨架，明确居中内容框、全宽或有依据的非对称构图；正文左对齐不算偏左，未声明的单边外边距、桌面偏移和不对称内边距不得带入手机端。

- 按 [color-systems.md](references/color-systems.md) 分配表面、文字、操作、反馈和数据角色；每个竞争色相必有职责，语义色不做无语义大面积装饰。无品牌/素材依据时不因科研、医疗或“专业”自动使用大面积深绿、深蓝等暗色外壳。计算关键正文、次要文字、按钮、链接、焦点和状态色的对比度；渐变/图片/透明叠层不能可靠自动判断时人工核对。

- 原创品牌插画、英雄图或纹理按需调用 imagegen；界面文字、数据、表单和真实截图留在 HTML/CSS 或真实渲染中。

- 新页面或整体改版在 320、390、430 像素附近预览（至少保存 390 像素正式证据）；局部修复只查受影响宽度与同类组件。动效可中断、优先 `transform`/`opacity`，离屏停止更新，并提供静态基线、键盘、触控与 `prefers-reduced-motion` 等价路径；视觉重构保持业务、API、鉴权与数据结构。

按实际 diff 选层级并严格执行 [quality-gates.md](references/quality-gates.md) 对应检查：

- **L 局部纯前端**：定向检查目标文件，HTML 或元数据变化加结构审计。只查受影响 URL、状态和最危险视口。共享布局、路由、依赖、构建、API、鉴权、持久化或安全变更升级检查。用户接手视觉验收时记录自动检查与用户确认，生产部署须明确授权，部署后只读检查。
- **P 页面或高风险发布**：跑受影响包的类型、lint、测试与构建。API、鉴权、存储、安全或生产发布加专项安全检查。按质量细则分开验收公开和后台页，用真实桌面和 CDP 手机布局视口覆盖首屏、深层和关键任务，检查溢出、控制台与网络异常。
- **组件基线、失败去重与反馈升级**：已有 Storybook/截图回归设施时按 [quality-gates.md](references/quality-gates.md) 固化适用状态，差异失败不得通过自动更新基线关闭（无此设施不强制安装）。无关稳定失败按规去重但保留失败状态，不得声称全套测试通过。技术检查与人工视觉验收分开记录，机器零问题不等于视觉通过。用户审阅态标为“待审阅”或“被否定”并暂停生产部署，确认后标为“可部署”；同一页面第二次连续出现整体否定时停止局部补丁，按 `quality-gates.md` 回到内容基线重建视觉方案。发现共性缺陷扫同类源并按需撤回破坏体验的高级效果。
