---
name: methods-section-writer
description: 根据配置文件、训练日志、训练脚本、数据说明与初稿，整理出可复现的方法与实验章节：参数、数据集与划分、步骤、对照基线与复现清单，每个数值标注材料位置，冲突与缺口进入待确认清单。适用于 Methods / Experimental setup 章的补写、改写与自查。
---

# 方法与实验章节写作

方法与实验章节的失败方式不是"写得不顺"，而是**写得太顺**：为了段落流畅补出一个看起来合理的数值、
把两处不同的配置合成一个"大概"，或者把三种设置压成一句话。本 skill 的取舍是：先抽取、再对齐、
再渲染；每个数值带材料位置；冲突不裁决；缺口写成问题交作者确认。

## 什么时候用

- 有一批材料（`config.yaml`、`train.log`、`run.py`、数据说明、初稿），需要整理成方法与实验章节。
- 初稿里已经有数值，需要核对是否与配置/日志一致。
- 需要交付参数表、数据与划分表、对照实验说明与复现清单。
- 投稿前自查：种子、硬件、版本、命令、划分是否齐全。

## 输入

| 内容 | 识别的字段名（任一） | 说明 |
|---|---|---|
| 配置 | `config` `configs` `hyperparameters` `hparams` `配置` | YAML / JSON / TOML / INI / `KEY=VALUE`；可为路径或内联文本 |
| 日志 | `log` `logs` `run_log` `training_log` `日志` | 训练日志：`key=value`、epoch 行、版本、设备、命令、commit |
| 代码 | `code` `script` `scripts` `source_code` `代码` | 取 argparse 默认值、模块常量、`manual_seed` |
| 数据 | `dataset` `data` `data_note` `数据` | 数据说明或 CSV/TSV（取列名与行数） |
| 初稿 | `draft` `manuscript` `section` `text` `草稿` `正文` | 已有初稿；步骤与限制从它的列表项与句子里取 |
| 其他材料 | `materials` `files` `inputs` `sources` | 路径列表（含 `.pdf`/`.docx`/`.yaml`/`.json`/`.toml`/`.log`/`.py`/`.csv`）；按后缀与内容判类型 |
| 目录 | `data_dir` `materials_dir` `input_dir` | 目录下所有可读文件（含 `.pdf`） |
| 任务说明 | 同目录 `task.md` / `task.txt` 或 `task` 字段 | 自动读取；决定学科体裁、目标期刊/会议风格与特定交付要求 |
| 合并材料 | 任意 `materials`/`text` 字段中含 ≥2 个 ``` 代码块 | 按块内容拆成配置/日志/代码，块外散文作为初稿 |
| 输出契约 | `output_contract` `deliverables` `outputs` | 逐字段映射到产物并提升至 `result.json` 顶层 |

任一项可缺；全部为空时以 `status: failed`、退出码 3 结束，并写出 `result.json`（保留 `case_id`）。

## 三步工作流

技能脚本位于 `/skills/weekly-skill/src/cli.py`（若在本地仓库运行则为 `src/cli.py`）。

### 第一步：读取输入与抽取（`prepare`）

1. 先阅读 `/input/case.json` 与同目录 `/input/task.md`（若存在），并检查全部输入材料（包括配置、日志、代码、数据表与 PDF/DOCX 文献或实验记录）。
2. 运行 `prepare` 生成结构化抽取结果与工作表：

```bash
python /skills/weekly-skill/src/cli.py prepare --case /input/case.json --out /app/work
```

`prepare` 写出 `elements.json`（抽取结果，可编辑）、`materials-inventory.json`（材料清单与解析统计）和 `worksheet.md`（已抽取参数、待补要素、底稿数值对照）。

### 第二步：按学科与目标体裁起草/润色 `methods.md`

结合 `/input/task.md` 的学科背景、目标期刊/会议要求与 `/app/work/elements.json`，撰写或润色可直接投稿的 `/app/output/methods.md`：

- 保留六小节结构（`## 1` 至 `## 6`），语言与目标语种一致，不混入另一语种的模板标签。
- **只使用材料中可核验的数值**（或作者确认的值），不凭空补值、不平滑冲突。
- 材料缺失的必要信息显式标注 `【待确认：…】`（英文写作可用 `[to confirm: ...]`）。
- **不向非机器学习研究强塞 ML 占位符**：若为湿实验、化学、生物、物理或临床研究且材料无训练信号，不要硬塞 `optimizer`/`lr`/`batch_size`/`epochs` 的待确认项。

### 第三步：对齐、出表与自检（`finish --methods`）

```bash
python /skills/weekly-skill/src/cli.py finish \
  --case /input/case.json \
  --out /app/output \
  --methods /app/output/methods.md \
  [--elements /app/work/elements.json]
```

传入 `--methods` 时，`finish` 会保留你撰写的 `methods.md` 正文，对其全部数值执行 `align.py` 对齐核验，生成全部配套表（`parameter_table.md`、`dataset_table.md`、`baseline_table.md`、`provenance.md`、`repro_checklist.md`、`gaps.md`、`qa.md`），并写出一致的 `check.json`、`uncertainty.json`、`sources.json` 与 `result.json`。随后检查 `check.json`（确认无阻断项、冲突与缺口一致）与 `result.json`（确认 `output_contract` 字段已提升至顶层）。

也可单独运行检查：

```bash
python /skills/weekly-skill/src/cli.py check --case /input/case.json [--methods /app/output/methods.md] [--elements /app/work/elements.json]
```

## 章节结构

