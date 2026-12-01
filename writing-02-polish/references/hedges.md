# 限定强度模型

润色最隐蔽的错误不是语法，是把"可能相关"写成"导致"。本文件说明强度如何分级、如何比较、哪些情况会误判。

## 四级

| 层级 | 名称 | 英文标记 | 中文标记 |
|---|---|---|---|
| 3 | 强断言 | `prove` `demonstrate` `establish` `confirm` `reveal` `conclusively` `always` `never` `all` `must` `will` `unequivocally` | 证实 证明 必然 完全 所有 从未 总是 确定 |
| 2 | 中等证据 | `show` `find` `observe` `report` `detect` `estimate` `support` `demonstrate`（描述性用法） | 表明 显示 发现 观察到 估计 |
| 1 | 试探 | `may` `might` `could` `suggest` `indicate` `appear` `seem` `likely` `possible` `approximately` `in part` `preliminary` `tends to` `unclear` `cannot be excluded` `limited` `modest` | 可能 或许 有望 提示 初步 部分 似乎 尚需 有待 相关 在一定程度上 |
| 0 | 无标记 | 直陈句，无认识论副词 | 直陈句 |

`0` 不是最弱：`The panel predicted response.` 的断言强度接近 `We observed that …`，因此比较时把 `0` 记作 2.0 分，`1` 记 1.0 分，`2` 记 2.0 分，`3` 记 3.0 分。这样：

- `0 → 1`（加 `may`）= 削弱（weakened）
- `1 → 0`（删 `may`）= 加强（strengthened）
- `0 → 2`（加 `we observed`）= 不变（kept）
- `2 → 3`（`show` → `prove`）= 加强
- `3 → 1`（`prove` → `suggest … may`）= 削弱

## 否定降级

`does not demonstrate`、`cannot confirm`、`no evidence that … proves` 不是强断言而是阴性结果，匹配到否定词时按 1 级计。否定窗口为标记前 18 个字符内出现 `not` `no` `never` `neither` `nor` `cannot` `without`。

## 中文处理

中文按词匹配，不使用分词器。以下情况会被计为 1 级但语义未必是试探，需要人工判断：

- `相关`：`与预后相关` 是统计相关，不是因果；若原文是因果表述，改写时不得升级为"导致"。
- `提示`：`结果提示` 属于 1 级；`提示了新的机制` 若指作者自己的推断，仍是 1 级。
- `显著`：统计显著（`P < 0.05`）与语义显著不同，本模型不计入 3 级，避免把统计表述误判为过强断言。

## 必须在记录中声明的情形

| 原文 | 改后 | 声明 |
|---|---|---|
| `proves that X drives Y` | `indicates that X may drive Y` | `weakened` + `needs_human` |
| `X is associated with Y` | `X predicts Y` | `strengthened` + `needs_human`，通常应回退 |
| `may improve outcomes` | `improves outcomes` | `strengthened` + `needs_human`，通常应回退 |
| `was observed in all patients` | `was observed in most patients` | `weakened`，且量词变化须作者确认 |
| `did not affect survival` | `had no effect on survival` | `kept`（否定范围未变） |

## 常见误判

- **跨句指代**：`This suggests …` 的强度取决于上一句，单句打分可能偏低。
- **双重否定**：`not unlikely` 实际是弱肯定，模型按 1 级处理，需人工确认。
- **引用他人的强断言**：`As shown by Smith et al., X proves Y` 中的 `proves` 属于转述，降级会改变对原文的忠实度，应保留并在 `reason` 注明。
- **方法学套语**：`we determined the IC50` 中的 `determine` 是实验操作，不是结论强度；出现在方法段时按 0 级处理为宜。
- **`significant`**：不进入强度词表；统计显著与语义显著混用应由 `diagnose` 的 `absolute`/`overclaim_verb` 规则提示，而不是强度检查。

## 加词不等于加强

以下改动保持 2 级不变，属于语域调整而非强度调整：`show` → `demonstrate`（描述性）、`found` → `observed`、`suggest` → `indicate`。它们在词表中同级，核验不会阻断，但 `changes.csv` 的类型应写 `register` 而非 `hedge`。
