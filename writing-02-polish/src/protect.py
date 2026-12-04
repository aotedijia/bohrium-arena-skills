"""Protected spans: the parts of a sentence that polishing must not touch.

Every span carries a *canonical key*. Verification compares the multiset of keys per paragraph,
not the raw strings, so typographic freedom is allowed where it is genuinely harmless:

    "Fig. 1"  ->  "Figure 1"          same key  fig:1        (journal house style)
    "12.5 %"  ->  "12.5%"             same key  num:12.5|%   (spacing only)
    "0.50"    ->  "0.5"               same key  num:0.5      (same value)
    "12 mg"   ->  "12 g"              different key           (unit changed -> blocking)
    "$R^2$"   ->  "$R^{2}$"           different key           (math changed -> blocking)

Kinds: math, cite, ref, figref, num, url, doi, accession, term, stat, ci.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

MASK_CHAR = "\u0001"

# --- numeric values -------------------------------------------------------------------------
_SYM_UNIT_ALT = r"\\%|%|‰|°C(?![A-Za-z])|°"
_WORD_UNIT_ALT = (
    r"mg|kg|µg|μg|ug|ng|pg|mL|ml|µL|μL|uL|dL|nm|µm|μm|um|mm|cm|km|ms|µs|ns|min|hr|h|"
    r"wk|s|d|Da|kDa|bp|kb|Mb|Gb|mol|mmol|µmol|μmol|mM|µM|μM|nM|pM|mEq|mU|IU|mW|kW|mV|µV|mA|"
    r"kHz|MHz|GHz|rpm|kPa|MPa|GPa|keV|MeV|mSv|Gy|copies|CFU|PFU|log2FC|log2|fold|folds|times|"
    r"years?|months?|weeks?|days?"
)
NUM_RE = re.compile(
    r"(?<![\w.])[-+±]?(?:\d{1,3}(?:[,\u00a0 ]\d{3})+|\d+)(?:[.,]\d+)?"
    r"(?:\s*[×x]\s*10\s*(?:\^|\*\*)?\s*[-\u2212]?\d+|[eE][-+]?\d+)?"
    r"(?:\s*(?:(?:" + _SYM_UNIT_ALT + r")|(?:" + _WORD_UNIT_ALT + r")\b))?"
)
FIG_RE = re.compile(
    r"(?:(?:Supplementary|Suppl\.?|Supplemental)\s+)?(?:Extended\s+Data\s+)?"
    r"(?:Figs?\.?|Figures?|FIGS?|Tab\.?|Tables?|Eqs?\.?|Equations?|Sects?\.?|Secs?\.?|Sections?)"
    r"\s*(?:S)?\d+[A-Za-z]?(?:\s*[(\[]?[a-z][)\]]?)?"
)
CITE_NUM_RE = re.compile(r"\[\s*\d+(?:[,\u2013-]\d+)*\s*\]")
CITE_YEAR_RE = re.compile(
    r"\((?:[A-Z][\w\-']+(?:\s+(?:et\s+al\.?|and\s+[A-Z][\w\-']+))?,?\s*\d{4}[a-z]?"
    r"(?:\s*[;,]\s*[^()]{0,60}?\d{4}[a-z]?)*)\)"
)
LATEX_CITE_RE = re.compile(r"\\[a-zA-Z]*cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{[^{}]*\}")
LATEX_REF_RE = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref|pageref|label)\{[^{}]*\}")
LATEX_ENV_RE = re.compile(r"\\(?:begin|end)\{[^{}]*\}")
LATEX_CMD_RE = re.compile(
    r"\\(?:url|href|includegraphics|textsuperscript|textsubscript|mathrm|text|SI|si)"
    r"(?:\[[^\]]*\])?\{(?:[^{}]|\{[^{}]*\})*\}"
)
MATH_DISPLAY_RE = re.compile(r"\$\$.*?\$\$", re.S)
MATH_INLINE_RE = re.compile(r"(?<!\\)\$(?!\$)[^$\n]{1,200}?(?<!\\)\$")
URL_RE = re.compile(r"https?://[^\s)>\]]+")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s,;)\]]+")
ACCESSION_RE = re.compile(
    r"\b(?:GSE\d{3,}|GSM\d{4,}|PRJ[EDN][A-Z]\d{4,}|SR[PR]\d{4,}|ERR\d{4,}|DRR\d{4,}|"
    r"PXD\d{5,}|E-[A-Z]{4}-\d+|NCT\d{6,}|CVCL_[A-Z0-9]{4,}|SAM[A-Z]\d{5,})\b"
)
TERM_RE = re.compile(
    r"\b(?:[A-Z]{2,}[A-Z0-9-]*\d[A-Z0-9-]*|[A-Z]{1,2}-\d+[a-z]?)\b|"
    r"\b(?:p53|Rb|MYC|KRAS|NRAS|BRAF|EGFR|ALK|MET|PTEN|APC|VHL|BRCA[12]|TP53)\b"
)
STAT_RE = re.compile(
    r"\b(?:p|P|q|F|t|r|R|HR|OR|RR|AUC)(?:\s*\(\s*\d+(?:\s*,\s*\d+)*\s*\))?"
    r"\s*(?:<|>|=|≤|≥|<=|>=)\s*[-−]?(?:\d+(?:\.\d+)?|\.\d+)"
    r"(?:\s*[×x]\s*10\s*(?:\^|\*\*)?\s*[-−+]?\d+|[eE][-+]?\d+)?",
    re.I,
)
CI_RE = re.compile(r"\b9[059]%\s*(?:CI|confidence interval)\b", re.I)
ZH_REF_RE = re.compile(r"(?:补充)?[图表]\s*S?\d+[A-Za-z]?|第\s*\d+\s*[章节]")

# (kind, regex). Order matters: earlier patterns win when spans overlap.
PATTERNS = [
    ("math", MATH_DISPLAY_RE),
    ("math", MATH_INLINE_RE),
    ("url", URL_RE),
    ("doi", DOI_RE),
    ("latex_cite", LATEX_CITE_RE),
    ("latex_ref", LATEX_REF_RE),
    ("latex_env", LATEX_ENV_RE),
    ("latex_cmd", LATEX_CMD_RE),
    ("accession", ACCESSION_RE),
    ("stat", STAT_RE),
    ("ci", CI_RE),
    ("num", NUM_RE),
    ("zhref", ZH_REF_RE),
    ("figref", FIG_RE),
    ("citenum", CITE_NUM_RE),
    ("citeyear", CITE_YEAR_RE),
    ("term", TERM_RE),
]

KIND_FAMILY = {
    "math": "math", "url": "identifier", "doi": "identifier", "accession": "identifier",
    "term": "identifier", "latex_cite": "cite", "citenum": "cite", "citeyear": "cite",
    "latex_ref": "ref", "figref": "ref", "zhref": "ref", "latex_env": "latex",
    "latex_cmd": "latex", "num": "num", "stat": "num", "ci": "num",
}


def _num_key(surface):
    s = surface.replace("\u00a0", " ").replace("\\%", "%").replace("\\,", "")
    s = s.replace("\u2212", "-").replace(" ", "")
    m = re.match(
        r"^([-+±]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:[.,]\d+)?)(?:[×x]10(?:\^|\*\*)?([-+]?\d+)|[eE]([-+]?\d+))?"
        r"([^\d.,]*)$",
        s,
    )
    if not m:
        return "num:" + s
    raw, exp1, exp2, unit = m.groups()
    raw = raw.replace(",", "")
    try:
        value = Decimal(raw)
        exp = exp1 or exp2
        if exp:
            value = value * (Decimal(10) ** int(exp))
        value = value.normalize()
        if value == value.to_integral_value():
            value = value.quantize(Decimal(1))
    except (InvalidOperation, ValueError):
        return "num:" + s
    unit = unit.lower().replace("µ", "u").replace("μ", "u")
    unit = {"percent": "%"}.get(unit, unit)
    return "num:%s|%s" % (value, unit)


def _fig_key(surface):
    s = surface.lower().replace(".", "").strip()
    supp = s.startswith("supplementary") or s.startswith("suppl") or s.startswith("supplemental")
    ext = "extended data" in s
    m = re.search(r"(fig|tab|eq|sec)\w*\s*([a-z]?\d+[a-z]?)", s)
    if not m:
        return "ref:" + re.sub(r"\s+", "", s)
    base = {"fig": "fig", "tab": "tab", "eq": "eq", "sec": "sec"}[m.group(1)]
    prefix = "s" if supp and not ext else ("ed" if ext else "")
    return "%s%s:%s" % (prefix, base, m.group(2).replace(" ", ""))


def _cite_key(surface):
    inner = surface.strip("[]()")
    keys = [re.sub(r"\s+", "", k) for k in re.split(r"[,;\u2013-]", inner) if re.search(r"\d", k)]
    return "cite:" + "|".join(sorted(keys))


def _latex_cite_key(surface):
    body = surface[surface.index("{") + 1: surface.rindex("}")]
    keys = [re.sub(r"\s+", "", k) for k in body.split(",") if k.strip()]
    return "cite:" + "|".join(sorted(keys))


def _citeyear_key(surface):
    inner = surface.strip("()")
    years = re.findall(r"\d{4}[a-z]?", inner)
    names = re.findall(r"[A-Z][\w\-']+", inner)
    name = names[0].lower() if names else "anon"
    return "citey:%s%s" % (name, years[0] if years else "")


def _default_key(kind, surface):
    if kind in ("citenum",):
        return _cite_key(surface)
    if kind == "citeyear":
        return _citeyear_key(surface)
    if kind == "num":
        return _num_key(surface)
    if kind == "figref":
        return _fig_key(surface)
    if kind == "latex_cite":
        return _latex_cite_key(surface)
    if kind == "latex_ref":
        target = surface[surface.index("{") + 1: surface.rindex("}")]
        return "ref:" + target
    if kind == "zhref":
        return "ref:" + re.sub(r"\s+", "", surface)
    if kind == "stat":
        return "num:" + re.sub(r"\s+", "", surface.lower())
    if kind == "ci":
        return "num:" + re.sub(r"\s+", "", surface.lower())
    return kind + ":" + re.sub(r"\s+", "", surface)


def find_spans(text):
    """Non-overlapping protected spans, longest first at equal starts."""
    candidates = []
    for kind, rx in PATTERNS:
        for m in rx.finditer(text):
            if m.end() > m.start():
                candidates.append((m.start(), m.end(), kind))
    candidates.sort(key=lambda c: (c[0], -(c[1] - c[0])))
    taken, out = [], []
    for start, end, kind in candidates:
        if any(not (end <= s or start >= e) for s, e, _ in taken):
            continue
        taken.append((start, end, kind))
        surface = text[start:end]
        out.append({
            "kind": kind,
            "text": surface,
            "start": start,
            "end": end,
            "key": _default_key(kind, surface),
        })
    out.sort(key=lambda s: s["start"])
    return out


def mask(text, spans, keep=()):
    """Replace protected characters with MASK_CHAR, preserving offsets and length."""
    chars = list(text)
    for span in spans:
        if span["kind"] in keep:
            continue
        for i in range(span["start"], span["end"]):
            chars[i] = MASK_CHAR
    return "".join(chars)


def counter(spans):
    out = {}
    for s in spans:
        out[s["key"]] = out.get(s["key"], 0) + 1
    return out


def family_counter(spans, family):
    return counter([s for s in spans if KIND_FAMILY.get(s["kind"]) == family])
