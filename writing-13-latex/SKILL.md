---
name: latex-build
description: Diagnose and fix LaTeX manuscripts with located errors, safe source repairs, multi-pass compilation records and a structured result; works with or without a local TeX installation.
---

# LaTeX 写作与编译

把一份 LaTeX 工程从"编译不过 / 不知道错在哪"推进到"能编译、改动可查、结论可复核"。核心不是生成新段落，
而是定位错误到文件与行、做可回退的机械修复、记录编译轮次与命令，并对无法核验的部分明说。

## 何时使用

- 稿件报错，只有一个 `! Missing $ inserted`，需要一次找出全部错误并给出根因。
- 换模板、换 TeX 发行版后编译失败，需要知道缺哪个宏包、哪个文件、哪条字体。
- 需要交付可编辑的 `.tex`，而不是 PDF 或截图；需要有人能按记录复现同一次编译。
- 需要检查 `\ref`/`\cite` 是否指向存在目标、表格列数、未转义字符、图表标签。

不适用：纯排版设计、期刊投稿系统操作、需要人工判断的语义改写（本 skill 只做机械修复并标注待确认）。

## 调用

```bash
# 1) 看清单：有哪些材料、主文件多少行、契约要求哪些产物
python src/cli.py prepare --case /input/case.json --out /app/output

# 2) 交付：扫描 → 修复 → 编译（有 TeX 时）→ 自查 → 写全部产物
python src/reproduce.py --case /input/case.json --out /app/output

# 3) 校验产物是否自洽（缺文件、未映射契约、状态非法）
python src/cli.py check --out /app/output
```

`src/reproduce.py` 固定执行 `finish`，任何异常也会写出 `result.json`（`status: failed` + 原因），
不会留下空目录。只依赖 Python 3.8+ 标准库，不需要 `pip install`。

## 输入

`case.json` 的字段按语义匹配，键名可不同（`tex`/`latex`/`source`/`draft`，`bib`/`references`，
`log`/`build_log`，`files`，`project_dir`，`template`，`output_contract`）：

| 形态 | 说明 |
|---|---|
| 内联源码 | `tex` 直接给 `.tex` 全文 |
| 文件路径 | `tex`/`bib`/`log` 给相对路径，按 case.json 所在目录解析 |
| 文件清单 | `files: [...]`，按后缀判类型；`.log` 自动当作编译日志 |
| 工程目录 | `project_dir`/`data_dir` 递归读取，取第一个 `.tex` 为主文件 |
| 编译日志 | `log` 或清单里的 `.log`：没有编译器时用它做错误定位 |

没有 `.tex` 也没有日志时报 `no_materials`（退出码 3），并写出带原因的 `result.json`。

## 输出

| 文件 | 内容 |
|---|---|
| `main.tex` | 修复后的源码（未改动时与输入相同） |
| `fixes.jsonl` | 每处修改一行：类别、行号、改前、改后、原因 |
| `errors.json` | 结构化错误：阶段（compile/static）、文件、行、消息、分类、根因提示、是否级联 |
| `build_report.md` | 人读报告：环境与命令、轮次、错误表、警告表、自查表、未核验项 |
| `compile.json` | 编译记录：编译器路径、每轮命令与退出码、耗时、是否收敛、PDF 字节数、日志尾部 |
| `checks.json` | 20 项自查（7 阻断 / 13 提醒）逐项结果 |
| `sources.json` | 材料清单与 sha256，标明日志来自编译还是案例提供 |
| `uncertainty.json` | 未核验项与阻断原因 |
| `result.json` | `case_id`、`status`、契约字段映射、编译与检查摘要 |
| `qa.md` | 一页自查说明 |
| `main.pdf` / `preview.png` | 仅在真实编译成功时产生；存在 pdftoppm 时另出首页预览图 |

## 方法要点

1. **一次报全部错误**：用 `nonstopmode` 而不加 `halt-on-error`，日志里的每个 `!` 都解析；错误带
   `l.NNN` 时取到源码行，缺行号时按日志位置记录（如 `File 'x.sty' not found`）。
2. **级联归因**：缺 `.sty` 会让后面的命令全部变成 `Undefined control sequence`；解析后把这类错误标为
   `cascade_of: 缺包`，提示先修根因，避免逐条瞎改。
3. **只在能判定的地方改**：重复 `\label` 改名、`\cite` 大小写对齐 `.bib`、未闭合环境在
   `\end{document}` 前补 `\end{...}`；每一处写进 `fixes.jsonl`。需要判断语义的错误（未定义引用、
   列数不符、数学符号）只报告不改。
4. **多轮直到收敛**：`latexmk` 存在时交给它；否则 `pdflatex` → 有 `\citation` 且存在 `.bib` 时跑
   `bibtex` → 再跑到 `.aux` 稳定（最多 4 轮），每轮命令与退出码都记录。
5. **没有 TeX 也给出结论**：环境无 `latexmk/pdflatex/xelatex/lualatex` 时，用案例提供的 `.log` 做
   定位，`uncertainty.json` 明确写"未执行编译"，不伪造 PDF 或"编译通过"。

## 自查（20 项）

阻断 7 项：`main_file` `envs_balanced` `braces_balanced` `refs_defined` `cites_resolved`
`log_errors` `template_required`。
提醒 13 项：`math_balanced` `specials_escaped` `labels_unique` `labels_used` `graphics_exist`
`overfull_boxes` `rerun_converged` `todo_markers` `packages_unique` `bib_uncited`
`verification_available` `float_labels` `materials_complete`。

阈值与判定细节见 `references/checks.md`。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | `status: pass`，阻断与提醒全过 |
| 1 | `status: warn`，只有提醒未过 |
| 2 | `status: fail`，存在阻断问题（含日志里的编译错误） |
| 3 | `no_case` / `bad_case` / `no_materials`，输入不可用 |

## 边界

- 不改写论文内容：语义、数值、结论一律不动，只在报告里指出问题行。
- 不保证一次修好全部错误：修完仍失败的，`errors.json` 与 `build_report.md` 保留原错误与行号。
- 字体缺失与宏包缺失只报告并给出安装线索，不在运行时联网安装。
- 编译器版本、宏包版本来自实际调用；没有编译器时如实标注，不推测版本。
