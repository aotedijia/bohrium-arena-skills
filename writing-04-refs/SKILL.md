---
name: citation-manager
description: 把稿件里的引用与文献库对齐——按首次出现重排编号、合并重复条目、按 GB/T 7714—2015 或 APA 等格式重排文献表、核验正文与文献表是否逐条对得上。适用于投稿前整理参考文献、合并多来源文献库（BibTeX/RIS/CSL-JSON/纯文本）、修复编号错乱与条目缺失。
---

# 参考文献与引用管理

一份稿件的引用要同时满足四件事：**挂得对**（每个标记落到正确的条目）、**编得顺**（编号连续、
按首次出现排序）、**收得净**（重复条目合并、无人引用的条目清掉）、**对得上**（正文标记、文献表、
条目字段三者一致）。这四件事靠肉眼核对不可靠，本 skill 把它们变成可重复执行的步骤和可核对的记录。

## 什么时候用

- 投稿前整理参考文献：编号乱序、缺号、重号、文献表与正文不一致。
- 合并多个来源的文献库：EndNote / CNKI 导出、BibTeX、RIS、CSL-JSON 混在一起，同一篇文献有两条记录。
- 换格式：BibTeX 转 GB/T 7714—2015 或 APA 7，补齐卷、期、页、DOI。
- 审稿或校对：核对正文每个引用是否真有对应条目，条目是否被人引用过。

## 输入

平台把输入放在 `/input/case.json`，字段名不固定，`src/io_case.py` 按同义词表探测：

| 内容 | 识别的字段名（任一） | 形态 |
|---|---|---|
| 稿件正文 | `manuscript` `draft` `text` `paper` `content` `正文` `稿件` | 字符串、段落列表，或指向 `.md/.tex/.docx` 的短路径 |
| 文献库 | `references` `library` `bibliography` `bib` `文献库` `参考文献` | BibTeX / RIS / CSL-JSON / EndNote(.enw) / RefWorks-CNKI / 纯文本列表，或文件名 |
| 目标格式 | `style` `citation_style` `target_style` `格式` | `gbt7714` `apa` `vancouver` `ieee` `nature` |

缺稿件或缺文献库时直接以 `status: failed`、退出码 3 结束，`result.json` 写明缺什么，不猜、不补造。

## 三步流程

```bash
python src/cli.py prepare --case /input/case.json --out /app/work   # 只读：解析、定位、找重复
python src/cli.py finish  --case /input/case.json --out /app/output  # 写稿：合并、重排、核验
```

1. **prepare** 产出 `worksheet.md`、`library.json`、`dedupe.json`、`citations.json`、`case-summary.json`。
   它不动稿件，只回答三个问题：正文有多少处引用、每处落到哪条文献、哪些条目互为重复。
2. **人工只做一件事**：看 `dedupe.json` 里 `review: true` 的簇，把判断写进 `merges.json`：
   ```json
   {"c02": "split", "c05": "merge"}
   ```
   没有这个文件时，全部按算法判定执行。低置信度的合并会被标出来，但不会阻断流程。
3. **finish** 依次完成：合并条目 → 按首次出现重排编号 → 重写正文标记 → 按目标格式输出文献表 →
   跑 9 项校验 → 写 `result.json`。

`src/reproduce.py` 等价于 `finish`，平台入口用它一条命令复现全部产物。

## 改什么，不改什么

**改**：

- 数字制引用标记本身（`[3]` → `[1]`、`[1,2]` → `[2,3]`、`[2-4]` 区间压缩），只改数字，不动周围文字。
- 稿件末尾的文献表：按目标格式整表重排；原稿已有 `References`/`参考文献` 小节时整段替换。
- 条目字段的**写法**：`1024--1038` → `1024-1038`、`https://doi.org/10.1002/HEP.30512` → `10.1002/hep.30512`、
  作者 `Li, N.` 补齐为可解析的 `family/given` 结构。
