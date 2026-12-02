# methods-section-writer — 方法与实验章节写作

把配置、日志、脚本、数据说明与初稿整理成可复现的方法与实验章节：六小节正文、参数表、数据与划分表、
对照实验表、复现清单、数值溯源与待确认清单。每个数值带 `file:line`；材料中没有的量标 `【待确认：…】`；
同一量的多个取值不裁决，交作者确认。

- 输入：`case.json` 中的配置/日志/代码/数据/初稿（路径、内联文本、材料列表或目录均可）。
- 输出：`methods.md` 与 7 份配套表，`result.json` 含契约映射。
- 仅 Python 标准库（3.8+），不联网，不调用模型。

## 用法

```bash
python src/cli.py prepare --case /input/case.json --out /app/work
python src/cli.py finish  --case /input/case.json --out /app/output [--elements /app/work/elements.json]
python src/reproduce.py   --case /input/case.json --out /app/output
```

`--strict` 让提醒也返回退出码 1。

## 目录

```
SKILL.md               技能说明（触发、流程、结构、抽取、对齐、检查、边界）
src/io_case.py         案例字段探测与材料装配
src/materials.py       材料读取（含 .docx、后缀/内容判类型）
src/parse.py           配置（YAML/JSON/TOML/INI/KV）、日志、代码、表格解析
src/extract.py         要素模型：参数、数据集与划分、基线、步骤、版本、命令、指标、限制
src/align.py           底稿数值与材料对齐（match / equivalent / drift / unsourced）
src/gaps.py            待确认清单（要素缺失、取值冲突、数值不一致）
src/render.py          六小节正文、参数表、数据表、基线表、溯源表、清单
src/checks.py          20 项检查（6 阻断 / 14 提醒）
src/report.py          产物、result.json、qa.md、sources.json
src/emit.py            output_contract 整词映射
src/cli.py             prepare / finish / check
src/reproduce.py       平台单入口
references/            检查、抽取、对齐、elements、输入输出
examples/              英文、中文、负向示例
tools/check_examples.py  重跑示例并与 expected/ 比对
```

## 快速验证

```bash
python tools/check_examples.py
# en        ok
# zh        ok
# negative  ok
# shapes    ok
```

## 已知边界

- 不联网，不检索文献；材料外的值只能来自作者确认。
- 不判实验设计优劣；只检查齐全性、可追溯性与划分自洽。
- 不重写初稿句子；数值与材料冲突时在正文标注并由检查阻断。
- 自定义格式解析失败会记录在 `sources.json`，不猜测取值。

MIT License，见仓库根目录 `LICENSE`。
