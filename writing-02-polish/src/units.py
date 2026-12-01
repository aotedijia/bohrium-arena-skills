"""Split a document into blocks and sentences with stable ids and exact offsets.

Ids are positional (`p03s02` = third block, second sentence) so they survive re-runs on the same
input and can be quoted in a change log. Splitting is protected-span aware: the period in
`Fig. 1`, `et al.` or `0.78` never ends a sentence.
"""
from __future__ import annotations

import re

from protect import find_spans, mask
from util import cjk_ratio, digest, words

ABBREV = {
    "e.g.", "i.e.", "et al.", "fig.", "figs.", "eq.", "eqs.", "vs.", "approx.", "ref.", "refs.",
    "no.", "nos.", "cf.", "dr.", "mr.", "ms.", "prof.", "etc.", "resp.", "suppl.", "tab.", "sec.",
    "ca.", "al.", "st.", "jr.", "sr.", "inc.", "ltd.", "vol.", "pp.", "p.", "min.", "max.",
}
SPECIAL_LINE = re.compile(
    r"^\s*(?:#{1,6}\s|\\(?:section|subsection|subsubsection|paragraph|chapter|begin|end|caption|"
    r"label|item|bibitem)\b|%|[-*+]\s|\d+[.)]\s|\|)"
)
ENV_BEGIN = re.compile(r"\\begin\{(equation\*?|align\*?|eqnarray\*?|gather\*?|multline\*?|table\*?|figure\*?|tabular\*?|verbatim|lstlisting)\}")
HEADING_CMD = re.compile(r"\\(?:section|subsection|subsubsection|paragraph|chapter)\*?\{")


def _is_abbrev(masked, dot):
    head = masked[max(0, dot - 14): dot + 1]
    token = re.search(r"[A-Za-z][A-Za-z.]*\.$", head)
    if not token:
        return False
    low = token.group(0).lower()
    return low in ABBREV or bool(re.match(r"^[A-Z]\.$", token.group(0)))


def _boundaries(text, masked):
    cuts = set()
    for m in re.finditer(r"[.!?]", masked):
        i = m.start()
        j = i + 1
        while j < len(masked) and masked[j] in "\"'\u201d\u2019)]":
            j += 1
        k = j
        while k < len(masked) and masked[k].isspace():
            k += 1
        if k >= len(masked):
            continue
        nxt = masked[k]
        if nxt.islower():
            continue
        if masked[i] == "." and _is_abbrev(masked, i):
            continue
        cuts.add(j)
    for m in re.finditer(r"[\u3002\uff01\uff1f]", masked):
        j = m.end()
        while j < len(masked) and masked[j] in "\u201d\u2019\"\uff09)":
            j += 1
        cuts.add(j)
    return sorted(c for c in cuts if 0 < c < len(text))


def split_sentences(text):
    """[(start, end, sentence_text)] for one block; empty when the block has no text."""
    if not text.strip():
        return []
    spans = find_spans(text)
    masked = mask(text, spans)
    bounds = _boundaries(text, masked)
    out, prev = [], 0
    for cut in bounds + [len(text)]:
        segment = text[prev:cut]
        lead = len(segment) - len(segment.lstrip())
        body = segment.strip()
        if body:
            start = prev + lead
            out.append((start, start + len(body), body))
        prev = cut
    return out


def _classify(line):
    s = line.strip()
    if HEADING_CMD.match(s) or re.match(r"^#{1,6}\s", s) or re.match(r"^%", s):
        return "heading"
    if re.match(r"^[-*+]\s|^\d+[.)]\s", s):
        return "body"
    if s.startswith("|"):
        return "verbatim"
    return "body"


