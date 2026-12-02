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

cp "$SKILL/examples/synthetic/entities.jsonl.txt"  "$EX/work/entities_S1.jsonl"
cp "$SKILL/examples/synthetic/relations.jsonl.txt" "$EX/work/relations_S1.jsonl"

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

## 增量更新（`expected/incremental/`）

只加第二篇论文时，既有节点编号不应该变。本目录存了两次构建的产物，可以直接对比：

```bash
SKILL=/skills/weekly-skill
EX=/app/work/example

# 第一步：只用 S1 建图
python "$SKILL/src/cli.py" finish --case "$SKILL/examples/synthetic/case.json" \
    --out "$EX/out" --sources S1
cp "$EX/out/graph.json" "$EX/step1.json"

# 第二步：两篇一起建图（registry.json 保留着第一步的编号）
python "$SKILL/src/cli.py" finish --case "$SKILL/examples/synthetic/case.json" --out "$EX/out"

python "$SKILL/tools/compare_ids.py" "$EX/step1.json" "$EX/out/graph.json"
```

实测输出：

```
build 1 nodes: 12
build 2 nodes: 17
preserved     : 11 live + 1 absorbed
lost          : 0
renamed       : 0
gained source : 3
  n-94ed39f814 'Fe-N-C catalyst' ['S1'] -> ['S1', 'S2'] basis=name_variant
  n-c3372daa39 'RDE' ['S1'] -> ['S1', 'S2'] basis=abbrev_defined,name_variant
  n-b83952dd7f 'half-wave potential' ['S1'] -> ['S1', 'S2'] basis=name_variant
  absorbed n-a067715059 -> n-c3372daa39
```

`absorbed` 是唯一会被"吃掉"的编号：第一步里 `RDE` 与 `rotating disk electrode` 是两个节点，第二步拿到跨篇缩写依据后合成一个，被并入的编号记在 `alignment.node_collapses` 里。除此之外没有任何编号被重排或改名（`lost = 0`、`renamed = 0`）。