- 重复条目的合并：保留字段最全的一条，把另一条的卷期页、摘要补进来，两边的引用键都记在 `cite_keys`。

**不改**：

- 正文措辞、句子结构、章节顺序。引用标记以外的字符一个不动（改动逐条记在 `changes.csv`）。
- 条目内容。缺卷号就留空、按 `--` 占位输出，不猜。
- 著者—年制的标记文字。这类引用不做重排，只做一致性检查（作者姓氏＋年份能否落到唯一条目）。
- 文献真实性。不联网核验，不补 DOI，不纠正标题拼写。

## 去重判据

只有下面四种情形会自动合并，其余一律不合并，只记入 `review`：

| 判据 | 触发条件 | 置信度 | 处理 |
|---|---|---|---|
| `same_doi` | 两侧 DOI 归一化后相同 | 1.00 | 自动合并 |
| `same_title_year` | 题名归一化后相同，年份相同或一侧缺失 | 0.98 | 自动合并 |
| `preprint_version` | 题名相同，年份差 ≤1，一侧为 arXiv/bioRxiv/medRxiv/SSRN | 0.96 | 合并，保留正式发表版 |
| `near_duplicate` | 题名相似度 ≥0.90，第一作者姓氏相同，年份差 ≤1 | 0.85–0.95 | 合并并标 `review` |

题名归一化：去 `{}`、去变音符、转小写、非字母数字统一为空格。相似度用 `difflib.SequenceMatcher`，
不用编辑距离阈值猜。合并后保留哪条：字段最全 → 作者信息最完整 → 序号最小；预印本减 3 分，让正式版胜出。
合并时逐字段比对，不同值写入 `conflicts`，不静默取一个。

## 编号与格式

- **数字制**（GB/T 7714、Vancouver、IEEE、Nature）：按正文首次出现顺序编号，1 起连续；区间 ≥3 个连续号
  压缩为 `a-b`，2 个连续号展开为 `a,b`。有未解析引用时不整体跳号：该处标记保持原样并报 blocking，
  其余照常重排。
- **著者—年制**（APA）：按第一作者姓氏字母序排文献表，正文标记不改写，只核对姓氏＋年份能否唯一命中。
- 文献表只列**被引用过**的条目；未被引用的条目留在 `library.json`/`bibliography.bib` 里并在报告中点名。
- 字段缺失按 `--` 占位输出并计入 `bib_warnings`，不补造卷期页。

格式细节见 `references/styles.md`，解析细节见 `references/parsers.md`。

## 校验项

`finish` 结束时跑 9 项检查，写入 `check.json`。第 1–4 项与第 9 项为 blocking（不通过即 `status: fail`、
退出码 2），其余为 warning（`status: warn`，退出码 0）：

| # | 检查 | 类型 | 含义 |
|---|---|---|---|
| 1 | `citations_resolved` | blocking | 每个引用标记都能落到唯一条目 |
| 2 | `citation_unambiguous` | blocking | 同作者同年不会同时命中两条 |
| 3 | `no_duplicate_numbers` | blocking | 一处引用内不重复指向同一条目 |
| 4 | `numbering_continuous` | blocking | 编号从 1 开始、连续、按首次出现排序 |
| 5 | `no_unused_entries` | warning | 文献库中无人引用的条目 |
| 6 | `system_consistent` | warning | 正文不混用数字制与著者—年制，且与目标格式一致 |
| 7 | `metadata_complete` | warning | 条目有题名、作者、年份、刊名 |
| 8 | `claim_support` | warning | 引用句与所引文献题名的词面重合度（线索，非语义判定） |
| 9 | `bibliography_written` | blocking | 文献表非空 |

`claim_support` 的分数是引用句与题名/关键词/摘要共有实词占题名实词的比例，≥0.30 记 `lexical_match`，
≥0.15 记 `weak`，否则 `no_overlap`；正文与文献语言不同（中英混排）时记 `not_comparable` 并跳过。
它只能提示"这句话和这条文献看起来不搭"，不能替代读原文。

