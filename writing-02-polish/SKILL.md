---
name: academic-language-polish
description: 学术语言润色，逐句改稿并守住事实与限定强度。当用户要求润色、改写、校对学术文本（论文摘要、引言、方法、结果、讨论、基金申请书、审稿回复、学位论文章节），包括中译英学术摘要/正文润色与双语对照，或要求统一术语与缩写、消除中式英语与宣传化措辞、在不改动数据与结论强度的前提下改稿时使用。产出完整改后文本＋逐条修改记录（原文/改文/类型/理由）＋术语表＋可复核的核验报告（跨语种润色时自动产出 `bilingual.md`）。纯内容问答、非学术通用翻译、从零生成新内容时不要触发。
---

# 学术语言润色

## 这个 Skill 解决什么

通用模型做润色时反复出现四类失败，任何一类都会让稿子不能直接用：

1. **整段重写**：给出"更好的版本"，但说不出改了哪几处，作者无法逐条复核。
2. **限定词消失**：`may be associated with` 变成 `is associated with`，`suggests` 变成 `demonstrates`，结论被悄悄加强。
3. **术语漂移**：同一概念在引言与方法之间换写法（`single-cell RNA-seq` / `scRNAseq` / `single cell RNA-seq`），缩写重复展开或首次出现不展开。
4. **改动不可核**：数字、单位、引用编号、图表指向在润色中被顺手改掉，事后无人发现。

本 Skill 用一条可执行流水线把"改得对、说得像、没改坏、讲得清"变成可检查的产物：改稿由**逐条编辑记录**生成，而不是由一次生成式重写产生；每条记录都带原文片段、改后片段、修改类型与理由；核验脚本在交付前逐项比对数值、引用、公式、术语与限定强度。

## 何时用、何时不用

| 用 | 不用 |
|---|---|
| 已有草稿需要改语法、语域、术语、句式 | 没有原文，要求从零写一段 |
| 需要术语表驱动的全篇一致性回扫 | 非学术通用翻译或整本译书（用翻译类技能） |
| 需要"改后文本＋逐条说明"的交付 | 只问"这句话怎么改更好"（直接回答即可） |
| 期刊/学位论文/基金/审稿回复的语域调整 | 事实核查、文献检索、统计分析 |
| 中译英学术摘要/论文润色改写（`kind: "translation"`，自动产出 `bilingual.md`） | 脱离原文的自由发挥或内容扩写 |

判断依据是**有没有一份需要保留其事实与主张的原文**。有，就走本流程；没有，不要触发。

## 三步流程

工作目录约定：先读 `/input/task.md`（若存在）与 `/input/case.json`（或 `--case` 指定），产物写到 `/app/output`（或 `--out`）。

```bash
# 1. 解析案例、切句、诊断、建术语表，产出工作表
python /skills/weekly-skill/src/cli.py prepare --case /input/case.json --out /app/output

# 2. 读工作表，写 edits.jsonl（每行一条最小修改）
#    工作表：/app/output/worksheet.md    诊断：/app/output/diagnose.json
#    术语：/app/output/glossary.json     受保护片段：/app/output/protected.json

# 3. 应用修改、核验、写交付物
python /skills/weekly-skill/src/cli.py report --case /input/case.json \
       --edits /app/work/edits.jsonl --out /app/output
```

本地调试时将 `/skills/weekly-skill/src/cli.py` 替换为当前 skill 目录下的 `src/cli.py`。`report` 会依次完成 apply → verify → 写文件，退出码 0 通过、1 未完成、2 核验失败、3 输入不可用。

打包入口 `src/reproduce.py` 等价于上面两步的自动版：检测到 edits 文件就走 `report`，否则只跑 `prepare`，因此中途中断也留下可检查的产物。

若手上只有一份整稿改后文本、没有逐条记录，可用 `--revised <file>` 走差异回退路径：按句对齐后自动生成 `rewrite` 条目，并由规则自动归类修改类型、生成简要说明与限定强度变化标记，仍然执行全部核验；但粒度粗于手工 `edits.jsonl`，应优先写逐条 `edits.jsonl`。

## 输入

案例 JSON 的字段名不固定，加载器按同义词表查找（见 `references/inputs.md`）：

