# 查询结果（实际执行）

语料：S1 = 10.0000/example.s1；S2 = 10.0000/example.s2

## Q1 “RDE”在图谱中的全部出现位置与原文依据是什么？

- 类型：`concept_evidence`
- 参数：`{'node_id': 'n-a067715059', 'type': 'METHOD', 'subtype': 'assay'}`
- 结果：METHOD/assay，3 处提及，覆盖 2 篇（S1:2、S2:1）；别名 rotating disk electrode；合并依据 abbrev_defined, name_variant

| source_id | paragraph_id | surface | strength | quote |
| --- | --- | --- | --- | --- |
| S1 | s1-p1 | RDE | direct | The rotating disk electrode (RDE) measurements were performed in a three-electrode cell filled with 0.1 M KOH. |
| S1 | s1-p1 | rotating disk electrode | direct | The rotating disk electrode (RDE) measurements were performed in a three-electrode cell filled with 0.1 M KOH. |
| S2 | s2-p1 | RDE | direct | All electrochemical data were collected with an RDE in 0.5 M H2SO4 at 1600 rpm. |

支撑引文：

- `S1/s1-p1`：The rotating disk electrode (RDE) measurements were performed in a three-electrode cell filled with 0.1 M KOH.
- `S1/s1-p1`：The rotating disk electrode (RDE) measurements were performed in a three-electrode cell filled with 0.1 M KOH.
- `S2/s2-p1`：All electrochemical data were collected with an RDE in 0.5 M H2SO4 at 1600 rpm.

## Q2 “RDE”与图中哪些对象相连，方向如何？

- 类型：`relations_of`
- 参数：`{'node_id': 'n-a067715059', 'relation': None}`
- 结果：出边 0 条、入边 2 条；←uses_method→Example  研究、←uses_method→Example  研究

| direction | relation | other | other_type | source_id | paragraph_id | quote |
| --- | --- | --- | --- | --- | --- | --- |
| ← | uses_method | Example  研究 | STUDY | S1 | s1-p1 | The rotating disk electrode (RDE) measurements were performed in a three-electrode cell |
| ← | uses_method | Example  研究 | STUDY | S2 | s2-p1 | All electrochemical data were collected with an RDE in 0.5 M H2SO4 at 1600 rpm. |

支撑引文：

- `S1/s1-p1`：The rotating disk electrode (RDE) measurements were performed in a three-electrode cell
- `S2/s2-p1`：All electrochemical data were collected with an RDE in 0.5 M H2SO4 at 1600 rpm.

## Q3 两篇材料中同名的方法/材料概念，各自用在什么情境下（关系 uses_method）？

- 类型：`cross_paper`
- 参数：`{'relation': 'uses_method'}`
- 结果：1 个概念在两篇中同时出现；每个概念下按来源分列其研究与数据集

| concept | node_id | type | merge_basis | per_source | same_context |
| --- | --- | --- | --- | --- | --- |
| RDE | n-a067715059 | METHOD | abbrev_defined、name_variant | S1:Example  研究[independent test set]；S2:Example  研究[independent test set] | False |

支撑引文：

- `S1/s1-p1`：The rotating disk electrode (RDE) measurements were performed in a three-electrode cell
- `S2/s2-p1`：All electrochemical data were collected with an RDE in 0.5 M H2SO4 at 1600 rpm.

无法确定 / 边界：

- 跨篇相同的是方法/材料的概念名称，不是同一样本、同一队列或同一实验条件；各篇的队列与数值分别记录，未合并成一个结论

## Q4 两篇材料中同名的方法/材料概念，各自用在什么情境下（关系 analyzes_material）？

- 类型：`cross_paper`
- 参数：`{'relation': 'analyzes_material'}`
- 结果：未发现跨篇同名概念

无法确定 / 边界：

