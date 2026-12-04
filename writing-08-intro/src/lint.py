"""Text-level lints for introduction prose: empty framing, unsupported absolutes, number fidelity.

These catch the failure the task names first: paragraphs that sound like an introduction but say
nothing checkable ("近年来受到广泛关注"), and claims of priority or superiority with no evidence behind
them. They are lexical rules, so they are reported with the exact matched phrase.
"""
from __future__ import annotations

import re

EMPTY_FRAMING = [
    (r"近年来[，,]?\s*随着.{0,20}(?:发展|进步)", "套话开头：随着……发展"),
    (r"受到(?:了)?(?:广泛|极大|越来越多)的?关注", "空泛：受到广泛关注"),
    (r"引起(?:了)?(?:广泛|极大)的?(?:关注|重视)", "空泛：引起广泛关注"),
    (r"具有(?:重要|重大)的?(?:研究|理论|现实)?意义", "空泛：具有重要意义"),
    (r"发挥(?:着)?(?:重要|关键)作用", "空泛：发挥重要作用"),
    (r"in recent years,?\s*(?:with|as)", "hollow opener: in recent years"),
    (r"has (?:attracted|received) (?:increasing|considerable|much) attention", "hollow: attracted attention"),
    (r"plays? an? (?:important|key|crucial) role", "hollow: plays an important role"),
    (r"is of (?:great|significant) importance", "hollow: of great importance"),
    (r"with the rapid (?:development|growth) of", "hollow: with the rapid development"),
]
ABSOLUTE = [
    (r"首次|首个|率先", "优先权表述需证据"),
    (r"最优|最强|最好|彻底|完全(?:解决|消除)", "绝对化表述需证据"),
    (r"显著(?:优于|超过|提升|改善)", "显著性表述需具体数值与检验"),
    (r"\bfirst(?!-line)\b|\bfor the first time\b", "priority claim needs evidence"),
    (r"\bstate-of-the-art\b|\bbest\b|\bsuperior\b", "superlative needs evidence"),
    (r"\bsignificantly (?:better|outperform|improve)", "significance claim needs a test"),
]
PROBLEM_WORDS = (r"不足|受限|难以|尚未|缺乏|无法|瓶颈|矛盾|不一致|代价|依赖|不稳定|失效|未获益|有限|偏小"
                 r"|异质|偏差|下降|however|limited|remain|lack|struggle|gap|bottleneck|constrain"
                 r"|insufficient|inconsistent|unstable|fail")
CONTRAST = r"然而|但|因此|这意味着|尚未|综上|however|therefore|yet|thus|remains?"
NUMBER_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:[, \u00a0\u202f]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(%|倍|万|亿|x|×)?")


def _search(patterns, text):
    hits = []
    for pattern, label in patterns:
        for m in re.finditer(pattern, text, re.I):
            hits.append({"label": label, "match": m.group(0), "start": m.start()})
    return hits


def empty_framing(text):
    return _search(EMPTY_FRAMING, text or "")


def absolutes(text):
    return _search(ABSOLUTE, text or "")


def has_problem_statement(text):
    return bool(re.search(PROBLEM_WORDS, text or "", re.I))


def has_contrast(text):
    return bool(re.search(CONTRAST, text or "", re.I))


def numbers(text):
    """Numbers in prose, with citation parentheses removed so a cited year is not read as a result."""
    body = re.sub(r"\([^()]{0,80}?(?:19|20)\d{2}[a-z]?[^()]{0,40}\)", " ", text or "")
    body = re.sub(r"（[^（）]{0,80}?(?:19|20)\d{2}[a-z]?[^（）]{0,40}）", " ", body)
    body = re.sub(r"\[[@\d][^\]]*\]", " ", body)
    out = []
    for m in NUMBER_RE.finditer(body):
        value = m.group(1)
        unit = m.group(2) or ""
        out.append({"value": value, "unit": unit, "raw": (value + unit).strip()})
    return out


def _strip_thousands(text):
    return re.sub(r"(?<=\d)[, \u00a0\u202f](?=\d{3}(?!\d))", "", text or "")


def number_in_paper(raw, paper):
    """A number counts as present when the same value appears in the materials, with or without unit."""
    cleaned = _strip_thousands(raw)
    value = re.match(r"[\d.]+", cleaned)
    if not value:
        return False
    v = value.group(0)
    norm_paper = _strip_thousands(paper or "")
    if re.search(r"(?<![\d.])%s(?![\d])" % re.escape(v), norm_paper):
        return True
    trimmed = v.rstrip("0").rstrip(".")
    return bool(trimmed) and re.search(r"(?<![\d.])%s(?![\d])" % re.escape(trimmed), norm_paper) is not None


def content_terms(text):
    """Content words; Chinese runs become character bigrams so that two phrasings can overlap."""
    terms = set()
    for token in re.findall(r"[A-Za-z][A-Za-z\-]{2,}|[\u4e00-\u9fff]+", text or ""):
        low = token.lower()
        if low in ("the", "and", "for", "with", "that", "this", "from", "using", "based"):
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]+", low):
            if len(low) == 1:
                continue
            for i in range(len(low) - 1):
                terms.add(low[i:i + 2])
            continue
        terms.add(low)
    return terms


def overlap(a, b):
    ta, tb = content_terms(a), content_terms(b)
    if not ta or not tb:
        return 0.0, []
    shared = ta & tb
    return len(shared) / float(len(ta)), sorted(shared)
