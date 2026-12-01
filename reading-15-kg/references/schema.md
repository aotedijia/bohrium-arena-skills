# 实体与关系词表

词表在 `src/schema.py` 中封闭定义。不在表内的类型或关系在 `apply` 阶段直接拒绝（`bad_type` / `bad_signature`），不会以自由标签的形式进入图谱。

## 节点类型

| 类型 | 子类型 | 判据 | 例 |
|---|---|---|---|
| `PAPER` | — | 每篇自动一个，读取 DOI/题名/作者/许可证 | — |
| `STUDY` | — | 每篇自动一个，代表该文的数据与实验情境 | — |
| `PERSON` | — | manifest 中的作者；正文中被具名引用的研究者 | — |
| `MATERIAL` | `specimen` / `analyte` / `marker` / `reagent` / `organism` / `material` | 样本、分析物、标志物、试剂、物种、一般材料 | plasma、cfDNA、SEPT9、KOH、Fe-N-C catalyst |
| `METHOD` | `assay` / `sequencing` / `statistics` / `software` / `protocol` | 实验或计算流程、算法、软件、统计方法 | MethyLight、Digital PCR、pROC、bisulfite conversion |
| `TASK` | `detection` / `diagnosis` / `prediction` / `screening` / `classification` | 论文声称解决的问题 | detection of colorectal precancerous lesions |
| `DATASET` | `cohort` / `public_dataset` / `benchmark` | 队列、公开数据集、基准 | validation cohort、GSE 19711、TCGA |
| `METRIC` | `performance` / `error` / `agreement` / `count` | 指标 | sensitivity、specificity、AUC、p-value |
| `VALUE` | `number` / `range` | 具体数值，必须带 `value`、`metric`、`condition` | 71%、0.82 V |
| `FINDING` | `claim` / `conclusion` / `limitation` | 作者的结论、判断、局限 | "combining the two markers … did not increase sensitivity" |

**子类型参与身份**：同名不同子类（`marker` 与 `specimen`）不合并，并记 `subtype_mismatch`。

**同一实体不要拆成两个类型**。"SEPT9 是一个基因标志物"就固定在 `MATERIAL/marker`，不要在某段写成 `METHOD`。类型漂移会让对齐层判定为冲突，反而降低图谱质量。

## 关系与方向

| 关系 | 主语 → 宾语 | 含义 | 易错点 |
|---|---|---|---|
| `uses_method` | STUDY/METHOD → METHOD | 在本文情境中使用某方法 | 不是"两篇都提到" |
| `evaluates_on` | STUDY/METHOD → DATASET | 在某队列/数据集上评估 | 数据集按论文隔离 |
| `measures` | STUDY → METRIC | 报告了某指标 | 指标存在 ≠ 有数值 |
| `reports_value` | STUDY → VALUE | 报告了具体数值 | 必填 `qualifiers.metric` |
| `outperforms` | METHOD/STUDY/MATERIAL → 同左 | 前者优于后者 | 方向不可反；标志物间比较按 MATERIAL |
| `comparable_to` | METHOD/STUDY → METHOD/STUDY | 报告为相当/无显著差异 | 不等于"相同" |
| `addresses_task` | METHOD/STUDY/MATERIAL → TASK | 用于解决某任务 | 手段 → 任务 |
| `analyzes_material` | STUDY/METHOD → MATERIAL | 检测/分析某样本或分析物 | |
| `variant_of` | METHOD/MATERIAL → METHOD/MATERIAL | 前者是后者的变体 | 如 nested MSP 之于 MSP |
| `part_of` | 多类型 → 多类型 | 组成/归属 | STUDY → PAPER 为结构性边 |
| `supports` | STUDY/FINDING → FINDING | 为该结论提供支持 | 不是"证明" |
| `contradicts` | FINDING/STUDY → FINDING | 与该结论冲突 | 跨篇冲突只能用这条，不能合并 |
| `authored_by` | PAPER → PERSON | 作者 | 由 manifest 生成 |

## 占位符

主语写 `study`（也接受 `this study`、`本研究`）指向该篇自动创建的 STUDY 节点，写 `paper` 指向 PAPER 节点。占位符不受"必须出现在引文中"的约束，但必须在行内给出 `subject_type` / `object_type`，否则拒绝为 `unknown_endpoint_type`。

这样设计是为了让关系行只关心"哪句话支持这条边"，不必为"本研究"再补一个实体行。

## VALUE 的写法

```json
{"type": "VALUE", "subtype": "number", "surface": "71%",
 "value": "71%", "metric": "sensitivity", "condition": "SEPT9 + ALX4 面板, 进展期癌前病变, plasma",
 "quote": "sensitivity and specificity for the detection of advanced precancerous colorectal lesions was 71% and 95%"}
```

- `value` 必须原样出现在 `quote` 里（`71%`、`0.82 V`、`83.3%`），不要换算单位、不要补全有效数字；
- `metric` 写指标名，`condition` 写清标志物/队列/切点/介质；这两项是后续"为什么不许跨篇汇总"的依据；
- 区间（`45–50%`）用 `subtype: range`，`value` 写整段区间字符串。

## 强度

| 值 | 含义 | 处理 |
|---|---|---|
| `direct` | 本文正文直接陈述 | 可作为图谱事实 |
| `reported` | 转述他人工作（引文含 `[n]`、"was reported"） | 保留，但查询会标出来源是转述 |
| `hedged` | 含 may / 可能 / 提示 / 相关 | 保留，不得当作已确立结论 |

同一句话里"作者自己的结果"与"引用别人的结果"要分开抽：前者 `direct`，后者 `reported`。混在一起会把别人的数字算成本文发现。
