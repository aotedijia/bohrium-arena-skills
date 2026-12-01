# 受控关系词表

关系决定方向与类型。`improves` 永远是"方法改进指标"，不会出现"指标改进方法"。

## 关系与类型约束

| relation | 主体类型 | 客体类型 | 含义 |
|---|---|---|---|
| `achieves` | method, model | result, metric, value | 达到某结果或指标 |
| `improves` | method, model | metric, result | 使指标变好 |
| `reduces` | method, model | metric, result | 使指标变差或成本降低 |
| `outperforms` | method, model | method, model | 优于另一方法 |
| `trained_on` | method, model | dataset | 在某数据集上训练 |
| `evaluated_on` | method, model | dataset, task | 在某数据集/任务上评测 |
| `uses` | method, model | method, model, component, dataset | 采用某方法/组件 |
| `produces` | method, model | result | 产生某结果 |
| `requires` | method, model | condition, dataset | 依赖某条件 |
| `causes` | phenomenon, material, method | phenomenon, result | 导致某现象 |
| `associated_with` | phenomenon, population, material | phenomenon, population | 与某现象相关 |
| `consists_of` | method, model | component | 由若干组件构成 |
| `is_a` | method, model, dataset, task, material | 任意类型 | 属于某类别 |
| `has_limitation` | method, model, dataset | limitation, condition | 存在局限或失效条件 |
| `performs_on` | method, model | task | 在某任务上表现 |
| `has_value` | metric, result | value | 指标取某数值 |

## 起草时的线索词

起草阶段按下列线索猜关系（多词优先，避免 `improve` 抢先命中 `improve on`）：

| 线索 | 关系 |
|---|---|
| outperform / surpass / better than / 优于 | `outperforms` |
| trained on / training set / 在……上训练 | `trained_on` |
| evaluated on / benchmark on | `evaluated_on` |
| achieve / reach / obtain / 达到 | `achieves` |
| improve / increase / boost / 提升 | `improves` |
| reduce / lower / decrease / 降低 | `reduces` |
| consist of / comprise / 由……组成 | `consists_of` |
| require / need / depends on / 依赖 | `requires` |
| cause / lead to / result in / 导致 | `causes` |
| correlate / associated with / 与……相关 | `associated_with` |
| produce / generate / output / 生成 | `produces` |
| perform / 表现 | `performs_on` |
| limited / fails when / cannot / 局限 | `has_limitation` |
| use / employ / adopt / 采用 | `uses` |

线索只用于起草，复核时以事实为准。

## 为什么需要词表

**可比。** 十篇论文的"提升"用同一个关系，才能跨文献聚合。

**可查错。** 方向反了会被类型约束拦下：`improves` 的主体必须是 method/model，若把指标写成主体，校验失败。

**可校验证据类型。** `achieves` 的证据通常直接给数值；`causes` 的证据往往需要实验对照，`evidence.type` 应据实标注 `direct`/`inferred`。

## 扩展方式

新增关系时同时给出：

1. 允许的主体与客体类型；
2. 线索词（写进 `relations.py` 的 `CUES`）；
3. 默认类型对（写进 `DEFAULT_TYPES`，供起草使用）。

三处缺一，起草与校验都会退化。改完后跑一遍 `python src/cli.py finish`，确认已有断言不被新约束误伤。

## 常见误用

| 写法 | 问题 | 正确做法 |
|---|---|---|
| `uses`: dataset → model | 方向反了 | `trained_on`: model → dataset |
| `improves`: metric → method | 方向反了 | `improves`: method → metric |
| `achieves`: method → dataset | 客体类型错 | `evaluated_on`: method → dataset |
| `is_a` 承载所有关系 | 信息量丢失 | 选具体关系，`is_a` 只用于分类 |
