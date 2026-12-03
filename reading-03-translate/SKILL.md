---
name: literature-translation
description: 把科研论文 PDF 翻译成可核验的中英对照结果——按语义边界切分段落、从原文抽取术语表并锁定译名、逐批翻译后回填、再用机械核验检查数字/单位/文献编号/图表编号/否定关系/术语一致。当任务要求"翻译文献并说明依据""保持术语一致""给出段落级对照"时使用；不适用于文学翻译、口语化改写或需要重新组织论证的编译。
---

# 文献翻译

把一篇论文变成**段落级中英对照**，并让每一段的译法可被机械核对。四件事按顺序发生：切分（段落不漏不重）、锁词（同一术语全篇同一译名）、翻译（分批进行，带上下文）、核验（数字、引用、编号、否定、术语逐条对照）。

翻译本身由调用方（Agent）完成，本 Skill 负责其余全部环节，并提供核验报告回答"哪里可能译错"。这样做的原因是：术语一致、段落对齐、数字回填、引用保留这些恰好是模型最容易出错、而脚本最容易查准的部分。

## 何时使用

- 要把论文（或其中明确段落区间）译成中文，且需要保留页/段定位；
- 要求同一术语在标题、摘要、正文、图注、结论中译法一致；
- 需要交付双语对照，供他人逐段核对与修改；
- 需要一份"哪些段可能需要人工确认"的清单，而不是一句"已翻译完成"。

不适合：文学性改写、跨文献编译、需要重排论证结构的综述写作、纯图片页（无文字层）。

## 工作流（四步）

```bash
SKILL=/skills/weekly-skill          # Skill 安装目录；本地运行时换成实际路径

# 1. 切分 + 抽词：PDF -> segments.json / glossary.csv
python "$SKILL/src/cli.py" prepare --case /input/case.json --out /app/output

# 2. 先锁术语：把 glossary.csv 的 zh 列填上（一次请求即可，20–40 条）
#    建议优先锁：缩写、方法名、数据集名、指标名

# 3. 分批翻译：每次取一批，译完写 patch.json 回填
python "$SKILL/src/segment_io.py" show --out /app/output --start 0 --count 15
python "$SKILL/src/segment_io.py" apply --out /app/output --patch patch.json

# 4. 核验 + 装配：生成 bilingual.md / translation.md / checks.json / result.json
python "$SKILL/src/cli.py" finish --case /input/case.json --out /app/output
```

`patch.json` 的格式是 `{"段号": "译文"}`，只按段号合并，不改变段序与原文。

## 预算安排

一篇 30 页双栏论文切成约 460 段、15 万字符。按每批 15 段（约 4500 字符原文、译文约 2500 字）计，需要约 30 次模型请求，加上术语表与返修，总量在 40 次以内，低于 64 次预算。

预算不足时的降级顺序：摘要 → 引言 → 方法 → 结果 → 讨论/结论 → 附录。未译段落保留空 `zh`，`bilingual.md` 标注"未翻译"，`result.json` 如实给 `partial`——不要用摘要式改写冒充全文翻译。

## 输入与输出

| 输入 | 说明 |
|---|---|
| `/input/case.json` | 案例描述；读取 `case_id`、PDF 路径与 `output_contract` |
| `/input/*.pdf` | 论文；无 `case.json` 时按目录扫描 |
| `task.md` | 题面；交付要求以它为准 |

| 输出 | 内容 |
|---|---|
| `segments.json` | 翻译单元：`id`、`page`、`block_id`、`section`、`src`、`zh`、`note` |
| `glossary.csv` | 术语表：`term,count,kind,full,zh,locked`，由调用方填 `zh` |
| `terminology_audit.md` / `.json` | 术语一致性核验：每个术语在原文出现的段落里，译文是否用了约定译法；不一致处给出段号 |
| `glossary_locked.csv` | 定稿术语表，供交付与复用 |
| `bilingual.md` | 段落级对照，每段标 `[p页码 · 段号]`，未译段落显式标注 |
| `translation.md` | 纯译文，按章节组织 |
| `checks.json` | 核验明细：按段列出问题类型与说明 |
| `result.json` | 按 `output_contract` 装配；含 `status`、`stats`、`checks`、`limits` |

