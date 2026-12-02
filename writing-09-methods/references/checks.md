# 检查项

`src/checks.py` 共 20 项：6 项阻断，14 项提醒。阻断意味着正文写了材料不支持的东西；提醒意味着要素缺失或
风格问题，作者可以判断。

## 阻断（6）

| id | 通过条件 | 不通过意味着 |
|---|---|---|
| `sections_present` | 六小节标题都在正文里 | 有整节没写 |
| `params_sourced` | 参数表每行有 `file:line` 来源或标 `author_confirmed` | 有参数不知道从哪来 |
| `conflicts_resolved` | 正文引用的量没有未裁决冲突 | 同一量在材料里有多个取值，正文却只写了一个 |
| `numbers_aligned` | 底稿数值无 `drift` | 初稿的数值与配置/日志不一致 |
| `split_math` | 划分合计为 1（容差 0.02） | 划分比例或数量对不上 |
| `steps_present` | 步骤 ≥ 3 条 | 方法被压成一两句 |

## 提醒（14）

| id | 判据 |
|---|---|
| `conflicts_declared` | 每个冲突都在 `gaps.md` 里出现 |
| `missing_seed` | 日志/配置/代码里有种子 |
| `missing_hardware` | 日志里有设备名（A100/V100/TPU 等） |
| `missing_versions` | 有框架/CUDA/Python 版本 |
| `missing_command` | 有含 `--` 或 `.py` 的命令行 |
| `missing_dataset_version` | 数据集有版本或发布日期 |
| `missing_repeats` | 有重复次数（`repeats`/`runs`/`num_seeds`） |
| `metric_named` | 有评价指标（dice/auc/f1/rmse…） |
| `limitation_specific` | 限制条件含具体触发场景（当/如果/when/fails/失效） |
| `baseline_comparable` | 至少一个基线 |
| `draft_unsourced` | 底稿中材料里找不到的数值（可能引自文献） |
| `gap_count` | 待确认项数量 |
| `duplicate_steps` | 步骤文本无重复 |
| `language_consistent` | 中文目标中文字符占比 ≥ 20%，英文目标 ≤ 10% |

## 阈值与判据细节

- **划分合计**：`train+val+test` 与 1 的差 ≤ 0.02；不给划分时不判失败（但 `missing_*` 与 `gaps.md` 会提示）。
- **数值一致**：`drift` 只在"数值所在句子指向某个量、而材料对该量给出别的取值"时触发；
  单纯在材料中找不到是 `unsourced`（警告），因为可能是引自他人工作的数值。
- **限制条件**：`存在一定局限`、`未来工作` 一类视为套话；`当结节贴胸膜时`、`when the target is smaller than`
  一类视为具体场景。
- **语言**：按中文字符占非空白字符的比例判断，混排稿件常见 5%–15%，不会误报。

## 为什么冲突要阻断

一个章节里 `learning rate 0.001` 与日志里的 `lr=0.01` 同时存在时，读者会按正文复现，然后得到不同的结果。
skill 不去猜哪一个对，也不按"配置文件优先"的惯例裁决——惯例不是证据。阻断后由作者在 `elements.json`
保留一个取值并标 `author_confirmed`，`gaps.md` 里同时留下另一处的出处。
