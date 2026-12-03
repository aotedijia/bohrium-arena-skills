---
name: literature-knowledge-graph
description: 把两篇（或多篇）论文的正文转成带证据的知识图谱：抽取实体与关系、跨篇对齐别名、每个节点与每条边绑定论文 source_id、段落 ID 与原文短引，并提供可直接执行的查询与 TriG 导出。当任务要求"从论文构建知识图谱/实体关系抽取/跨篇实体对齐/证据绑定/图谱查询/增量加入新论文"时使用；不适用于只做摘要、只做翻译，或需要推断原文未陈述关系的场景。
---

# 文献知识图谱：抽得准、连得对、对得齐、回得去

把一个文献包（通常是两篇）转成一张图：节点是论文里真实出现的科研对象，边是有原文依据的关系，每个节点和每条边都能回到 `source_id` + 段落 ID + 原文短引。图建好后立刻用真实查询验证它能不能回答问题，而不是只交付一份 JSON。

分工是刻意的：**语义判断交给模型**（什么算实体、哪句支持哪条关系、两个表述是不是同一对象），**机械判断交给脚本**（引文是否真在原文里、类型与方向是否合规、哪些可以合并、编号是否稳定）。模型容易在"看起来对"的地方糊弄，脚本一查就露；反过来，脚本判不准同义与转述。

## 核心设计：两层，只有一层可跨篇合并

| 层 | 节点类型 | 跨篇合并 | 理由 |
|---|---|---|---|
| 概念层 | METHOD、MATERIAL、TASK、METRIC、FINDING、PERSON | 允许，但须有合并依据 | 两篇都叫 "MethyLight" 的方法概念是同一个 |
| 情境层 | STUDY、DATASET、VALUE | **永不合并** | 两篇都写 "controls" 或都报 "71%"，指的仍是不同队列、不同切点 |

每条边带 `source_id`，边本身从不跨篇合并。因此"两篇都用了 X"在图上表现为同一个概念节点挂两条不同来源的边，而不是把两篇的结论合成一条。查询默认按来源分列输出，`cross_paper` 查询只并列展示，不判定互相印证。

## 何时使用

- 要把一批论文变成可查询的节点/边，而不是一段综述；
- 需要每个节点、每条边回到具体段落与原文短引；
- 需要处理跨篇别名（缩写、全称、大小写、单复数）同时又不能错误合并（同名不同物、同名不同队列）；
- 需要交付可执行的查询结果，以及"哪些关系证据不足"的清单；
- 需要在新论文加入时保留既有节点编号。

不适合：单篇摘要、翻译、纯图表信息（图内数值无文本证据，不得抽取为 VALUE）。

## 工作流（四步）

```bash
SKILL=/skills/weekly-skill          # Skill 安装目录；本地运行时换成实际路径

# 1. 索引：读 case.json 与材料，识别输入形态，产出段落索引与抽取工作表
python "$SKILL/src/cli.py" prepare --case /input/case.json --input /input \
    --work /app/work --out /app/output

# 2. 抽取：按 work/10_extract_S1.md、10_extract_S2.md 的规则，
#    把实体写入 work/entities_S*.jsonl，关系写入 work/relations_S*.jsonl

# 3. 校验：逐行核对引文、类型、方向；不合格的行连同原因写进 extraction.json
python "$SKILL/src/cli.py" apply --work /app/work --out /app/output

# 4. 建图 + 对齐 + 查询 + 导出
python "$SKILL/src/cli.py" finish --case /input/case.json --out /app/output
```

`prepare` 会打印 `sources=2 paragraphs=N`；`apply` 会打印接受/拒绝计数与拒绝原因分布；`finish` 会打印 `nodes / edges / queries / status`。若 `apply` 之后拒绝数偏高（例如 `quote_not_found`、`endpoint_not_in_quote` 多），修正工作表里被点名的行再跑一次 `apply`，不必重跑 `prepare`。

**增量加入新论文**：把新论文的材料放进输入目录，重跑 `prepare` 与 `apply`，再 `finish`。节点编号登记在 `registry.json`，既有编号保持不变；`checks.id_stability` 会报告上一次构建的节点有多少被保留。若新论文提供了别名依据、使两个既有节点合并，被并入的编号记在 `alignment.json.node_collapses`（保留者不变），`tools/compare_ids.py` 可对比两次构建核实。

## 输入

