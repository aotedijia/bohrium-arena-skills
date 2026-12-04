---
name: nanopublication-claims
description: 把论文段落拆成可独立判断真假的科研断言，绑定最小证据片段与页码/区块锚点，并按 nanopublication 结构导出为 TriG（assertion/provenance/pubinfo）。当任务要求"把文献结论转成机器可读知识单元""每条断言给出原文依据""输出 RDF 或 nanopublication"时使用；不适用于跨文献知识融合或需要推断原文未陈述内容的场景。
---

# Nanopublication：断言与证据

把一段论文正文变成若干条**各自可判断真假**的断言，每条断言带四样东西：主体、受控关系词、客体、原文证据片段（含页码与区块号）。再按 nanopublication 的四图结构导出 TriG，使下游程序可以直接解析、逐条回溯。

拆解由模型完成（语义判断），约束与校验由脚本完成（类型、证据子串、重复、序列化）。这样分工的原因：断言粒度与关系方向是语义问题，脚本判不准；而"证据是否真在原文里""关系方向是否反了""结构是否合规范"是机械问题，模型容易糊弄、脚本一查就露。

## 何时使用

- 要把论文的结论转成可逐条核验的知识单元，而不是一段摘要；
- 需要每条断言回到具体页、具体块、具体引文；
- 需要导出 RDF/TriG，供知识图谱、问答或数据管线直接消费；
- 需要在导出前拿到一份"哪些断言证据不足/过宽/重复"的清单。

不适合：跨文献事实融合、需要推断原文未陈述的内容、纯图表结论（图内信息无法作为文本证据）。

## 工作流（五步）

```bash
SKILL=/skills/weekly-skill          # Skill 安装目录；本地运行时换成实际路径

# 0. 先读题面与合同：明确目标断言范围与 output_contract
cat /input/task.md
cat /input/case.json

# 1. 起草：PDF（或 .txt/.md/内联文本回退）-> claims.json（草稿，含证据锚点）+ parsed.json
python "$SKILL/src/cli.py" prepare --case /input/case.json --out /app/output

# 2. 筛选、拆分、删噪与精修：保留约 10-25 条高价值原子断言，确保保留项均为 draft=false
python "$SKILL/src/claim_io.py" show --out /app/output --count 15 --drafts
python "$SKILL/src/claim_io.py" apply --out /app/output --patch /app/work/patch.json
python "$SKILL/src/claim_io.py" validate --out /app/output

# 3. 校验 + 序列化：validation.json / nanopubs.trig / claims.csv / uncertainties.json / result.json
python "$SKILL/src/cli.py" finish --case /input/case.json --out /app/output

# 4. 若 validation.json 仍有 blocking 项，修正 patch 后再次运行 apply 与 finish
```

`patch.json` 支持四种操作（键为 claim id）：

```json
{
  "c007": {
    "relation": "achieves",
    "subject": {"label": "SAM", "type": "method"},
    "object":  {"label": "high-quality masks from one point", "type": "result"},
    "qualifiers": {"condition": "single point prompt", "scope": "zero-shot"},
    "confidence": {"basis": "§7.1 与表 2 报告", "level": "high"}
  },
  "c003": {"_drop": true},
  "c005": {
    "_split": [
      {"id": "c005a", "text": "Method A improves F1 by 3%.", "relation": "improves",
       "object": {"label": "F1 (+3%)", "type": "metric"}},
      {"id": "c005b", "text": "Method A reduces latency by 20%.", "relation": "reduces",
       "object": {"label": "latency (-20%)", "type": "metric"}}
    ]
  },
  "c101": {
    "text": "Table 2 reports 91.4% top-1 accuracy on ImageNet.",
    "subject": {"label": "top-1 accuracy", "type": "metric"},
    "relation": "has_value",
    "object": {"label": "91.4%", "type": "value"},
    "evidence": {"quote": "91.4% top-1 accuracy on ImageNet", "page": 6, "table_id": "t2", "type": "direct"},
    "confidence": {"basis": "Table 2", "level": "high"}
  }
}
```

