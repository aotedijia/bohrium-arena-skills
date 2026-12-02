# 输入、输出与退出码

## case.json 字段

| 内容 | 字段名（按优先级） |
|---|---|
| 配置 | `config` `configs` `hyperparameters` `hparams` `配置` |
| 日志 | `log` `logs` `run_log` `training_log` `日志` |
| 代码 | `code` `script` `scripts` `source_code` `代码` |
| 数据 | `dataset` `data` `data_note` `data_description` `数据` `数据集` |
| 记录 | `notes` `records` `experiment_notes` `protocol` `说明` |
| 初稿 | `draft` `manuscript` `section` `text` `content` `body` `paper` `草稿` `正文` |
| 材料列表 | `materials` `files` `inputs` `sources` `materials_files` |
| 目录 | `data_dir` `materials_dir` `input_dir` |
| 语言 | `language` `lang` `语言`（缺省按材料中文字符占比判断） |
| 输出契约 | `output_contract` `outputs_contract` `required_outputs` `expected_outputs` `deliverables` `outputs` |

任一字段可以是路径（相对 `case.json` 解析）、内联文本、文本列表或 `{名称: 文本}` 映射。
类型判定先看后缀、再看内容：`.txt` 里带 `epoch 1/…` 会被当作日志，带 `key: value` 多行会被当作配置。

## 产物

| 文件 | 内容 |
|---|---|
| `methods.md` | 六小节正文 |
| `parameter_table.md` | 参数、取值、作用对象、来源 |
| `dataset_table.md` | 数据集、版本、规模、划分、来源 |
| `baseline_table.md` | 基线、版本/预算、来源 |
| `provenance.md` | 底稿每个数值的状态与来源 |
| `repro_checklist.md` | 复现清单 |
| `gaps.md` | 待确认清单 |
| `check.json` | 20 项检查与统计 |
| `result.json` | 契约映射与状态 |
| `qa.md` `sources.json` `uncertainty.json` | 报告、材料来源、待确认项 |

`prepare` 额外写 `elements.json`、`materials-inventory.json`、`worksheet.md`。

## result.json

```json
{
 "case_id": "methods-en-01",
 "status": "pass",
 "language": "en",
 "section": "methods.md",
 "summary": {"params": 30, "steps": 5, "baselines": 1, "gaps": 0, "conflicts": 0,
             "numbers": 17, "aligned": {"match": 17}},
 "counts": {"gaps": 0, "conflicts": 0, "numbers": {"match": 17}},
 "contract_fields": {"methods_section": "methods.md", "...": "..."},
 "contract_fields_unmapped": [],
 "limits": ["..."]
}
```

契约字段按整词映射（`methods` 不会吞掉 `metrics`），未匹配的键留在 `contract_fields_unmapped`。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | `pass` 或 `warn` |
| 1 | `--strict` 下的 `warn` |
| 2 | `fail`（有阻断） |
| 3 | 输入不可用：`no_case` / `no_materials` / `bad_case` |

退出码 3 时 `result.json` 仍会写出：`status: failed`、`error.code`、`error.message`，
`contract_fields_unmapped` 列出全部契约键，便于平台判断缺什么。

## 运行环境

仅 Python 标准库（3.8+）。TOML 在 3.11+ 用 `tomllib`，更低版本走内置简化解析。
入口 `src/reproduce.py`（等价于 `finish`），示例自检 `tools/check_examples.py`。
