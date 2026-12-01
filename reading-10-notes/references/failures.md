# 故障与处置

## 依赖类

| 现象 | 原因 | 处置 |
|---|---|---|
| `ModuleNotFoundError: pymupdf` | 未安装 | `python -m pip install pymupdf`；已有 `fitz` 的环境走兼容导入 |
| `doctor.py` 报 tesseract 缺失 | 无 OCR | 不影响文字层 PDF；扫描页会记入 `uncertainties.json` |
| `pdftotext` 找不到 | 未装 poppler | 仅影响回退路径 |

## 输入类

| 现象 | 原因 | 处置 |
|---|---|---|
| `status: failed`，`no PDF found` | `case.json` 未给路径且目录无 PDF | 检查 `--input`、`--pdf` 与 `case.json` 的 `pdf`/`files` 字段 |
| `status: failed`，`limits` 含"有打开口令" | PDF 需用户口令 | 不尝试破解，索取无口令版本 |
| `status: failed`，`limits` 含"无法作为 PDF 打开" | 损坏、空文件或后缀不符 | 校验文件头与大小 |
| `status: failed`，`limits` 含"未产出任何笔记" | 整篇无文字层 | 走 OCR 或人工阅读 |
| `case.json` 带 BOM | 编辑器保存引入 BOM | 读取端已用 `utf-8-sig`；自写脚本时保留 |

## 笔记质量类

| 现象 | 原因 | 处置 |
|---|---|---|
| 卡片多个字段指向同一句 | 线索权重未能区分 | 检查该句是否同时命中多组线索；可调 `CARD_FIELDS` 权重与负向线索 |
| 卡片某字段为空 | 原文未明确报告，或表述不含线索 | 看 `uncertainties.json` 的 `field_empty`；人工确认后再补 |
| 章节"目的"是过渡句 | 该节首句承接上文 | 人工把 `purpose` 改为该节主题句，保留 `quote` |
| 某章节无要点 | 该节只有一两句，或全是题注 | 记入 `section_no_keypoint`，人工补读 |
| 局限字段混入方法细节 | "limitation of using …" 是对设计选择的说明 | 已对 `of using`、`previous methods` 等扣分；仍误判时人工替换 |
| 笔记数为 0 | 无文字层或结构全失败 | 看 `status` 与 `uncertainties.json`，不要当作"论文没有内容" |

## 核验类

| 现象 | 原因 | 处置 |
|---|---|---|
| `problem_count > 0`，集中在少数条目 | 改写引入新词或改数 | 按 `problems[].note_id` 定位，改回或调整 `quote` |
| 大量条目引文不匹配 | 用旧版 `parsed.json` 配新版笔记 | 重跑 `cli.py` 生成同批次产物 |
| 数值检查报错但语义无误 | 数字来自相邻块 | 确认后可在该条 `quote` 中补齐来源句 |

## 运行类

| 现象 | 原因 | 处置 |
|---|---|---|
| 处理超时 | 页数多、图块多 | 先只出笔记（`--no-figures` 等价的裁剪由 `parse` 参数控制），再补图 |
| 内存占用高 | 大页 PDF 高 dpi 渲染 | 降低裁剪 dpi 或跳过图块渲染 |
| 重复运行结果不同 | 不应发生 | 全流程无随机采样；若出现，检查输入 PDF 是否被替换（比对 `source.sha256_16`） |

## 复核顺序

1. `python src/notes_check.py --out out` 确认 `ok: true`；
2. 打开 `out/uncertainties.json`，逐条决定是否需要人工补；
3. 抽查 `out/notes.md` 的前三节与最后一节，看章节切分是否符合论文结构；
4. 打开 `out/card.json`，确认五个字段互不重复且与摘要一致；
5. 随机取 `anchors.csv` 三行，按 `block_id` 回 PDF 核对。
