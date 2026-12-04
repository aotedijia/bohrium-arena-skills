# 断言字段字典

`claims.json` 顶层：`source`、`claims`、`stats`。

## source（来源元数据）

| 键 | 含义 | 提取方式 |
|---|---|---|
| `title` | 论文标题 | 解析器识别（首页最大字号块） |
| `authors` | 作者行 | 首页标题之后、摘要之前的人名行 |
| `year` | 年份 | 优先 arXiv 编号/版权行/PDF 元数据，再回退首页四位年份 |
| `version` | 版本号 | 如 `v1`、`v2`（提取自 `arXiv:XXXX.XXXXXvN` 或文件名） |
| `doi` | DOI | 正则 `10.\d{4,9}/…` |
| `arxiv_id` | arXiv 编号 | 正则 `arXiv:XXXX.XXXXX` |
| `file` | 文件名 | 输入 |
| `pages` | 页数 | 解析结果 |
| `sha256_16` | 文件指纹前 16 位 | 用于确认断言对应哪一版 PDF |

缺失即留空，不猜。

## claim（断言）

| 键 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | str | 是 | `c001` 起编号，序列化时成为 URI 的一部分 |
| `assertion_id` | str | 自动生成 | 跨运行稳定的断言指纹（`a-` + 16 位 SHA-1），写入 `claims.json`、`claims.csv` 与 TriG `bohr:assertionId` |
| `text` | str | 是 | 断言的自然语言表述，取原文句子或分句 |
| `subject.label` | str | 是 | 主体名称 |
| `subject.type` | enum | 是 | 13 个实体类型之一 |
| `relation` | enum | 是 | 16 个受控关系之一 |
| `object.label` | str | 是 | 客体名称或数值描述 |
| `object.type` | enum | 是 | 实体类型 |
| `qualifiers.condition` | str | 否 | 成立条件 |
| `qualifiers.scope` | str | 否 | 适用范围 |
| `evidence.quote` | str | 是 | 所引区块原文的子串 |
| `evidence.page` | int | 是 | 页码，从 1 起 |
| `evidence.block_id` | int | 是 | `parsed.json` 中的块 id |
| `evidence.section` | str | 否 | 章节路径 |
| `evidence.type` | enum | 是 | `direct`（原文直陈）或 `inferred`（由原文推出） |
| `confidence.basis` | str | 否（有提示） | 置信依据，如"表 2"、"§7.1 单点评测" |
| `confidence.level` | enum | 否 | `high` / `medium` / `low` |
| `draft` | bool | 是 | 起草阶段为 true，复核后置 false |

## 实体类型

`method`、`model`、`dataset`、`task`、`metric`、`result`、`phenomenon`、`material`、`component`、`condition`、`limitation`、`population`、`value`。

类型不是装饰：关系与类型绑定（见 `relations.md`），写错类型会被校验器拦下。

## 示例

```json
{
  "id": "c012",
  "text": "SAM produces high-quality masks from a single point prompt in the zero-shot setting.",
  "subject": {"label": "SAM", "type": "method"},
  "relation": "achieves",
  "object": {"label": "high-quality masks from one point", "type": "result"},
  "qualifiers": {"condition": "single point prompt", "scope": "zero-shot"},
  "evidence": {"quote": "...", "page": 9, "block_id": 98,
               "section": "7. Zero-Shot Transfer Experiments", "type": "direct"},
  "confidence": {"basis": "§7.1 与图 4", "level": "high"},
  "draft": false
}
```

## 与 TriG 的对应

| JSON | TriG |
|---|---|
| `id` | 图 URI 与 claim 节点 |
| `assertion_id` | `claim bohr:assertionId` |
| `text` | `claim rdfs:label` |
| `subject` / `object` | 实体节点 + `rdfs:label` + `a bohr:<Type>` |
| `relation` | `claim bohr:relation bohr:<rel>`，以及直接三元组 `<subj> bohr:<rel> <obj>` |
| `qualifiers` | `claim bohr:condition` / `bohr:scope` |
| `evidence` | provenance 图中的 `bohr:SourceBlock`（page / blockId / tableId / figureId / quote / evidenceType） |
| `confidence.basis` | pubinfo 图的 `bohr:confidenceBasis` |
| `source` | provenance 图中的 `bohr:Paper`（title / creator / issued / version / doi / arxivId / sourceHash） |
