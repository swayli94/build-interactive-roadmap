---
name: build-interactive-roadmap
description: Build validated, flowchart-style development roadmaps as standalone interactive HTML sites using Archify workflow JSON. Use for visual or global development roadmaps, phased technical plans, dependency graphs, execution sequences, parallel branches and convergence gates, especially when roadmap-stage cards, capability items, resizable detail popups, roadmap-item or OpenSpec Change associations, versioned notes, deep links, acceptance-gate tables or final-capability tables are needed. Also use for 可视化路线图、开发路线图、全局路线图、路线阶段流程图、能力条目卡片、计划项关联表, or turning a textual roadmap into a real node-and-edge diagram with linked detail pages.
---

# 构建交互式开发路线图

用 Archify `workflow` v2 生成真正的节点、泳道和有向连线，再按需要扩展为“图＋路线阶段详情＋计划项关联＋多页表格”的独立 HTML 站点。不要把 Markdown、段落或普通卡片排版伪装成路线图。

## 依赖与两层产物

优先使用运行环境已有的 Archify 技能与 CLI；若环境提供 `archify:archify`，同时遵守其渲染、交付和视觉检查规则。本技能补充开发路线语义、交互详情和关联页面。

- **仅路线图**：完成 Archify 校验、独立 HTML 渲染和浏览器检查后即可交付。
- **交互式路线站点**：保留 Archify 原始 HTML 为只读底图，用 `scripts/roadmap_site.py` 注入页头版本信息、图下注释、双标签详情弹层和页面导航，并生成计划项关联页与任意数量的通用表格页。

跨环境执行 `scripts/roadmap.py` 时，渲染器按以下顺序定位：`--cli`、`ARCHIFY_CLI`、PATH 中的 `archify`、`ARCHIFY_HOME/bin/archify.mjs`。找不到渲染器时停止，不生成替代性的文档式 HTML。脚本需要 Python 3.10+；Archify 需要 Node.js 18+；浏览器检查需要 Chrome，可用 `--chrome` 或 `ARCHIFY_CHROME` 指定。

## 1. 从证据建立路线语义

先读取用户提供的计划、仓库规格、活跃 Change 和真实状态，整理路线阶段交付、入口条件、出口证据、并行关系、汇合门和持续演进能力。不根据旧文档猜项目状态；事实不足时标为待决策，不虚构已完成或已立项结论。

采用与 devflow 对齐的分层；能力条目是项目自定义信息，不是额外执行层级：

```text
roadmap stage／路线阶段 Sx
  ├─ capability item／能力条目 Sx.y（项目自定义）
  └─ roadmap item／计划项 Sx.Iy
       → 可选的真实 OpenSpec Change
           → task／slice／gate task／checkpoint
```

`Sx.Iy.Wn` 如需使用，只表示规划要点，不冒充 task 或 slice。条目编号和计划项代号在创建时显式分配，保持稳定，不复用已取消编号。**不得根据能力条目自动编造计划项，也不得根据计划项自动创建正式 Change。** 路线阶段只作有序显示分组；真实启动顺序由计划项 `dependsOn` 表达，项目能力验收门由验收计划项、Checks／外部证据、Review 和 checkpoint 等组合实现。

## 2. 设计并校验图拓扑

复制 `assets/roadmap.workflow.json` 为项目自己的候选 JSON，替换标题、节点和关系。模板保留一条经诊断修复的 `via`／`labelAt` 示例；修改拓扑或文字后先删除这些硬编码几何控制并回到自动布局，仅在新诊断需要时重新添加。

- 设置唯一、从左向右的 `mainPath`，侧支从最近前置节点引出；
- 可并行分支放在同一泳道的不同列，用显式验证节点表达汇合；
- 辅助接口或治理侧支放在主干上方，专业交付分支放在下方；
- 默认控制在 4 个逻辑列、5 条泳道、12 个主要节点以内；
- 用 `semanticChecks` 固定真实起点、终点、直接依赖和必须可达关系；
- 新图使用 `schema_version: 2` 和 `meta.quality_profile: "showcase"`。

需要字段、节点类型或布局修复顺序时读取 `references/authoring.md`。

```bash
python scripts/roadmap.py validate <candidate.workflow.json> --cli <archify-cli>
python scripts/roadmap.py deliver <candidate.workflow.json> <base.html> --cli <archify-cli>
```

每次修改后重新校验。`showcase` 必须包含 9 项 artifact 检查，composition 为 `pass`，且 0 errors、0 warnings。通过后冻结候选和底图字节；`deliver` 成功后才检查新底图，失败时不得沿用旧 HTML。

