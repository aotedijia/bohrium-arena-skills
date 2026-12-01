# 文献翻译 · 使用说明

把论文翻译成可核对的段落级中英对照：术语先锁定，段落带页号，译完自动核对数字、引用、编号、否定与术语。

## 安装

```bash
python -m pip install -r requirements.txt
python src/doctor.py
```

Python 3.10+；无 PyMuPDF 时退回 `pdftotext -bbox-layout`，段落切分仍可用，字号相关判断降级。

## 完整流程

```bash
# 一、切分与抽词
python src/cli.py prepare --case /input/case.json --out /app/output
# 产出 segments.json（约 460 段 / 15 万字符）与 glossary.csv（约 40 条术语）

# 二、锁定术语：打开 glossary.csv，填 zh 列的前 20–40 行
#     缩写通常保留原文（SAM -> SAM），方法名/数据集名按领域惯例

# 三、分批翻译
python src/segment_io.py show --out /app/output --start 0 --count 15 > batch.json
#     把 batch.json 里每段的 src 译成中文，写成 {"<id>": "<译文>"} 的 patch.json
python src/segment_io.py apply --out /app/output --patch patch.json

# 四、核验与装配
python src/cli.py finish --case /input/case.json --out /app/output
```

`finish` 可以反复运行：每批回填后跑一次，`checks.json` 会随覆盖率的提高而变短。

## 产物怎么用

| 文件 | 用途 |
|---|---|
| `bilingual.md` | 交给评审或合作者逐段核对；每段一个 `[p页码 · 段号]` |
| `translation.md` | 只读译文，按章节组织 |
| `segments.json` | 程序处理：按 `section`/`page` 过滤，或导出到 CAT 工具 |
| `checks.json` | 返修清单：按段列出问题类型 |
| `glossary_locked.csv` | 术语表定稿，可直接给下一篇同领域论文复用 |

## 设计取舍

**先锁词，再翻译。** 术语表在翻译前定稿，核验时按锁定译名逐段检查。若等到译完再统一术语，模型每批都会重新选择译名，长文必然漂移——这是基础模型翻译长文最常见的失败。

**按块切分，不按句子。** 翻译单元是"同块内连续句子"，上限 700 字符。保留块内指代与转折，同时让每批输出可控；跨页、跨栏的段落由块号自然承接，不会因为分页被拆成两半丢失上下文。

**只按段号回填。** `segment_io.py apply` 按 id 合并，不重排、不增删。批量作业时最怕的是整文件覆盖导致段落错位，这里从机制上排除了。

**核验报告可执行。** 每条问题给出段号、类型、具体缺失的值（例如"原文数字未在译文中出现：1100万"），而不是笼统的"质量不佳"。

## 适用范围

适用：英文或中文科研论文（期刊、会议、预印本），双栏或单栏，含摘要与章节标题；图表题注会作为独立段落进入翻译。

不适用：扫描件（无文字层）、竖排文本、三栏以上复杂版式、以公式推导为主且公式为图片的页面、需要重新组织论证的编译型任务。

## 已知限制

- 机械核验不判断语义正确性：数字、"不"字都在，句子仍可能译反；
- 中文数字（"十亿"）不参与数值比对，只比对阿拉伯数字与 K/M/B、万/亿等；
- 公式按原字符保留，不做 LaTeX 规范化；
- 图内文字不进正文，因此不翻译；
- 术语候选基于频次与共现，长尾术语需人工补进 `glossary.csv`。

## 目录结构

```
SKILL.md
README.md
references/
  workflow.md     四步流程与批次策略
  glossary.md     术语表格式与维护
  checks.md       核验口径与阈值
  failures.md     故障对照
examples/         合成示例
src/
  cli.py          prepare / finish 两阶段入口
  prepare.py      切分与术语候选
  segment_io.py   批量读写
  checks.py       核验规则
  assemble.py     双语对照与译文装配
  glossary.py     术语表读写与锁定
  emit.py         合同字段映射
  reproduce.py    ARM manifest 入口
  parse_document.py / extract.py / layout.py / structure.py / tables.py  解析内核
  doctor.py / util.py / selfcheck.py / cli_common.py
```

## 许可

MIT。
