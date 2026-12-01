# 输入格式与解析

`src/parsers.py` 处理五种输入，`src/io_case.py` 负责从 `case.json` 里把它们找出来。

## 探测顺序

1. 按同义词表在顶层找文献库字段（`references` `library` `bibliography` `bib` `refs` `文献库` …）；
2. 找不到就递归遍历整个 JSON，取第一段含 `@xxx{` 或行首 `TY  - ` 的字符串，或第一个元素含
   `title`/`author` 的对象列表；
3. 字段值是短路径时按 `case.json` 所在目录解析成文件读入。

稿件正文同理，见 `references/inputs.md`。

## BibTeX

- 条目按大括号配对扫描，支持 `@article{...}` 与 `@article(...)`；`@comment`、`@string`、`@preamble` 跳过。
- 字段值支持 `{...}`（可嵌套）、`"..."`、裸值（数字、宏名）三种。
- 字段映射：`journal`/`journaltitle`/`booktitle` → `container`，`number` → `issue`，`address` → `place`，
  `pages` 的 `--` 统一成 `-`。`date` 在缺 `year` 时兜底。
- 条目键保留在 `cite_keys`，供 `\cite{}` 与数字制解析使用。

## RIS

- 记录以 `TY  - ` 开始、`ER  - ` 结束；标签格式 `^([A-Z][A-Z0-9])  - ?(.*)$`。
- `AU`/`A1` 多行累加为作者列表，`KW` 多行累加为关键词；`SP`+`EP` 拼页码。
- `PY` 优先于 `Y1`；`JO`/`JF`/`T2` 依次取刊名。
- 标签表见 `RIS_TYPES`：`JOUR` → 期刊、`BOOK` → 专著、`CHAP` → 章节、`CONF` → 会议、`THES` → 学位论文等。

## CSL-JSON

- 接受单个对象、对象数组，或含 `references`/`items`/`records`/`entries`/`library`/`bibliography`
  列表的对象。
- 年份从 `issued.date-parts[0][0]` 取，缺失时退回 `issued.raw` 前四位。
- 作者从 `author`（缺则 `editor`）取，支持 `{family, given}` 与 `{literal}`。

## 纯文本列表

兜底路径，只在上面几种都不匹配时使用：

- 按行首 `[12]` 或 `12.` 切块，要求块长 ≥20 字符；
- 年份取第一个 19xx/20xx；DOI 用正则抽；作者取第一个句点前的部分按 `;` 切。
- 这类条目 `source` 记为 `text`、`note` 记「字段可能不完整」，`warnings` 会带缺字段提示。
  它适合救急，不适合当作正式文献库。

## 解析失败

- 单条解析异常写进 `parse_errors`，不影响其余条目；全部失败时 `io_case` 抛 `library_unreadable`，
  进程以退出码 3 结束，`result.json` 记 `status: failed` 与错误详情。
- 缺题名/作者/年份/刊名/DOI 不视为失败，记 `warnings` 进入 `metadata_complete` 检查。

## 一个坑

`looks_like` 判断 JSON 用"首字符是 `[` 或 `{`"。像 `library.json` 这种值，先按路径读文件内容再判断，
否则会把文件名当成纯文本条目解析。文件读取失败时退回按字符串内容解析，不抛异常。
