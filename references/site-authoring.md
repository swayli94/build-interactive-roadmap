# 交互式路线站点编写参考

仅在配置路线阶段详情、计划项关联或额外表格时阅读。先按 `authoring.md` 生成通过 `showcase` 校验的 Archify 原始 HTML，再复制 `assets/roadmap.site.json`。

## 页面组成

生成器保留 Archify 工具栏、主题和图交互，并增加：

1. 页头题目、版本号和最终修改日期；
2. 原始路线图；
3. 图下注释卡及所有关联页面导航；
4. 节点焦点卡中的“能力条目／计划项”双标签；
5. 能力条目与计划项深链接、空状态、右下角拖动调整大小、方向键调整、展开／还原；普通弹层限制在可视图区，展开后使用完整浏览器视口，说明区默认保留最小可读空间，长列表独立滚动。详情框标题为“Roadmap Stage 详情”；Stage 详情／入口出口关系之间的无文字水平手柄支持拖动、上下方向键和比例保持，两侧保留可用最小高度，双击或 Home 恢复自动布局；
6. 自动生成的计划项总表，以及 `pages[]` 声明的通用表格页。

站点 JSON 的 `formatVersion` 当前固定为 `2`。`title`、`version` 和 `updated` 必填；`updated` 必须是真实的 `YYYY-MM-DD` 日期，不由脚本擅自取当前时间。

## 路线阶段与稳定能力条目

`stages` 是对象，键必须等于底图中的 `data-node-id`。可以只配置需要扩展详情的节点；未配置节点仍保留 Archify 原焦点卡。模板为所有节点提供了示例。

```json
"s1": {
  "code": "S1",
  "title": "最小公共核心",
  "goal": "本路线阶段要验证的能力边界。",
  "items": [
    { "id": "S1.1", "type": "能力", "text": "条目正文。" },
    { "id": "S1.2", "type": "完成判据", "text": "可检查的出口证据。" }
  ]
}
```

- `code` 使用 `S0`、`S4A`、`AUX` 一类稳定代号，同站唯一；
- 能力条目 `id` 以所属 `code` 开头，例如 `S1.1`，全站唯一；
- `type` 可使用能力、示范、完成判据、必要前置、明确非前置，也可按项目规范扩展；
- `goal` 可为空字符串，其余展示文本不得为空；
- 能力条目编号是永久锚点，不因显示排序、插入条目或依赖调整而重排，不复用已取消编号；
- 路线阶段只作显示分组，不代替计划项依赖，也不门控执行；
- 所有文本按纯文本处理。需要强调时使用措辞和条目类型，不在 JSON 中写 HTML。

能力条目深链接形式：

```text
index.html#focus=s1&tab=items&item=S1.1
```

## 计划项记录与唯一关联事实源

```json
{
  "id": "S2.I1",
  "name": "开放公共复用契约",
  "stage": "S2",
  "purpose": "目的与范围。",
  "covers": ["S2.1", "S4A.1"],
  "dependsOn": ["S1.I1"],
  "onDemandExternalDependsOn": [],
  "gates": ["G2", "G3A"],
  "scopeClass": "mainline",
  "lifecycle": "planned",
  "stableBaseline": "notRequired",
  "recordRole": "executable",
  "verificationMode": "core",
  "acceptanceProfile": "affected",
  "formalChange": null
}
```

字段规则：

- `id`：稳定计划项代号，例如 `S2.I1` 或 `S3.I9.a`，不等于 OpenSpec 目录名；
- `name`：计划项的固定显示名称；
- `stage`：唯一主路线阶段的 `code`，必须已经存在；
- `purpose`：目的与范围，不写未经证实的完成结论；
- `covers`：覆盖的能力条目 ID，是**唯一手工维护的条目关联事实源**；
- `dependsOn`：真实前置计划项 ID，不得包含自身、指向拆分来源锚点或形成依赖环；
- `onDemandExternalDependsOn`：按需外部能力链的前置计划项，不并入核心依赖；
- `gates`：首验项目能力验收门字符串列表；单门也可写成 `gate: "G2"`，但不能同时写 `gate` 和 `gates`；
- `scopeClass`：主线、案例、候选、按需或路线入口等项目范围分类；
- `lifecycle`：`planned／draft／deferred／done`，是路线生命周期，不是正式 Change 执行状态；deferred 必须明确写 deferred item；
- `stableBaseline`：`required／notRequired／laterVersion／aggregate`，单独声明首个稳定基线范围；
- `recordRole`：`executable` 或 `splitParent`。拆分来源锚点只汇总子项，不拥有执行依赖或正式 Change；
- `verificationMode`：核心、混合或按需外部验证方式等项目规划分类；
- `acceptanceProfile`：正式立项后拟采用的 `affected` 或 `all` 验收范围，不表示验收已通过；
- `formalChange`：可选真实 OpenSpec Change 名称或 `null`。未登记时不自动创建目录或链接。