字段级合并：编辑已有 id 时只需提交改动的字段（自动置 `draft: false`）；`_drop: true` 删除低价值/噪声草稿；`_split` 将复合句拆为多条原子断言（默认继承原证据锚点）；新 id（如 `c101`）可补充图表题注或遗漏的关键结论。

## 输入与输出

| 输入 | 说明 |
|---|---|
| `/input/case.json` | 案例描述；读取 `case_id`、PDF 路径与 `output_contract` |
| `/input/*.pdf` | 论文 |
| `task.md` | 题面 |

| 输出 | 内容 |
|---|---|
| `claims.json` | 断言集：`id`、`assertion_id`、`text`、`subject`、`relation`、`object`、`qualifiers`、`evidence`、`confidence`、`draft` |
| `validation.json` | 逐条核验结果：`blocking`（不可用）与 `warnings`（需人工看） |
| `nanopubs.trig` | 通过核验的断言，按 nanopublication 四图结构序列化 |
| `claims.csv` | 供人工通读的表格视图（含完整引文、`section`、`evidence_type` 与核验状态） |
| `uncertainties.json` | 局限性、未通过/草稿断言与 OCR 提示（自动映射到 `uncertain/limit/caveat` 合同字段） |
| `parsed.json` | 解析中间结果，证据锚点的对照表 |
| `result.json` | 按 `output_contract` 装配并提升至顶层；含 `status`、`stats`、`checks`、`limits` |

## 断言结构

| 字段 | 取值 | 说明 |
|---|---|---|
| `subject` | `{label, type}` | 类型取自 13 个受控实体类型 |
| `relation` | 16 个受控关系之一 | 见 `references/relations.md` |
| `object` | `{label, type}` | 关系决定允许的类型组合 |
| `qualifiers.condition` | 自由文本 | 使断言成立的前提（提示方式、数据划分、温度…） |
| `qualifiers.scope` | 自由文本 | 适用范围（零样本、单数据集、某语言…） |
| `evidence.quote` | 原文子串 | 必须是所引区块原文的子串（去空白后比对） |
| `evidence.page` / `block_id` | 整数 | 页码与区块号，回原文用 |
| `evidence.type` | `direct` / `inferred` | 直接陈述还是推论 |
| `confidence.basis` | 自由文本 | 依据（哪一节、哪张表、哪个实验） |

## 核验口径

**阻断项**（不通过则不写入 TriG）：缺字段、关系不在词表、主体/客体类型与关系不匹配、证据引文不是所引区块原文的子串、页码与区块不一致、三元组重复。

**提示项**（可写入，但列入清单）：仍标记 draft、句子含多个分句（可能不是最小断言）、含 all/every/only 却无 scope 限定、`confidence.basis` 为空。

**序列化校验**：先做结构自检（图数与括号配对），若环境装有 `rdflib` 则再做一次真实解析并报告三元组与图数。未装 rdflib 时如实写明"仅结构自检"。

## 失败与降级

| 情况 | 行为 |
|---|---|
| 找不到 PDF | `status: failed`，退出码 2 |
| 加密 / 损坏 / 空文件 | `status: failed`，`limits` 写明原因 |
| 扫描件（无文字层） | `status: failed`，不产出无证据的断言 |
| 断言证据找不到 | 该条列入 `validation.json`，不写入 TriG，其余照常导出 |
| 只完成部分断言 | `status: partial`，`stats.accepted/rejected/drafts` 如实计数 |
| 未装 rdflib | 仍在 `limits` 说明"未做 RDF 解析" |

## 依赖

Python 3.10+，`pymupdf>=1.23`；可选 `rdflib`（真实解析 TriG 做二次校验）、`pdftotext`（回退抽取）。`python src/doctor.py` 逐项确认。

## 示例

`examples/` 为合成示例（文件内标注非真实结果）：输入、断言草稿与 `result.json` 的装配方式。字段与关系词表见 `references/`。
