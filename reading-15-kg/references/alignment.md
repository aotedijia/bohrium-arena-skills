# 跨篇对齐：什么可以合并，什么必须分开

对齐不是相似度排序，而是一个带书面依据的决定。`alignment.json` 里每条合并记录都写着依据与证据段落，每条阻断记录都写着原因；没有依据的对一律留在 `review`，不合并。

## 四种合并依据

| 依据 | 触发条件 | 正例 | 反例（不得合并） |
|---|---|---|---|
| `name_variant` | 归一后完全相同：大小写、连字符、空格、复数 | `MethyLight` / `methylight`、`sensitivity` / `sensitivity` | `controls` / `healthy controls`（不是一个组） |
| `abbrev_defined` | 某篇正文写过"全称 (缩写)"或"缩写 (全称)" | `rotating disk electrode (RDE)` 与另一篇的 `RDE` | `PCR`（泛指）与 `digital PCR`（具体方法） |
| `explicit_same_as` | 正文明确写 also known as / formerly / renamed | `… (formerly called X)` | 仅因拼写相近 |
| `external_id` | 共享 accession / DOI / 注册号 / URL | 两篇都引用 `GSE 19711` | 两篇都写 "public dataset" |

归一规则（`src/util.py: key()`）：NFKC、小写、连字符与斜杠折成空格、去标点、压缩空白、去掉词尾复数 `s`（`ss` 除外）。因此 `Methylation-Specific PCR` 与 `methylation specific PCR` 是同一个键。

## 六种阻断

| 原因 | 触发 | 处置 |
|---|---|---|
| `type_mismatch` | 同形而类型不同 | 保留两个节点，记冲突 |
| `subtype_mismatch` | 同类型不同子类 | 保留两个节点 |
| `acronym_collision` | 同一缩写在两篇里展开不同 | 保留，记下两种展开 |
| `attribute_conflict` | 同名声明的规模/数值/物种互斥 | 保留 |
| `source_scoped` | 情境层类型（STUDY/DATASET/VALUE）同名 | **一律不合并**，即使字面完全一致 |
| — | 仅字面相似（Jaccard ≥ 0.6）且无依据 | 进 `review`，默认不合并 |

`source_scoped` 是这套设计的关键。两篇都写 `controls`、都报 `71%`，在字面上完全一致，但它们指的是不同队列、不同切点、不同检测平台。合并会造出一个两边都不成立的"共同结论"，而且合并之后无法从图上恢复。

## 情境层隔离

| 节点 | 编号是否含 source_id | 跨篇合并 |
|---|---|---|
| STUDY / DATASET / VALUE | 是 | 否 |
| METHOD / MATERIAL / TASK / METRIC / FINDING / PERSON | 否 | 有依据时合并 |

因此"两篇都用了 MethyLight"表现为一个 METHOD 节点、两条不同 `source_id` 的边；"两篇的队列"永远是两个 DATASET 节点。查询 `cross_paper` 只并列展示，不判定互相印证。

## 编号稳定性

- 概念层节点编号 = `sha1(type|subtype|归一表述)`，首次出现时登记到 `registry.json`；
- 情境层节点编号 = `sha1(type|subtype|最小归一表述|source_id)`，不查 registry，避免新论文"继承"旧论文的队列节点；
- 合并只改 `sources` 与 `mentions`，不改 `node_id`；
- `checks.id_stability` 报告上一次构建的节点有多少被保留。`preserved_ratio < 1` 说明有节点被重命名或删除，应视为缺陷。

## 何时该人工复核

- `review` 非空：说明有字面相近但没有依据的对，需要读原文决定；
- `acronym_collision` 非空：说明同一缩写有两义，检查抽取时是否把两义混用；
- 某概念节点 `sources` 只有一篇但另一篇显然也在用：多半是另一篇的表述没被抽到，回 `entities_*.jsonl` 补。

不要为了提高"合并率"而放宽依据。合并率不是指标，错误合并的代价远高于重复节点。
