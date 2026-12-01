# Nanopublication · 使用说明

把论文的结论拆成一条条可核验的断言，绑定原文证据，导出为 TriG。

## 安装

```bash
python -m pip install -r requirements.txt   # pymupdf, pillow
python -m pip install rdflib                # 可选：真实的 RDF 解析校验
python src/doctor.py
```

## 一次完整调用

```bash
python src/cli.py prepare --case /input/case.json --out /app/output
python src/claim_io.py show --out /app/output --count 10 --drafts
# 编辑 patch.json 后
python src/claim_io.py apply --out /app/output --patch patch.json
python src/cli.py finish --case /input/case.json --out /app/output
```

没有 `case.json` 时直接给 PDF：

```bash
python src/reproduce.py paper.pdf --out out
```

## 产物怎么用

| 文件 | 用途 |
|---|---|
| `nanopubs.trig` | 导入三元组库（rdflib、GraphDB、Virtuoso 等）；每个断言四个命名图 |
| `claims.csv` | 人工通读：一行一条断言，含证据与通过/拒绝状态 |
| `validation.json` | 返修清单：按断言列出阻断项与提示项 |
| `claims.json` | 程序处理：保留 `draft` 标记与完整证据字段 |

TriG 中每条断言的图命名：

```
https://w3id.org/bohrium/arc/<case>/np/<claim>/{Head,assertion,provenance,pubinfo}
```

assertion 图同时给出 n 元结构（`bohr:Claim` 节点带 subject/relation/object）与直接三元组（`<subject> bohr:<relation> <object>`），下游可任选。

## 设计取舍

**拆解交给模型，约束交给脚本。** 断言粒度、关系方向、限定条件是语义判断；而"证据是否真在原文里""类型是否匹配""是否重复"是机械判断。把后者写成校验器，模型就无法用"看起来合理"的断言蒙混过关。

**受控关系词表。** 16 个关系，每个声明允许的主客体类型。这既统一了不同论文的表达（`improves` 永远是 method→metric），也能直接抓出方向反了的断言（把"数据集被模型使用"写成 `uses`）。

**证据是子串，不是转述。** `evidence.quote` 必须是所引区块原文的子串（去空白比较）。这一条排除了"模型自己总结一句当证据"的常见做法。

**draft 标记不隐藏。** 起草阶段所有断言都是 `draft: true`，未复核的断言会一直带着提示，`status` 也不会变成 `success`。

## 适用范围

适用：含明确结论句的科研论文（期刊、会议、预印本），英文或中文，单栏或双栏。

不适用：扫描件、以图表为主且结论只在图中的论文、需要跨文献融合的任务、需要推断未陈述内容的任务。

## 已知限制

- 起草阶段的 subject/object 是启发式切分，需要复核；核对成本主要在关系方向与限定条件；
- 图表内的数值不进入断言（图内文字被排除出正文流）；
- 不判断断言的科学正确性，只判断它与原文陈述是否一致、结构是否合规；
- 同一结论在不同章节重复出现时，按三元组去重，可能丢掉不同语境下的细微差别；
- 中文论文的关系线索词覆盖弱于英文。

## 目录结构

```
SKILL.md
README.md
references/
  fields.md       断言字段字典
  relations.md    受控关系词表与类型约束
  checks.md       核验口径与 TriG 结构
  failures.md     故障对照
examples/         合成示例
src/
  cli.py          prepare / finish
  prepare.py      候选句选择与断言起草
  claim_io.py     批量读写
  relations.py    关系词表、类型约束、线索词
  validate.py     逐条核验
  serialize.py    TriG 序列化与结构自检
  emit.py         合同字段映射
  reproduce.py    ARM manifest 入口
  parse_document.py / extract.py / layout.py / structure.py / tables.py  解析内核
```

## 许可

MIT。
