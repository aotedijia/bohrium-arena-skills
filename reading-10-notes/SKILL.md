---
name: literature-structured-notes
description: 把一篇科研 PDF 变成可复核的结构化笔记——按论文自身章节顺序生成章节笔记，抽出研究问题、数据、方法、主要发现、局限五字段论文卡片，并把每条笔记回链到页码与区块坐标。当任务要求"读论文并整理成笔记/卡片/条目"，且需要说明每条结论出自原文何处时使用；不适用于需要跨文献比较或推断未报告内容的综述写作。
---

# 文献总结与结构化笔记

给定一份科研论文 PDF（或 `.md`/`.txt` 文本材料），产出四类东西：**对得上**的章节笔记（按论文自己的章节树与论证顺序，不套通用摘要模板）、**留得住**的论文卡片（研究问题、数据、方法、前提与条件、主要发现、结论、局限七字段）、**找得回**的锚点（每条笔记带页码、区块 id、bbox 与原文引文 `quote`）、**用得上**的可检索条目（`notes.json`、`card.json`、`anchors.csv`、`notes.md` 四视图同步）。

本 Skill 采用 **三阶段锚定混合工作流（3-stage Anchored Hybrid Workflow）**：脚本负责确定性的版面还原、章节树构建、图表索引、基线抽取与严格核验；Agent 在基线之上做语义精炼（提升概括质量、补全条件/结论、知识点去重与图表锚定），同时保持 `quote`、`block_id`、`page`、`bbox` 逐字不变，最后通过 `--sync` 同步全部视图并经 `notes_check.py` 强制核验。

## 何时使用

- 要把论文变成按章节组织的阅读笔记，而不是一段压缩摘要；
- 要一份可并排比较的论文卡片（同一领域多篇论文用同一组字段）；
- 要每条结论都能回到原文某页某块，评审或合作者可以核对；
- 要一份可继续加工的结构化结果（JSON + CSV + Markdown 同步视图）。

不适合：跨文献综述、需要推断原文未报告内容的写作。原文没写的，本 Skill 留空并写进 `uncertainties.json`，不补造。

## 三阶段工作流（推荐执行顺序）

脚本路径以当前已安装 Skill 目录为准（在评测/容器环境中通常为 `/skills/weekly-skill/src/cli.py`，本地开发为 `src/cli.py`）：

### Stage 1：确定性解析与基线抽取

```bash
python /skills/weekly-skill/src/doctor.py                                  # 依赖自检（仅 pymupdf 为必需）
python /skills/weekly-skill/src/cli.py --case /input/case.json --out /app/output
```

直接给 PDF 或 `.md`/`.txt`（不写 `case.json`）：

```bash
python /skills/weekly-skill/src/reproduce.py paper.pdf --out out
```

如需跳过图块裁剪以加速解析，可加 `--no-figures`。

### Stage 2：Agent 语义精炼（保留原文锚点）

在 Stage 1 产物基础上，依次阅读：
1. `/input/task.md` 与 `/input/case.json`（重点核对 `output_contract` 要求的全部字段与交付格式）；
2. `/app/output/outline.md`、`/app/output/fulltext.md`、`/app/output/tables/*.md` 与 `/app/output/uncertainties.json`。

然后直接精炼 `/app/output/notes.json`：
- 改进 `card`（`research_question` / `data` / `method` / `conditions` / `findings` / `conclusions` / `limitations`）与 `sections` 中 `text` 的可读性与综合凝练；
- 补全前提/方法条件（`conditions`）、核心结论（`conclusions`），并对 `knowledge` 去重、核对 `figures_and_tables` 图表锚点；
- **硬约束**：每条笔记必须保留逐字原文 `quote` 以及对应的 `block_id`、`page`、`bbox`；改写 `text` 时不得引入原文该块中不存在的数值。

### Stage 3：视图同步、严格核验与合同验收

```bash
python /skills/weekly-skill/src/cli.py --sync --case /input/case.json --out /app/output
python /skills/weekly-skill/src/notes_check.py --out /app/output
```

- `--sync`（也支持 `python /skills/weekly-skill/src/notes_build.py --sync --out /app/output`）读取精炼后的 `notes.json`，确定性重新生成 `notes.md`、`card.json`、`anchors.csv` 并刷新 `uncertainties.json` 与 `result.json`，确保多视图 100% 一致；
- `notes_check.py` 对每条笔记执行完整 `quote` 匹配、页码一致性核验与数值词边界核验，必须保证 `problem_count == 0`；
- 最后检查 `/app/output/result.json`，确认所有 `output_contract` 键已正确填充在顶层且无遗漏（`contract_fields_unmapped` 为空）。

## 输入与输出

| 输入 | 说明 |
|---|---|
| `/input/case.json` | 案例描述；读取 `case_id`、PDF/文本路径与 `output_contract` 字段名。缺少时按输入目录扫描 PDF 或 `.md`/`.txt` |
| `/input/*.pdf`（或 `.md`/`.txt`） | 案例材料；无 PDF 时自动回退到 `.md`/`.txt` 或 `case.json` 内联文本 |
| `/input/task.md` | 题面；交付要求以它为准 |

