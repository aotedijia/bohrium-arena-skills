---
name: intro-related-work
description: 撰写或重写论文的引言与相关工作——按"研究背景 / 相关工作分组比较 / 研究空白 / 本文贡献"四部分组织，每个论断带文献出处或明确标为作者判断，相关工作按比较维度分组并给出横向结论，空白由所引工作的局限推出，贡献逐条挂到材料中的图表、章节与数值。适用于投稿前的引言、related work、贡献列表撰写与自查。
---

# 引言与相关工作写作

引言难写的不是句子，是**结构**：背景要有具体问题、相关工作要分组比较而不是罗列、空白要从前人
局限推出来、贡献要能指回材料里的图表和数字。本 skill 把这条结构做成可校验的中间表示
（`intro.json`），再由它渲染成中文或英文的正文；写得好不好仍由作者判断，但"缺了哪块、哪句话没出处、
哪个数字材料里没有"可以机械查出来。

## 什么时候用

- 投稿前补写或重写 Introduction / Related work / Contributions。
- 已有初稿，但相关工作是一串"某某做了什么"的流水账，需要按维度分组并给出比较结论。
- 研究空白写成了"据我们所知尚无研究"，需要改成由具体局限推出。
- 贡献条目只有形容词，需要挂到 Fig./Table/Section 与实验数值上。

## 输入与启动顺序

开始写作前，先读取 `/input/task.md`（若存在）、`/input/case.json` 以及 `/input/` 下的全部附件（含 `.md` / `.txt` / `.tex` / `.docx` / `.pdf`、多文件列表或已有初稿），再运行 `prepare` 提取锚点与文献清单。

| 内容 | 识别的字段名（任一） | 说明 |
|---|---|---|
| 材料 | `paper` `materials` `manuscript` `text` `正文` `材料` | 全文、多文件路径列表或 PDF/DOCX；若未显式指定则自动发现同目录材料文件 |
| 文献库 | `references` `library` `bib` `文献库` | BibTeX / RIS / CSL-JSON / 通用 JSON / EndNote / 纯文本，或文件名 |
| 引用格式 | `citation_style` `style` `引用格式` | `gbt7714`（顺序编码）或 `apa`（著者—年），另支持 `vancouver` `ieee` `nature` |
| 已有结构/初稿 | `intro` `introduction` `outline` `draft_intro` | 可选；结构 JSON 直接校验，已有文本初稿会在 `result.json` 中记录修订差异 |

边界降级：
- **缺文献库**：不直接退出码 3 报错，而是降级为 `status: partial`（退出码 1），在 `uncertainty.json` 记录提醒并照常输出正文与检查结果。
- **未指定或未知引用格式**：默认按 `gbt7714` 处理，并在 `uncertainty.json` 记录待确认项。
- **PDF 材料**：依次尝试 `pdftotext`、`pypdf`/`PyPDF2`、`fitz` 提取文本；均不可用时优雅报错。
- 仅材料缺失或 `intro.json` 缺失/不可解析时以 `status: failed`、退出码 3 结束（仍保留 `case_id`）。

## 三步流程

```bash
# 1. 读材料与文献库，产出工作表、文献清单与结构模板（若不在 /skills/weekly-skill 则替换为实际 skill 目录）
python /skills/weekly-skill/src/cli.py prepare --case /input/case.json --out /app/work

# 2. 结合 /input/task.md 与工作表填写 intro.json（作者或模型完成，这是唯一的"写作"步骤）

# 3. 校验并渲染
python /skills/weekly-skill/src/cli.py finish --case /input/case.json --out /app/output --intro /app/work/intro.json
```

`prepare` 输出 `materials-inventory.json`（材料中的数值、图表/章节锚点、标题）、`refs.json`
（可引文献清单，含 `id`）、`intro.template.json`（待填结构）与 `worksheet.md`（填写要点）。

`finish` 做四件事：规范化结构 → 校验 → 渲染四部分正文与文献表 → 写 `result.json`。
它不生成论证内容，只判断结构是否成立、引用是否落地、数字与锚点是否存在于材料中。

## intro.json 结构

```json
{
  "language": "zh",
  "background": [
    {"text": "……（含 [@r001] 标记或（张三等，2020））", "refs": ["r001"], "kind": "evidence"},
    {"text": "……", "refs": [], "kind": "author"}
  ],
  "groups": [
    {"dimension": "data modality", "name": "Imaging models", "comparison": "……",
     "works": [{"ref": "r003", "problem": "……", "method": "……", "data": "……",
                "finding": "……", "limitation": "……", "text": ""}]}
  ],
  "gap": {"text": "……", "from": ["r003", "r004"], "type": "common_limitation"},
  "contributions": [
    {"text": "……", "evidence": ["fig:2", "tab:1"], "refs": []}
  ]
}
```

- `background`：至少一条；`kind` 取 `evidence`（有出处）或 `author`（作者判断）。两者的区别会被检查：
  `evidence` 必须带 `refs` 或在正文写出引用。
- `groups`：至少两组；`dimension` 是**比较维度**（problem / method / data / metric 或自定义），同一维度
  下要有两组才形成横向比较；每项工作必填 problem / method / finding，`data` 与 `limitation` 缺省时给提醒（综述或理论工作可留空 `data`）。
