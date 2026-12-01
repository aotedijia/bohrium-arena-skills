# 故障与处置

## 依赖类

| 现象 | 原因 | 处置 |
|---|---|---|
| `ModuleNotFoundError: pymupdf` | 未安装 | `python -m pip install -r requirements.txt`；已有 `fitz` 时走兼容导入 |
| 切分后段落数异常少 | 无 PyMuPDF，退回 `pdftotext` 合并成段 | 看 `result.json.limits` 的引擎说明；重建段落需装 PyMuPDF |

## 输入类

| 现象 | 原因 | 处置 |
|---|---|---|
| `status: failed`，`no PDF found` | 路径未给且目录无 PDF | 检查 `--case`/`--input`/`--pdf` |
| `status: failed`，"有打开口令" | 加密 PDF | 索取无口令版本；本 Skill 不破解 |
| `status: failed`，"无法作为 PDF 打开" | 损坏、空文件、后缀不符 | 校验文件头与大小 |
| `status: failed`，"未解析出任何页面" | 扫描件、纯图页 | 先 OCR 再翻译；本 Skill 不产出来源不明的译文 |
| 段落里有大段乱码 | 字体缺 ToUnicode 映射 | 该段标 `note` 说明，人工对照 PDF 处理 |

## 流程类

| 现象 | 原因 | 处置 |
|---|---|---|
| `prepare` 后所有段 `zh` 为空 | 正常：等待翻译 | 按 `references/workflow.md` 分批填写 |
| `apply` 返回 `unknown` 段号 | patch 里的 id 不属于本文 | 用 `segment_io.py show` 重新取准确 id |
| 回填后段落顺序变了 | 不应发生：`apply` 按 id 合并 | 检查是否手工整体覆盖了 `segments.json` |
| 重复运行 `prepare` 覆盖译文 | `prepare` 会重写 `segments.json` | 已生成的译文先备份；`finish` 不会触碰原文 |
| 术语表改了但核验结果没变 | 新术语 `zh` 为空 | 填 `zh` 后再跑 `finish` |

## 核验类

| 现象 | 原因 | 处置 |
|---|---|---|
| `number_missing` 指向 `50ms` | 早期版本把 `m` 当百万 | 已修：倍率后不接字母才生效；若仍报，确认译文是否真的漏了 50 |
| `number_added` 指向年份 | 译文补了出版年 | 删除译文中的额外年份，或确认原文确有该年 |
| 大量 `glossary_miss` | 术语表与译文口径不一致 | 统一：要么全用译名，要么把 `zh` 填成原文术语 |
| `negation_lost` 误报 | 原文是 `not only` 或修辞性否定 | 已排除 `not only`；其余按段人工确认后改译文 |
| `length_ratio` 报警但译文完整 | 公式或术语密集段 | 属提示项，不阻塞；可在 `note` 写明原因 |

## 复核顺序

1. `python src/cli.py finish --out out` 看 `checks.blocking` 是否下降；
2. 打开 `out/bilingual.md`，抽查摘要、方法、结论各一段，对照原文读；
3. 打开 `out/checks.json`，按 `kind` 从硬性项往下处理；
4. 打开 `out/glossary_locked.csv`，确认没有一名多词；
5. 确认 `out/result.json` 的 `status`、`stats.coverage`、`limits` 与实际一致。
