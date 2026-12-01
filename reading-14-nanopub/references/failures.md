# 故障与处置

## 依赖类

| 现象 | 原因 | 处置 |
|---|---|---|
| `ModuleNotFoundError: pymupdf` | 未安装 | `python -m pip install -r requirements.txt` |
| `limits` 含"未安装 rdflib" | 没有 RDF 解析器 | `python -m pip install rdflib`；不装也能导出，但只做结构自检 |

## 输入类

| 现象 | 原因 | 处置 |
|---|---|---|
| `status: failed`，`no PDF found` | 路径缺失 | 检查 `--case` / `--input` / `--pdf` |
| `status: failed`，"有打开口令" | 加密 PDF | 索取无口令版本 |
| `status: failed`，"无法作为 PDF 打开" | 损坏或空文件 | 校验文件头与大小 |
| `status: failed`，"未解析出任何页面" | 扫描件 | 先 OCR；不产出无证据的断言 |
| 断言数远少于预期 | 章节未识别或正文被当作图表标签 | 看 `parsed.json` 的 `sections` 与 `blocks`；必要时用 `--pdf` 指定文件重跑 |

## 断言质量类

| 现象 | 原因 | 处置 |
|---|---|---|
| 主体全是同一实体（如 SAM） | 首句为"We introduce…"，主语退化为论文主实体 | 复核时把主语改为具体方法/组件，或把该句降级为非断言 |
| 客体是半截短语 | 动词切分落在从句中 | 复核时重写 `object.label`，保留 `evidence.quote` |
| 关系多为 `is_a` | 句中没有命中线索词 | 按语义改选具体关系；`is_a` 只用于分类 |
| 大段断言被判"多分句" | 原句本身含并列 | 拆成两条断言，各自绑定同一段证据（`evidence.quote` 可为同一子串的不同片段） |
| 断言含 all/every 被判过宽 | 原文确实泛化 | 补 `qualifiers.scope` 写明范围，或把断言收敛到实验条件 |
| 同一结论出现两次被去重 | 不同章节重复陈述 | 保留信息量更大的一条，另一条在 `qualifiers` 注明语境 |

## 校验类

| 现象 | 原因 | 处置 |
|---|---|---|
| `evidence.quote 不是所引区块原文的子串` | 改写了引文，或换了 block_id | 从 `parsed.json` 复制原句；不要手打 |
| `evidence.page 与区块所在页不一致` | 从别的页取了 quote | 以 `block_id` 为准改页码 |
| `关系不在受控词表内` | 自造关系名 | 从 `relations.md` 选最接近的；确需新增则按扩展流程改 `relations.py` |
| `与 c0xx 三元组重复` | 两条断言同主同宾同关系 | 合并，或在客体上区分具体条件 |
| TriG 结构自检未通过 | 断言被并发改写 | 重跑 `finish`，不要手工编辑 `nanopubs.trig` |

## 复核顺序

1. `python src/cli.py finish --out out` 看 `checks.blocking`；
2. 打开 `out/validation.json`，先处理阻断项，再看提示项；
3. 打开 `out/claims.csv`，按 `status=ok` 行抽三条，回 PDF 核对证据；
4. 装 rdflib 时确认 `checks.rdf_ok` 为 true；
5. 确认 `result.json` 的 `status` 与 `stats.accepted/rejected/drafts` 和实际一致。
