# 输出字段说明

## parsed.json

| 字段 | 类型 | 含义 |
|---|---|---|
| `source.file` | str | 输入文件名 |
| `source.sha256_16` | str | PDF 内容指纹，用于确认复核的是同一份文件 |
| `source.pages` | int | 页数 |
| `source.engine` | str | `pymupdf` 或 `pdftotext`（回退） |
| `title` | str | 首页识别出的文档标题，多行标题已合并 |
| `stats` | obj | 正文主字号、行高、文本块数、字符数、图像块数 |
| `pages[].blocks[]` | obj | 正文块，见下表 |
| `sections` | tree | 章节树，节点含 `id/title/level/page/bbox/blocks/children` |
| `captions` | list | 题注：`kind`(figure/table)、`number`、`page`、`bbox`、`linked_bbox` |
| `tables` | list | 表格：`rows/cols/non_empty_cells/bbox/markdown_file/caption` |
| `table_images` | list | 无框线表格的裁剪图：`page/bbox/png/caption/method=image` |
| `figures` | list | 图块：`page/bbox/png/caption` |
| `references` | list | 参考文献条目：`text/page/bbox` |
| `checks` | obj | 覆盖率、顺序回跳、证据块数、图表计数 |

### 块字段

| 字段 | 含义 |
|---|---|
| `id` | 全局序号，按阅读顺序递增；页眉页脚为 `null` |
| `page` | 页码，从 1 开始 |
| `bbox` | `[x0, y0, x1, y1]`，PDF 坐标系（原点左上） |
| `column` | 栏带序号，单栏为 0 |
| `order` | 页内阅读顺序 |
| `text` | 拼接后的段落文本（去连字符、去控制符、连字展开）；识别为单元格网格的块按行列还原，行间换行 |
| `size` | 块内主字号 |
| `bold` | 是否过半字符加粗 |
| `math` | 是否命中数学字体或数学符号密集 |
| `furniture` | 是否被判为页眉页脚 |

## evidence.csv

每行一个正文块，列：`block_id, page, column, order, x0, y0, x1, y1, chars, text_sha1, text_head`。

- `text_sha1` 是块文本前 16 位 sha1，用于确认证据与正文一致；
- `text_head` 是前 60 字，便于人工定位；
- 行数与 `parsed.json` 中非空 `id` 的块数相同，`selfcheck.py` 会校验。

## result.json

由 `emit.py` 生成，基础字段：

| 字段 | 含义 |
|---|---|
| `case_id` | 来自 `case.json` 的 `case_id`/`id`/`case`，缺省用文件名 |
| `status` | `success` / `partial` / `failed` |
| `artifacts` | 产物相对路径列表 |
| `checks` | 与 `parsed.json.checks` 相同 |
| `limits` | 本次运行的边界说明 |
| `contract_fields_unmapped` | `output_contract` 中无法映射的字段名；仅在存在时出现 |

`output_contract` 的每个字段按名称片段映射：`parsed/document/structure` → `parsed.json`；`section/outline/toc` → `outline.md`；`fulltext/text` → `fulltext.md`；`evidence/provenance` → `evidence.csv`；`table` → `tables/`；`figure/image` → `figures/`；`title`、`pages`、`status`、`uncertain/criteria` 直接取值。映射不到时写字段名到 `contract_fields_unmapped`，**不填占位符**。

## run_report.json

| 字段 | 含义 |
|---|---|
| `generated_at` | UTC 时间戳 |
| `source` | 同 `parsed.json.source` |
| `stats` / `checks` | 统计与自检 |
| `scanned_pages` | 无文字层页码列表 |
| `warnings` | 抽取层告警（如回退到 pdftotext） |
| `limits` | 结果边界 |
