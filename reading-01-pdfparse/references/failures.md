# 故障与处置

## 依赖类

| 现象 | 原因 | 处置 |
|---|---|---|
| `ModuleNotFoundError: pymupdf` | 未安装或环境不对 | `python -m pip install pymupdf`；或在已有 `fitz` 的环境里走兼容导入 |
| `doctor.py` 报 tesseract 缺失 | 无 OCR 引擎 | 不影响文字层 PDF；扫描件会记入 `scanned_pages`，不伪造文本 |
| `pdftotext` 找不到 | poppler 未装 | 仅影响回退路径；有 PyMuPDF 时不需要 |

## 输入类

| 现象 | 原因 | 处置 |
|---|---|---|
| `status: failed`，`no PDF found` | `case.json` 未给路径且输入目录无 PDF | 检查 `--input` 与 `case.json` 的 `pdf`/`files` 字段 |
| 页数与 PDF 不一致 | 文件被替换或损坏 | `source.sha256_16` 与复核文件比对 |
| `status: failed`，`limits` 含"有打开口令" | PDF 需要用户口令 | 不尝试破解；向材料方索取无口令版本 |
| `status: failed`，`limits` 含"无法作为 PDF 打开" | 文件损坏、空文件或后缀不符 | 校验文件头 `%PDF-`、大小与来源 |
| `limits` 含"第 N 页解析失败" | 单页结构损坏 | 其余页照常输出；该页需重取或人工补录 |
| `case.json` 含 UTF-8 BOM 导致读取失败 | 编辑器保存时写入 BOM | 读取端已用 `utf-8-sig`，正常解析；自行改脚本时保留该编码 |

## 解析质量类

| 现象 | 原因 | 处置 |
|---|---|---|
| `coverage < 0.95` | 有文字未被块级抽取捕获 | 看 `limits`，对照该页渲染图；必要时用 `pdftotext` 回退比对 |
| `order_violations > 0` | 浮动图、双栏误判 | 看该页 `blocks` 的 `column`/`order`；通栏图是否被识别为分段器 |
| 章节树层级错误 | 标题字号与正文接近、或编号不规范 | 检查 `size`/`bold`；必要时在 `structure.heading_level` 增补编号模式 |
| 表格缺失 | 无框线或检测行数不足 | 单元格文本仍在正文流；`limits` 会说明 |
| 表格列错位 | 合并单元格、跨页续表 | 当前不自动拼接；以原表图块与正文行为准 |
| 图块为空或过小 | 图由大量小图元组成、被面积阈值过滤 | 调 `cluster_images` 的面积与边长阈值 |
| 公式变成乱码 | 字体缺 ToUnicode 映射 | 保留原字符并标 `math`；报告中说明可能失真 |

## 运行类

| 现象 | 原因 | 处置 |
|---|---|---|
| 处理超时 | 页数多、图块多 | 先 `--no-figures` 只出文本与结构，再补图 |
| 内存占用高 | 大页 PDF 渲染 200 dpi | 降低 `crop_region` 的 `dpi`，或只导出被题注锚定的图块 |
| 输出目录残留旧表 | 上次运行的文件未清理 | `parse_document` 会删除未通过过滤的表格 markdown；必要时手动清空 `tables/` |

## 复核顺序

1. `python src/selfcheck.py --out out --pdf paper.pdf`；
2. 打开 `out/run_report.json` 看 `limits` 与 `checks`；
3. 抽查 `out/fulltext.md` 的跨栏页（对比 PDF 渲染）；
4. 抽查 `out/tables/*.md` 与原文表；
5. 抽查 `out/evidence.csv` 任一行的 bbox 是否落在对应段落上。
