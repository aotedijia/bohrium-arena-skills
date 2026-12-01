"""Cheap, high-recall candidate finding.

The model decides what is an entity and what a sentence asserts. This module only narrows
the reading surface: which spans look like names, abbreviations, metrics or specimens, and
which paragraphs contain relation cues. Nothing here becomes a graph fact by itself.
"""
from __future__ import annotations

import re

ACRONYM_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9})\b")
DEFINED_RE = re.compile(r"(?<![A-Za-z])([A-Z][A-Za-z0-9 \-]{2,60}?)\s*\(([A-Z][A-Z0-9]{1,9})\)")
NUMBER_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(%|percent|×|x\b)?")
UNIT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(%|years?|months?|mL|ml|µg|μg|ng|pg|bp|kb|Gy|copies)")
ROMAN_RE = re.compile(r"^(I|II|III|IV|V|VI|VII|VIII|IX|X)$")

METRIC_WORDS = {
    "sensitivity": "performance", "specificity": "performance", "auc": "performance",
    "area under the curve": "performance", "accuracy": "performance", "ppv": "performance",
    "npv": "performance", "positive predictive value": "performance",
    "negative predictive value": "performance", "odds ratio": "performance",
    "hazard ratio": "performance", "confidence interval": "agreement",
    "p-value": "agreement", "false positive rate": "error", "detection rate": "performance",
}

MATERIAL_CUES = ("plasma", "serum", "stool", "stools", "tissue", "urine", "blood", "cfdna",
                 "cell-free dna", "ctdna", "dna", "rna", "protein", "saline", "buffer")
METHOD_CUES = ("pcr", "sequencing", "assay", "immunoassay", "elisa", "chromatography",
               "mass spectrometry", "microarray", "bisulfite", "pyrosequencing", "ngs",
               "regression", "model", "classifier", "algorithm", "score", "index")
TASK_CUES = ("detection", "diagnosis", "screening", "prediction", "classification",
             "prognosis", "monitoring", "stratification")
DATASET_CUES = ("cohort", "patients", "cases", "controls", "subjects", "participants",
                "samples", "dataset", "training set", "validation set", "discovery set")

RELATION_CUES = {
    "uses_method": ("using", "used", "performed", "applied", "based on", "by means of", "assayed"),
    "evaluates_on": ("in a cohort", "cohort of", "patients", "samples from", "validation set",
                     "training set", "discovery set", "cases and", "were enrolled", "were included"),
    "measures": ("sensitivity", "specificity", "auc", "accuracy", "detected", "yielded"),
    "reports_value": ("%", "auc", "sensitivity of", "specificity of", "ci", "p =", "p<"),
    "outperforms": ("superior", "better than", "higher than", "improved", "outperform",
                    "greater than", "compared with", "compared to"),
    "comparable_to": ("similar to", "comparable", "no significant difference", "did not differ",
                      "equivalent"),
    "addresses_task": ("for the detection", "for detection", "to detect", "aimed to", "screening for"),
    "analyzes_material": ("plasma", "serum", "stool", "blood", "tissue", "urine"),
    "supports": ("these data suggest", "indicate", "support", "demonstrate", "show that"),
    "contradicts": ("in contrast", "however", "whereas", "conflicting", "discrepant", "failed to"),
    "variant_of": ("nested", "modified", "adapted", "derived from", "variant"),
}


def _spans(text: str, pattern: re.Pattern) -> list[str]:
    return [m.group(0).strip() for m in pattern.finditer(text)]


def in_words(text: str, phrase: str) -> bool:
    """Whole-word (or whole-phrase) match; 'rna' must not fire inside 'internationale'."""
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def paragraph_candidates(text: str, limit: int = 10) -> list[dict]:
    """Rank surface forms that plausibly name something, with a coarse type hint."""
    found: dict[str, dict] = {}

    def add(surface: str, hint: str, weight: int) -> None:
        surface = re.sub(r"^(?:the|a|an)\s+", "", surface.strip(" ,.;:()[]"), flags=re.I)
        if len(surface) < 2:
            return
        cur = found.get(surface.lower())
        if cur is None or weight > cur["weight"]:
            found[surface.lower()] = {"surface": surface, "hint": hint, "weight": weight}

    for full, abbr in DEFINED_RE.findall(text):
        add(abbr, "abbreviation", 9)
        add(full, "defined_name", 8)
    for m in ACRONYM_RE.finditer(text):
        if ROMAN_RE.match(m.group(1)):
            continue
        add(m.group(1), "acronym", 6)
    low = text.lower()
    for word, subtype in METRIC_WORDS.items():
        if in_words(low, word):
            add(word.upper() if len(word) <= 4 else word, f"metric:{subtype}", 7)
    for cues, hint, weight in ((MATERIAL_CUES, "material", 4), (METHOD_CUES, "method", 4),
                               (TASK_CUES, "task", 3), (DATASET_CUES, "dataset", 3)):
        for cue in cues:
            if in_words(low, cue):
                add(cue, hint, weight)

    rows = sorted(found.values(), key=lambda r: (-r["weight"], r["surface"]))
    return rows[:limit]


def relation_score(text: str) -> tuple[int, list[str]]:
    low = text.lower()
    hits = [rel for rel, cues in RELATION_CUES.items() if any(c in low for c in cues)]
    score = len(hits)
    if UNIT_RE.search(text) or "%" in text:
        score += 1
    if re.search(r"\b(we|our)\b", low):
        score += 1
    return score, hits


def select_relation_paragraphs(paragraphs: list[dict], limit: int) -> list[dict]:
    """Pick paragraphs worth relation extraction, keeping reading order in the output."""
    scored = []
    for p in paragraphs:
        score, hits = relation_score(p["text"])
        if score >= 3:
            scored.append((score, p["order"], p, hits))
    scored.sort(key=lambda r: (-r[0], r[1]))
    keep = sorted(scored[:limit], key=lambda r: r[1])
    for _, _, p, hits in keep:
        p["_rel_cues"] = hits
    return [r[2] for r in keep]


def sentence_split(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", text)
    return [s.strip() for s in parts if len(s.split()) >= 5]
