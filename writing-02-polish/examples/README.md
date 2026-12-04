# 示例

三份**示意**输入与对应输出，用于说明接口与核验边界。**不是正式评测结果**，也不是平台固定案例的答案。

| 目录 | 演示什么 | 关键点 |
|---|---|---|
| `abstract/` | 英文摘要润色 | 中式开头、主谓一致、冠词、术语三种写法归一、宣传语、过强断言降级 |
| `latex/` | LaTeX 结果段润色 | 公式、`\cite`、`\ref`、`\begin{equation}` 原样保留；只改句内错误 |
| `zh/` | 中文摘要润色 | 直译框架、名词化冗余（`进行分析`）、半角逗号、术语大小写 |
| `edge/` | 无正文输入 | 输出 `status: failed`、列出顶层键、退出码 3 |

## 运行

```bash
# 在 skill 根目录
python src/cli.py prepare --case examples/abstract/case.json --out /tmp/abs
python src/cli.py report  --case examples/abstract/case.json \
       --edits examples/abstract/edits.jsonl.txt --out /tmp/abs
```

`expected/` 里只保留四件：改后全文、逐条修改记录（CSV）、核验结果、结果清单。其余过程件（`worksheet.md`、`diagnose.json`、`glossary.json`、`qa.md`、`units.json`）由命令现场生成。

一次性核对全部示例：

```bash
python tools/check_examples.py
```

## 负向测试

`abstract/bad-edits.jsonl.txt` 故意做三件错事：把 AUC 从 `0.78` 改成 `0.81`、删掉 `[12,13]`、把 `may` 改成 `definitely` 却声明 `kept`。运行后应当 `status: fail`、退出码 2，阻断项为：

- `protected_spans`：引用 `cite:12|13` 丢失
- `number_values`：`num:0.78` → `num:0.81`
- `claim_strength`：声明 `kept`，实际 `strengthened`

```bash
python src/cli.py report --case examples/abstract/case.json \
       --edits examples/abstract/bad-edits.jsonl.txt --out /tmp/bad
```

这条路径用来验证核验器不是"永远通过"的装饰：它必须能拦住真实的破坏性改动。

## 数字

| 示例 | 句数 | 改动条目 | 硬错误 | 软提示 | 术语违规 | 受保护片段 | 结论 |
|---|---|---|---|---|---|---|---|
| abstract | 7 | 15 | 5 → 0 | 6 → 2 | 4 → 0 | 11 处未动 | warn（1 处强度变化待确认） |
| latex | 5 | 4 | 3 → 0 | 0 → 0 | 0 → 0 | 10 处未动 | pass |
| zh | 4 | 3 | 0 → 0 | 5 → 1 | 1 → 0 | 2 处未动 | pass |

这些数字来自 `tools/check_examples.py` 的复现运行，可随时重算。
