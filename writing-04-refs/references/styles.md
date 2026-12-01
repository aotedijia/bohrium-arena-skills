# 输出格式规则

五种目标格式，实现在 `src/styles.py`。格式选择由 `style` 字段决定，未给时按任务描述猜，都猜不到则用
GB/T 7714—2015。

| 键 | 名称 | 制式 | 文献表排序 | 作者上限 | 超出后 |
|---|---|---|---|---|---|
| `gbt7714` | GB/T 7714—2015 | 数字 | 出现顺序 | 3 | `等` / `et al.` |
| `apa` | APA 7th | 著者—年 | 姓氏字母 | 20 | `et al.` |
| `vancouver` | Vancouver | 数字 | 出现顺序 | 6 | `et al.` |
| `ieee` | IEEE | 数字 | 出现顺序 | 6 | `et al.` |
| `nature` | Nature | 数字 | 出现顺序 | 1 | `et al.` |

别名：`gb` `gbt` `gb/t 7714` `国标` → `gbt7714`；`apa7` `apa-7` → `apa`。

## 字段摆放

**GB/T 7714—2015**

```
[序号] 主要责任者. 题名[文献类型标志]. 刊名, 年, 卷(期): 起止页码. DOI.
```

- 文献类型标志：期刊 `[J]`、专著 `[M]`、论文集/会议 `[C]`、学位论文 `[D]`、报告 `[R]`、电子资源 `[EB/OL]`、
  数据集 `[DB/OL]`、其他 `[Z]`。中文条目用中文标志表，英文条目用英文表（`preprint` 英文记 `EB/OL`、中文记 `Z`）。
- 西文作者姓全大写、名缩写不加点：`SMITH JA`；中文作者照录。
- 三位以上作者取前三位加 `等` / `et al.`。
- 专著：`出版地: 出版者, 年.`；缺出版地时只写出版者。

**APA 7th**

```
Author, A. A., & Author, B. B. (2020). Title of article. Journal Name, 12(3), 45–67. https://doi.org/10.xxxx
```

- 姓在前、名缩写带点，`&` 连接最后一位，两位作者也保留逗号：`Li, N., & Zhou, M.`。
- 年份进圆括号；页码范围用 en dash。
- DOI 写成完整 URL。

**Vancouver**

```
1. Smith JA, Lee K. Title of article. Journal Name. 2020;12(3):45-67. doi:10.xxxx
```

**IEEE**

```
[1] J. A. Smith and K. Lee, "Title of article," Journal Name, vol. 12, no. 3, pp. 45–67, 2020, doi: 10.xxxx.
```

**Nature**

```
1. Smith, J. A. & Lee, K. Title of article. Journal Name 12, 45–67 (2020).
```

## 缺失字段

任何格式下，缺失的字段不补造：正文里用 `--` 占位，并在 `bibliography` 的 `warnings` 中记一条
`字段缺失，输出中出现 -- 占位`；该计数进入 `check.json` 的 `stats.bib_warnings`。宁可让读者看到空位，
也不让一个编造的卷号混进文献表。

## 引用标记

数字制标记由 `styles.citation_token` 生成：

- 连续 3 个及以上压缩为区间：`[1,2,3,4]` → `[1-4]`；恰好 2 个连续号展开：`[1,2]`。
- 不连续号用逗号连接，升序。
- 区间连接符默认为 `-`（GB/T、Vancouver、IEEE、Nature 一致）。

著者—年制标记不生成、不改写，只核对。

## 只列被引条目

文献表只输出正文引用到的条目。未被引用的条目仍保留在 `library.json` 与 `bibliography.bib` 中，
并在 `check.json` 的 `no_unused_entries` 与 `qa.md` 中点名，由作者决定删除还是补引。