| 文件 | 用途 | 缺失时 |
|---|---|---|
| `/input/case.json` | `case_id`、根 DOI/题名/作者、`output_contract` | 用目录名代替 `case_id`，并在 `notes` 记录 |
| `material.json` | 两篇正文段落的汇总索引，通常带段落 ID | 退回到 per-paper 文件或 JATS XML |
| `primary-material.json` / `secondary-material.json` | 单篇原文 | 可与 `material.json` 互为补充 |
| `corpus-manifest.json` | DOI、作者、来源哈希、许可证 | 元数据留空并列入 `missing` |
| `*-publisher.xml` | 出版方 JATS，提供段落 ID 与章节路径 | 段落 ID 按 `S1-<section>-<n>` 派生，并在 `id_source` 标注 |

读取是形态自适应的：顶层可以是数组，也可以是 `papers` / `documents` / `sources` / `materials` 之一；段落可以是字符串、对象或按 ID 键控的字典；章节可以嵌套。识别过程写入 `corpus.json.notes`，不要假设某一种固定形态。

**根 DOI/题名/作者只属于第一篇**。脚本按 DOI 匹配绑定，匹配不上就不套用；第二篇的元数据只能来自它自己的文件或 manifest。

## 输出

| 文件 | 内容 |
|---|---|
| `graph.json` | 节点、边、来源、统计、对齐记录；`schema.invariants` 写明三条不变量 |
| `graph.trig` | 按来源分图的 TriG；每条边另有 `bohr:Statement` 复述节点，带 `sourceId`/`paragraphId`/`quote` |
| `queries.json` / `queries.md` | 实际执行的查询、结果行、支撑引文、无法确定项 |
| `alignment.json` | 合并决定（依据 + 证据）、阻断冲突、待复核对 |
| `nodes.csv` / `edges.csv` | 人工通读视图；`edges.csv` 即证据表，含 `evidence_kind`：`quote`（抽取所得，带原文引句）或 `structural`（段落归属推导，无引句） |
| `evidence_index.md` | 逐边证据索引：来源、段落、页、强度、证据类型与原文引句（≤120 字） |
| `merge_log.md` | 已合并（依据 + 来源）、阻断的冲突、待人工复核 |
| `coverage.md` | 实体类型、关系类型、查询有无答案、各来源段落引用比例 |
| `direction_check.md` | 关系方向核验：每条带引句的边比对主语/宾语在引句中的出现顺序（含别名匹配与"主语为论文本身"情形） |
| `review_bundle.json` | 上述三份的计数（含 quote/structural/missing 三类边数） |
| `corpus.json` | 输入识别记录、来源元数据、段落全量（供复查） |
| `extraction.json` | 抽取行、逐行校验结果、拒绝原因 |
| `checks.json` | 引文校验、类型/方向校验、每篇边数、ID 稳定性、TriG 与 rdflib 解析 |
| `result.json` | 按 `output_contract` 装配；含 `status`、`stats`、`checks`、`limits` |

## 抽取口径

写 `entities_S1.jsonl` 时，每行一个对象：

```json
{"source_id": "S1", "paragraph_id": "sec6-p1", "type": "METHOD", "subtype": "assay",
 "surface": "MethyLight", "quote": "Genomic DNA was analysed by the MethyLight technique after bisulfite conversion", "strength": "direct"}
```

- `quote` 必须是该段原文的子串（去空白后比对，大小写与全半角不敏感），**不可改写、不可拼接、不可翻译**；
- `surface` 必须是 `quote` 的子串，写法与原文一致；
- `type` / `subtype` 取自 `src/schema.py` 的封闭词表，不在表内直接拒绝；
- `strength` 三档：`direct`（本文陈述）、`reported`（转述他人，引文含 `[n]` 或 "was reported"）、`hedged`（含 may/可能/提示）。转述与推测不得升格为本文结论；
- `VALUE` 必须额外给 `value`（原文数字，含 `%` 或小数）、`metric`、`condition`，且 `value` 须在 `quote` 中出现。

关系每行：

```json
{"source_id": "S1", "paragraph_id": "sec13-p1", "type": "reports_value",
 "subject_surface": "study", "subject_type": "STUDY",
 "object_surface": "71%", "object_type": "VALUE",
 "quote": "sensitivity and specificity for the detection of advanced precancerous colorectal lesions was 71% and 95%",
 "qualifiers": {"metric": "sensitivity", "condition": "SEPT9 + ALX4 panel, advanced lesions"}}
```

- 主语写 `study` 时指向该篇自动创建的 STUDY 节点，写 `paper` 指向 PAPER 节点，不必自造实体；
- 引文必须同时覆盖两个端点（占位符 `study`/`paper` 除外）；
- 方向不可颠倒，见 `references/schema.md`；
- 证据不足就不写。空着比编一条强：`q_relations` 会把"实体已抽到但没有关系"如实报出来。

