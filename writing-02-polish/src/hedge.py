"""Claim-strength inventory.

A polishing pass may not silently change how strongly a sentence asserts something, so every
sentence is assigned a strength tier before and after the edit:

    tier 0  bare assertion        "The panel predicted response."
    tier 1  tentative / hedged    "The panel may predict response."  "results suggest"
    tier 2  moderate evidence     "the results show", "we observed"
    tier 3  strong / conclusive   "demonstrates", "proves", "always", "all"

The lexicon contains only forms that carry epistemic force. A strong marker that is negated
("does not demonstrate") is re-scored as tentative rather than strong.
"""
from __future__ import annotations

import re

# (tier, pattern). Phrases are listed before their head words so the phrase wins on overlap.
EN_LEXICON = [
    (1, r"\bmay\b"), (1, r"\bmight\b"), (1, r"\bcould\b"), (1, r"\bwould\b"),
    (1, r"\bpossibl[ey]\b"), (1, r"\bpossibly\b"), (1, r"\bperhaps\b"), (1, r"\bprobably\b"),
    (1, r"\bpresumably\b"), (1, r"\barguably\b"), (1, r"\bpotentially\b"),
    (1, r"\blikely\b"), (1, r"\bunlikely\b"), (1, r"\bseem(?:s|ed)?\b"), (1, r"\bappear(?:s|ed)?\b"),
    (1, r"\bsuggest(?:s|ed|ing|ive)?\b"), (1, r"\bindicat(?:e|es|ed|ing|ive)\b"),
    (1, r"\bconsistent with\b"), (1, r"\bcompatible with\b"), (1, r"\bin line with\b"),
    (1, r"\bassociated with\b"), (1, r"\bcorrelat(?:e|es|ed|ion)\b"), (1, r"\brelated to\b"),
    (1, r"\bapproximately\b"), (1, r"\babout\b"), (1, r"\baround\b"), (1, r"\bup to\b"),
    (1, r"\bin part\b"), (1, r"\bpartly\b"), (1, r"\bpreliminary\b"), (1, r"\bexploratory\b"),
    (1, r"\bhypothesis[- ]generating\b"), (1, r"\bremains? to be\b"), (1, r"\bfurther stud(?:y|ies)\b"),
    (1, r"\bunclear\b"), (1, r"\buncertain\b"), (1, r"\bunknown\b"),
    (1, r"\bcannot (?:be )?(?:excluded?|ruled out)\b"), (1, r"\bnot (?:yet )?(?:clear|known|established)\b"),
    (1, r"\btends? to\b"), (1, r"\btendenc(?:y|ies)\b"), (1, r"\bmodest\b"), (1, r"\blimited\b"),
    (2, r"\bshow(?:s|ed|n)?\b"), (2, r"\bfind(?:s|ing)?\b"), (2, r"\bfound\b"),
    (2, r"\bobserv(?:e|es|ed|ation)\b"), (2, r"\breport(?:s|ed)?\b"), (2, r"\bdetect(?:s|ed)?\b"),
    (2, r"\bestimat(?:e|es|ed)\b"), (2, r"\bwe propose\b"), (2, r"\bsupport(?:s|ed)?\b"),
    (2, r"\bdemonstrat(?:e|es|ed|ing)\b"),
    (3, r"\bprove(?:s|d|n)?\b"), (3, r"\bestablish(?:es|ed)?\b"), (3, r"\bconfirm(?:s|ed)?\b"),
    (3, r"\bdetermine(?:s|d)?\b"), (3, r"\breveal(?:s|ed)?\b"), (3, r"\bconclusiv(?:e|ely)\b"),
    (3, r"\bdefinit(?:e|ely|ive|ively)\b"), (3, r"\bundoubtedly\b"), (3, r"\bcertainly\b"), (3, r"\bclearly\b"),
    (3, r"\balways\b"), (3, r"\bnever\b"), (3, r"\ball\b"), (3, r"\bevery\b"), (3, r"\bnone\b"),
    (3, r"\bmust\b"), (3, r"\bwill\b"), (3, r"\bunequivocal(?:ly)?\b"), (3, r"\brobust(?:ly)?\b"),
]

ZH_LEXICON = [
    (1, r"可能"), (1, r"或许"), (1, r"或可"), (1, r"也许"), (1, r"有望"), (1, r"倾向于"),
    (1, r"初步"), (1, r"部分"), (1, r"似乎"), (1, r"看来"), (1, r"尚需"), (1, r"有待"),
    (1, r"提示"), (1, r"相关"), (1, r"在一定程度上"),
    (2, r"表明"), (2, r"显示"), (2, r"发现"), (2, r"观察到"), (2, r"估计"),
    (3, r"证实"), (3, r"证明"), (3, r"必然"), (3, r"完全"), (3, r"所有"), (3, r"从未"),
    (3, r"总是"), (3, r"确定"),
]

_EN = [(t, re.compile(p, re.I)) for t, p in EN_LEXICON]
_ZH = [(t, re.compile(p)) for t, p in ZH_LEXICON]

# A strong marker preceded by one of these is a negative result, not an overclaim.
NEGATORS = re.compile(
    r"\b(?:not|no|neither|nor|cannot|can't|doesn't|didn't|isn't|wasn't|without)\b[^.;]{0,18}$", re.I
)


def hits(text, language="en"):
    """Return [(tier, surface, start, end)] for every epistemic marker."""
    found = []
    for tier, rx in (_ZH + _EN if language == "zh" else _EN):
        for m in rx.finditer(text):
            found.append((tier, m.group(0), m.start(), m.end()))
    found.sort(key=lambda h: (h[2], -h[3]))
    # Drop nested hits: "may be associated with" should count once, at its strongest marker.
    kept = []
    for h in found:
        if any(h[2] >= k[2] and h[3] <= k[3] and h is not k for k in kept):
            continue
        kept.append(h)
    return kept


def tier(text, language="en"):
    """Strength tier of a sentence: max marker tier, with negated strong markers demoted."""
    found = hits(text, language)
    best = 0
    for t, surface, start, _ in found:
        if t == 3 and NEGATORS.search(text[:start]):
            t = 1
        best = max(best, t)
    return best, [s for _, s, _, _ in found]


def strength(tier_value):
    """Map a tier onto a comparable strength score.

    Tier 0 (no marker) is not the weakest: "the panel predicted response" asserts as much as
    "we observed that the panel predicted response". It sits just below moderate evidence.
    """
    return {0: 2.0, 1: 1.0, 2: 2.0, 3: 3.0}.get(tier_value, 2.0)


def direction(before, after):
    if before == after:
        return "kept"
    return "strengthened" if strength(after) > strength(before) else "weakened"


TIER_NAME = {0: "bare", 1: "tentative", 2: "moderate", 3: "strong"}
