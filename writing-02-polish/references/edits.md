# 编辑记录规范

一条记录 = 一次局部修改。粒度决定可核验性：一句一条，写不出"改了哪几个字"就无法复核。

## 字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `unit_id` | 是 | 工作表句 id，`p03s02` = 第 3 段第 2 句 |
| `kind` | 是 | `grammar` `terminology` `register` `clarity` `concision` `hedge` `structure` `format` `translation` `number` `citation` |
| `before` | 二选一 | 原文片段，必须在原句中出现；区分大小写 |
| `after` | 是 | 改后片段，必须出现在改后句中 |
| `reason` | 是 | 改了什么、为什么改、语义为什么不变 |
| `hedge_change` | 建议 | `kept` / `strengthened` / `weakened`；强度变化必须声明 |
| `needs_human` | 可选 | `true` 时进入 `uncertainty.json` 的人工确认清单 |
| `insert_after` | 二选一 | 插入用：锚点文本，`after` 插在锚点之后 |
| `unit_text` | 二选一 | 整句重写：整句新文本，标为 `rewrite` 并在核验中单列 |
| `note` | 可选 | 给作者看的补充说明 |

`before` 与 `insert_after` 二选一；`unit_text` 单独使用。三者都给时以 `unit_text` 为准。

## 应用顺序

按文件行序应用，每句维护一个游标：下一条从上一处改动的末尾继续查找，避免同一片段被反复替换。找不到时回退到全句查找并标 `out_of_order`，仍找不到则该条进入 `rejected_edits`，核验 `edits_applied` 阻断。

## 写得好的记录

```json
{"unit_id": "p03s01", "kind": "grammar", "before": "a 8-week", "after": "an 8-week",
 "reason": "eight 以元音音素开头，冠词用 an；8 本身未改", "hedge_change": "kept"}
```

```json
{"unit_id": "p04s01", "kind": "hedge",
 "before": "which proves that TP53 mutation drives immune evasion",
 "after": "which indicates that TP53 mutation may drive immune evasion",
 "reason": "proves 为过强断言，观察性数据只能 support；改为 indicates … may drive，基因名 TP53 保持原样",
 "hedge_change": "weakened", "needs_human": true}
```

```json
{"unit_id": "p02s01", "kind": "terminology", "before": "single cell RNA-seq",
 "after": "single-cell RNA sequencing (scRNA-seq)",
 "reason": "三种写法合并为术语表首选形式，并在此处首次定义；后文只用缩写",
 "hedge_change": "kept"}
```

## 写得差的记录

| 反例 | 问题 |
|---|---|
| `"before": "整句原文", "after": "整句改写"` | 整句替换，等于没记录；除非确有必要，否则拆成局部改动 |
| `"reason": "更通顺"` | 无法复核；要写具体误用与依据 |
| `{"before": "was analyzed", "after": "was analysed"}` 但未说明期刊拼写 | 未说明依据，且同一篇内可能混用两种拼写 |
| 把 `0.78` 改成 `0.81` 并标 `kind: number` | 数值变化一律阻断，除非作者明确要求更正并接受人工复核 |
| 一条记录里同时改语法、术语和语序 | 无法判断哪部分导致了语义变化；应拆成多条 |

## 整句重写

仅在以下情形使用 `unit_text`：原句存在结构性缺陷（悬垂 + 被动 + 指代不明叠加），逐处替换反而更难核对。使用时：

1. 在 `reason` 里列出保留的信息点。
2. 核验会单列该行为 `rewrite`，`changes.csv` 的 `human_review` 置 `yes`。
3. 重写句仍要通过受保护片段、数值、引用与强度检查。

## 拆句与合句

句子数量变化不被禁止，但必须显式：拆句用 `structure` 类型，`before` 取拆分点附近的唯一片段，`after` 写入含句号的新文本。核验的 `edit_budget` 会检查字符长度比（0.5–2.0），超出即提醒。

## 自查

```bash
python src/cli.py check --case case.json --edits edits.jsonl
```

只校验结构（未知句 id、未知类型、缺理由、空改动、未声明的强度值），不写文件，适合批量写完后先跑一遍。
