# 文献总结与结构化笔记 · 使用说明

把论文变成可核对的结构化笔记：章节笔记按论文自身结构生成，五字段论文卡片可横向比较，每条笔记能按页码与区块 id 回原文。

## 安装

```bash
python -m pip install -r requirements.txt     # pymupdf, pillow
python src/doctor.py                          # 逐项确认依赖与回退路径
```

Python 3.10 及以上。没有 PyMuPDF 时会退回 `pdftotext -bbox-layout`：仍能还原双栏顺序，但字号信息丢失，章节判定会变粗，`run_report.json` 会注明引擎。

## 一次完整调用

```bash
python src/cli.py --case /input/case.json --out /app/output
python src/notes_check.py --out /app/output
```

`case.json` 最小形态：

```json
{
  "case_id": "demo-001",
  "pdf": "paper.pdf",
  "output_contract": {
    "notes": "structured notes",
    "card": "paper card",
    "evidence": "anchor table",
    "uncertainties": "limits"
  }
}
```

没有 `case.json` 也可以：

```bash
python src/reproduce.py paper.pdf --out out
```

## 产物怎么读

| 文件 | 谁用 | 怎么用 |
|---|---|---|
| `notes.md` | 人 | 直接阅读；每条要点后面跟着页码与区块号 |
| `notes.json` | 程序 | `sections[]` 按章节，`card` 按字段，`knowledge[]` 按条目 |
| `card.json` | 比较 | 同一领域多篇论文并排看五个字段 |
| `anchors.csv` | 质检 | 按 `block_id` 回 `parsed.json` 取 bbox，或直接在 PDF 里跳页 |
| `uncertainties.json` | 审阅 | 先看这里，再决定哪些字段需要人工补 |

字段定义、取值约定与示例见 [`references/fields.md`](references/fields.md)；锚点格式与核验方法见 [`references/anchors.md`](references/anchors.md)；故障处置见 [`references/failures.md`](references/failures.md)。

## 设计取舍

**抽取式而非生成式。** 每条笔记都取自原文句子，`text` 与 `quote` 初始相同。好处是不会出现原文没有的论断，数值、条件、变量名原样保留；代价是语句偏长、可读性弱于人工摘要。需要更顺的中文时，可由调用方改写 `text`，保留 `quote` 与 `block_id`，然后跑 `notes_check.py`——引文对不上的改写会被判为不通过。

**字段由线索打分而非模板填充。** 卡片五个字段各自有章节先验与线索权重，选择时跨字段去重。这样摘要里的"我们提出…"不会同时被填进研究问题、方法、发现三栏——这是基础模型做同类任务时最常见的退化。

**空值不补。** 原文没有明确报告数据规模、或没有讨论局限时，对应字段为空数组，并写入 `uncertainties.json`。留空可被复核，编造不可。

## 适用范围

适用：单篇英文或中文科研论文（期刊、会议、预印本），含摘要、章节标题、正文段落；双栏与单栏均可；带附录的长文。

不适用：扫描件（无文字层，只能如实报告失败）、竖排文本、三栏及以上复杂版式、以图表为主的短文、需要跨文献综合的综述任务。

## 已知限制

- 章节"目的"取该节首句，若首句是承接上文的过渡句，目的会偏弱；
- 卡片字段是候选句排序结果，个别论文的"局限"会把方法细节误判为局限，需人工扫一眼；
- 数值核验只检查"数字在原文出现过"，不检查语义归属；
- 表格与图片只做定位与裁剪，不进入笔记正文；
- 不处理公式语义，公式按原字符保留并标 `math`。

## 目录结构

```
SKILL.md              触发条件、流程、边界
README.md             本文件
references/
  fields.md           字段字典（卡片、章节、知识点、uncertainties）
  anchors.md          锚点格式与核验规则
  failures.md         故障对照与复核顺序
examples/             合成示例（非真实结果）
src/
  cli.py              入口
  reproduce.py        ARM manifest 入口
  notes_build.py      章节笔记、卡片、知识点、uncertainties
  notes_check.py      引文与数值核验
  parse_document.py   解析编排
  extract.py          文本/图像/图元抽取与回退
  layout.py           页眉页脚、栏带、阅读顺序
  structure.py        标题层级与章节树
  tables.py           表格网格
  emit.py             合同字段装配
  selfcheck.py        产物自洽检查
  doctor.py           依赖自检
  util.py             公共工具
```

## 许可

MIT。
