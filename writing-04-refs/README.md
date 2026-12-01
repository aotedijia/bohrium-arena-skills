# citation-manager — 参考文献与引用管理

把稿件的正文引用、文献条目和文献表对齐成一套可核对的记录：按首次出现重排编号、按判据合并重复条目、
按 GB/T 7714—2015 / APA 7 / Vancouver / IEEE / Nature 输出文献表、逐项核验三者是否对得上。

- 输入：稿件（md/tex/docx/字符串）+ 文献库（BibTeX/RIS/CSL-JSON/纯文本）+ 目标格式。
- 输出：重排后的稿件、独立文献表、去重后 BibTeX、逐条改动记录、校验报告、`result.json`。
- 只依赖 Python 标准库（3.8+），不联网。

## 用法

```bash
python src/cli.py prepare --case /input/case.json --out /app/work   # 只读分析
python src/cli.py finish  --case /input/case.json --out /app/output  # 产出全部交付物
python src/reproduce.py   --case /input/case.json --out /app/output  # 同 finish，平台入口
```

`finish` 可选 `--merges merges.json`（`{"c02": "split", "c05": "merge"}`）覆盖去重判定；
`--strict` 让 warning 也返回退出码 1。

## 目录

```
SKILL.md              技能说明（触发方式、流程、规则、校验、边界）
src/io_case.py        case.json 字段探测与装配
src/materials.py      旁文件读取（md/txt/tex/docx）
src/parsers.py        BibTeX / RIS / CSL-JSON / EndNote / 纯文本解析
src/model.py          统一记录模型、作者与 DOI 归一化
src/dedupe.py         并查集去重、保留策略、冲突记录
src/cite.py           引用定位（LaTeX / 数字 / 著者—年）、句级归属
src/renumber.py       按首次出现重排、区间压缩、回读校验
src/styles.py         五种格式的条目与标记渲染
src/check.py          9 项一致性检查 + 词面匹配线索
src/report.py         稿件、文献表、BibTeX、改动表、报告、result.json
src/emit.py           output_contract 整词映射
src/util.py           JSON/文本读写、归一化、语言判定
src/cli.py            prepare / finish / check
src/reproduce.py      平台单入口
references/           规则、格式、校验、解析、输入输出细节
examples/             五个可复现示例（含 expected/ 回归基线）
tools/check_examples.py  重跑示例、比对产物、检查输入形态
```

## 快速验证

```bash
python tools/check_examples.py
# numeric   ok
# apa       ok
# endnote   ok
# negative  ok
# edge      ok
# shapes    ok
```

## 已知边界

- 不联网核验条目真伪，DOI 只做格式归一与同库比对。
- `claim_support` 是引用句与题名的词面重合度，不判断语义支持，且正文与文献语言不同时跳过。
- 著者—年制不改写正文标记文字，只核对能否唯一命中。
- 纯文本文献库是兜底路径，字段可能不全。

MIT License，见仓库根目录 `LICENSE`。