| 输出 | 内容 |
|---|---|
| `notes.md` | 人读版：论文卡片 + 章节笔记 + 图表索引 + 知识点，每条带页码与区块 id |
| `notes.json` | 全量结构：`card`、`sections[]`、`figures_and_tables[]`、`knowledge[]`、`notes[]`、`stats` |
| `card.json` | 七字段论文卡片（含 `conditions` 与 `conclusions`），字段定义见 `references/fields.md` |
| `anchors.csv` | 笔记索引：`note_id, kind, section, page, block_id, chars, text_head` |
| `uncertainties.json` | 未报告字段、OCR 页、无文字层页、缺锚点条目、引文不一致等，逐条给出处置建议 |
| `outline.md` | 论文章节树（页码、块数） |
| `fulltext.md` | 按阅读顺序还原的正文，页边界标 `<!-- page N -->` |
| `parsed.json` | 解析中间结果：块级 bbox、字号、栏号、阅读序 |
| `evidence.csv` | 块级证据表，供独立复核 |
| `run_report.json` | 版本、统计、自检结果 |
| `result.json` | 按 `output_contract` 装配并提升映射键至顶层；映射不到的字段列入 `contract_fields_unmapped`，不填占位值 |

## 处理流程

1. **版面与阅读顺序**：复用 `src/layout.py`，从长正文块推断栏带，通栏元素作分段器，栏内自上而下；无稳定栏结构时退回 XY-cut。扫描页在系统安装了 `tesseract` 时自动触发 OCR 回退（标记 `"ocr": true` 并记入 `uncertainties.json`）。
2. **章节树**：`src/structure.py` 按字号、加粗与中英文编号模式（含 `一、`、`1、`、`第X章`）判层级，同时识别居中与左对齐期刊标题；行内 `Abstract—`/`摘要：` 及首节前正文归入 `Front Matter / Abstract`，不静默丢弃。
3. **章节笔记**：每个章节取首句作"目的"，其后句子按"论断线索 > 含数值 > 信息量"排序取前 3 条作"要点"，再恢复阅读顺序输出；图题、表题、参考文献条目不参与。
4. **论文卡片**：候选句按章节角色赋先验分，叠加跨学科字段线索权重与中英文自适应长度、题注惩罚，跨字段全局去重，产出七字段卡片（`kind` 使用单数 `finding`/`limitation`/`condition`/`conclusion`）。
5. **图表索引与知识点**：生成 `figures_and_tables` 索引；从非参考文献章节抽取中英文定义（含 `是指`/`定义为`/`称为`）与全半角缩写配对，去重并附带 `section` 与 `bbox`。
6. **同步与核验**：Agent 精炼 `notes.json` 后运行 `--sync` 重生全部视图；`notes_check.py` 执行完整 `quote`、页码与词边界数值核验。
7. **装配**：`result.json` 写入 `status`（`success` / `partial` / `failed`）、`checks`、`limits` 与顶层合同字段。

## 证据与边界

- 每条笔记的 `block_id` 对应 `parsed.json` 中 `pages[].blocks[].id`，`bbox` 为该块坐标，可按页码 + 坐标回原文定位。
- 章节笔记的 `section` 字段保留完整路径（如 `7. Zero-Shot Transfer Experiments / 7.1 …`），父子章节不混淆。
- 卡片字段为空时写空数组，并在 `uncertainties.json` 记为 `field_empty`，说明"原文未见可判定为该字段的句子"，不补写。
- 数值核验按数字边界检查笔记中的数值是否在对应原文块中出现，避免子串误匹配（如 `2` 匹配 `2024`）；语义归属仍需核对。

## 失败与降级

| 情况 | 行为 |
|---|---|
| 找不到 PDF 或文本材料 | `result.json` 写 `status: failed` 与原因，退出码 2 |
| 加密/损坏/空文件 | 捕获打开异常，`status: failed`，`limits` 写明"有打开口令"或"无法作为 PDF 打开" |
| 扫描件（无文字层） | 若本机有 `tesseract`，自动 OCR 恢复文本（标记 `"ocr": true`，`status: partial` 并在 `uncertainties.json` 提示复核数值与公式）；无 `tesseract` 时整篇无文字为 `failed`，部分无文字为 `partial` |
| 章节识别失败 / 存在未映射合同字段 | `status: partial`，`limits` 与 `contract_fields_unmapped` 如实说明 |
| 引文、页码或数值与原文不一致 | `status: partial`，`checks.anchors_ok=false`，明细在 `notes_check` 输出 |
| `case.json` 带 BOM | 以 `utf-8-sig` 读取，不中断 |

## 依赖

Python 3.10+，`pymupdf>=1.23`（必需）；可选 `pdftotext`（无 PyMuPDF 时的回退抽取）、`pillow`（图块重编码）、`tesseract`（扫描页 OCR 回退）。`python src/doctor.py` 逐项确认，可选组件缺失不影响 `ready=true`。

## 示例

`examples/example-case.json` 与 `examples/example-result.json` 为合成示例（非真实论文结果），说明输入字段与 `result.json` 的装配方式；字段含义与锚点格式见 `references/`。
