"""Closed vocabulary for the knowledge graph: node types, relation signatures, merge bases.

Everything the extractor is allowed to emit is declared here. A type or relation that is
not in this module is rejected at validation time instead of being silently accepted, so
the graph cannot drift into an open-ended tag soup.
"""
from __future__ import annotations

# --- node types -------------------------------------------------------------------
# `subtype` is a closed list per type. Subtype participates in identity: two mentions
# with the same label but different subtypes are different objects and are not merged.
NODE_TYPES: dict[str, dict] = {
    "PAPER": {
        "subtypes": [],
        "desc": "一篇文献（source），由 corpus-manifest / case.json 生成，不由模型抽取",
    },
    "PERSON": {
        "subtypes": [],
        "desc": "研究者：作者，或正文中被具名引用的研究者",
    },
    "STUDY": {
        "subtypes": [],
        "desc": "本研究的某个具体数据/实验情境（队列、样本集、模型实例）。每篇论文至少一个，自动创建，不跨篇合并",
    },
    "MATERIAL": {
        "subtypes": ["specimen", "analyte", "marker", "reagent", "organism", "material"],
        "desc": "材料：样本类型（血浆）、分析物（cfDNA）、标志物（SEPT9）、试剂（KOH）、物种/细胞系、"
                "以及一般材料（催化剂、载体、电极）",
    },
    "METHOD": {
        "subtypes": ["assay", "sequencing", "statistics", "software", "protocol"],
        "desc": "方法：实验/计算流程、算法、软件、统计方法",
    },
    "TASK": {
        "subtypes": ["detection", "diagnosis", "prediction", "screening", "classification"],
        "desc": "任务：论文声称要解决的问题",
    },
    "DATASET": {
        "subtypes": ["cohort", "public_dataset", "benchmark"],
        "desc": "数据集/队列。跨篇默认不合并，除非有外部标识（accession、DOI、注册号）",
    },
    "METRIC": {
        "subtypes": ["performance", "error", "agreement", "count"],
        "desc": "指标：敏感度、特异度、AUC、准确率等",
    },
    "VALUE": {
        "subtypes": ["number", "range"],
        "desc": "具体数值结果，必须带 metric 与条件；数值字符串须在引文中出现",
    },
    "FINDING": {
        "subtypes": ["claim", "conclusion", "limitation"],
        "desc": "结论：作者对结果的陈述或判断（可与他人结论冲突）",
    },
}

# --- relations --------------------------------------------------------------------
# subject/object are lists of allowed node types. `inverse` is used by the query layer to
# report direction unambiguously; `qualifiers` lists keys required for a complete statement.
RELATIONS: dict[str, dict] = {
    "uses_method": {
        "subject": ["STUDY", "METHOD"],
        "object": ["METHOD"],
        "desc": "主体在其情境中使用某方法；方向：使用者 -> 方法",
        "qualifiers": [],
    },
    "evaluates_on": {
        "subject": ["STUDY", "METHOD"],
        "object": ["DATASET"],
        "desc": "在某队列/数据集上评估；方向：被评估对象 -> 数据",
        "qualifiers": [],
    },
    "measures": {
        "subject": ["STUDY"],
        "object": ["METRIC"],
        "desc": "研究报告了某指标；方向：研究 -> 指标",
        "qualifiers": [],
    },
    "reports_value": {
        "subject": ["STUDY"],
        "object": ["VALUE"],
        "desc": "研究报告了某具体数值；metric 与 condition 写入 qualifiers",
        "qualifiers": ["metric"],
    },
    "outperforms": {
        "subject": ["METHOD", "STUDY", "MATERIAL"],
        "object": ["METHOD", "STUDY", "MATERIAL"],
        "desc": "前者优于后者（作者报告的比较结论）；方向不可颠倒。标志物之间的性能比较按 MATERIAL 处理",
        "qualifiers": [],
    },
    "comparable_to": {
        "subject": ["METHOD", "STUDY"],
        "object": ["METHOD", "STUDY"],
        "desc": "作者报告两者相当/无显著差异；不是『相同』",
        "qualifiers": [],
    },
    "addresses_task": {
        "subject": ["METHOD", "STUDY", "MATERIAL"],
        "object": ["TASK"],
        "desc": "用于解决某任务；方向：手段 -> 任务",
        "qualifiers": [],
    },
    "analyzes_material": {
        "subject": ["STUDY", "METHOD"],
        "object": ["MATERIAL"],
        "desc": "检测/分析某样本或分析物",
        "qualifiers": [],
    },
    "variant_of": {
        "subject": ["METHOD", "MATERIAL"],
        "object": ["METHOD", "MATERIAL"],
        "desc": "前者是后者的变体/改进版本（如 nested MSP 之于 MSP）",
        "qualifiers": [],
    },
    "part_of": {
        "subject": ["TASK", "METRIC", "METHOD", "MATERIAL", "STUDY", "VALUE"],
        "object": ["TASK", "METRIC", "METHOD", "MATERIAL", "PAPER", "STUDY"],
        "desc": "组成/归属关系（子任务、子指标、流程步骤、研究属于论文）",
        "qualifiers": [],
    },
    "supports": {
        "subject": ["STUDY", "FINDING"],
        "object": ["FINDING"],
        "desc": "为该结论提供支持证据；不是『证明』",
        "qualifiers": [],
    },
    "contradicts": {
        "subject": ["FINDING", "STUDY"],
        "object": ["FINDING"],
        "desc": "与该结论冲突；跨篇冲突只能这样记录，不能合并成一个结论",
        "qualifiers": [],
    },
    "authored_by": {
        "subject": ["PAPER"],
        "object": ["PERSON"],
        "desc": "作者关系，由 manifest 生成",
        "qualifiers": [],
    },
}

