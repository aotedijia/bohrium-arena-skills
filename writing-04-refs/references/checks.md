# 校验项说明

`finish` 结束前在 `src/check.py` 里跑 9 项检查，结果写入 `check.json`：

```json
{"status": "warn", "blocking": [...], "warnings": [...], "checks": [{"id": ..., "status": ..., "detail": ...}], "claims": [...], "stats": {...}}
```

`status` 取值：`pass`（全过）、`warn`（有 warning，退出码 0）、`fail`（有 blocking，退出码 2）。
`strict` 模式下 warn 也返回 1。

## Blocking

| id | 通过条件 | 不通过时的信息 |
|---|---|---|
| `citations_resolved` | 每个引用标记的每个目标都能落到条目 | 未匹配的键/编号/姓氏+年份 |
| `citation_unambiguous` | 同作者同年只命中一条 | 命中的多条记录 id |
| `no_duplicate_numbers` | 同一处引用不重复指向同一条目 | 原标记与解析结果 |
| `numbering_continuous` | 新编号从 1 开始、连续、按首次出现非降序 | 实测顺序、缺失编号 |
| `bibliography_written` | 文献表非空 | — |

## Warning

| id | 提示内容 | 处理建议 |
|---|---|---|
| `no_unused_entries` | 文献库中零引用的条目 | 删除，或补引 |
| `system_consistent` | 正文混用数字制与著者—年制，或与目标格式不符 | 统一制式 |
| `metadata_complete` | 缺题名/作者/年份的条目 | 补全或从库中移除 |
| `claim_support` | 引用句与所引文献题名无词面重合 | 复核该句引文是否指对了文献 |

## claim_support 的算法与限度

实词集合：`[A-Za-z][A-Za-z\-]{2,}` 与连续中文（≥2 字），去掉停用词表（`STOP`，约 90 个高频学术词）、
纯数字与非字母符号。分数 = |引用句实词 ∩ 题名实词| / |题名实词|。

- ≥ 0.30 → `lexical_match`
- ≥ 0.15 → `weak`
- 否则 → `no_overlap`（记为 warning）

正文语言与题名语言不一致（一句含中文、一条题名全拉丁）时记 `not_comparable`，不计分也不告警——
中英混排的稿子里，这个分数没有解释力。

它衡量的是"这句话和这条文献的题名有没有共同词汇"，**不判断引文是否真的支持论断**。综述性引文
（"多项研究报道了类似现象[3]"）本来就会得低分，这时的正确动作是回原文核对，而不是改句子凑词。

## stats

```json
{"occurrences": 5, "records": 7, "cited": 6, "unused": 1, "missing": 0, "ambiguous": 0,
 "claims_weak": 0, "claims_checked": 6, "numbers": 6, "bibliography": 6, "bib_warnings": 0}
```

- `occurrences`：正文引用标记处数（一处多号算一处）。
- `references`：解析出的条目引用次数。
- `cited`：被引用到的唯一条目数；`records` 是去重后的条目数。
- `claims_checked` 含 `not_comparable` 行。
