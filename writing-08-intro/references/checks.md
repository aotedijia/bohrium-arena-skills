# 校验项

`src/checks.py` 共 21 项，另有 `schema` 结构错误单列。blocking 不通过即 `status: fail`、退出码 2；
warning 只提醒（`--strict` 下退出码 1）。

## Blocking（8 项）

| id | 通过条件 | 不通过时的含义 |
|---|---|---|
| `sections_complete` | 背景、≥2 组相关工作、空白、贡献四部分齐全 | 结构缺块 |
| `background_sourced` | 每条背景论断要么带 `refs`，要么 `kind: "author"` | 有论断既无出处也未声明为作者判断 |
| `groups_compared` | 每个分组都有 `comparison` | 分组只是罗列，没有比较结论 |
| `gap_from_cited_work` | `gap.from` 非空且都出现在相关工作的 `works[].ref` 里 | 空白没有依据，或依据没在前文出现 |
| `contributions_evidence` | 每条贡献的 `evidence` 锚点都能在材料中找到 | 锚点指向材料里不存在的图表/章节 |
| `contribution_numbers` | 贡献条目中的数值都能在材料中找到 | 数值可能是编的 |
| `citations_resolved` | 正文中所有 `[@id]` 都能解析 | 引用标记悬空 |
| `refs_exist` | 结构化引用（refs/from/works.ref）都在文献库里 | 引用了库里没有的条目 |

## Warning（13 项）

| id | 提醒什么 | 判据 |
|---|---|---|
| `background_problem` | 背景是否点出具体问题 | 出现 `不足/受限/尚未/难以/缺乏/不一致/however/limited/lack` 一类词 |
| `no_empty_framing` | 是否有空转铺垫 | 匹配「随着……发展」「受到广泛关注」「plays an important role」等 10 种套话 |
| `groups_comparable` | 每组是否有 ≥2 项工作 | 只有一项工作无法横向比较 |
| `dimensions_shared` | 同一 `dimension` 下是否有 ≥2 组 | 每个维度只有一组时无从比较 |
| `gap_linked_to_limitations` | 空白是否复述了所引工作的局限 | 空白与 `gap.from` 对应工作的 `limitation` 有共享实词 |
| `gap_has_contrast` | 空白段是否有转折/推论连接 | 出现 `然而/但/因此/尚未/however/therefore` 等 |
| `reference_coverage` | 文献库是否被用尽 | 有未被引用的条目（可能是冗余，也可能是漏引） |
| `citation_placement` | 引用是否贴在论断句内 | 标记落在句末标点之后、或只在段末孤立出现 |
| `refs_marked_in_text` | 声明过的引用是否在正文标出 | `refs` 里有、正文既无 `[@id]` 也无著者—年写法（`works[].text` 留空时由渲染器插入标记，不在此列） |
| `citation_form` | 引用形式是否与目标制式一致 | 数字制里出现著者—年，或反之 |
| `numbers_in_material` | 背景与空白中的数值能否在材料中核对 | 找不到的数值（可能引自他人工作，需在文献中可查） |
| `no_unsupported_absolutes` | 是否有未加证据的绝对化表述 | `首次/最优/完全/显著优于/first/state-of-the-art/significantly better` |
| `language_consistent` | 语言是否与目标一致 | 中文目标：中文字符占比 ≥0.25；英文目标：≤0.15 |

## 空白与局限的关联度

`gap_linked_to_limitations` 用词面重合度：把空白文本与 `gap.from` 所列工作的 `limitation` 拼在一起，
分别取实词集合（英文按词、中文按二字组），计算 `|共享| / |空白实词|`。有共享即通过，重合度写进提醒文本。
它只能发现"空白与前人局限毫无词面联系"，无法判断空白是否真的成立——那需要读文献。

## 绝对化与套话为什么只提醒

这两种都是**语域问题**而不是事实错误：`首次提出` 在有优先权证据时是对的，`近年来受到广泛关注` 在综述里
也可能合适。规则只能看到词，看不到证据，所以给出命中片段交作者判断，由 `lint.py` 的
`EMPTY_FRAMING` 与 `ABSOLUTE` 两张表维护。

## 数值核对

`lint.numbers` 先从文本中剥离引用括号（避免把 `(Zhang et al., 2021)` 的年份当结果），再抽取数字与单位；
`lint.number_in_paper` 在材料中按"同值、前后不接数字"匹配，`0.78` 与 `0.780` 视为相同。
贡献条目中的数值缺失是 blocking，背景与空白中的缺失是 warning，因为后者常引自他人工作。