# --- evidence strength -------------------------------------------------------------
# Only `direct` counts as a graph fact. `reported` marks statements the paper attributes to
# another work; `hedged` marks modal/uncertain wording. Both are kept but flagged, so a
# query never silently upgrades a citation into the paper's own result.
STRENGTHS = {
    "direct": "本文正文直接陈述，引文即依据",
    "reported": "本文转述他人工作（引文含 [n] 或 he/she/they reported）",
    "hedged": "含可能/提示/相关等限定词，不能当作已确立结论",
}

# --- merge bases -------------------------------------------------------------------
# A cross-paper merge is only allowed when at least one basis below is attested. The basis
# string is written into alignment.json together with the paragraph that attests it.
MERGE_BASES: dict[str, str] = {
    "name_variant": "归一后完全相同：大小写、连字符、空格、复数差异",
    "abbrev_defined": "某篇正文定义了『全称 (缩写)』或『缩写 (全称)』，另一表述与之对应",
    "explicit_same_as": "正文明确写出『also known as / formerly / renamed』等同义表述",
    "external_id": "共享外部标识：accession、DOI、注册号、URL",
}

# Reasons a candidate pair is kept separate. `blocking: true` means a merge would be wrong,
# not merely unsupported.
NON_MERGE: dict[str, dict] = {
    "type_mismatch": {"blocking": True, "desc": "同形不同类（如缩写既是模型名又是数据集名）"},
    "subtype_mismatch": {"blocking": True, "desc": "同类不同子类（marker vs specimen）"},
    "acronym_collision": {"blocking": True, "desc": "同一缩写在两篇中展开不同"},
    "attribute_conflict": {"blocking": True, "desc": "同名声明的规模/数值/物种互斥"},
    "source_scoped": {"blocking": True, "desc": "数据集、队列、数值默认按论文隔离，跨篇不合并"},
    "no_basis": {"blocking": False, "desc": "仅字面相近，无合并依据；保留为待复核"},
}


def check_node_type(ntype: str, subtype: str | None) -> tuple[bool, str]:
    if ntype not in NODE_TYPES:
        return False, f"未知实体类型 {ntype!r}"
    allowed = NODE_TYPES[ntype]["subtypes"]
    if allowed and not subtype:
        return False, f"{ntype} 需要 subtype，可选 {allowed}"
    if subtype and allowed and subtype not in allowed:
        return False, f"{ntype} 不支持 subtype {subtype!r}，可选 {allowed}"
    if subtype and not allowed:
        return False, f"{ntype} 不接受 subtype"
    return True, ""


def check_relation(rtype: str, subj_type: str, obj_type: str) -> tuple[bool, str]:
    spec = RELATIONS.get(rtype)
    if spec is None:
        return False, f"未知关系 {rtype!r}"
    if subj_type not in spec["subject"]:
        return False, f"{rtype} 的主语不能是 {subj_type}（允许 {spec['subject']}）"
    if obj_type not in spec["object"]:
        return False, f"{rtype} 的宾语不能是 {obj_type}（允许 {spec['object']}）"
    return True, ""


def relation_table() -> str:
    rows = ["| 关系 | 主语 | 宾语 | 含义 |", "| --- | --- | --- | --- |"]
    for name, spec in RELATIONS.items():
        rows.append(f"| `{name}` | {'/'.join(spec['subject'])} | {'/'.join(spec['object'])} | {spec['desc']} |")
    return "\n".join(rows)


def type_table() -> str:
    rows = ["| 类型 | 子类型 | 说明 |", "| --- | --- | --- |"]
    for name, spec in NODE_TYPES.items():
        rows.append(f"| `{name}` | {', '.join(spec['subtypes']) or '-'} | {spec['desc']} |")
    return "\n".join(rows)
