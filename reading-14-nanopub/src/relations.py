"""Controlled relation vocabulary for scientific claims.

Every claim is one (subject, relation, object) triple plus optional qualifiers.
Restricting relations to this list is what makes the output comparable across
papers: "improves" always means method -> metric, never the reverse.

Each relation declares the entity types it accepts on each side. The generator
uses ``CUES`` to draft a relation from the sentence; the validator rejects a
relation whose types do not match, which is the cheapest way to catch reversed
or confused subject/object pairs.
"""
from __future__ import annotations

ENTITY_TYPES = [
    "method", "model", "dataset", "task", "metric", "result", "phenomenon",
    "material", "component", "condition", "limitation", "population", "value",
]

# relation -> (allowed subject types, allowed object types, Chinese gloss)
RELATIONS: dict[str, tuple[set[str], set[str], str]] = {
    "achieves": ({"method", "model"}, {"result", "metric", "value"}, "达到/取得某结果或指标"),
    "improves": ({"method", "model"}, {"metric", "result"}, "使某指标变好"),
    "reduces": ({"method", "model"}, {"metric", "result"}, "使某指标变差或成本降低"),
    "outperforms": ({"method", "model"}, {"method", "model"}, "优于另一方法"),
    "trained_on": ({"method", "model"}, {"dataset"}, "在某数据集上训练"),
    "evaluated_on": ({"method", "model"}, {"dataset", "task"}, "在某数据集或任务上评测"),
    "uses": ({"method", "model"}, {"method", "model", "component", "dataset"}, "采用某方法或组件"),
    "produces": ({"method", "model"}, {"result"}, "产生某结果"),
    "requires": ({"method", "model"}, {"condition", "dataset"}, "依赖某条件"),
    "causes": ({"phenomenon", "material", "method"}, {"phenomenon", "result"}, "导致某现象"),
    "associated_with": ({"phenomenon", "population", "material"}, {"phenomenon", "population"}, "与某现象相关"),
    "consists_of": ({"method", "model"}, {"component"}, "由若干组件构成"),
    "is_a": ({"method", "model", "dataset", "task", "material"}, ENTITY_TYPES, "属于某类别"),
    "has_limitation": ({"method", "model", "dataset"}, {"limitation", "condition"}, "存在某局限或失效条件"),
    "performs_on": ({"method", "model"}, {"task"}, "在某任务上表现"),
    "has_value": ({"metric", "result"}, {"value"}, "指标取某数值"),
}

# 线索词 -> 关系。多词优先匹配，避免 "improve" 抢先命中 "improve on"。
CUES: list[tuple[tuple[str, ...], str]] = [
    (("outperform", "surpass", "beats", "better than", "优于"), "outperforms"),
    (("trained on", "train on", "training set", "训练于", "在……上训练"), "trained_on"),
    (("evaluated on", "evaluate on", "benchmark on", "评测于"), "evaluated_on"),
    (("achieve", "achieves", "achieved", "reach", "obtain", "达到", "取得"), "achieves"),
    (("improve", "improves", "improved", "increase", "boost", "提升", "提高"), "improves"),
    (("reduce", "reduces", "reduced", "lower", "decrease", "降低", "减少"), "reduces"),
    (("consist of", "comprises", "composed of", "由……组成", "包括"), "consists_of"),
    (("require", "requires", "need", "depends on", "依赖", "需要"), "requires"),
    (("cause", "causes", "lead to", "leads to", "result in", "导致", "引起"), "causes"),
    (("correlate", "associated with", "related to", "与……相关"), "associated_with"),
    (("produce", "produces", "generate", "output", "生成", "产生"), "produces"),
    (("perform", "performs", "performed", "表现"), "performs_on"),
    (("limited", "limitation", "fails when", "cannot", "局限", "无法"), "has_limitation"),
    (("use", "uses", "employ", "adopt", "rely on", "采用", "使用"), "uses"),
    (("is a", "is an", "refers to", "是一种", "属于"), "is_a"),
]

HEDGES = ("may", "might", "could", "suggest", "suggests", "appear", "appears",
          "likely", "possibly", "potentially", "可能", "或许", "似乎")
BROAD = ("all", "every", "always", "never", "only", "any", "none", "所有", "全部", "总是", "从不")
COMPARATIVES = ("more", "less", "higher", "lower", "better", "worse", "larger", "smaller",
                "faster", "slower", "更", "优于", "高于", "低于")

# 关系默认的实体类型：起草时按关系给出，强后缀线索再覆盖
DEFAULT_TYPES: dict[str, tuple[str, str]] = {
    "achieves": ("method", "result"),
    "improves": ("method", "metric"),
    "reduces": ("method", "metric"),
    "outperforms": ("method", "method"),
    "trained_on": ("method", "dataset"),
    "evaluated_on": ("method", "task"),
    "uses": ("method", "component"),
    "produces": ("method", "result"),
    "requires": ("method", "condition"),
    "causes": ("phenomenon", "phenomenon"),
    "associated_with": ("phenomenon", "phenomenon"),
    "consists_of": ("method", "component"),
    "is_a": ("method", "method"),
    "has_limitation": ("method", "limitation"),
    "performs_on": ("method", "task"),
    "has_value": ("metric", "value"),
}


def guess_relation(sentence: str) -> str:
    low = sentence.lower()
    for cues, rel in CUES:
        for cue in cues:
            if cue in low:
                return rel
    return "is_a"


def is_declarative(sentence: str) -> bool:
    s = sentence.strip()
    if s.endswith("?"):
        return False
    if any(h in s.lower() for h in HEDGES):
        return False
    return True


def has_broad_scope(sentence: str) -> bool:
    low = f" {sentence.lower()} "
    return any(f" {w} " in low for w in BROAD)


def check_types(relation: str, subj_type: str, obj_type: str) -> list[str]:
    """Return type violations; empty means the pair fits the relation."""
    spec = RELATIONS.get(relation)
    if spec is None:
        return [f"未知关系 {relation}"]
    sub_ok, obj_ok, _ = spec
    out = []
    if subj_type not in sub_ok:
        out.append(f"{relation} 的主语类型应为 {sorted(sub_ok)}，实际 {subj_type}")
    if obj_type not in obj_ok:
        out.append(f"{relation} 的宾语类型应为 {sorted(obj_ok)}，实际 {obj_type}")
    return out