渲染按六小节固定顺序，与题面的六类要素一一对应：

1. **数据与划分**：数据集名称、版本、规模、训练/验证/测试比例或数量。
2. **方法步骤**：有序步骤；来自配置的 `pipeline/steps/stages` 或初稿的编号列表。
3. **训练与评测设置**：优化器、学习率、批大小、轮数、权重衰减、种子、重复次数、硬件、软件版本、指标。
4. **对照实验**：基线名称、版本、是否同预算、指标。
5. **复现清单**：代码版本、运行命令、软件环境、种子、数据获取方式、硬件。
6. **限制条件**：具体失效场景与适用范围。

缺失的要素不静默补空：正文写 `【待确认：<要素>】`，并在 `gaps.md` 里给出问题与应查看的材料位置。

## 抽取规则

- **配置**：格式按后缀先判、再按内容判（`[section]`+`=` → TOML，行首 `{`/`[` 且能 json 解析 → JSON，
  其余按 YAML）；内联配置同样适用。YAML 按缩进解析（嵌套映射、`- ` 列表、内联 `[a, b]`），
  TOML 走 `tomllib`（3.8–3.10 用简化解析），INI 走 `configparser`，其余按 `KEY=VALUE`。
  键名按别名归一：`train.lr`、`learning_rate`、`optim.lr` → `lr`；`data.splits.train` → `train_split`。
- **日志**：`key=value` 与 `key: value` 逐行抽，保留行号；另有版本（`torch==2.1.2`、`torch 2.1.2`）、
  设备（`NVIDIA A100`）、`seed`、命令（含 `--`/`.py`）、commit、epoch 记录与末轮指标。
- **代码**：`add_argument("--lr", default=0.001)`、`SEED = 42`、`manual_seed(42)`，均带行号。
- **数据**：CSV/TSV 取列名与行数，作为数据集规模。

## 数值对齐

底稿里的每个数值都会分类：

| 状态 | 含义 | 处理 |
|---|---|---|
| `match` | 材料中存在同值 | 可写 |
| `drift` | 该句指向的量在材料里有别的取值 | **阻断**；正文该步标注"与材料不一致" |
| `unsourced` | 材料里找不到 | 警告；若引自文献需在正文注明出处 |

比较时处理千分位、百分数与小数（`78%` 与 `0.78` 视为同一量），但**百分数等价只用于划分与指标**，
否则硬件数量 `4` 会被误当成 `400`。数值与量名的关联要求同句相邻（`batch size 8` 成立，
`Runs were executed on 4` 不成立）。

## 冲突与确认

同一量在不同材料给出不同取值时，`elements.conflicts` 记录全部取值与位置，`gaps.md` 生成一条问题；
若该量会被正文引用，检查 `conflicts_resolved` 阻断。裁决方式：在 `elements.json` 里只保留一个取值并标
`"author_confirmed": true`（或删掉另一处并说明）。

作者补的要素同样标 `author_confirmed`：正文照常渲染，来源列显示 `author-confirmed`，
`params_sourced` 视为通过。

## 检查

共 20 项，6 项阻断：

| 类型 | 检查项 |
|---|---|
| blocking | `sections_present` `params_sourced` `conflicts_resolved` `numbers_aligned` `split_math` `steps_present` |
| warning | `conflicts_declared` `missing_seed` `missing_hardware` `missing_versions` `missing_command` `missing_dataset_version` `missing_repeats` `metric_named` `limitation_specific` `baseline_comparable` `draft_unsourced` `gap_count` `duplicate_steps` `language_consistent` |

明细与阈值见 `references/checks.md`。

## 输出

| 文件 | 内容 |
|---|---|
| `methods.md` | 六小节正文，缺失处为 `【待确认：…】` |
| `parameter_table.md` | 参数、取值、作用对象、来源（`file:line`） |
| `dataset_table.md` | 数据集、版本、规模、划分、来源 |
| `baseline_table.md` | 基线、版本/预算、来源 |
| `provenance.md` | 底稿每个数值 → 状态与来源 |
| `repro_checklist.md` | 代码版本、环境、命令、种子、数据、硬件 |
| `gaps.md` | 待确认清单（要素缺失、取值冲突、数值不一致） |
| `check.json` | 20 项检查与统计 |
| `result.json` | `case_id`、`status`、统计、产物、契约映射、限制 |
| `qa.md`、`sources.json`、`uncertainty.json` | 人读报告、材料来源、待确认项 |

## 退出码

| 码 | 含义 |
|---|---|
| 0 | `pass` 或 `warn` |
| 1 | `--strict` 下的 `warn` |
| 2 | `fail`（有阻断） |
| 3 | 输入不可用（无 case、无材料、JSON 损坏） |

## 边界

- 不联网、不读论文：材料外的数值只能来自作者确认。
- 不判断实验设计是否合理，只检查要素齐全、数值可回溯、划分自洽、冲突是否裁决。
- 不重写作者的句子：初稿的步骤按原文保留，只在数值与材料冲突时标注。
- 自定义配置格式会在 `sources.json` 记录解析失败行，不猜测取值。

## 最小示例

```bash
python src/cli.py finish --case examples/en/case.json --out /tmp/out
# {"status": "pass", "params": 30, "steps": 5, "gaps": 0, "blocking": 0, "warnings": 0}
```

`examples/en`（英文，nnUNet 分割）、`examples/zh`（中文）、`examples/negative`（学习率与材料不一致、
划分合计 1.1、Dice 无来源）三份示例由 `python tools/check_examples.py` 复现并与 `expected/` 比对。
