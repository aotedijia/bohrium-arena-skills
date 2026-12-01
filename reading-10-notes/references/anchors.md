# 锚点格式与核验

## 1. 锚点由什么构成

一条笔记的锚点是 `(page, block_id, bbox, quote)` 四元组：

- `page`：PDF 页码，从 1 起，与阅读器显示一致；
- `block_id`：文档级正文块编号，按阅读顺序递增，可在 `parsed.json` 的 `pages[].blocks[].id` 找到；
- `bbox`：`[x0, y0, x1, y1]`，单位 point，原点在页面左上角；
- `quote`：该块中被选中的原始句子。

回原文的三条路径，任选其一：

```bash
# 1) 按 block_id 查坐标
python -c "import json;d=json.load(open('out/parsed.json'));b=[x for p in d['pages'] for x in p['blocks'] if x['id']==301][0];print(b['page'], b['bbox'])"

# 2) 按 anchors.csv 的 note_id 找行
grep '^17,' out/anchors.csv

# 3) 直接翻 PDF 第 page 页，按 bbox 定位
```

`bbox` 是该块的包围盒，不是句子包围盒。若一页有多个句子来自同一块，`block_id` 相同、`bbox` 相同，靠 `quote` 区分。

## 2. 为什么要 block 级而不是页面级

页面级锚点（"第 5 页"）在双栏页面上不足以定位：一页可能有两栏、十几个段落、若干图注。块级锚点把范围缩到一段，配合 `quote` 可以逐字核对。这是"找得回"与"给了个页码"的区别。

## 3. 核验规则

`python src/notes_check.py --out out` 做两项检查：

**引文一致性**：把 `quote` 与 `block_id` 对应块的原文做**去空白后**的字符串包含比较。去空白是因为 PDF 抽取会在连字符、换行处产生空格差异，这属于排版噪声，不属于内容差异。

**数值一致性**：用正则 `\d+(\.\d+)?` 抽出 `quote` 中的数字，逐个检查是否出现在该块原文中。用于发现改写时被改动的数字（如把 97.1% 写成 97%）。

输出：

```json
{ "ok": true, "notes": 155, "checked": 155, "problems": [], "problem_count": 0 }
```

`problem_count > 0` 时：

- `result.json.status` 变为 `partial`；
- `checks.anchors_ok` 为 `false`；
- `uncertainties.json` 增加 `quote_mismatch` 条目，指向需复核的条数。

## 4. 改写后怎么办

允许改写 `text`，但 `quote` 与 `block_id` 必须保留原值。改写流程：

1. 读取 `notes.json`，改 `text`；
2. 原样写回（不要动 `quote` / `block_id` / `page`）；
3. 运行 `notes_check.py`。

若改写引入了原文没有的数字或术语，`problem_count` 会上升，据此定位到具体条目。这是把"改写自由"限制在"可核验"范围内的机制：允许你写得更顺，但不允许写出原文没有的事实。

## 5. 已知边界

- 同一句话被 PDF 拆成两个块时，`quote` 只覆盖其中一块，另一块需另行引用；
- 断词连字符（`highresolution` 这类）按抽取结果原样保留，`notes_check` 的去空白比较能吸收空格差异，但不修复缺失的连字符；
- 表格单元格内的文字若被还原为正文行，其 `block_id` 指向该表格块，`bbox` 为整表范围；
- 图内文字标记为 `label`，不产生笔记，因此不存在对应锚点。