## 输出

| 文件 | 内容 |
|---|---|
| `manuscript.md` / `manuscript.tex` | 重排编号后的完整稿件，末尾附目标格式文献表 |
| `bibliography.md` | 独立文献表 |
| `style_audit.md` / `.json` | 文献表逐条格式核验：句末标点、年份、文献类型标识或序号前缀；缺句点的条目在输出前已自动补齐 |
| `bibliography.bib` | 去重合并后的 BibTeX（含未被引用的条目） |
| `changes.csv` / `changes.md` | 每处引用改动：位置、原文、改后、旧号、新号、原因 |
| `dedupe.json` / `dedupe.md` | 重复簇、判据、置信度、冲突字段、待确认项 |
| `check.json` | 9 项校验结果、blocking/warning 明细、论断匹配表 |
| `uncertainty.json` | 需要作者确认的事项（待确认合并、未解析引用、缺 DOI 的条目） |
| `sources.json` | 输入来源与格式、目标格式、未做外部核验的说明 |
| `qa.md` | 人读的报告 |
| `result.json` | `case_id`、`status`、统计、各产物文件名、`output_contract` 映射 |

`result.json` 的 `contract_fields` 按整词匹配 `output_contract` 的键（`bibtex` 不会误落到
`bibliography` 规则上），匹配不上的键留在 `contract_fields_unmapped`，不填占位值。

## 边界

- 不联网：DOI 只做格式归一与同库比对，不解析到注册机构；条目真伪、卷期页是否正确无从判断。
- 不判断语义：`claim_support` 是词面线索；引用是否真正支持论断仍需读原文。
- 著者—年制不做改写：APA 只重排文献表，正文标记的文字（缩写、`et al.`、`&`）保持作者原样。
- LaTeX 稿件：`\cite{key}` 不动（LaTeX 自己按 .bib 排序），只重排文中的数字标记；不向 `.tex` 追加文献表，
  交付 `bibliography.bib` 与 `bibliography.md` 供 `\bibliography{}` 使用。
- 纯文本文献表解析是兜底路径：字段可能不全，`library.json` 里 `source: "text"` 的条目会带提示。

## 最小示例

```bash
# 在 skill 目录下执行（平台安装后为 /skills/weekly-skill）
python src/cli.py finish --case examples/numeric/case.json --out /tmp/out
# {"status": "warn", "records": 7, "numbers": 6, "changes": 3, ...}
```

`examples/numeric` 演示编号错乱＋DOI 重复＋预印本重复＋未引用条目；`examples/apa` 演示 RIS 输入与
著者—年制；`examples/endnote` 演示 EndNote 标签与中英混排文献表；`examples/negative` 演示未解析引用导致
的 fail；`examples/edge` 演示空文献库导致的退出码 3。
`python tools/check_examples.py` 会重跑五个示例并与 `expected/` 比对，另外检查三种输入形态
（短正文、`.docx` 路径、`APA（第7版）` 这类格式写法）。

## 预算与时限

平台每次评测给 64 次模型请求、900 秒、单次回答 16384 token。本 skill 的流程是确定性的，正常情况
不需要模型调用：

1. `prepare` 一次读完稿件与文献库，按格式嗅探（BibTeX / RIS / CSL-JSON / EndNote / RefWorks /
   纯文本）解析，不做逐条来回提问。
2. `finish` 在单进程内完成去重、编号重排、文献表渲染、一致性核验，复杂度与条目数线性相关；
   500 条以内通常 1 秒内结束。
3. 需要人工判断的只有合并候选（`dedupe.md` 里的 review 列表），逐条给依据与置信度；
   时间或预算不足时先输出 `uncertainty.json`，把未决项交回，而不是猜。

降级顺序：合并存疑 → 保留原编号并列入 `uncertainty.json`；条目字段缺失 → 照常渲染并在
`check.json` 标 warning；引用无法落到条目 → 保留原 token 并列入 `skipped`。任何降级都不静默。