- `gap`：`from` 必须是相关工作中出现过的文献 id；`text` 要复述这些文献的局限并转折出自己的问题。
- `contributions`：每条至少一个 `evidence` 锚点（`fig:2`、`tab:1`、`sec:3.2`、`eq:1`）或 `refs`；
  条目里出现的数值必须能在材料中检索到。
- `works[].text` 可留空，由 problem/method/data/finding 拼句；填了 `text` 则原样使用。

字段名容错：`related_work`/`works`、`contribution`/`contributions`、`research_gap`/`gap` 等常见变体都能识别，
缺失的必填项由 `schema.normalize` 报错，不在渲染阶段静默补空。

## 引用

- 正文里写 `[@r001]` 或 `[@r001; @r002]`，渲染时按目标格式变成 `[1,2]` 或 `(Zhang et al., 2021; Li & Zhou, 2019)`。
- 也可以直接写著者—年（`(Zhang et al., 2021)`、`（张三等，2020）`），只要该文献在 `refs` 里声明过，
  检查会认为它"已标出"。这类写法**不会被改写成编号**：目标为数字制时 `citation_form` 会提醒，
  需要作者改成 `[@id]` 后才能自动编号。
- 编号按正文首次出现顺序分配；文献表只列被引用条目。
- 引用标记要贴在论断句内，出现在句末标点之后、或整段末尾无指向的，记 `citation_placement` 提醒。

## 证据与数值

- 锚点形式：`fig:2`、`tab:1`、`sec:3.2`、`eq:1`；`schema.evidence_present` 在材料里找 `Fig. 2 / Figure 2 / 图 2`、
  `Table 1 / 表 1`、`Section 3.2 / 3.2 节` 等写法。
- 数值比对：材料中出现的写法都算数（`0.78`、`78%`、`1,248`），找不到的记 blocking（贡献条目）或
  warning（背景与空白，因为可能引自他人工作）。
- 绝对化表述（`首次`、`最优`、`完全`、`显著优于`、`first`、`best`、`state-of-the-art`、`superior`）与空转铺垫
  （`近年来，随着……的发展`、`in recent years, with the rapid development of`）只提醒，不改写。

## 校验

`finish` 跑 21 项检查（另有 `schema` 结构错误单列）。blocking 不通过即 `status: fail`、退出码 2：

| 类型 | 检查项 |
|---|---|
| blocking | `sections_complete` `background_sourced` `groups_compared` `gap_from_cited_work` `contributions_evidence` `contribution_numbers` `citations_resolved` `refs_exist` |
| warning | `background_problem` `no_empty_framing` `groups_comparable` `dimensions_shared` `gap_linked_to_limitations` `gap_has_contrast` `reference_coverage` `citation_placement` `refs_marked_in_text` `citation_form` `numbers_in_material` `no_unsupported_absolutes` `language_consistent` |

明细与阈值见 `references/checks.md`。

## 输出

| 文件 | 内容 |
|---|---|
| `introduction.md` | 四部分正文，标题按目标语言编号（`## 1 研究背景` / `## 1 Background`） |
| `related_work_matrix.md` | 分组 × 维度的比较矩阵与每组的比较结论 |
| `contributions.md` | 贡献条目与对应证据锚点 |
| `bibliography.md` | 按目标格式排的文献表（只含被引条目） |
| `citations.json` | 每条引用的位置、原文、解析结果 |
| `check.json` | 21 项校验结果、blocking/warning 明细 |
| `uncertainty.json` | 需要作者确认的事项（含空文献库、默认引用格式等提醒） |
| `sources.json` | 材料与文献库来源、目标格式、未做外部核验的说明 |
| `qa.md` | 人读报告 |
| `result.json` | `case_id`、`status`、统计、各产物文件名、`change_records` 及顶层 `output_contract` 映射 |

## 退出码

| 码 | 含义 |
|---|---|
| 0 | `pass` 或 `warn` |
| 1 | `partial`（如空文献库降级）或 `--strict` 下的 `warn` |
| 2 | `fail`（有 blocking） |
| 3 | 输入或结构不可用（缺材料、没有 intro.json） |

## 边界

- 不生成论证，不判断论证好坏：结构齐不齐、引用落不落地、数字在不在材料里，是它能回答的；
  "这个空白是不是真空白"仍要作者判断。
- 不联网：文献元数据来自案例提供的库，真实性无从核验。
- 不改写材料：材料只读，用于核对锚点与数值；输出是新的引言文件。
- 语言：按 `language` 输出中文或英文标题与连接词；正文语言占比偏离目标时提醒，不自动翻译。

## 最小示例

```bash
# 在 skill 目录下执行（平台安装后为 /skills/weekly-skill）
python src/cli.py finish --case examples/en/case.json --out /tmp/out --intro examples/en/intro.json
# {"status": "pass", "groups": 2, "works": 6, "refs_cited": 6, ...}
```

`examples/en` 是英文 APA 示例，`examples/zh` 是中文顺序编码示例；`python tools/check_examples.py`
重跑两份示例并与 `expected/` 比对，另含一份负向示例（缺口空白、伪造锚点、材料中不存在的数值）。
