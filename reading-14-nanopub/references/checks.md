# 核验口径与 TriG 结构

## 阻断项（不写入 TriG）

| 判据 | 说明 |
|---|---|
| 缺字段 | `text` / `relation` / `subject` / `object` / `evidence` 任一为空 |
| 关系不在词表 | `relation` 不是 16 个之一 |
| 类型不匹配 | 主体或客体类型不在该关系允许的集合内 |
| 证据不是原文子串 | `evidence.quote` 去空白后不是所引区块原文的子集 |
| 页码与区块不一致 | `evidence.page` 与该块实际页码不同 |
| 区块不存在 | `block_id` 不在 `parsed.json` |
| 三元组重复 | 归一化后的 (subject, relation, object) 已出现 |

## 提示项（写入但在清单中标出）

| 判据 | 含义 |
|---|---|
| `draft: true` | 断言未复核 |
| 多分句 | 句中出现分号，或 ≥2 个 and/but/whereas/while，可能不是最小断言 |
| 范围过宽 | 含 all/every/always/never/only/any 但未给 `scope` |
| 依据缺失 | `confidence.basis` 为空 |
| 证据类型非常规 | `evidence.type` 不是 direct/inferred |

## TriG 结构

每条断言一个 nanopublication，四个命名图：

```trig
<.../np/c012/Head> {
  <.../np/c012/> a np:Nanopublication ;
      np:hasAssertion <.../np/c012/assertion> ;
      np:hasProvenance <.../np/c012/provenance> ;
      np:hasPublicationInfo <.../np/c012/pubinfo> .
}

<.../np/c012/assertion> {
  <.../np/c012/claim> a bohr:Claim ;
      rdfs:label "…" ;
      bohr:subject <.../subject> ;
      bohr:relation bohr:achieves ;
      bohr:object <.../object> .
  <.../subject> bohr:achieves <.../object> .      # 直接三元组
  <.../subject> a bohr:Method ; rdfs:label "SAM" .
  <.../object>  a bohr:Result ; rdfs:label "…" .
}

<.../np/c012/provenance> {
  <.../assertion> prov:wasDerivedFrom <.../source> ;
      prov:wasGeneratedBy <…/agent/nanopub-claim-extraction> .
  <.../source> a bohr:SourceBlock ;
      bohr:page 9 ; bohr:blockId 98 ; bohr:section "…" ;
      bohr:evidenceType "direct" ; bohr:quote "…" ;
      bohr:paper <.../paper> .
  <.../paper> a bohr:Paper ; dct:title "…" ; dct:creator "…" ;
      dct:issued "2023"^^xsd:gYear ; bohr:doi "…" .
}

<.../np/c012/pubinfo> {
  <.../np/c012/> prov:wasAttributedTo <…/agent/…> ;
      prov:generatedAtTime "2026-12-01T00:00:00Z"^^xsd:dateTime ;
      dct:license <https://creativecommons.org/licenses/by/4.0/> ;
      bohr:confidenceBasis "…" .
}
```

要点：

- 断言图同时给出 n 元结构与直接三元组，下游按需取用；
- 证据放在 provenance 而不是 assertion——断言本身不应包含出处，出处是断言之外的信息；
- `prov:generatedAtTime` 可由 `--timestamp` 固定，用于复现；缺省取当前时间。

## 序列化校验

1. **结构自检**（始终执行）：`np:Nanopublication` 数量 = 断言数 = 三类指针数量；花括号配对。
2. **真实解析**（装 `rdflib` 时）：以 TriG 解析，报告三元组数与图数；失败则记入 `limits`。
3. 未装 `rdflib` 时 `limits` 明确写"未做 RDF 解析"，不假装校验过。

## 结果状态

| `status` | 条件 |
|---|---|
| `success` | 无阻断项，且没有断言仍为 draft |
| `partial` | 有断言被拒、或有 draft、或 rdflib 解析失败 |
| `failed` | 没有产出任何断言（输入不可读） |