**每段抽多少**：3–6 个实体、0–3 条关系即可。整段只抽 1 个实体通常是漏，整段抽 10 个通常是拿常识补全。表格标题、图注、伦理声明、参考文献段落不抽。

## 对齐口径

合并只认四种依据（`references/alignment.md` 有正反例）：

1. `name_variant`：归一后完全相同（大小写、连字符、空格、复数）；
2. `abbrev_defined`：正文出现"全称 (缩写)"或"缩写 (全称)"，另一表述与之对应；
3. `explicit_same_as`：正文明确写 also known as / formerly / renamed；
4. `external_id`：共享 accession、DOI、注册号。

阻断合并的情形写进 `alignment.json.conflicts`，不合并：同形不同类（`type_mismatch`）、同类不同子类、同一缩写两种展开（`acronym_collision`）、属性互斥、以及**情境层类型的同名**（`source_scoped`）。字面相似但没有依据的对，进 `review` 待复核，默认不合并。

不要为了"图更干净"强行合并。两个节点重复，读者能看出来；错误合并会制造一个不存在的结论，且无法从图上恢复。

## 查询

`finish` 自动执行 7 个查询，参数从图中选取（不写死答案）：

| 编号 | 类型 | 回答 |
|---|---|---|
| Q1 | `concept_evidence` | 某概念的全部出现位置、别名、合并依据 |
| Q2 | `relations_of` | 某节点的出入边、方向、每条边的引文 |
| Q3/Q4 | `cross_paper` | 两篇共用的方法/材料，各自的研究与数据集（并列，不合并） |
| Q5 | `values` | 全部数值，按来源分列；同值不同源单独提示 |
| Q6 | `alignment` | 合并了什么、阻断了什么、依据是什么 |
| Q7 | `coverage` | 段落覆盖率、类型分布、缺失 |

新增查询在 `src/query.py` 里加一个 `q_*` 函数并注册到 `run_all`，查询必须是图上的真实遍历，不能预先写好答案。查询结果里 `limits` 必须写"无法确定"的部分。

## 核验口径

`checks.json` 记录：引文是否全部命中原文（`quotes_ok`）、类型与方向是否全部合规（`signatures_ok`）、每篇边数（为 0 说明该篇没建起来）、ID 是否保持（`id_stability`，含 `absorbed` 与 `lost`）、TriG 括号是否平衡、装了 `rdflib` 时再做一次真实解析并报告三元组与图数。

`status` 取值：`success` 需要上述全通过且每篇至少一条边；`partial` 表示图可用但有未覆盖段落或未决合并；`failed` 表示没有可用段落或一条边都建不起来。

## 失败与降级

| 情况 | 行为 |
|---|---|
| 输入目录为空 / 无正文段落 | `status: failed`，退出码 2，`limits` 写明 |
| 只有一篇可读 | 单篇建图，`limits` 写明另一篇缺失，`cross_paper` 查询报"未发现跨篇概念" |
| 段落无 ID | 按 `S1-<section>-<n>` 派生，`id_source: derived`，不冒称出版方 ID |
| 某行引文不在原文 | 拒绝该行并记 `quote_not_found`，其余照常建图 |
| 两端点不在同一引文 | 拒绝并提示"把引文扩到覆盖两端" |
| 同名但类型/情境不同 | 阻断合并，写 `alignment.json.conflicts` |
| XML 与 JSON 段落对不上 | 保留派生 ID，并在 `notes` 说明未匹配 |
| 未装 rdflib | 仅结构自检，`checks.rdf.parsed = null`，`limits` 写明 |

## 依赖

Python 3.10+，只用标准库（`json`、`xml.etree`、`csv`、`hashlib`）。可选 `rdflib`：装了就对 `graph.trig` 做一次真实 RDF 解析。没有 PDF 依赖，也不做 OCR。

## 资源与预算

两篇论文、每篇 30 段左右的规模下：`prepare` 一次，抽取按每篇 8–10 段一批，约 6–10 次模型调用，`apply` 与 `finish` 各一次。`--max-paragraphs` 控制每篇参与实体抽取的段落数（默认 30），`--max-relations` 控制关系抽取段数（默认 12），段落按"方法/结果 + 含数值"打分选取，不是简单取前 N 段。

## 示例

`examples/` 是**合成示例**（文件内标注，非真实论文结果）：两份三段的假论文、对应的 `entities_*.jsonl` / `relations_*.jsonl`、以及跑完后 `result.json` 与 `queries.md` 的形态。真实语料上的运行记录见仓库根目录的 `README.md`。
