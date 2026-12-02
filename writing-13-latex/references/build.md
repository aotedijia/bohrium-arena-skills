# 编译流程与复现记录

## 编译器选择

按顺序探测 `latexmk`、`pdflatex`、`xelatex`、`lualatex`；`--compiler PATH` 可指定任意可执行文件。
中文稿件建议 `xelatex`，因为 `ctex` 依赖 `fontspec` 宏包加载中文字体。

## 轮次

`latexmk` 存在时一次调用由它自己处理 bibtex 与 rerun，记录为 1 轮；否则：

1. `pdflatex -interaction=nonstopmode -file-line-error -output-directory=<out> main.tex`
2. 第 1 轮后若 `.aux` 含 `\citation` 且工程里有 `.bib`，执行 `bibtex main`
3. 继续 `pdflatex`，直到 `.aux` 的 sha256 与上一轮相同且退出码为 0，最多 4 轮

不使用 `-halt-on-error`：那会停在第 1 条错误，恰好是题面批评的行为。非停止模式下日志里含全部错误，
逐条定位。

## 记录

`compile.json` 保存：

| 字段 | 含义 |
|---|---|
| `compiler` | 实际使用的可执行文件路径与名称；未找到时为 `null` |
| `commands[]` | 每条命令、退出码、耗时、最后 3 行输出 |
| `passes` | 实际轮次 |
| `converged` | 是否收敛（`.aux` 稳定且退出码 0） |
| `pdf` / `pdf_bytes` | 产物路径与大小；小于 1500 字节视为空文档并备注 |

## 复现他处的编译

按 `compile.json` 的 `commands` 原样执行即可；差别通常来自：

- TeX 发行版不同（`TeX Live 2023` vs `MiKTeX`），宏包版本随之不同；
- 缺字体（`Font ... not loadable`），需要装 `texlive-fonts-extra` 或系统字体；
- 中文模板需要 `xelatex`/`lualatex`，用 `pdflatex` 会报 `Unicode character` 类错误。

这些差异会出现在 `build_report.md` 的警告表里，不会被静默吞掉。

## 无 TeX 环境

探测不到编译器时：跳过编译，用案例提供的 `.log` 定位错误，`result.compile.executed = false`，
`uncertainty.json` 写明"未执行编译"，产物里不会出现伪造的 `main.pdf`。
