# 示例

四个示例覆盖主路径与两条失败路径，`python tools/check_examples.py` 会逐个重跑并与 `expected/` 比对。

| 目录 | 输入 | 演示什么 | 退出码 | 结果 |
|---|---|---|---|---|
| `numeric/` | 中文稿件 + BibTeX，目标 GB/T 7714—2015 | 编号错乱重排、DOI 重复合并、预印本与正式版合并、未引用条目 | 0 | `warn` |
| `apa/` | 英文稿件 + RIS，目标 APA 7 | 著者—年制解析、RIS 重复条目、字母序文献表 | 0 | `warn` |
| `endnote/` | 中文稿件 + EndNote `.enw`（中英混排），目标 GB/T 7714 | EndNote 标签解析、中文条目排版、中文词面匹配 | 0 | `warn` |
| `negative/` | 英文稿件 + CSL-JSON，目标 Vancouver | 引用 `[9]` 无对应条目、数字制与著者—年制混用 | 2 | `fail` |
| `edge/` | 稿件 + 空文献库 | 输入不可用时不留半成品 | 3 | `failed` |

## numeric

```bash
python src/cli.py prepare --case examples/numeric/case.json --out /tmp/prep
python src/cli.py finish  --case examples/numeric/case.json --out /tmp/out
```

稿件引用了 `[3] [1,2] [4,5] [3] [6]`，文献库 9 条。库里第 7 条与第 2 条 DOI 相同（大小写与 URL 前缀不同），
第 8 条是第 5 条的 arXiv 版（年份差 1），第 9 条无人引用。处理后：

- 合并 2 条重复，剩 7 条；文献表只列被引的 6 条。
- 编号按首次出现重排：`[3]`→`[1]`、`[1,2]`→`[2,3]`、`[3]`→`[1]`，三处改动记进 `changes.csv`。
- `no_unused_entries` 报 1 条未引用（`Unused2017`），状态 `warn`。

`expected/` 保存了 `manuscript.md`、`bibliography.md`、`changes.csv`、`check.json`、`result.json`。

## apa

`(Zhang et al., 2021)`、`(Li & Zhou, 2019)`、`(Li & Zhou, 2019; Wang et al., 2020)` 三种形态都要正确
拆分成"一条引用 → 一条文献"：分号分隔不同文献，`&` 只是同一篇的两位作者。RIS 里第 6 条与第 1 条
DOI 相同（大小写不同、题名差一个介词），合并后保留作者更完整的一条。

## endnote

EndNote 导出的 `.enw` 里中英文条目混排：`%0 Journal Article` + `%A`/`%T`/`%J` 标签逐条解析，
中文作者名不拆姓/名、按 `literal` 保留。稿件先引 `[2]` 再引 `[1]`，重排后两条对调，
文献表按新编号给出（英文条目在上）。中文引用句与中文题名的匹配用二字组计算重合度，不做整句比对。

## negative

`[9]` 在库里不存在 → `citations_resolved` 不通过、`status: fail`、退出码 2，`[9]` 保持原样不被改写；
句中 `(Smith, 2020)` 与数字标记混用 → `system_consistent` 提醒。两条未被引用的条目一并列出。

## edge

`references: []` → `no_library`，`result.json` 为 `status: failed`，`contract_fields_unmapped` 列出全部
契约键，不产出稿件与文献表。

## 关于 expected/

`expected/` 是**本仓库的回归基线**，不是平台评分结果。比对时丢弃 `generated_at` 字段，其余逐字节比较
（换行统一为 LF）。
