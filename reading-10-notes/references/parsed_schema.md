# `parsed.json` 字段字典

解析阶段的全部中间结果写在这一个文件里，后续的笔记构建（`NoteBuilder`）、证据表与
`selfcheck` 都只读它。字段定义于 `src/parse_document.py` 的 `parse()` 返回处，区块记录由
`src/extract.py:block_record()` 生成。

## 顶层

| 字段 | 类型 | 含义 |
|---|---|---|
| `source` | object | 输入标识，见下表 |
| `title` | string | 文档标题（首个书名号/最大字号文本推断） |
| `stats` | object | 页数、区块数、词数等汇总 |
| `scanned_pages` | int[] | 无文字层的页码，需人工 OCR |
| `warnings` | string[] | 解析阶段的告警 |
| `pages` | object[] | 逐页记录，见下 |
| `sections` | object[] | 章节树（按标题层级嵌套，含 `children`） |
| `captions` | object[] | 图表题注与锚定关系 |
| `tables` | object[] | 可还原为网格的表格 |
| `table_images` | object[] | 仅能截图保留的表格区域 |
| `figures` | object[] | 图片与题注、PNG 路径 |
| `references` | object[] | 参考文献条目 |
| `checks` | object | 自检结果，见下 |

## `source`

| 字段 | 含义 |
|---|---|
| `file` | 原文件名 |
| `sha256_16` | 内容指纹前 16 位，用于判断"是否同一份 PDF" |
| `pages` | 页数 |
| `engine` | 解析引擎标识 |
| `error` | 引擎级错误（无则 null） |
| `pdf_metadata` | PDF 内嵌元数据 |

## `pages[]`

| 字段 | 含义 |
|---|---|
| `page` | 1 起的页码 |
| `width` / `height` | 页面尺寸（pt） |
| `blocks[]` | 文本区块，见下 |

区块：`id`（全文唯一，锚点用它）、`page`、`kind`（`text` 等）、`bbox`（`[x0,y0,x1,y1]`）、
`column`（分栏序号）、`order`（阅读顺序）、`furniture`（页眉页脚标记）、`text`（规范化文本）、
`size`、`bold`、`lines`（行数）。

## `checks`

| 字段 | 含义 |
|---|---|
| `coverage` | 已抽取字符 / PDF 原始字符数 |
| `order_violations` | 阅读顺序异常计数 |
| `tables` / `figures` / `sections` | 各类对象数量 |
| `pages` / `blocks` | 规模 |

## 复现示例的最小结构

无 PDF 时可手工构造，至少需要：`source`（含 `pages`）、`pages[]`（`width`、`height`、
`blocks[]`，每个区块含 `id` 与 `text`）、`sections[]`、`tables`、`figures`、
`scanned_pages`、`checks`（含 `coverage` 与 `order_violations`）。缺字段会直接抛
`KeyError`，这是当前实现的一个已知生硬之处：消费方按必需字段直取，不做默认值兜底。
