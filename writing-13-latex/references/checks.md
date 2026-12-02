# 自查项与阈值

20 项，7 项阻断、13 项提醒。阻断失败 ⇒ `status: fail`；只有提醒失败 ⇒ `warn`；全过 ⇒ `pass`。

## 阻断

| id | 通过条件 | 失败时的处理 |
|---|---|---|
| `main_file` | 有 `\documentclass`、`\begin{document}`、`\end{document}` | 报告缺哪一项；不猜测补全 |
| `envs_balanced` | 没有未闭合环境、没有多余 `\end` | 未闭合环境在 `\end{document}` 前补结束标记并记录；多余 `\end` 只报告 |
| `braces_balanced` | 全文 `{` 与 `}` 数量相等 | 给出首个不配对的行号 |
| `refs_defined` | 静态 `\ref/\eqref/\autoref/...` 的目标都在 `\label` 中；日志无 undefined reference | 列出缺失目标与行号 |
| `cites_resolved` | 每个 `\cite` key 都在 `.bib` 中；日志无 undefined citation | 大小写不一致的自动对齐并记录，其余报告 |
| `log_errors` | 日志中 0 条 `!` 级错误 | 列出全部错误（不止第一条），带文件与行 |
| `template_required` | 有 `\title`，且引言/方法/结果/结论四节齐备（中文按"引言/方法/结果/结论"匹配） | 列出缺失章节 |

`log_errors` 在既无日志也无编译器时视为无法核验，不计为失败（由 `verification_available` 提醒）。

## 提醒

| id | 触发条件 | 为什么值得看 |
|---|---|---|
| `math_balanced` | 行内或行间 `$` 未闭合 | 常见崩溃源，但可能跨行，需人工确认 |
| `specials_escaped` | 文本模式出现未转义的 `& _ ^ #` | `&` 在表格里合法、`_ ^` 在数学里合法，已排除这两类 |
| `labels_unique` | 同一 `\label` 出现多次 | 重复者已改名，剩下的提示复核 |
| `labels_used` | 有 `\label` 未被引用 | 死标签 |
| `graphics_exist` | `\includegraphics` 的文件不在工程目录 | 缺图会编译失败，但文件可能是运行时生成 |
| `overfull_boxes` | 日志有 overfull/underfull box | 版式溢出，通常要调列宽而非缩放 |
| `rerun_converged` | 日志提示 rerun，或编译未收敛 | 交叉引用未稳定 |
| `todo_markers` | 正文残留 `TODO/TBD/待补/FIXME` | 交付前应清理 |
| `packages_unique` | 同一宏包被 `\usepackage` 多次 | 容易引发选项冲突 |
| `bib_uncited` | 未被引用的条目超过 max(3, 总数/3) | 允许保留少量备用条目 |
| `verification_available` | 既无编译器也无日志 | 编译期问题未经核验 |
| `float_labels` | 图表数量多于 `fig:`/`tab:` 标签数 | 图表无法被正文引用 |
| `materials_complete` | 正文有 `\cite` 但没有任何 `.bib` | 参考文献无法核验 |

## 修复边界

只有以下三类会被自动改，且每处写入 `fixes.jsonl`：

1. `duplicate_label`：第 2 个及以后的同名 `\label` 改名为 `name-dupN`。
2. `cite_case`：cite key 与 `.bib` 仅大小写不同时，改写为 `.bib` 中的写法。
3. `close_env`：未闭合环境在 `\end{document}` 前补 `\end{...}`，带注释标明原始行号。

列数不符、未定义引用、数学定界符、缺包缺字体一律只报告：自动改这些需要判断作者意图。
