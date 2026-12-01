# 输入与输出约定

## case.json 的字段容忍

平台不保证字段名，`src/io_case.py` 按同义词探测，并记录命中位置（写进 `sources.json`）：

| 内容 | 字段名（按优先级） |
|---|---|
| 稿件正文 | `manuscript` `draft` `text` `paper` `content` `body` `article` `document` `正文` `稿件` `论文` |
| 文献库 | `references` `library` `bibliography` `refs` `bib` `citations` `reference_list` `文献库` `参考文献` `文献表` `引文` |
| 目标格式 | `style` `citation_style` `reference_style` `target_style` `format` `规范` `引用格式` `参考文献格式` |
| 输出契约 | `output_contract` `outputs_contract` `required_outputs` `expected_outputs` `deliverables` `outputs` |

探测规则：

- 稿件：先看同义词字段，值可以是字符串、段落数组、`{text|content|value|body|sentence}` 对象，或指向
  `.md/.txt/.tex/.docx` 的短路径（<400 字符、无换行、后缀在白名单内、文件存在则读入）。
  正文长度不足 10 字符、或内容本身像文献库（`@article{`、行首 `TY  - `、`%A`、`A1`）时跳过该字段。
- 文献库：空值（`""`/`[]`/`{}`）视为未提供，继续找；找不到抛 `no_library`。
- 值形如短路径且文件存在时读文件，否则按字符串内容解析。
- 目标格式按包含关系识别：含 `gb/t`、`gbt`、`7714`、`国标` → GB/T 7714—2015；含 `apa` → APA 7；
  含 `vancouver`、`ieee`、`nature` 同理。于是 `APA（第7版）`、`APA 7th edition` 都能落到 APA。
- 兜底：整份 JSON 里最长的可读字符串（≥60 字符、非 URL/路径、非文献库），仍找不到才报 `no_manuscript`。

## 稿件形态

- 纯文本 / Markdown / LaTeX：按空行分段，段内按 `。！？.!?` 断句；`\documentclass`、`\cite{`、
  `\begin{document}` 任一出现即判为 LaTeX，产出 `manuscript.tex`，否则 `manuscript.md`。
- `.docx`：只读 `word/document.xml`，段落按 `</w:p>` 切，去掉标签、还原五个 XML 实体；
  不读样式、批注、脚注、公式。
- 原稿末尾若已有 `References` / `Bibliography` / `参考文献` 标题（可带 `#`），
  其后的内容整段替换为新文献表；没有则在末尾追加。**LaTeX 稿件例外**：不追加、不替换，
  因为排版由 `\bibliography{}` 与 `.bib` 完成，交付物是 `bibliography.bib` 与独立的 `bibliography.md`。

## 输出清单

| 文件 | 说明 |
|---|---|
| `manuscript.md` / `manuscript.tex` | 重排后的完整稿件 |
| `bibliography.md` | 独立文献表 |
| `bibliography.bib` | 去重后的 BibTeX |
| `changes.csv` / `changes.md` | 引用改动明细 |
| `dedupe.json` / `dedupe.md` | 去重簇与依据 |
| `check.json` | 校验结果 |
| `uncertainty.json` | 待确认事项 |
| `sources.json` | 输入来源、格式、外部核验声明 |
| `qa.md` | 人读报告 |
| `result.json` | 契约映射与统计 |

`prepare` 额外产出 `worksheet.md`、`library.json`、`citations.json`、`case-summary.json`，只读不改稿。

## result.json

```json
{
 "case_id": "...", "status": "pass|warn|fail|failed",
 "summary": {"records": 7, "occurrences": 5, "numbers": 6, "changes": 3, "merged": 2, "unused": 1},
 "manuscript": "manuscript.md", "bibliography": "bibliography.md", "change_log": "changes.csv",
 "contract": {...}, "contract_fields": {...}, "contract_fields_unmapped": [...]
}
```

`contract_fields` 的值是实际写出的文件名，键来自 `output_contract`。匹配用整词（`bibtex` 不会落到
`bibliography` 规则），匹配不上的键留在 `contract_fields_unmapped`，不填占位值。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | `pass` 或 `warn` |
| 1 | `--strict` 下的 `warn`；或 `partial` |
| 2 | `fail`（有 blocking） |
| 3 | 输入不可用（缺稿件、缺文献库、JSON 损坏） |

## 运行环境

只用 Python 标准库，3.8 及以上。无网络、无第三方包。入口 `src/reproduce.py`（等价于 `finish`），
交互路径 `src/cli.py prepare|finish|check`，示例自检 `tools/check_examples.py`。
