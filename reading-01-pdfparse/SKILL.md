---
name: literature-document-parsing
description: 把科研 PDF 解析成可复核的结构化结果——按版式还原阅读顺序，抽取章节层级、图表题注、表格网格与参考文献，并为每一段文字保留页码、区块坐标与文本指纹。当任务要求"读 PDF 并给出依据"（多栏论文、复杂表格、扫描件、公式符号、章节树）时使用；不适用于需要理解图表科学含义的推理任务。
---

# 文献文档解析

给定一份科研 PDF，产出四类东西：**可继续处理的正文**（顺序正确、不串栏、不混页眉页脚）、**结构**（标题/章节树/图表题注/参考文献）、**证据**（每块的页码、坐标、字符指纹）、**边界说明**（哪些页没读出来、哪些表没还原）。全部由确定性脚本完成，不依赖模型调用，因此同一份 PDF 重复运行结果一致。

## 何时使用

- 需要把论文正文按阅读顺序导出，供后续翻译、问答、知识抽取使用；
- 需要章节树、图表题注、表格式数据，而不是一段"看起来像全文"的文本；
- 需要说明结论来自哪一页、哪一块，评审可以回原文核对；
- 需要区分"读出来了"与"读不出来"，而不是靠猜补齐。

不适合：要求解释图表科学含义、跨文献推理、或对扫描件做高精度 OCR（本 Skill 只检测并如实标注无文字层页面）。

## 快速开始

```bash
python src/doctor.py                 # 依赖自检，缺什么会给出安装命令
python src/cli.py --case /input/case.json --out /app/output
python src/selfcheck.py --out /app/output --pdf /input/paper.pdf
```

无 `case.json` 时直接给 PDF：

```bash
python src/parse_document.py paper.pdf --out out
```

## 输入与输出

| 输入 | 说明 |
|---|---|
| `/input/case.json` | 案例描述；从中读取 `case_id`、PDF 路径与 `output_contract` 字段名 |
| `/input/*.pdf` | 案例材料；无 `case.json` 指路时按目录扫描 |
| `task.md` | 题面；以其中的交付要求为准 |

| 输出 | 内容 |
|---|---|
| `parsed.json` | 页 → 块（页码、bbox、栏号、阅读序、字号、加粗、数学标记）、章节树、题注、表格、图块、参考文献 |
| `fulltext.md` | 按阅读顺序拼接的正文，页边界以 `<!-- page N -->` 标注 |
| `outline.md` | 章节树，附页码与块数 |
| `evidence.csv` | 每个正文块一行：页码、栏、序、bbox、字符数、文本 sha1、前 60 字 |
| `tables/*.md` | 表格式数据（带框线的表格）；无框线表格保留为正文行，另存裁剪图 `tables/*.png` 并记入 `table_images` |
| `figures/*.png` | 图块裁剪，用于人工核对 |
| `run_report.json` | 版本、统计、自检结果、限制 |
| `equations.json` / `equations.md` | 公式块：编号、页码、bbox、原文、线性 LaTeX（希腊字母、上下标）；置信度与 `structure: heuristic` |
| `footnotes.json` | 小字号且位于页面下部的脚注块，与正文分离，含页码与 bbox |
| `coverage.json` | 逐页保留字符数、被剔除的页眉页脚字符数、无文字层页、覆盖率 |
| `rubric_coverage.md` | 题面四个关注点（提得全/排得对/拆得清/核得回）到产物的对照 |
| `result.json` | 按案例 `output_contract` 装配；映射不到的字段写 `contract_fields_unmapped`，不填占位值 |

## 处理流程

1. **抽取**（`src/extract.py`）：PyMuPDF 逐页取文本块、图像块与矢量图元，保留 span 级字号、字体与上下标标记；无 PyMuPDF 时退回 `pdftotext -bbox-layout`（按行合并成段后仍做栏带判定），并在报告中降级说明。
2. **去页眉页脚**（`src/layout.py`）：先按页边带 + 纯数字规则粗判，再用跨页重复文本（≥30% 页面同位置同内容）二次确认。
3. **图内文字剥离**：图注标签若被矢量图元覆盖、或落在高密度图元簇内、或是小字号短串，标为 `label` 并排除出正文流——否则坐标轴文字会插进段落中间。
4. **阅读顺序**：从长正文块推断栏带；整宽元素（通栏图、通栏题注）作为分段器；每段内先左栏后右栏、栏内自上而下。无稳定栏结构时退回递归 XY-cut。
5. **结构**（`src/structure.py`）：按字号、加粗与编号模式（`1.`、`1.1`、`A.`、`IV.`）判标题层级；排除 arXiv 边注、旋转边注、图表标签；首页标题与作者区合并为文档标题，不进章节树。
6. **题注与图表**：正则识别 `Figure N` / `Fig. N` / `Table N` / `图 N` / `表 N`，按同页最近图块绑定；表格用 `page.find_tables()` 取单元格，再以"≥3 行 ≥3 列且 ≥12 个非空单元格"过滤掉坐标框、虚线框等假阳性。
7. **参考文献**：定位 `References`/`参考文献` 章节，按编号或作者起始切条，保留页码与 bbox。
8. **自检**（`src/selfcheck.py`）：证据行与块一一对应、章节页码存在、图表文件存在、页数与 PDF 一致。

## 证据与边界

- 每个正文块有稳定 `id`，`evidence.csv` 与 `parsed.json.pages[].blocks[].id` 一致，可直接按 id 回查页码与坐标。
- `checks.coverage` 是块级字符数与 PDF 页面字符数之比；低于 95% 会在 `limits` 中列为待复核项。
- `checks.order_violations` 统计同栏内 y 坐标回跳次数；非零表示需要人工看该页。
- `scanned_pages` 列出无文字层的页；未安装 Tesseract 时只标注、不伪造文字。
- 无框线表格不强行还原网格：题注保留、单元格文本保留在正文流中，并在 `limits` 说明。

## 失败与降级

| 情况 | 行为 |
|---|---|
| 找不到 PDF | `result.json` 写 `status: failed` 与原因，退出码 2 |
| 加密 PDF（需口令） | 不尝试破解；`status: failed`，`limits` 说明"有打开口令" |
| 损坏/空文件 | 捕获打开异常；`status: failed`，`limits` 说明"无法作为 PDF 打开" |
| 单页损坏 | 跳过该页并记入 `warnings` 与 `limits`，其余页照常输出 |
| 无文字层 | 记入 `scanned_pages`，`status: partial`，不编造正文 |
| 表格无框线 | 保留题注与文本行，`tables` 为空并在 `limits` 说明 |
| 字体导致乱码 | `norm_text` 去控制符与连字，异常字符记入 `warnings` |
| `case.json` 带 BOM | 以 `utf-8-sig` 读取，不中断 |

## 依赖

Python 3.10+，`pymupdf>=1.23`；可选 `pillow`（图块重编码）、`pdftotext`（回退抽取）、`tesseract`（OCR，未安装则跳过）。`python src/doctor.py` 会逐项确认。

## 示例

`examples/example-case.json` 与 `examples/example-result.json` 是一组合成的调用示例（非真实论文结果），展示输入字段与 `result.json` 的装配方式。
