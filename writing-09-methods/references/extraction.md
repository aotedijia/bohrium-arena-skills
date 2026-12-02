# 抽取规则

材料形态不同，抽取方式也不同。共同约束是**每个值带行号**，因为后面的对齐与溯源都要用它。

## 配置

格式判定先看后缀，再看内容：行首是 `{`/`[` 且能整体 JSON 解析 → JSON；出现 `[section]` 且 `=` 行 ≥2 → TOML；
否则按 YAML 缩进解析。**内联配置没有文件名，必须靠内容判定**——把 TOML 当 YAML 读会只拿到零散键名，
这一点在探测里踩过。

| 格式 | 解析方式 | 键的归一 |
|---|---|---|
| YAML | 缩进解析：嵌套映射、`- ` 列表、内联 `[a, b]`、`#` 注释 | 去引号、按别名表归一 |
| JSON | `json.loads` + 递归展平为点号键 | 同上 |
| TOML | 3.11+ 用 `tomllib`；3.8–3.10 用 `[section]` + `key = value` 简化解析 | 同上 |
| INI | `configparser`，行号按同名键回查 | 同上 |
| `KEY=VALUE` | 逐行正则 | 同上 |

归一示例：

```
train.lr              -> lr
optimizer.learning_rate -> lr
data.splits.train     -> train_split
preprocess.patch_size -> patch_size
eval.primary_metric   -> primary_metric
```

前缀 `train/training/data/eval/evaluation/model/optim/optimizer/preprocess/args` 会被剥离；
剥离前先查完整别名表，所以 `data.name` 仍归到 `dataset` 而不是 `name`。

## 日志

按行抽取，保留行号：

- `key=value`、`key: value`：`epoch=3`、`lr=0.001`、`loss=0.42`。
- 版本：`torch==2.1.2`、`torch 2.1.2+cu121`、`cuda 12.1`、`python 3.10.13`。
- 设备：`NVIDIA A100`、`Tesla V100`、`TPU v4`、`RTX 4090`。
- 设备数量：`x4`、`4 GPU`（记 `device_count`）。
- 种子：`seed = 42`、`manual_seed(42)`。
- 命令：含 `--` 或 `.py`/`.sh` 的行（避免把 `[INFO] python 3.10.13 ...` 当命令）。
- commit：`commit 7f3c2a1`、`git rev-parse` 输出。
- epoch 行：`epoch 3/120 loss=0.61 dice=0.64`，末轮指标进入 `metrics`。

## 代码

- `add_argument("--lr", type=float, default=0.001)` → `lr = 0.001`（跨行时向后看 3 行）。
- 模块常量 `SEED = 42`、`PATCH_SIZE = 96`。
- `manual_seed(42)`、`np.random.seed(42)`。

## 数据说明

CSV/TSV 取首行列名与数据行数，作为数据集规模；列名进入 `dataset.columns`。JSON 列表按条目数计。

## 合并材料

有时材料不是分开的文件，而是一份带 ``` 代码块的说明文档（`config.yaml`、`train.log`、初稿都在同一份 .md 里）。
处理方式：代码块 ≥2 个时按块切开，每块按内容判类型（`def`/`import` → 代码，`epoch`/时间戳 → 日志，
≥3 行 `key: value` → 配置），块外的散文作为初稿。块名记为 `文件#block1`、`文件#prose`，仍可回指。

## 解析失败

自定义格式（比如段落式的实验记录）不会被硬猜：`sources.json` 记录 `status` 与失败行，
`prepare` 的 `materials-inventory.json` 里 `errors` 列出原因，正文把对应要素标为待确认。
