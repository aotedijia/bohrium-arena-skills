---
name: literature-structured-notes
description: 把一篇科研 PDF 变成可复核的结构化笔记——按论文自身章节顺序生成章节笔记，抽出研究问题、数据、方法、主要发现、局限五字段论文卡片，并把每条笔记回链到页码与区块坐标。当任务要求"读论文并整理成笔记/卡片/条目"，且需要说明每条结论出自原文何处时使用；不适用于需要跨文献比较或推断未报告内容的综述写作。
---

# 文献总结与结构化笔记

给定一份论文 PDF，产出四类东西：**对得上**的章节笔记（按论文自己的章节树与论证顺序，不套通用摘要模板）、**留得住**的论文卡片（研究问题、数据、方法、主要发现、局限五字段，含让结论成立的条件）、**找得回**的锚点（每条笔记带页码、区块 id、bbox 与原文引文）、**用得上**的可检索条目（`notes.json` 可按章节、类型、页码过滤）。

笔记是**抽取式**的：每条要点直接取自原文句子，`quote` 与 `text` 初始相同。改写留给调用方，但改完必须重跑 `notes_check.py`，否则视为未通过核验。

## 何时使用

- 要把论文变成按章节组织的阅读笔记，而不是一段压缩摘要；
- 要一份可并排比较的论文卡片（同一领域多篇论文用同一组字段）；
- 要每条结论都能回到原文某页某块，评审或合作者可以核对；
- 要一份可继续加工的结构化结果（JSON + CSV + Markdown 三种视图）。

不适合：跨文献综述、需要判断图表科学含义、需要补写原文未报告的内容。原文没写的，本 Skill 留空并写进 `uncertainties.json`，不补造。

## 快速开始

```bash
python src/doctor.py                                  # 依赖自检
python src/cli.py --case /input/case.json --out /app/output
python src/notes_check.py --out /app/output           # 引文与数值核验
```

直接给 PDF（不写 `case.json`）：

```bash
python src/reproduce.py paper.pdf --out out
```

## 输入与输出

| 输入 | 说明 |
|---|---|
| `/input/case.json` | 案例描述；读取 `case_id`、PDF 路径与 `output_contract` 字段名。缺少时按输入目录扫描 PDF |
| `/input/*.pdf` | 案例材料 |
| `task.md` | 题面；交付要求以它为准 |

| 输出 | 内容 |
|---|---|
| `notes.md` | 人读版：论文卡片 + 章节笔记 + 知识点，每条带页码与区块 id |
| `notes.json` | 全量结构：`card`、`sections[]`、`knowledge[]`、`notes[]`、`stats` |
| `card.json` | 五字段论文卡片，字段定义见 `references/fields.md` |
| `anchors.csv` | 笔记索引：`note_id, kind, section, page, block_id, chars, text_head` |
| `uncertainties.json` | 未报告字段、无文字层页、缺锚点条目、引文不一致等，逐条给出处置建议 |
| `outline.md` | 论文章节树（页码、块数） |
| `fulltext.md` | 按阅读顺序还原的正文，页边界标 `<!-- page N -->` |
| `parsed.json` | 解析中间结果：块级 bbox、字号、栏号、阅读序 |
| `evidence.csv` | 块级证据表，供独立复核 |
| `run_report.json` | 版本、统计、自检结果 |
| `result.json` | 按 `output_contract` 装配；映射不到的字段列入 `contract_fields_unmapped`，不填占位值 |

## 处理流程

1. **版面与阅读顺序**：复用 `src/layout.py`，从长正文块推断栏带，通栏元素作分段器，栏内自上而下；无稳定栏结构时退回 XY-cut。
2. **章节树**：`src/structure.py` 按字号、加粗与编号模式判层级，首页标题与作者区合并为文档标题，不进章节树。
3. **章节笔记**：每个章节取首句作"目的"，其后句子按"论断线索（we propose / 我们 / 本文…）> 含数值 > 信息量"排序取前 3 条作"要点"，再恢复阅读顺序输出；图题、表题、参考文献条目不参与。
4. **论文卡片**：候选句按章节角色（摘要、引言、方法、数据、实验、讨论、局限）赋先验分，叠加字段线索权重与长度、题注惩罚，跨字段全局去重，避免四个字段指向同一句。
5. **知识点**：抽取"X is a …"式定义与"全称（缩写）"配对，去重后按出现顺序输出。
6. **核验**：`notes_check.py` 把每条笔记的 `quote` 与原文块逐字比对（忽略空白差异），并检查笔记中的数值是否都能在原文找到，输出 `problem_count`。
7. **装配**：`result.json` 写入 `status`（`success` / `partial` / `failed`）、`checks`、`limits` 与合同字段。

## 证据与边界

- 每条笔记的 `block_id` 对应 `parsed.json` 中 `pages[].blocks[].id`，`bbox` 为该块坐标，可按页码 + 坐标回原文定位。
- 章节笔记的 `section` 字段保留完整路径（如 `7. Zero-Shot Transfer Experiments / 7.1 …`），父子章节不混淆。
- 卡片字段为空时写空数组，并在 `uncertainties.json` 记为 `field_empty`，说明"原文未见可判定为该字段的句子"，不补写。
- 数值核验只保证"笔记里的数字在原文出现过"，不保证该数字的语义归属正确；后者需人工确认。
- 抽取式笔记不含改写，因此不会出现原文没有的表述；代价是可读性弱于人工摘要。

## 失败与降级

| 情况 | 行为 |
|---|---|
| 找不到 PDF | `result.json` 写 `status: failed` 与原因，退出码 2 |
| 加密/损坏/空文件 | 捕获打开异常，`status: failed`，`limits` 写明"有打开口令"或"无法作为 PDF 打开" |
| 扫描件（无文字层） | `status: failed`（整篇无文字）或 `partial`，`uncertainties.json` 列出页号，不编造内容 |
| 章节识别失败 | `status: partial`，退化为卡片级笔记，`limits` 说明 |
| 引文与原文不一致（改写后） | `status: partial`，`checks.anchors_ok=false`，明细在 `notes_check` 输出 |
| `case.json` 带 BOM | 以 `utf-8-sig` 读取，不中断 |

## 依赖

Python 3.10+，`pymupdf>=1.23`；可选 `pdftotext`（无 PyMuPDF 时的回退抽取）、`pillow`（图块重编码）。`python src/doctor.py` 逐项确认。

## 示例

`examples/example-case.json` 与 `examples/example-result.json` 为合成示例（非真实论文结果），说明输入字段与 `result.json` 的装配方式；字段含义与锚点格式见 `references/`。