- 正文：`draft` / `manuscript` / `text` / `content` / `paragraphs` / `sections` / `原文` …，支持字符串、段落数组、章节字典。
- 若正文以文件形式提供（`draft.docx`、`manuscript.md`、`section.tex` 等），按 JSON 中的路径字段读取；JSON 里没有路径但同目录存在稿件文件时也会读取，来源记入 `sources.json`。
- 约束：`genre` / `text_type` / `style`（体裁）、`audience`（读者）、`target_language`（目标语言）、`journal`（期刊风格）。
- 术语：`glossary` / `terminology` / `terms` / `术语表`，支持 `{preferred, abbrev, alts}`、`{en, zh}`、`{术语: 释义}`、`[[原文, 译法]]` 等写法。
- 交付：`output_contract`（或 `deliverables` / `expected_outputs`），结果按字段名映射到实际文件。

找不到正文时**不猜**：写出 `status: failed` 的 `result.json`，列出 `case.json` 的顶层键，退出码 3。

## 改什么、不改什么

**改**（每条都要在 `changes.csv` 留下可核对的原文/改文）：

| 类型 | 典型问题 | 处理 |
|---|---|---|
| `grammar` | 主谓一致、冠词、单复数、时态、悬垂修饰、搭配、标点 | 只改错处，不动句法骨架 |
| `terminology` | 术语变体、缩写重复展开、大小写/连字符不一致 | 以术语表为准，正文首次出现处定义一次 |
| `register` | 口语化、宣传化、绝对化、空话套语、中式开头 | 换成可核查的陈述 |
| `clarity` | 指代不明、被动堆叠、长句、信息重心错位 | 拆句或调整语序，信息不增不减 |
| `concision` | 名词化冗余（`进行…分析`、`carry out an analysis`） | 还原为动词 |
| `hedge` | 过强断言（`proves`、`证实`） | 按证据强度降级，**必须在记录中声明** |

**不改**（改了会被核验拦下，或必须显式声明）：

- 数值、单位、样本量、置信区间、p 值、百分比。
- 引用编号、引用键、参考文献顺序、图表与章节指向。
- 公式、变量名、基因/蛋白/试剂/数据集编号。
- 结论强度：不得悄悄加强或削弱；确有需要时写 `hedge_change` 并标 `needs_human`。
- 段落顺序、段落数量、标题层级。

## 编辑记录

`edits.jsonl` 每行一条，字段固定：

```json
{"unit_id": "p02s01", "kind": "grammar", "before": "the datas was collected",
 "after": "data were collected", "reason": "data 为复数，datas 不是英语词；谓语改复数",
 "hedge_change": "kept"}
```

- `unit_id`：工作表里的句 id（`p03s02` = 第 3 段第 2 句）。
- `before`：必须在原句中出现；`after` 必须出现在改后句中。两者都是可字符串检索的片段，第三方能直接核对。
- `kind`：`grammar|terminology|register|clarity|concision|hedge|structure|format|translation|number|citation`。
- `reason`：说明**改了什么、为什么改、语义为什么不变**；不写"更通顺""更专业"这类空话。
- `hedge_change`：`kept|strengthened|weakened`；改变断言强度时必须写，并加 `needs_human: true`。
- 整句重写用 `unit_text`（会标为 `rewrite` 并在核验中单列）；插入用 `insert_after` 定位。

写作要点见 `references/edits.md`：一条记录只做一件事；相邻改动拆开；不要用同义替换代替修改。

## 限定强度

每句按词表标注强度层级：0 无标记、1 试探（`may`/`可能`）、2 中等（`show`/`表明`）、3 强断言（`prove`/`证实`/`always`）。

核验会比较改前改后的层级：**未声明的变化一律阻断**；声明了的变化记为提醒项，进入 `uncertainty.json` 等作者确认。把 `proves` 改成 `indicates … may` 是合规的降级，但必须让作者看见。

词表与边界见 `references/hedges.md`。

## 术语与缩写

`prepare` 会合并输入术语表与正文定义，生成 `glossary.json`：

- 每个概念有首选写法、缩写、其他写法、定义位置、全部出现位置。
- 违规类型：`term_variant`（用了别名）、`term_orthography`（连字符/空格/大小写漂移）、`abbrev_undefined`（用了没定义）、`abbrev_before_definition`（先缩写后定义）、`abbrev_redefined`（重复展开）、`abbrev_case`。
- 改后重扫：**新增**违规阻断，**残留**违规只提醒（可能是有意引用原文）。
- 高频但未入表的短语列在 `candidates`，由作者决定是否纳表。

## 核验门槛

