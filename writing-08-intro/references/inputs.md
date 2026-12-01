# 输入、输出与退出码

## case.json 的字段容忍

| 内容 | 字段名（按优先级） |
|---|---|
| 材料 | `paper` `materials` `material` `manuscript` `draft` `text` `content` `body` `正文` `材料` |
| 文献库 | `references` `library` `bibliography` `refs` `bib` `citations` `文献库` `参考文献` |
| 引用格式 | `citation_style` `style` `reference_style` `format` `引用格式` `参考文献格式` |
| 结构 | `introduction` `intro` `sections` `outline` `structure` `draft_intro` |
| 输出契约 | `output_contract` `outputs_contract` `required_outputs` `expected_outputs` `deliverables` `outputs` |

- 材料与文献库可以是内容字符串，也可以是指向 `.md/.txt/.tex/.docx/-.bib/.ris/.json` 的短路径
  （按 `case.json` 所在目录解析）。
- 结构可以内联在 `case.json`（`intro` 字段），也可以用 `--intro` 传文件；都没有时先跑 `prepare` 生成模板。
- 目标格式按包含关系识别：`gb/t`、`gbt`、`7714`、`国标` → GB/T 7714；`apa` → APA 7；`vancouver`、`ieee`、`nature` 同理。

## 输出文件

| 文件 | 内容 |
|---|---|
| `introduction.md` | 四部分正文，`## 1 …` 到 `## 4 …`，每组工作一段、组末比较结论一段 |
| `related_work_matrix.md` | 表格：分组 × （problem/method/data/finding/limitation），附每组比较结论 |
| `contributions.md` | 贡献条目、证据锚点、对应空白 |
| `bibliography.md` | 目标格式文献表（只含被引条目） |
| `citations.json` | 每条引用的位置、原文、解析后的记录 id、缺失情况 |
| `check.json` | 21 项校验 + `schema` 错误、`stats` |
| `uncertainty.json` | 待作者确认项（缺局限、空白未关联、未引用条目等） |
| `sources.json` | 材料与文献库来源、格式、目标格式、外部核验声明 |
| `qa.md` | 人读报告 |
| `result.json` | `case_id`、`status`、`summary`、各产物文件名、契约映射、`limits` |

`prepare` 另外产出 `materials-inventory.json`、`refs.json`、`intro.template.json`、`worksheet.md`，不改材料。

## result.json

```json
{
 "case_id": "example-intro-en-01",
 "status": "pass",
 "summary": {"background": 3, "groups": 2, "works": 6, "dimensions": 2, "contributions": 3,
              "refs_total": 6, "refs_cited": 6, "coverage": 1.0, "words": 612},
 "introduction": "introduction.md",
 "contract_fields": {"introduction": "introduction.md", "...": "..."},
 "contract_fields_unmapped": [],
 "limits": ["..."]
}
```

契约映射按整词匹配（`matrix` 不会误落到 `introduction`），未匹配的键留在 `contract_fields_unmapped`，
不填占位值。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | `pass` 或 `warn` |
| 1 | `--strict` 下的 `warn` |
| 2 | `fail`（有 blocking） |
| 3 | 输入或结构不可用（`no_paper` / `no_library` / `no_intro` / JSON 损坏） |

退出码 3 时仍会写 `result.json`：`status: failed`、`error.code`、`error.message`、`detail`，
并在 `contract_fields_unmapped` 列出全部契约键，便于平台判断"缺什么"，而不是给出一份空引言。

## 运行环境

仅 Python 标准库（3.8+），无网络、无第三方包。入口 `src/reproduce.py`（等价于 `finish`），
交互路径 `src/cli.py prepare|finish|check`，示例自检 `tools/check_examples.py`。
