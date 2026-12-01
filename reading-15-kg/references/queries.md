# 查询模板与扩展

`finish` 会对建好的图执行 7 个查询，参数从图中选取，结果是真实遍历而不是预写答案。查询写入 `queries.json`（结构化）与 `queries.md`（可读）。

## 七个模板

| 编号 | `kind` | 参数 | 回答什么 | 典型失败 |
|---|---|---|---|---|
| Q1 | `concept_evidence` | 提及最多的概念 | 该概念在哪些段落出现、有哪些别名、依据什么合并 | 只有 1 处提及 → 证据单薄 |
| Q2 | `relations_of` | 度数最高的方法 | 出入边、方向、每条边的引文 | 0 条边 → 实体抽到但关系没抽 |
| Q3 | `cross_paper` | `uses_method` | 两篇共用的方法，各自的研究与数据集 | 无共享概念 → 覆盖不足或概念没合并 |
| Q4 | `cross_paper` | `analyzes_material` | 两篇共用的样本/分析物，各自情境 | 同上 |
| Q5 | `values` | 全部 | 所有数值，按来源分列 | 无 |
| Q6 | `alignment` | — | 合并、阻断、待复核的依据 | 无 |
| Q7 | `coverage` | — | 段落覆盖率、类型分布、未覆盖段落 | 覆盖率低说明预算或选取有问题 |

## 输出结构

```json
{
 "query_id": "Q3",
 "kind": "cross_paper",
 "question": "两篇材料中同名的方法/材料概念，各自用在什么情境下（关系 uses_method）？",
 "params": {"relation": "uses_method"},
 "rows": [{"concept": "MethyLight", "type": "METHOD", "merge_basis": ["name_variant"],
           "per_source": {"S1": [{"study": "...", "datasets": ["..."], "quote": "..."}],
                          "S2": [...]}}],
 "answer": "1 个概念在两篇中同时出现…",
 "evidence": [{"source_id": "S1", "paragraph_id": "sec6-p1", "quote": "..."}],
 "limits": ["跨篇相同的是概念名称，不是同一样本或同一实验条件…"]
}
```

`answer` 是给人读的一句话，`rows` 是给程序用的，`evidence` 是回原文的路径，`limits` 是这次查询**没能**确定的部分。四者缺一不可：只有 `answer` 的查询无法复核，只有 `rows` 的查询读者看不懂。

## 新增查询

1. 在 `src/query.py` 写一个 `q_xxx(nodes, edges, docs, ...) -> dict`，返回上面六个字段；
2. 在 `run_all` 里注册，参数从图里算（例如"度数最高的节点"），不要写死具体论文的标签；
3. 保证不跨篇聚合数值：需要比较时按来源分列，并在 `limits` 说明为什么不能合并。

```python
def q_same_dataset(nodes, edges, docs):
    """两篇是否用了同一个公开数据集：只有共享 external_id 才算。"""
    rows = []
    for n in nodes:
        if n["type"] != "DATASET":
            continue
        ids = {m["source_id"]: m["quote"] for m in n["mentions"]}
        if len(ids) > 1:
            rows.append({"dataset": n["label"], "sources": sorted(ids), "basis": n["merge_basis"]})
    return {"kind": "same_dataset", "question": "两篇是否使用同一数据集？", "params": {},
            "rows": rows, "answer": f"{len(rows)} 个数据集在两篇中出现",
            "evidence": [], "limits": ["只有共享 accession/DOI 才视为同一数据集"]}
```

## 读查询结果时注意

- `rows` 为空不等于"论文没有这个关系"，也可能是抽取没覆盖到。看 `Q7 coverage` 与 `extraction.json` 的拒绝原因；
- `cross_paper` 的 `same_context` 恒为 `false`：模板只证明概念同名，不证明情境相同；
- `values` 若提示"某数值在两篇中都出现"，那是在提醒不要把它当成互相验证——相同数字可能来自不同标志物与不同队列。
