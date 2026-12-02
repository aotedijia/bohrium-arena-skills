# 日志解析与错误定位

编译日志是本题的主要证据来源。解析目标：把每条错误落到文件与行，并给出根因类别，而不是复述第一行。

## 错误块结构

```
! Missing $ inserted.
<inserted text>
                $
l.42 visible in both batches, and the fit uses a linear model with x_i
                                                                        as the predictor.
```

- `!` 开头是错误消息；`l.NNN` 之后那一行是出错的源码行（TeX 会用空格对齐到出错位置）。
- 有的错误没有 `l.NNN`，例如 `! LaTeX Error: File 'booktabs.sty' not found.`——它发生在读宏包时，
  此时用文件栈里当前的文件名并保留 `line: null`，报告里写"位置：读宏包处"。
- 连续两个 `!` 之间没有 `l.NNN` 时，前一条仍要收进结果，不能被后一条覆盖。

## 文件栈

日志里的 `(./main.tex`、`(/usr/share/.../natbib.sty)` 是 TeX 打开/关闭文件的记录。用括号配对维护
栈：遇到 `(` 后跟 `.tex/.sty/.cls` 就压栈，遇到 `)` 弹栈。错误发生时的栈顶就是"哪个文件出错"。

## 警告分类

| 类别 | 来源 | 用途 |
|---|---|---|
| `undefined_citation` | `Citation 'x' ... undefined` | 与 `.bib` 交叉核对，指出具体 key |
| `undefined_reference` | `Reference 'x' ... undefined` | 与 `\label` 交叉核对 |
| `missing_file` | `File 'x' not found` | 缺宏包/图片/文献，给出文件名 |
| `box` | `Overfull/Underfull \hbox` | 版式溢出，附 `at lines N--M` |
| `rerun` | `Rerun to get cross-references right` | 说明还需一轮 |
| `font` | `Font ... not loadable` | 字体缺失，常见于换发行版后 |

## 级联归因

缺 `.sty` 时，TeX 会继续跑，随后每条用到该宏包命令的地方都报 `Undefined control sequence`。
解析完成后做一次归因：若日志中存在 `not found` 类错误，则其**之后**的 `undefined_command` 错误标
`cascade_of: <缺包消息>`，提示先修缺包再逐条看剩余错误。示例里 `\bottomrule` 的未定义命令就是这样被
归到 `booktabs.sty` 缺失下的。

## 无日志时

`log_errors` 不阻断，`verification_available` 提醒"未经核验"；`uncertainty.json` 写明未执行编译。
不把静态扫描的结论冒充编译结果。
