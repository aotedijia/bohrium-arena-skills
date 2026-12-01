# 输入形态、段落 ID 与降级

文献包的形态没有被完全规定，`src/material.py` 因此做形态识别而不是固定解析。识别结果写入 `corpus.json.notes`，读不通的地方写入 `missing`。

## 识别的 JSON 形态

| 形态 | 例子 | 处理 |
|---|---|---|
| 顶层数组 | `[{...}, {...}]` | 每个元素当作一篇 |
| 容器键 | `{"papers": [...]}`、`documents`、`sources`、`materials`、`corpus`、`items` | 取第一个命中的列表 |
| 单篇 | `{"doi": ..., "sections": [...]}` | 当作一篇 |
| 段落为字符串 | `{"sections": [{"title": "Methods", "paragraphs": ["...", "..."]}]}` | 保留章节路径 |
| 段落为对象 | `{"paragraph_id": "p1", "section": "Methods", "text": "..."}` | 优先取自带 ID |
| 段落按键控 | `{"p1": "...", "p2": "..."}` | 键名即 ID |
| 章节嵌套 | `{"sec": [{"title": ..., "sec": [...]}]}` | 递归展开，章节路径用 ` > ` 连接 |

段落字段名识别：文本取 `text` / `content` / `body` / `paragraph` / `value` / `sentence`；ID 取 `paragraph_id` / `paragraphId` / `para_id` / `pid` / `id` / `n` / `index`；章节取 `section` / `section_title` / `sec` / `heading` / `title`。

少于 4 个词的段落跳过（多为小节标题、表注、图注）。跳过的数量体现在 `coverage.paragraphs` 与实际抽取段落的差值上。

## JATS XML

`*-publisher.xml` 逐层走 `body/sec/p`，章节路径取各级 `<title>` 拼接，段落 ID 取 `<p id="...">`；没有 `id` 时按 `sec{n}-p{m}` 派生。行内公式、上下标被线性化（`itertext()`），这与题面"正文行内公式/上下标被线性化"一致；原始 XML 保留在输入目录供核对，脚本不写回。

`<table-wrap>`、`<fig>` 跳过：图内数值没有文本证据，不抽为 VALUE。

## 段落 ID 的优先级

1. 材料自带 ID → `id_source: provided`
2. JATS XML 的 `<p id>` → `jats-provided`
3. JSON 段落与 XML 段落按正文匹配（去空白后相等）取回 ID → `jats-provided`，并在 `notes` 记录匹配了几段
4. 都没有 → 按 `S1-<section>-<n>` 派生，`id_source: derived`

题面规定位置是"组织方 JATS 段落 ID，不是实际 PDF 页码"。派生 ID 会在 `id_source` 中标明来源，不会冒充出版方 ID；报告里也不出现"第几页"这种本包没有的信息。

## 根元数据的绑定

`case.json` 根上的 `doi` / `title` / `authors` 只属于第一篇：

- 根 DOI 与某个来源的 DOI 相同 → 题名与作者只绑定到该来源；
- 根 DOI 与任何来源都不匹配 → 不套用，`notes` 写明"未套用根题名/作者"；
- 根上没有 DOI → 不按位置猜，`notes` 写明。

这条规则是为了避免把第一篇的题名挂到第二篇上——一旦挂错，后续所有引用都会指错文献。

## 元数据来源

`corpus-manifest.json` 的条目按 `source_id`、DOI 或文件名匹配到来源，补齐 DOI、作者、许可证、哈希。匹配不上就留空，并在 `missing` 里列出"缺少 DOI/作者"。不用默认值填充，也不从别处推断。

## 降级表

| 情况 | 行为 | 读者会看到 |
|---|---|---|
| 输入目录为空 | 退出码 2 | `status: failed`，`limits: 输入缺失` |
| 无可用段落 | 退出码 2 | 同上 |
| 只有一篇可读 | 单篇建图 | `limits` 写明另一篇缺失 |
| 两篇 DOI 相同 | 合并为一篇 | `notes` 记录 |
| 同一篇以两种文件重复出现 | 按 DOI 合并，取段落更多的一份 | `notes` 记录 |
| JSON 与 XML 段落对不上 | 保留派生 ID | `notes` 写明未匹配 |
| 抽取行引文不匹配 | 拒绝该行 | `extraction.json` 记原因 |
| 关系端点不在引文中 | 拒绝该行 | 提示"把引文扩到覆盖两端" |
| 未装 rdflib | 仅结构自检 | `checks.rdf.parsed = null` |

## 不做什么

- 不解析 PDF，不做 OCR，不推断图内数值；
- 不补全缺失的作者、年份、许可证；
- 不把补充材料、临床原始数据的内容当作文本证据；
- 不在没有段落 ID 时编造一个"看起来像出版方"的 ID。
