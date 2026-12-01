# 字段字典

`notes.json` 顶层键：`title`、`source`、`card`、`sections`、`knowledge`、`notes`、`stats`。

## 1. 论文卡片 `card`

五个字段，每个字段的值是**笔记对象数组**（0–3 条）。空数组表示原文未见明确报告，不是遗漏。

| 字段 | 中文 | 记录什么 | 典型线索 | 章节先验 |
|---|---|---|---|---|
| `research_question` | 研究问题 | 论文要解决什么、提出什么任务或目标 | in this work / our goal / we introduce / we propose / 本文 / 研究问题 | 摘要 1.0，引言 0.8 |
| `data` | 数据 | 用了什么数据、规模、来源、标注方式 | dataset / data engine / we collect / annotat / billion / 数据集 | 数据节 1.2，摘要 0.9，方法 0.9 |
| `method` | 方法 | 模型或流程的构成、训练方式、关键设计 | architecture / encoder / decoder / we train / components / 训练 | 方法节 1.2，摘要 0.5 |
| `findings` | 主要发现 | 可核查的结果陈述，优先带数值 | results show / we find / outperform / achiev / 表明 | 摘要 1.4，实验节 1.0，结论 0.9 |
| `limitations` | 局限 | 方法或数据的适用边界、失效条件、作者自述不足 | limitation / not designed / future work / cannot / 局限 | 局限节 2.5，讨论 1.0 |

选择规则：先按章节角色给先验分，再叠加命中的线索权重；含数值 +0.6，长于 320 字符 −1.5，短于 45 字符 −1.0；命中负向线索扣分（如"局限"字段里出现 outperform、previous methods）。同一条句子不会同时进入两个字段。

## 2. 章节笔记 `sections[]`

```json
{
  "section": "7. Zero-Shot Transfer Experiments / 7.1. Zero-Shot Single Point Valid Mask Evaluation",
  "level": 2,
  "page": 19,
  "purpose": { "text": "...", "page": 19, "block_id": 301, "bbox": [...] },
  "key_points": [ { "text": "...", "page": 19, "block_id": 302, "bbox": [...] } ],
  "numbers": ["0.1M", "11M"],
  "blocks": 14
}
```

| 键 | 含义 |
|---|---|
| `section` | 章节路径，父子用 ` / ` 连接；与论文标题层级一一对应 |
| `level` | 标题层级，1 为一级章节 |
| `page` | 章节起始页 |
| `purpose` | 该节首句（跳过图题、表题），视为本节目的 |
| `key_points` | 其后按线索与信息量选出的至多 3 条要点，按原文顺序排列 |
| `numbers` | 本节出现的数值记号，最多 8 个，用于快速比对 |
| `blocks` | 归属本节的正文块数；为 0 表示该节只剩标题 |

## 3. 笔记对象

`sections[].purpose`、`sections[].key_points[]`、`card.*[]`、`knowledge[]` 与顶层 `notes[]` 用同一结构。

| 键 | 类型 | 含义 |
|---|---|---|
| `kind` | str | `purpose` / `key_point` / `research_question` / `data` / `method` / `finding` / `limitation` / `definition` / `abbreviation` |
| `text` | str | 展示文本，初始与 `quote` 相同；改写后可与 `quote` 不同 |
| `quote` | str | 原文句子，核验依据 |
| `block_id` | int | 对应 `parsed.json` 的块 id；空表示该条未锚定 |
| `page` | int | 页码，从 1 起 |
| `section` | str | 章节路径；卡片条目固定为 `card` |
| `bbox` | [x0,y0,x1,y1] | 块坐标，单位为 PDF point |

## 4. 知识点 `knowledge[]`

| `kind` | 来源模式 | 例子 |
|---|---|---|
| `definition` | `X is a/an/the …`（含中文"X 是指…"） | `A foundation model is a model trained on broad data …` |
| `abbreviation` | `全称 (缩写)`，缩写 2–6 个大写字母 | `Segment Anything Model (SAM)` |

知识点按出现顺序排列，同一缩写只保留首次出现。定义句长度上限 300 字符，避免把整段当定义。

## 5. 不确定性 `uncertainties.json`

| `kind` | 含义 | 处置 |
|---|---|---|
| `scanned_page` | 该页无文字层，未纳入笔记 | 人工 OCR 后补录 |
| `field_empty` | 卡片某字段无候选句 | 人工阅读确认原文是否报告该项 |
| `section_no_keypoint` | 章节只抽到目的句 | 人工补读该章节 |
| `missing_anchor` | 笔记缺少 `block_id` | 人工定位 |
| `quote_mismatch` | 引文或数值与原文不一致 | 按 `notes_check` 明细复核 |
| `coverage` | 全文覆盖率低于 95% | 核对 `parsed.json` 是否有漏段 |

`uncertainties.json` 与 `result.json.limits` 互补：前者逐条给对象，后者给一句话摘要。两者都不能为空——至少会记录"章节要点为抽取式，未做改写"这一条方法限制。

## 6. `result.json`

| 键 | 含义 |
|---|---|
| `case_id` | 取自 `case.json`；缺失时用文件名 |
| `status` | `success` / `partial` / `failed` |
| `title` | 识别出的论文标题 |
| `pages` | 页数 |
| `stats` | 笔记数、章节数、带锚点数、页数 |
| `checks` | `anchors_ok`、`notes`、`checked`、`parse_coverage` |
| `limits` | 本轮限制摘要（人类可读） |
| `artifacts` | 产物文件清单 |
| `<contract 字段>` | 按 `output_contract` 键名装配的实际值 |
| `contract_fields_unmapped` | 无法映射的键名，诚实列出而不填占位值 |
