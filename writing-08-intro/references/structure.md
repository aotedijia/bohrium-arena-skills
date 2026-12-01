# intro.json 结构与规范化

`src/schema.py` 把输入结构规范成渲染与校验共用的形态，并记录**结构性错误**（blocking）与
**提醒**（warning）。渲染阶段不会替作者补内容：缺字段就在这里报出来。

## 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `language` | 否 | `zh` / `en`；缺省用案例语言 |
| `title` | 否 | 论文题名，仅记录 |
| `background[]` | 是（≥1） | `text`、`refs[]`、`kind`（`evidence`/`author`） |
| `groups[]` | 是（≥2） | `dimension`、`name`、`comparison`、`works[]` |
| `groups[].works[]` | 是（≥1） | `ref`、`problem`、`method`、`data`、`finding`、`limitation`、`text` |
| `gap` | 是 | `text`、`from[]`、`type` |
| `contributions[]` | 是（≥1） | `text`、`evidence[]`、`refs[]` |

`gap.type` 取值：`common_limitation`（共同局限）、`conflict`（结论冲突）、`unexplored`（未探索）、
`scale`（规模/数据缺口）。未知值按 `common_limitation` 处理并提醒。

## 别名

结构里常见的同义写法会被接受：`related_work`/`related`/`works` → `groups`；`contribution`/`contrib` →
`contributions`；`research_gap`/`gap_text` → `gap`；`work`/`item` → `works[]` 元素。
单个字符串条目会被提升成 `{"text": ...}`。

## 引用解析

`refs`、`gap.from`、`works[].ref` 里的 id 会与文献库比对（大小写不敏感，别名表见 `schema.ref_index`：
记录 `id`、`cite_keys`、首次作者姓+年份）。不存在的 id 记 blocking，路径写进 `error.path`，
例如 `background[1].refs`。

## 结构错误（blocking）

| 情形 | `path` 示例 |
|---|---|
| 条目不是对象/字符串 | `background[0]` |
| 背景条目为空或过短 | `background[0].text` |
| 引用 id 不存在 | `background[0].refs` / `groups[1].works[0].ref` / `gap.from` |
| 分组缺比较维度或名称 | `groups[0].dimension` / `groups[0].name` |
| 分组内没有工作条目 | `groups[0].works` |
| 工作条目缺 problem/method/data/finding | `groups[0].works[0].method` |
| 工作条目没有引用来源 | `groups[0].works[0].ref` |
| 没有研究空白段落 | `gap.text` |
| 空白没有指明依据 | `gap.from` |
| 贡献条目为空或没有证据 | `contributions[0].text` / `contributions[0].evidence` |
| 没有背景 / 少于两组 / 没有贡献 | `background` / `groups` / `contributions` |

## 结构提醒（warning）

| 情形 | 说明 |
|---|---|
| `groups[].works[].limitation` 为空 | 空白推导会缺依据，仍可渲染 |
| `gap.type` 未知 | 按 `common_limitation` 处理 |

## 证据锚点

`schema.parse_evidence` 把 `fig:2`、`tab:1`、`sec:3.2`、`eq:1` 拆成类型与编号；
`evidence_present` 在材料里按语言找对应写法：

- 图：`Fig. 2` / `Figure 2` / `图 2` / `图2`
- 表：`Table 1` / `表 1`
- 章节：`Section 3.2` / `3.2 节` / `§3.2`
- 公式：`Eq. 1` / `公式 1` / `(1)`

找不到即 blocking（`contributions_evidence`）。锚点写错比写空更危险：读者按 `fig:9` 翻不到东西，
整段贡献的可信度都会受损。
