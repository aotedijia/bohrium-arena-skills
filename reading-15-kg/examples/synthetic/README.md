# 合成示例（非真实论文，非真实结果）

本目录用于说明接口与完整流程，**不是**正式案例结果，也不是任何真实论文的结论。

- 两份"论文"（S1、S2）各 3 段，正文以 `Synthetic example text, not a real study.` 开头；
- DOI 为 `10.0000/example.s*`，不指向任何真实文献；
- `expected/` 是把本目录输入真的跑一遍后产生的输出，用来展示文件形态。

## 输入

| 文件 | 说明 |
| --- | --- |
| `case.json` | 案例描述，根 DOI/题名只属于 S1 |
| `material.json` | 两篇正文段落汇总索引，段落自带 `paragraph_id` |
| `corpus-manifest.json` | 两篇的 DOI、作者、许可证（示例值） |
| `entities.jsonl` / `relations.jsonl` | 抽取结果，跑 `apply` 前需按来源拆成 `entities_S1.jsonl`、`relations_S1.jsonl` |

## 复现

```bash
SKILL=/skills/weekly-skill
EX=/app/work/example

python "$SKILL/src/cli.py" prepare --case "$SKILL/examples/synthetic/case.json" \
    --input "$SKILL/examples/synthetic" --work "$EX/work" --out "$EX/out"

cp "$SKILL/examples/synthetic/entities.jsonl"  "$EX/work/entities_S1.jsonl"
cp "$SKILL/examples/synthetic/relations.jsonl" "$EX/work/relations_S1.jsonl"

python "$SKILL/src/cli.py" apply  --work "$EX/work" --out "$EX/out"
python "$SKILL/src/cli.py" finish --case "$SKILL/examples/synthetic/case.json" --out "$EX/out"
```

预期：`nodes=17 edges=13 queries=7 status=success`。

## 这份示例演示了什么

| 现象 | 结果 |
| --- | --- |
| 两篇都写 `RDE`，其中一篇定义过 `rotating disk electrode (RDE)` | 合并，依据 `abbrev_defined`，证据取定义句 |
| 两篇都写 `Fe-N-C catalyst`、`half-wave potential` | 合并，依据 `name_variant` |
| 两篇都写 `independent test set` | **不合并**，记 `source_scoped` 冲突：不同电极、不同电解液 |
| 两篇的半波电位分别是 0.82 V 与 0.75 V | 两个独立 VALUE 节点，查询按来源分列，不取均值 |
| `outperforms` 的方向 | `Fe-N-C catalyst → commercial Pt/C`，引文覆盖两端 |
