# elements.json：抽取结果与作者确认

`prepare` 写出的 `elements.json` 是章节的唯一数据源；`finish --elements` 读它。结构如下。

```json
{
 "params": {"lr": [{"key": "lr", "value": 0.001, "raw": "0.001", "line": 20,
                    "format": "yaml", "source": "config.yaml", "tier": "config"}]},
 "datasets": [{"name": "LIDC-IDRI", "version": "v2.1",
               "splits": {"train": {"value": 0.7, "source": "config.yaml", "line": 5}, "...": {}},
               "size": 888, "columns": ["id", "dice"]}],
 "baselines": [{"name": "U-Net", "version": "2015", "budget": true, "metric": "dice",
                "source": "config.yaml", "line": 31}],
 "steps": [{"text": "Preprocess every CT volume ...", "source": "draft", "line": 3}],
 "versions": [{"name": "torch", "value": "2.1.2+cu121", "source": "train.log", "line": 2}],
 "devices": [{"value": "NVIDIA A100 80GB x4", "source": "train.log", "line": 1}],
 "seeds": [{"value": 42, "source": "train.log", "line": 5}],
 "commands": [{"value": "torchrun --nproc_per_node=4 train.py --config config.yaml", "...": 4}],
 "git": [{"value": "7f3c2a1", "source": "train.log", "line": 3}],
 "metrics": {"dice": [{"value": 0.91, "source": "train.log", "line": 8}]},
 "limitations": [{"text": "the cohort contains nodules larger than 3 mm only", "source": "draft", "line": 12}],
 "conflicts": [{"key": "lr", "values": [{"value": 0.001, "source": "config.yaml", "line": 20},
                                        {"value": 0.01, "source": "train.log", "line": 5}]}]
}
```

## 编辑规则

1. **有来源的值**保持 `source` 与 `line`，不要手改数值；要改就改材料。
2. **作者补的值**：`"source": ""`、`"author_confirmed": true`。正文照常渲染，来源列显示 `author-confirmed`。
3. **裁决冲突**：把 `params.<key>` 收敛为一个条目并标 `author_confirmed`；未裁决的冲突若进入正文会阻断。
4. **列表整体替换**：`steps`、`limitations`、`baselines` 等列表按整体替换处理，不做逐项合并。
5. **不要新增没有出处的数值**：`params_sourced` 会检查；`resolved` 之外的新值等于把编造写进了结构。

## 最小编辑示例

材料里没有重复次数，作者知道是 5：

```json
"params": {"repeats": [{"key": "repeats", "value": 5, "raw": "5", "line": 0,
                        "format": "author", "source": "", "author_confirmed": true}]}
```

渲染后正文里出现 `5 repeats`，`gaps.md` 不再追问重复次数，`provenance.md` 的来源列显示 `author-confirmed`。
