# writing-13-latex

LaTeX 写作与编译 skill：把编译不过或来源不明的稿件推进到"能编译、改动可查、结论可复核"。

## 目录

```
SKILL.md              触发条件、调用方式、输出、退出码、边界
src/
  reproduce.py        平台入口：固定执行 finish，异常也写 result.json
  cli.py              prepare / finish / check
  io_case.py          case.json → 工程视图（内联、路径、清单、目录）
  texscan.py          环境/花括号/数学/特殊字符/label/ref/cite/宏包扫描
  bibscan.py          .bib 条目解析
  logscan.py          日志 → 带文件与行的错误、警告分类、级联归因
  fix.py              三类可回退修复，逐条记录
  build.py            编译器探测、多轮编译、bibtex、收敛判断
  checks.py           20 项自查（7 阻断 / 13 提醒）
  render.py           报告渲染
  report.py           产物与 result.json
  emit.py             契约字段 → 产物映射
examples/
  broken/             有 4 处编译错误 + 4 处静态问题的稿件，含失败日志
  fixed/              修复后版本，含成功日志
  zh/                 中文稿件，无日志（演示静态检查与中文模板必填项）
references/           checks / scan / log / build 四份规则说明
tools/check_examples.py  三份示例 + 四种输入形态自检
```

## 用法

```bash
python src/reproduce.py --case /input/case.json --out /app/output
python src/cli.py check --out /app/output
python tools/check_examples.py
```

## 实测

| 示例 | 期望 | 实际 |
|---|---|---|
| broken | `fail`（exit 2） | 4 条编译错误定位到行、2 条阻断（未定义引用、日志错误）、5 处修复 |
| fixed | `pass`（exit 0） | 20 项全过，无修复 |
| zh | `warn`（exit 1） | 静态全过，仅"无日志/无编译器"提醒 |
| 输入形态 | 内联 / 工程目录 / 仅日志 / 缺 case | 4/4 符合预期（缺 case 退出码 3 且写 result.json） |

无 TeX 环境下的 `fixed` 示例仍得 `pass`：`verification_available` 认可"有日志可核验"。
用假编译器（`.cmd` wrapper 指向 Python 桩）验证过 `build.py` 的调用、日志捕获、PDF 复制与收敛判断。

## 限制

- 语义正确性不在检查范围：公式含义、数值与原文一致性需要人读。
- 自动修复只覆盖重复 label、cite 大小写、未闭合环境三类。
- 没有编译器时不生成 PDF，`uncertainty.json` 明写未执行编译。
