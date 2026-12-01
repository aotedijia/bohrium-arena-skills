# 文献文档解析 Skill

面向科研 PDF 的确定性解析器：正文按版式顺序还原，章节、图表、表格、参考文献结构化，每块文字可回指页码与坐标。

## 目录

```
SKILL.md              给 Agent 的主说明（触发条件、流程、边界）
src/
  cli.py              入口：读 case.json -> 解析 -> 写 result.json
  parse_document.py   编排：抽取 -> 结构 -> 图表 -> 证据 -> 输出
  extract.py          文本/图像/矢量抽取，图内标签剥离
  layout.py           页眉页脚、栏带检测、阅读顺序、行拼接
  structure.py        标题层级、章节树、题注、参考文献
  tables.py           表格网格与 markdown 导出
  emit.py             按 output_contract 装配 result.json
  selfcheck.py        成品自洽检查
  doctor.py           依赖自检
  util.py             文本规范化与哈希
references/           算法细节、输出字段、故障对照
examples/             合成示例（非真实结果）
```

## 用法

```bash
python src/doctor.py
python src/cli.py --case /input/case.json --out /app/output
python src/selfcheck.py --out /app/output --pdf /input/paper.pdf
```

只给 PDF：

```bash
python src/parse_document.py paper.pdf --out out
```

## 判定规则（摘要）

- **栏带**：以行数 ≥3、宽度占页宽 22%–62% 的正文块聚类左边界；两簇以上视为多栏。
- **分段**：宽度 ≥72% 页宽且高度不超过 45% 页高的块（通栏图、通栏题注）作为分段器。
- **顺序**：段内先左栏后右栏，栏内自上而下；无栏结构时用递归 XY-cut。
- **标题**：编号模式或字号 ≥1.08×正文且加粗；arXiv/doi 边注、旋转边注、图表内小字不计。
- **表格**：`find_tables()` 结果需 ≥3 行、≥3 列、≥12 个非空单元格，否则视为坐标框或图内网格丢弃；无框线表格虽不还原网格，但按 y 坐标把单元格行还原成行文本，并在 `table_images/` 存裁剪图与题注。
- **图内文字**：被图元覆盖、落在密集图元簇内、或小字号短串，判为 `label`，不进正文流。

## 实测（两篇公开论文，本机）

| 论文 | 页数 | 版式 | 字符覆盖 | 章节 | 表格 | 图块 | 顺序回跳 |
|---|---|---|---|---|---|---|---|
| Segment Anything (arXiv 2304.02643) | 30 | 双栏 + 通栏图 | 97.1% | 32 | 1 | 21 | 0 |
| MatterGen (arXiv 2312.03687) | 56 | 单栏 + 附录 | 97.6% | 59 | 2 | 12 | 0 |

上述为开发期回归数据，不是平台固定案例的成绩。

## 已知限制

- 无框线表格不重建网格，仅按 y 坐标还原行文本并保留裁剪图（`table_images`）；
- 跨页续表不自动合并且不保证列对齐；
- 扫描件只检测、不 OCR（未装 Tesseract 时不伪造文字）；
- 三栏及以上版式、竖排文本、公式结构还原不在当前范围，公式仅按原字符保留并标记 `math`；
- 图内小字并入图块，若评审要求图内文字逐字提取，需另行 OCR；
- 无 PyMuPDF 时退回 `pdftotext -bbox-layout`：页数、字符覆盖与栏序仍可用，但字号/加粗信息丢失，章节层级判定变粗。

## 依赖

Python 3.10+、`pymupdf>=1.23`；可选 `pillow`、`pdftotext`、`tesseract`。