## 3. 配置交互式站点

只要路线阶段弹层、计划项关联或额外表格，复制 `assets/roadmap.site.json` 为项目自己的站点 JSON，并替换全部模板示例。站点 `formatVersion` 为 `2`。必填页头字段为：

- `title`：路线题目；
- `version`：路线版本号；
- `updated`：最终修改日期，格式 `YYYY-MM-DD`。

主要配置：

- `notes`：图下注释卡标题与条目；
- `stages`：以 Archify 节点 ID 为键，维护路线阶段目标、稳定能力条目编号、类型和文本；
- `roadmapItems[].covers`：唯一手工维护的能力条目—计划项关联事实源；
- `itemsPage`：总关联表的文件名、导航、说明和空状态；
- `pages[]`：通用表格页，可表示测试阶段／项目能力验收门、最终能力或其他追踪表。

弹层计划项列表和总关联表均由 `covers` 反向生成，支持多对多。一个计划项有唯一主路线阶段 `stage`，还可包含目的、前置计划项、首验门、范围、生命周期、稳定基线分类、验收范围和可选正式 OpenSpec Change 名称。完整字段与深链接规则见 `references/site-authoring.md`。

## 4. 校验配置并生成站点

在技能目录中执行：

```bash
python scripts/roadmap_site.py validate <site.json> <base.html>
python scripts/roadmap_site.py build <base.html> <site.json> <output-dir>
```

`build` 输出 `index.html`、计划项关联页和 `pages[]` 声明的所有表格，并报告逐文件 SHA-256。生成器会拒绝未知节点、重复编号、失效能力条目或计划项引用、自依赖、依赖环、重复文件名和重复注入。拆分来源锚点以 `recordRole: splitParent` 保留，不参与执行依赖。所有配置文本按纯文本转义，不执行配置中的 HTML。

底图必须是本次通过校验的原始 Archify HTML，不要把已增强的 `index.html` 再作为底图。生成器依赖 Archify 的稳定焦点卡锚点；若上游结构改变，它会明确报错，不静默生成缺少交互的页面。

## 5. 检查真实浏览器与交互

```bash
python scripts/roadmap.py visual-check <output-dir/index.html> --cli <archify-cli> --chrome <chrome-path>
```

确认 1440×900、1600×1000、1920×1080 无横向或纵向溢出；面向大屏幕时再检查 2048×1320。自动检查不能替代视觉审查：实际读取截图，确认主干、分叉、汇合、箭头、标签、版本日期、图下注释和导航完整可见，需要时同时查看明暗主题。

交互站点还必须用真实浏览器检查：

1. 单击有配置的节点后，能力条目与计划项双标签显示正确；
2. 能力条目编号、`tab=items&item=...` 和 `tab=roadmap-items&roadmapItem=...` 深链接定位正确，空计划项状态诚实；
3. 普通详情卡的位置、宽度和高度均不越出可视区域，长能力条目与计划项列表独立滚动，目标、标签和首尾条目均可访问；
4. 右下角拖动、方向键调整有效；“展开”使用完整浏览器视口而非画布高度，“还原”恢复原尺寸，窗口缩放及底图缩放／平移后仍保持可见；
5. Stage 详情框标题明确显示“Roadmap Stage 详情”，说明区默认保留最小可读空间，长列表独立滚动。Stage 详情／入口出口关系之间的无文字水平手柄可拖动和用上下方向键调整，两侧保留可用最小高度；展开、还原、整卡缩放及窗口缩放后保持比例，计划项标签同样有效，双击或 Home 可恢复自动布局；
6. 计划项总表与 `covers` 一致，跨路线阶段和空关联没有漏项；
7. 每个表格页导航、横向滚动、明暗主题和打印布局可用。

只生成单图时可一次执行 Archify 全步骤：

```bash
python scripts/roadmap.py all <candidate.workflow.json> <base.html> --cli <archify-cli> --chrome <chrome-path>
```

## 6. 报告与交付

最终只交付用户需要的完整产物：单图交付 HTML；站点交付包含所有关联 HTML 的目录或打包文件，JSON 规格作为可维护源保留。分别报告图校验、配置校验、逐文件 SHA-256、自动浏览器状态、实际视觉审查和交互检查状态。未执行的检查明确标为 `pending`，不把脚本退出码称为视觉通过，也不把模板示例状态当成真实项目结论。
