# introduction-writer — 引言与相关工作写作

把引言拆成"研究背景 / 相关工作分组比较 / 研究空白 / 本文贡献"四部分，用 `intro.json` 承载结构，
校验通过后渲染成中文或英文正文。每个论断要么带文献出处、要么明确标为作者判断；每条贡献挂到材料中
真实存在的图表、章节与数值上。

- 输入：材料（全文或结果段）+ 文献库 + 目标引用格式 + 结构（`intro.json`）。
- 输出：四部分正文、比较矩阵、贡献—证据映射、文献表、引用记录、校验报告、`result.json`。
- 只依赖 Python 标准库（3.8+），不联网，不调用模型。

## 用法

```bash
python src/cli.py prepare --case /input/case.json --out /app/work    # 材料清单 + 结构模板
python src/cli.py finish  --case /input/case.json --out /app/output --intro /app/work/intro.json
python src/reproduce.py   --case /input/case.json --out /app/output --intro intro.json
```

`--strict` 让 warning 也返回退出码 1。

## 目录

```
SKILL.md               技能说明（触发、流程、结构、校验、边界）
src/io_case.py         case.json 字段探测与装配
src/materials.py       旁文件读取（md/txt/tex/docx）
src/parsers.py         文献库解析（BibTeX/RIS/CSL-JSON/EndNote/纯文本）
src/model.py           统一记录模型与作者归一化
src/schema.py          intro.json 规范化、引用解析、证据锚点核对
src/cites.py           引用标记、编号、渲染与位置检查
src/lint.py            套话、绝对化、数值核对、词面重合
src/checks.py          21 项校验
src/render.py          四部分正文、比较矩阵、贡献映射、文献表
src/styles.py          五种引用格式
src/report.py          报告、uncertainty、sources、result.json
src/emit.py            output_contract 整词映射
src/util.py            JSON/文本读写与语言判定
src/cli.py             prepare / finish / check
src/reproduce.py       平台单入口
references/            结构、校验、引用、写法、输入输出
examples/              英文 APA、中文顺序编码、负向示例
tools/check_examples.py  重跑示例并与 expected/ 比对
```

## 快速验证

```bash
python tools/check_examples.py
# en        ok
# zh        ok
# negative  ok
```

## 已知边界

- 不判断论证质量，只判断结构、引用与数值是否落地。
- 不联网核验文献真伪。
- 不改写材料；材料只读。
- 语言偏离只提醒，不自动翻译。

MIT License，见仓库根目录 `LICENSE`。
