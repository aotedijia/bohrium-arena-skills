# 输入解析与字段映射

固定案例的 `case.json` 结构事先不可见，加载器按同义词与结构启发式定位内容，并对每种失败给出明确原因。

## 正文定位

按以下顺序取第一个非空结果：

1. 顶层键（按优先级）：`draft` `manuscript` `source_text` `original_text` `text` `content` `body` `paragraphs` `sections` `passage` `abstract` `document` `input_text` `input` `原文` `正文` `稿件` `草稿` `待润色文本`。
2. 递归遍历 JSON，取长度 ≥ 120 且不是路径/URL 的字符串，按"键名优先级 × 长度"排序。

支持的值形态：

| 形态 | 处理 |
|---|---|
| 字符串 | 按空行切段 |
| 字符串数组 | 每项一段 |
| `{id, text}` 数组 | 取 `text`，保留顺序 |
| `{章节名: 正文}` 字典 | 键作为标题，正文作为段落（标题不会被当成句子） |
| 嵌套对象 | 深度 ≤ 6 展开，`text`/`content`/`value` 优先 |

多个候选时选优先级最高者，其余记入 `other_text_fields`，便于核对是否取错。

## 正文来自文件

若 JSON 中没有可用正文，或某个字符串字段是稿件路径，则按以下顺序读文件：

1. JSON 中后缀为 `.md` `.txt` `.tex` `.markdown` `.docx` `.json` 的路径字段（相对 `case.json` 所在目录解析，也接受绝对路径）。
2. 同目录下的稿件文件：优先文件名含 `draft` `manuscript` `paper` `abstract` `text` `chapter` `稿` `正文` 者，其次取体积最大者；`case.json`、`task.json`、`config.json`、`manifest.json` 排除在外。

`.docx` 只读 `word/document.xml`，按 `</w:p>` 分段、剥离标签，保留段落结构，不解析样式、批注、脚注与表格。`.json` 取 `text`/`draft`/`content`/`body` 字段，或把长字符串值按 `键名 + 正文` 拼接。读不到时按 `no_text` 处理，不猜测内容。

## 约束字段

| 语义 | 可接受的键 |
|---|---|
| 体裁 | `genre` `text_type` `document_type` `register` `style` `target_genre` `体裁` `文种` `风格` |
| 读者 | `audience` `readers` `target_audience` `readership` `读者` |
| 目标语言 | `target_language` `output_language` `language` `lang` `目标语言` |
| 期刊 | `journal` `target_journal` `venue` `publisher` |
| 术语 | `glossary` `terminology` `terms` `term_list` `termbase` `术语表` `术语` |
| 交付字段 | `output_contract` `outputs_contract` `required_outputs` `expected_outputs` `deliverables` `outputs` |

体裁缺省时读 `task.md` 前 4000 字，按关键词（abstract/摘要、introduction/引言、methods/方法、grant/基金、response/审稿意见、thesis/学位论文、cover letter/投稿信）判定，都没有则记 `unknown`。

目标语言缺省时按正文 CJK 占比判断：> 0.55 为中文，> 0.15 为中英混排，否则英文。

## 术语表写法

```json
{"glossary": [
  {"preferred": "single-cell RNA sequencing", "abbrev": "scRNA-seq", "alts": ["scRNAseq", "single cell RNA-seq"]},
  {"en": "targeted therapy", "zh": "靶向治疗"},
  {"Cox 回归模型": ["COX 回归模型", "Cox模型"]},
  ["hepatocellular carcinoma", "肝细胞癌"]
]}
```

- `alts` 也接受 `variants` / `alternatives` / `synonyms`，可用字符串（按 `;` `,` `/` 切分）。
- 字典形态 `{术语: 释义}` 视为"首选写法 + 说明"。
- 二元组 `[原文, 译法]` 视为"首选 + 别名"。
- 若同一首选写法或同一缩写出现两次且指向不同概念，记入 `term_conflicts`，进入人工确认清单。

## 输出字段映射

`result.json` 的 `contract_fields` 把案例声明的字段名映射到实际文件，按词元匹配，不做子串匹配（`change_log` 不会误配到 `glossary`）：

| 字段名关键词 | 文件 |
|---|---|
| `polish` `revised` `edited` `final` `text` `润色` | `polished.md` / `polished.tex` |
| `change` `edit` `diff` `log` `修改` `差异` | `changes.csv` |
| `glossary` `terminolog` `术语` | `glossary.json` |
| `verif` `check` `qa` `核验` `自查` | `verify.json` |
| `uncertain` `limit` `human` `不确定` `局限` `待确认` | `uncertainty.json` |
| `source` `evidence` `citation` `来源` `证据` | `sources.json` |
| `report` `summary` `说明` `报告` | `qa.md` |
| `bilingual` `parallel` `双语` `对照` | `bilingual.md`（仅在案例要求双语时生成） |

映射不到的字段列入 `contract_fields_unmapped`，**不填占位内容**。

## 失败码

| 代码 | 含义 | 处置 |
|---|---|---|
| `case_missing` | `--case` 指向的文件不存在 | 检查路径；评测环境为 `/input/case.json` |
| `case_invalid` | JSON 解析失败或顶层不是对象 | 报告原始错误，不猜测内容 |
| `no_text` | 找不到长度足够的正文 | 输出 `failed` 与顶层键清单，退出码 3 |
| `unit_emptied` | 某句被改成空串 | 该条进入 `rejected_edits` |

失败时仍写出 `result.json`，`status: failed`，`contract_fields_unmapped` 列出案例声明的全部字段，便于平台判断缺了什么。

## 格式识别

| 依据 | 判定 |
|---|---|
| 出现 `\documentclass`、`\begin{document}`、`\section{`、`\cite{` | LaTeX，输出 `polished.tex` |
| 出现 `#` 标题或 `- **粗体**` 列表 | Markdown |
| 其他 | 纯文本，输出 `polished.md` |

LaTeX 稿中的 `\begin{equation}`、`\begin{table}` 等环境整块保留，不参与句切分与改写；花括号与 `$` 的平衡在核验中检查。
