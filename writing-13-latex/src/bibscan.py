"""Parse a BibTeX file: entry keys, types, and the fields a reference check needs."""
from __future__ import annotations

import re

ENTRY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", re.I)


def scan(text):
    entries, duplicates = [], []
    seen = set()
    blocks = []
    for m in ENTRY_RE.finditer(text or ""):
        blocks.append((m.group(1).lower(), m.group(2), m.end()))
    for idx, (kind, key, start) in enumerate(blocks):
        end = blocks[idx + 1][2] if idx + 1 < len(blocks) else len(text)
        body = text[start:end]
        fields = {}
        for fm in re.finditer(r"(\w+)\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|[^,\n]+)", body):
            name = fm.group(1).lower()
            value = fm.group(2).strip()
            if value.startswith("{") and value.endswith("}"):
                value = value[1:-1]
            elif value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            fields.setdefault(name, re.sub(r"\s+", " ", value).strip())
        if key in seen:
            duplicates.append(key)
        seen.add(key)
        entries.append({"key": key, "type": kind, "fields": fields})
    return {"entries": entries, "keys": [e["key"] for e in entries], "duplicates": duplicates,
            "count": len(entries)}