- 跨篇相同的是方法/材料的概念名称，不是同一样本、同一队列或同一实验条件；各篇的队列与数值分别记录，未合并成一个结论
- 没有在 ≥2 篇中找到同时出现的 analyzes_material 概念（可能是抽取覆盖不足）

## Q5 各篇报告的数值结果分别是多少（按来源分列，不汇总）？

- 类型：`values`
- 参数：`{'metric': None}`
- 结果：4 个数值，来源分布 S1:2、S2:2

| value | metric | condition | source_id | paragraph_id | quote |
| --- | --- | --- | --- | --- | --- |
| 0.82 V | half-wave potential | 0.1 M KOH, Fe-N-C, RDE | S1 | s1-p2 | reached a half-wave potential of 0.82 V versus RHE in 0.1 M KOH |
| 0.75 V | half-wave potential | 0.5 M H2SO4, Fe-N-C, RDE | S2 | s2-p2 | the Fe-N-C catalyst showed a half-wave potential of 0.75 V versus RHE |
| 40 mV | potential difference | Fe-N-C 相对商业 Pt/C，0.1 M KOH | S1 | s1-p2 | which is 40 mV higher than the commercial Pt/C reference measured under identical conditions |
| 12 mV | standard deviation | 0.5 M H2SO4, 重复测量 | S2 | s2-p3 | gave a standard deviation of 12 mV for the half-wave potential |

支撑引文：

- `S1/s1-p2`：reached a half-wave potential of 0.82 V versus RHE in 0.1 M KOH
- `S2/s2-p2`：the Fe-N-C catalyst showed a half-wave potential of 0.75 V versus RHE
- `S1/s1-p2`：which is 40 mV higher than the commercial Pt/C reference measured under identical conditions
- `S2/s2-p3`：gave a standard deviation of 12 mV for the half-wave potential

无法确定 / 边界：

- 不同论文的队列、切点与检测平台不同，数值不可相加、不可取均值，也不可互相替代

## Q6 跨篇哪些表述被判为同一对象，哪些明确不能合并，依据是什么？

- 类型：`alignment`
- 参数：`{}`
- 结果：合并 4 组、阻断 1 组、待复核 0 组

| kind | action | surfaces | sources | basis | evidence |
| --- | --- | --- | --- | --- | --- |
| name_variant | merged | RDE / RDE | S1、S2 | name_variant | All electrochemical data were collected with an RDE in 0.5 M H2SO4 at 1600 rpm. |
| name_variant | merged | Fe-N-C catalyst / Fe-N-C catalyst | S1、S2 | name_variant | The Fe-N-C catalyst loading was 0.8 mg cm-2 on glassy carbon. |
| name_variant | merged | half-wave potential / half-wave potential | S1、S2 | name_variant | the Fe-N-C catalyst showed a half-wave potential of 0.75 V versus RHE |
| abbrev_defined | merged | rotating disk electrode / RDE | S1、S2 | abbrev_defined | The rotating disk electrode (RDE) |
| source_scoped | kept separate | independent test set / independent test set | S1、S2 | 数据集、队列、数值默认按论文隔离，跨篇不合并 |  |

无法确定 / 边界：

- 合并只依据 schema 列出的四种依据之一；无依据的字面相似一律保留为待复核，不自动合并

## Q7 图谱覆盖了多少段落、每篇抽到多少实体，哪些类型缺失？

- 类型：`coverage`
- 参数：`{}`
- 结果：节点 17、边 13、跨篇共享节点 3；类型分布 {'DATASET': 2, 'MATERIAL': 5, 'METHOD': 1, 'METRIC': 1, 'PAPER': 2, 'STUDY': 2, 'VALUE': 4}

| source_id | paragraphs | paragraphs_cited | ratio | words | entities_per_1k_words |
| --- | --- | --- | --- | --- | --- |
| S1 | 3 | 3 | 1.0 | 109 | 100.9 |
| S2 | 3 | 3 | 1.0 | 97 | 92.8 |
