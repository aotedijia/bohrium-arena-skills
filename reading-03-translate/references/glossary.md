# 术语表格式与维护

## 文件格式

`glossary.csv`（UTF-8，逗号分隔）：

```csv
term,count,kind,full,zh,locked
SAM,179,abbreviation,Segment Anything Model,SAM,true
Segment Anything,16,phrase,,分割一切,true
ground truth,29,phrase,,真值,false
```

| 列 | 含义 | 谁填 |
|---|---|---|
| `term` | 原文术语 | `prepare` |
| `count` | 出现次数（缩写为词频，短语为出现段落数） | `prepare` |
| `kind` | `abbreviation` 或 `phrase` | `prepare` |
| `full` | 缩写对应的全称 | `prepare` |
| `zh` | 中文译名 | **调用方填写** |
| `locked` | 是否已锁定 | `finish` 自动维护 |

## 候选怎么来的

- **缩写**：正则匹配"大写开头的词组 (2–6 个大写字母)"，允许 `for / of / and / the` 等连接词，因此 `More Inclusive Annotations for People (MIAP)` 能整体识别。
- **短语**：统计 2–3 词组合，要求至少出现在 3 个段落、首尾不是功能词、不出现在首页作者区；命中标题/摘要的候选加权，因为领域词多在那里首次出现。

候选只是起点，长尾术语需要人工补。补法是直接在 CSV 末尾追加一行，`zh` 填好即可。

## 一致性怎么强制

`finish` 调用 `checks.py` 时，对每个已锁定的术语做如下判断：

1. 该段的 `src` 中是否出现该术语（词边界匹配，大小写不敏感）；
2. 若出现，译文里是否有锁定译名——**或者**原文术语本身被保留（模型名、方法名的常见处理）；
3. 两者都没有，记 `glossary_miss`。

这条规则的好处是：不强迫把 `SAM` 译成中文，但强迫全篇统一——要么处处用译名，要么处处保留原文，不允许一半一半。

## 一名多词检测

同一中文名绑定两个不同英文术语时（例如 `image` 与 `picture` 都译成"图像"，但它们在原文里是不同概念），`glossary.duplicates` 会列出冲突：

```
「图像」同时对应 image 与 picture
```

出现在 `result.json.limits` 中。处理方式是合并术语（若同义）或改用不同译名（若不同义）。

## 复用

`glossary_locked.csv` 是定稿术语表，可直接给同领域下一篇论文使用：

```bash
cp glossary_locked.csv next-paper/glossary.csv   # 保留 term/zh，清空 count
```

注意：`count` 列只用于排序，不参与核验，旧值不影响正确性。

## 常见问题

| 问题 | 处理 |
|---|---|
| 术语表里的词在译文中被拆开（"图像 分割"） | 中文不需要空格；核验按子串匹配，空格会破坏匹配，译文中不要插入空格 |
| 缩写同时是全称的一部分（SAM / Segment Anything Model） | 两条都锁，缩写保留原文、全称给译名 |
| 人名被当作术语 | 只出现在首页的候选已被排除；仍误入时把 `zh` 留空即可不参与核验 |