`report` 结束时 `verify.json` 给出 13 项检查。阻断项非空即 `status: fail`，退出码 2；只有提醒则 `warn`，退出码 0。

| 检查 | 阻断条件 |
|---|---|
| `protected_spans` | 数值/引用/公式/标识符/图表指向被增删改 |
| `number_values` | 数值或单位变化（`0.50`→`0.5` 这类同值写法不算） |
| `claim_strength` | 强度变化未声明，或声明与实际方向不符 |
| `term_regression` | 改后新增术语漂移 |
| `diff_closure` | 有改动无法追溯到任何条目 |
| `edits_applied` | 条目找不到 `before`/锚点，未能落地 |
| `lint_regression` | 改后硬错误多于改前 |

失败时**改条目重跑**，不要手改 `polished.*`：手改会让改稿与记录脱节，下一轮核验必然报 `diff_closure`。

## 输出

| 文件 | 内容 |
|---|---|
| `polished.md` / `polished.tex` | 改后全文，保留原有格式、标题、公式环境 |
| `bilingual.md` | 跨语种学术润色（如 `zh -> en`）时自动生成的逐句双语对照表 |
| `changes.csv` / `changes.md` | 逐条修改：位置、类型、原文、改文、理由、是否需复核 |
| `glossary.json` / `glossary.md` | 术语表、初始与剩余违规、候选词 |
| `verify.json` / `qa.md` | 13 项核验结果、阻断与提醒、强度变化、人工确认清单 |
| `uncertainty.json` | 需作者确认的条目（强度变化、数字/引用相关改动、术语判断） |
| `sources.json` | 正文来源字段、术语来源、未引入外部材料声明 |
| `result.json` | `case_id`、`status`、摘要统计、各交付物路径、顶层与 `contract_fields` 映射（生成双语时含 `"bilingual": "bilingual.md"`） |
| `units.json` / `diagnose.json` / `protected.json` / `worksheet*.md` | 过程件，供复核与断点续做 |

`result.json` 中 `contract_fields` 按案例声明的字段名映射到实际文件，并同步镜像到 `result.json` 顶层字段；映射不到的字段列在 `contract_fields_unmapped`，不用占位内容填充。

## 边界

- 不做事实核查、不检索文献、不改参考文献表；引用编号按原文保留，未与文献表核对。
- 公式、图表只校验"未被改动"，不校验其正确性。
- 术语自建表覆盖正文显式定义与高频短语，低频同义写法可能漏检。
- 限定强度按词表分级，反讽、双重否定、跨句指代可能误判，此类句子在 `qa.md` 中标出。
- 支持跨语种学术润色（如中文草稿改写为英文摘要/论文正文）：通过 `kind: "translation"` 写逐句改写条目，核验仍强制检查数值、引用、术语与限定强度，并自动生成 `bilingual.md`；但非学术通用翻译或脱离原文的自由改写不在范围内。

## 最小示例

```bash
python src/cli.py prepare --case examples/abstract/case.json --out /tmp/demo
python src/cli.py report  --case examples/abstract/case.json \
       --edits examples/abstract/edits.jsonl.txt --out /tmp/demo
```

示例输出见 `examples/abstract/expected/`，均为**示意结果**，不是正式评测结果。

## 预算与时限

平台每次评测给 64 次模型请求、900 秒、单次回答 16384 token。本 skill 把模型调用集中在阅读工作表并编写 `edits.jsonl` 这一步，其余全部是本地确定性处理：

1. `prepare` 一次读完稿件、任务说明与术语表，完成切句、诊断、受保护片段提取与术语建表，生成 `worksheet*.md`，不逐句调用模型。
2. 编写 `edits.jsonl` 按小节（或工作表批次）批量提交，避免请求数随句数线性增长；长稿件每完成一至两个关键小节即可先跑一次 `report` 落盘阶段性交付物，防止超时丢失进度。
3. `report` 单进程完成应用、术语回扫、13 项核验与全部文件输出，千句级文本通常 1 秒内结束。

预算或时限紧张时按此顺序降级：优先修复硬错误（`hard` 诊断、术语漂移、过强断言）与核心小节（摘要/结果/讨论），其余未及润色的小节保持原文不动（不改动任何事实与数值），并尽早执行 `report` 保存 `polished.*`、`changes.csv`、`verify.json` 与 `result.json`。任何未覆盖小节都如实写入 `result.json.limits` 与 `qa.md`，不静默截断。
