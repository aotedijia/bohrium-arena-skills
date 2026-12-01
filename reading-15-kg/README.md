# 文献知识图谱（reading-15）

把两篇论文的正文转成一张可查询、可回查的知识图谱：实体与关系都有原文短引，跨篇别名有合并依据，同名不同物有阻断记录，数值按来源分列而不汇总。

本目录是赛题 **阅读15｜文献知识图谱构建** 的参赛作品。

## 它解决什么

| 问题 | 做法 |
| --- | --- |
| 抽得准 | 实体必须对应原文子串；引文不是原文子串直接拒绝；转述与推测降级为 `reported` / `hedged` |
| 连得对 | 12 个受控关系，各有主宾类型约束与固定方向；引文须同时覆盖两端 |
| 对得齐 | 四种合并依据 + 六种阻断；概念层可合并、情境层（STUDY/DATASET/VALUE）永不跨篇合并 |
| 查得到、回得去 | 7 个真实执行的查询，结果按来源分列，每条带 `source_id` + `paragraph_id` + 短引 |

## 快速开始

```bash
SKILL=/skills/weekly-skill        # 本地运行时换成仓库路径

python "$SKILL/src/cli.py" prepare --case /input/case.json --input /input \
    --work /app/work --out /app/output
# 按 work/10_extract_S*.md 写 entities_S*.jsonl / relations_S*.jsonl
python "$SKILL/src/cli.py" apply   --work /app/work --out /app/output
python "$SKILL/src/cli.py" finish  --case /input/case.json --out /app/output
```

或一次跑完（工作表为空时只做 prepare）：

```bash
python "$SKILL/src/reproduce.py" --case /input/case.json --input /input \
    --work /app/work --out /app/output
```

产物：`graph.json`、`graph.trig`、`queries.json`、`queries.md`、`alignment.json`、`nodes.csv`、`edges.csv`、`checks.json`、`result.json`。

## 目录

```
SKILL.md                 主说明：何时用、四步流程、抽取与对齐口径、失败处理
references/schema.md     12 类实体、13 个关系、方向与占位符
references/alignment.md  合并依据、阻断原因、编号稳定性
references/queries.md    7 个查询模板与扩展方式
references/inputs.md     输入形态识别、段落 ID 优先级、降级表
src/material.py          形态自适应读取（JSON 多种形状 + JATS XML）
src/schema.py            封闭词表与关系签名
src/candidates.py        候选表述与关系句筛选（只提示，不产生事实）
src/extract_io.py        工作表生成、逐行校验
src/align.py             跨篇对齐与冲突判定
src/graph.py             稳定编号、节点与边装配
src/query.py             查询模板与执行
src/serialize.py         JSON / TriG / CSV 导出
src/cli.py               prepare / apply / finish
tools/compare_ids.py     对比两次构建的节点编号（增量更新核实）
examples/synthetic/      合成示例（非真实论文，文件内标注）+ 两次构建的增量对比产物
```

## 设计要点

**两层图，只有一层可跨篇合并。** 概念层（方法、材料、任务、指标）允许按依据合并；情境层（研究、数据集、数值）按论文隔离，编号里带 `source_id`。这条不变量让"两篇都用了 X"和"两篇得到同一个数"在结构上不可能被误读成互相印证。

**边不跨篇合并。** 每条边带 `source_id` 与段落 ID，TriG 导出时按来源分图，并额外生成 `bohr:Statement` 复述节点。下游 SPARQL 查询无法悄悄把两篇的断言并成一条。

**编号在首次出现时分配。** `registry.json` 记录"表述 → 节点编号"，增量加入新论文只增加节点，不重排既有编号；若新论文带来别名依据使两个既有节点合并，被并入的编号记在 `alignment.node_collapses`，保留者不变。`checks.id_stability` 报告保留、并入与丢失的数量，`tools/compare_ids.py` 可对两次构建做对比。

**合并是决定，不是分数。** 没有依据的字面相似一律不合并，进 `review` 待复核。合并率不是指标。

## 实测

见仓库根目录 `README.md` 的"实测"一节：两篇 PLOS ONE 结直肠癌甲基化标志物论文（DOI 见该节），本地实跑得到 65 节点 / 40 边 / 7 查询，引文校验全通过，rdflib 解析 683 个三元组、4 个命名图；增量测试中先建 S1 的 32 个节点在加入 S2 后全部保留。

## 限制

- 抽取质量取决于调用它的模型；脚本只保证引文、类型、方向不出错，不保证抽全；
- 当前覆盖的是 Methods/Results/Discussion 中的高信息密度段落，Introduction 与补充材料基本不抽；
- 不做 PDF 解析与 OCR，不推断图内数值；
- 表格中的数值需要模型先把"单元格内容 + 行列标题"写成一句可引用的话，否则无法作为短引；
- `FINDING` 之间的 `contradicts` 依赖模型主动识别，脚本不会自动比对语义。

## 许可

MIT（见仓库根目录 `LICENSE`）。
