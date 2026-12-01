# 体裁与语域

同一段话放进摘要、方法、基金申请或审稿回复，要求完全不同。`prepare` 从 `genre` 字段或 `task.md` 关键词识别体裁，下表是要在润色时落到实处的差别。

## 摘要

| 项目 | 要求 |
|---|---|
| 人称 | 多用 `we`，可省略主语；不用 `the author` |
| 时态 | 背景现在时，方法与结果过去时，结论现在时 |
| 强度 | 结论句必须带限定（`may`、`suggests`、`in this cohort`），避免 `proves` |
| 长度 | 单词 200–300，句子 ≤ 30 词 |
| 禁忌 | `novel`、`breakthrough`、`for the first time`（无证据时）、`it is well known that` |

## 引言

- 漏斗结构：领域现状 → 未解决问题 → 本研究做了什么。润色不改变这个顺序，只修句法与衔接。
- 文献评述用现在完成时（`Several studies have shown`），本文工作用过去时或现在时。
- 避免连续三句以 `Moreover`/`Furthermore` 开头；`diagnose` 的 `connective_overuse` 会提示。
- 不得把"相关"改写成"导致"：`associated with` → `leads to` 属于强度提升，必须声明或回退。

## 方法

- 被动语态可接受，但同一段内不要与主动混用造成主语漂移。
- 试剂、仪器、软件、版本号、参数、单位一律不动；`37 °C`、`1,500 × g`、`pH 7.4` 均为受保护片段。
- 时态统一为过去时（描述已完成的实验），普遍原理用现在时。
- `we determined the IC50` 中的 `determine` 是操作而非结论，不按强断言处理。

## 结果

- 先陈述发现，再给数值；数值与统计量不得改写。
- 图表指向必须与编号一致：`Fig. 1` 改成 `Figure 1` 可以（同一指向），改成 `Fig. 2` 会被核验拦下。
- 避免 `significant` 在无统计检验时使用；`diagnose` 的 `absolute` 与 `overclaim_verb` 会提示。

## 讨论

- 推断必须带限定：`These findings suggest …`，不用 `These findings prove …`。
- 与他人结果比较时用 `consistent with` / `in contrast to`，不用 `contradicts` 这类绝对表述，除非原文如此。
- 局限性段落不得弱化到消失：删除 `limitation` 相关句子属于内容删减，应在 `reason` 中说明并标 `needs_human`。

## 基金申请书

- 未来工作用将来时（`we will`），预期成果用 `is expected to` / `has the potential to`。
- 避免口语化承诺（`huge impact`、`world-leading`），改为可核查的指标。
- 中文申请书的"将"字句不要一律改成"拟"；保持原文的计划强度。

## 审稿回复

- 对审稿人用过去时陈述已完成的修改（`We have added …`），对科学问题用现在时。
- 不同意时用 `We respectfully disagree because …`，不用 `The reviewer is wrong`。
- 引用审稿意见原文时保持原样，包括其措辞强度。

## 学位论文

- 章节间术语必须完全一致（同一概念在引言与方法中同一写法）。
- 中文章节注意"的/地/得"、全角标点、数字与单位间空格。
- 避免"本文认为"与"笔者认为"混用；统一为"本文"。

## 覆盖信

- 一句话说明投稿价值，不重复摘要；不使用宣传语。
- 必须包含：期刊名、稿件类型、未一稿多投声明、通讯作者信息（若案例提供）。

## 通用红线

以下改动在任何体裁下都属于越界，会被核验拦下或需要作者确认：

1. 改数值、单位、样本量、统计量。
2. 改引用编号、图表编号、章节指向。
3. 改公式、变量名、基因/试剂/数据集标识。
4. 未声明地改变结论强度。
5. 删除局限性、伦理声明、利益冲突声明。
6. 增加原文没有的事实、数据或文献。