生成器从所有 `covers` 反向计算每个节点的计划项标签和总表。主归属节点也会显示该计划项，即使 `covers` 为空。一个计划项可覆盖多个路线阶段的能力条目，一个能力条目也可由多个计划项分路线阶段覆盖；不要为了得到页面关联而从条目名称、顺序或编号自动推断计划项。

Stage 详情弹层的计划项字段表使用 9 rem 首列，字段名保持单行，值列独立换行；不要缩回无法容纳“记录角色／稳定基线”“acceptanceProfile”“正式 OpenSpec Change”的窄列。窄屏仍保留字段名宽度，通过弹层宽度和值列换行适配。

计划项深链接形式：

```text
index.html#focus=s2&tab=roadmap-items&roadmapItem=S2.I1
changes.html#item-S2.I1
```

`changes.html` 仅是兼容现有项目链接的文件名示例，不改变页面中的“计划项”语义。`Sx.Iy.Wn` 如用于规划细化，只称规划要点，不是 task、slice 或独立路线层级。

## 计划项总表

`itemsPage` 是必填对象：

| 字段 | 用途 |
| --- | --- |
| `file` | 输出文件名，例如 `changes.html` |
| `navLabel` | 主页和其他页面的导航名称 |
| `title` | 页面标题 |
| `subtitle` | 关联视图副标题 |
| `note` | 关联规则和维护边界 |
| `emptyTitle` | 无计划项时的标题 |
| `emptyText` | 无计划项时的诚实说明 |
| `footer` | 页脚，可为空字符串 |

总表由 `roadmapItems[]` 自动生成，不另写一份关联行，避免双事实源漂移。空数组会生成明确空状态，不会被解释为无需规划或已经立项。

## 通用表格页

`pages[]` 可包含任意数量的页面。测试阶段／项目能力验收门、最终能力列表只是常见用途，不为每种表单独写生成脚本。

```json
{
  "file": "gates.html",
  "navLabel": "测试阶段与能力验收门",
  "title": "测试阶段／项目能力验收门列表",
  "subtitle": "路线阶段出口与汇合验证索引",
  "note": "表格解释与使用边界。",
  "columns": ["能力验收门", "验证范围", "必要前置", "出口证据"],
  "rows": [
    ["G1", "公共核心首验", "G0", "最小案例和单元验证记录"]
  ],
  "footer": "不替代详细验收判据。"
}
```

每行必须与 `columns` 数量一致，单元格使用字符串，可为空字符串。`rows` 可为空数组，此时显示通用空状态。表格页共享响应式、深浅色和打印样式；宽表在窄屏横向滚动，不缩小正文字体伪装适配。

所有页面文件名使用小写 ASCII 字母、数字、点、下划线或连字符，以 `.html` 结尾，不含目录。`index.html` 保留给主页面；计划项页和通用页文件名不得重复，重复检测不区分大小写。

## 校验、重建与兼容性

```bash
python scripts/roadmap_site.py validate site.json
python scripts/roadmap_site.py validate site.json base.html
python scripts/roadmap_site.py build base.html site.json output-dir
```

第一种只检查配置内部一致性；第二种同时检查路线阶段键是否存在于底图；`build` 执行完整检查并输出逐文件 SHA-256。

始终保留未增强的 Archify `base.html`。修改配置后用同一底图重建输出目录；不要把已生成的 `index.html` 当作下一次底图。生成器发现已有增强标记、缺少 Archify 焦点卡锚点或锚点数量异常时会停止，此时应核对此技能与当前 Archify 版本，而不是绕过校验。

生成后除 Archify 自动检查外，还要在真实浏览器中逐项点击节点、标签、能力条目和计划项深链接，实际拖动／展开弹层并打开所有表格页。配置校验通过不等于视觉或交互审查通过。