def _explode(block, headings=()):
    """Split one blank-line block into (kind, text) pieces, isolating headings and environments."""
    if "\n" not in block:
        return [("heading" if block.strip() in headings else _classify(block), block)]
    pieces, buf, i = [], [], 0
    lines = block.split("\n")

    def flush():
        if buf:
            text = "\n".join(buf)
            if text.strip():
                pieces.append((_classify(buf[0]), text))
            buf.clear()

    while i < len(lines):
        line = lines[i]
        env = ENV_BEGIN.search(line)
        if env:
            flush()
            name = env.group(1)
            chunk = [line]
            i += 1
            closed = line.rstrip().endswith("\\end{%s}" % name)
            while i < len(lines) and not closed:
                chunk.append(lines[i])
                closed = "\\end{%s}" % name in lines[i]
                i += 1
            pieces.append(("verbatim", "\n".join(chunk)))
            continue
        if SPECIAL_LINE.match(line):
            flush()
            pieces.append((_classify(line), line))
            i += 1
            continue
        buf.append(line)
        i += 1
    flush()
    return pieces or [("body", block)]


def build(text, headings=()):
    """Build the block/unit model for a whole document."""
    headings = set(headings or ())
    raw_blocks = re.split(r"(\n[ \t]*\n+)", text)
    blocks, sep = [], ""
    for chunk in raw_blocks:
        if re.fullmatch(r"\n[ \t]*\n+", chunk or ""):
            sep = chunk
            continue
        if chunk is None or chunk == "":
            continue
        for kind, piece in _explode(chunk, headings):
            blocks.append({"kind": kind, "text": piece, "sep_before": sep if blocks else ""})
            sep = ""
        sep = ""

    units, section = [], None
    for bi, block in enumerate(blocks):
        pid = "p%02d" % (bi + 1)
        block["pid"] = pid
        block["unit_ids"] = []
        text_b = block["text"]
        if block["kind"] == "heading":
            section = re.sub(r"^[#\s]+|\\[a-zA-Z]+\*?\{|\}$", "", text_b.strip()).strip()
            block["section"] = section
            continue
        block["section"] = section
        if block["kind"] != "body":
            continue
        for si, (start, end, body) in enumerate(split_sentences(text_b)):
            uid = "%ss%02d" % (pid, si + 1)
            block["unit_ids"].append(uid)
            units.append({
                "unit_id": uid,
                "pid": pid,
                "block_index": bi,
                "kind": "sentence",
                "section": section,
                "text": body,
                "start": start,
                "end": end,
                "offset": start,
                "sha": digest(body, n=8),
            })
    # Recover inter-sentence separators verbatim so rebuild() is lossless.
    index = {u["unit_id"]: u for u in units}
    for block in blocks:
        if block["kind"] != "body" or not block["unit_ids"]:
            continue
        text_b = block["text"]
        prev_end = 0
        for uid in block["unit_ids"]:
            u = index[uid]
            u["sep"] = text_b[prev_end:u["start"]]
            prev_end = u["end"]
        block["tail"] = text_b[prev_end:]

    body = text
    return {
        "blocks": blocks,
        "units": units,
        "stats": {
            "blocks": len(blocks),
            "body_blocks": sum(1 for b in blocks if b["kind"] == "body"),
            "units": len(units),
            "words": words(body),
            "chars": len(body),
            "cjk_ratio": round(cjk_ratio(body), 3),
        },
    }


def rebuild(doc, unit_texts):
    """Reassemble the document from (possibly revised) unit texts."""
    index = {u["unit_id"]: u for u in doc["units"]}
    out = []
    for block in doc["blocks"]:
        out.append(block.get("sep_before", ""))
        if block["kind"] == "body" and block["unit_ids"]:
            parts = []
            for uid in block["unit_ids"]:
                u = index[uid]
                parts.append(u.get("sep", "") + unit_texts.get(uid, u["text"]))
            out.append("".join(parts) + block.get("tail", ""))
        else:
            out.append(block["text"])
    return "".join(out)


def by_id(doc):
    return {u["unit_id"]: u for u in doc["units"]}


def format_of(text, explicit=None):
    if explicit:
        return explicit
    if re.search(r"\\documentclass|\\begin\{document\}|\\section\*?\{|\\cite[a-zA-Z]*\{", text):
        return "latex"
    if re.search(r"(?m)^#{1,6}\s|^\s*[-*+]\s+\*\*", text):
        return "markdown"
    return "plain"


LANGUAGE_NAMES = {"en": "English", "zh": "Chinese", "ja": "Japanese"}


def detect_language(text):
    ratio = cjk_ratio(text)
    if ratio > 0.55:
        return "zh"
    if ratio > 0.15:
        return "mixed"
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    return "en"