## 核验口径

| 类型 | 判据 | 为什么重要 |
|---|---|---|
| `number_missing` / `number_added` | 原文数字（含 K/M/B、万/亿、billion 等倍率）折算后必须出现在译文；译文不得出现原文没有的数字 | 数字错是文献翻译最严重的错误，且肉眼难查 |
| `citation_lost` | `[12]`、`(Smith et al., 2020)` 必须原样保留 | 丢掉引用等于改写了论证来源 |
| `reference_lost` | `Figure 4` / `Table 2` / `Eq. 3` / `Sec. 5` 的编号必须保留（可写成"图 4"） | 编号丢失后无法回查图表 |
| `negation_lost` | 原文有否定词而译文没有否定词时报警 | 否定翻转会改变结论方向 |
| `glossary_miss` | 术语出现时，译文须用锁定译名（或按惯例保留原文） | 术语一致性的强制项 |
| `length_ratio` | 每英文词对应汉字数落在 0.6–3.2 | 过低多是漏译，过高多是添加 |
| `untranslated` / `mostly_latin` | 中文字符为 0 或拉丁字母占比过高 | 识别"没译"与"只译了一半" |

机械核验只能证明"没有丢东西"，不能证明"译得对"。译文语义仍需人工确认，`result.json.limits` 会写明这一条。

## 段落与术语约定

- 段号 `s{页:02d}-{块号}-{序}`：页、PDF 文本块、块内批次三层定位，重复运行不变；
- 一个段落单元不超过 700 字符，跨句但不出块，保证指代与转折留在同一单元内；
- 人名、机构行按约定保留原文（`keep: true`），不计入未译；
- 参考文献条目不进入翻译单元；
- 术语 `locked: true` 表示已有译名，后续核验按它执行。

## 失败与降级

| 情况 | 行为 |
|---|---|
| 找不到 PDF | `status: failed`，退出码 2 |
| 加密 / 损坏 / 空文件 | `status: failed`，`limits` 写明"有打开口令"或"无法作为 PDF 打开" |
| 扫描件（无文字层） | `status: failed`，不产出来源不明的译文 |
| 只译了一部分 | `status: partial`，`stats.coverage` 给出比例，未译段落显式标注 |
| 核验未通过 | `status: partial`，`checks.blocking` 计数，明细在 `checks.json` |
| 术语表一名多词 | `limits` 列出冲突条目，提示统一后再核验 |

## 依赖

Python 3.10+，`pymupdf>=1.23`；可选 `pdftotext`（回退抽取）、`pillow`。`python src/doctor.py` 逐项确认。

## 示例

`examples/` 内为合成示例（非真实论文结果）：`example-case.json` 说明输入，`example-segments.json` 展示切分结果，`example-result.json` 展示 `result.json` 与合同字段的装配方式。

## 复现与版本

- 版本：见 `README.md` 的变更记录；同一版本在相同输入上产出逐字节相同的 `segments.json` 与
  `term_candidates` 顺序（无随机源，词典遍历按插入顺序）。
- 输入标识：`parsed.json` 记录 PDF 的 sha1 与页数；`result.json.sources` 记录 case 路径与
  文本字段名。两次运行只要 sha1 相同，分段与术语候选即相同。
- 重跑：`python src/cli.py prepare --case <case.json> --pdf <paper.pdf> --out <work>`，
  填完 `segments.json` 的 `zh` 后 `python src/cli.py finish --case <case.json> --out <out>`。
- 依赖：仅标准库（见 `requirements.txt`）；Python 3.8+。
