"""Parsers for the material shapes a methods section is built from.

Every parser returns parameters that carry the line they were read from, because a value without a
locator cannot be checked later. Nothing here guesses: a shape that does not parse is reported as an
error with its line, and the caller keeps the raw text as evidence.
"""
from __future__ import annotations

import configparser
import json
import re

try:  # Python 3.11+
    import tomllib  # type: ignore
except Exception:  # pragma: no cover - 3.8/3.9/3.10
    tomllib = None

KV_RE = re.compile(r"(?<![\w.\-])([A-Za-z_][\w.\-/]{0,48})\s*[=:]\s*(\"[^\"]*\"|'[^']*'|[^\s,;]+)")
FLAG_RE = re.compile(r"--([A-Za-z][\w\-]{0,40})")
DEFAULT_RE = re.compile(r"default\s*=\s*(\"[^\"]*\"|'[^']*'|[^,)\s]+)")
CONST_RE = re.compile(r"^\s*([A-Z][A-Z0-9_]{2,})\s*=\s*(\"[^\"]*\"|'[^']*'|[^#\s]+)")
SEED_RE = re.compile(r"(?:manual_seed|random\.seed|np\.random\.seed|set_seed)\s*\(\s*(\d+)")
VERSION_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_.\-]{2,20})\s*==\s*([0-9][\w.\-+]*)")
SOFT_RE = re.compile(r"\b(python|torch|pytorch|cuda|cudnn|tensorflow|jax|numpy|scipy|sklearn|"
                     r"scikit-learn|transformers|xgboost|lightgbm|pandas)\s*[:= ]\s*v?([0-9][\w.\-+]*)", re.I)
DEVICE_RE = re.compile(r"\b(NVIDIA[\w\s\-]{2,28}|Tesla[\w\s\-]{1,20}|A100|H100|V100|A6000|3090|4090|"
                       r"RTX\s?\d{4}|TPU\s?v?\d|Apple\s?M\d)\b")
DEVICE_COUNT_RE = re.compile(r"(?:[x×]\s?(\d{1,2})\b)|(\d{1,2})\s?[x×]\s?(?:GPU|A100|V100|H100|GPU)", re.I)
COMMAND_RE = re.compile(r"(?:^|\s)(?:\$|>)\s*(\S.*)$|(?:^|\s)((?:python|torchrun|accelerate|deepspeed|bash|"
                        r"sh|make|sbatch)\s+\S.*)$")
SCRIPT_HINT = re.compile(r"(?:--[\w\-]+|\.py\b|\.sh\b|\.ya?ml\b)")
EPOCH_RE = re.compile(r"\bepoch\s*[=: ]?\s*(\d+)\s*(?:/\s*(\d+))?", re.I)
STAMP_RE = re.compile(r"^\s*\[?(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)\]?")


def scalar(raw):
    """Type a scalar the way a config file would: numbers, booleans, null and inline lists stay typed."""
    s = (raw or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1], "str"
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return [], "list"
        return [scalar(part)[0] for part in inner.split(",")], "list"
    low = s.lower()
    if low in ("true", "yes", "on"):
        return True, "bool"
    if low in ("false", "no", "off"):
        return False, "bool"
    if low in ("null", "none", "~", ""):
        return None, "null"
    if re.fullmatch(r"[-+]?\d+", s):
        return int(s), "int"
    if re.fullmatch(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?", s):
        return float(s), "float"
    return s, "str"


def _param(key, value, raw, line, fmt):
    return {"key": key, "value": value, "raw": raw if raw is not None else str(value),
            "line": line, "format": fmt}


def _flatten(obj, prefix, out, line=0):
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten(v, "%s.%s" % (prefix, k) if prefix else str(k), out, line)
    elif isinstance(obj, list):
        if all(not isinstance(v, (dict, list)) for v in obj):
            out.append(_param(prefix, obj, json.dumps(obj, ensure_ascii=False), line, "json"))
        else:
            for i, v in enumerate(obj):
                _flatten(v, "%s[%d]" % (prefix, i), out, line)
    else:
        out.append(_param(prefix, obj, str(obj), line, "json"))


def _json_lines(text):
    hits = {}
    for i, line in enumerate(text.splitlines(), 1):
        for m in re.finditer(r'"([^"]+)"\s*:', line):
            hits.setdefault(m.group(1), []).append(i)
    return hits


def _assign_lines(params, line_map, fmt=None):
    used = {}
    for p in params:
        if fmt:
            p["format"] = fmt
        if p.get("line"):
            continue
        tail = re.sub(r"\[\d+\]$", "", str(p["key"]).rsplit(".", 1)[-1])
        lines = line_map.get(tail) or line_map.get(tail.lower()) or []
        idx = used.get(tail, 0)
        if idx < len(lines):
            p["line"] = lines[idx]
            used[tail] = idx + 1


def parse_json(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return [], [{"issue": "JSON 解析失败: %s" % exc, "line": exc.lineno}]
    out = []
    _flatten(data, "", out)
    _assign_lines(out, _json_lines(text), fmt="json")
    return out, []


YAML_KEY_RE = re.compile(r"^[A-Za-z_][\w.\-]{0,48}$")


def parse_yaml(text):
    """Indentation-based subset: nested mappings, `- ` lists (plain and dict items), scalars."""
    params, errors = [], []
    stack = [(-1, "")]
    list_counts = {}
    lines = text.splitlines()
    for i, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#") or line.strip() in ("---", "..."):
            continue
        indent = len(line) - len(line.lstrip(" "))
        body = line.strip()
        if body.startswith("- ") or body == "-":
            item_body = body[2:].strip() if body.startswith("- ") else ""
            while len(stack) > 1 and (
                indent < stack[-1][0]
                or (indent == stack[-1][0] and stack[-1][1].endswith("]"))
            ):
                stack.pop()
            parent = stack[-1][1]
            is_mapping = False
            key, rest = "", ""
            if item_body and item_body[0] not in "\"'" and ":" in item_body:
                k_cand, _, r_cand = item_body.partition(":")
                k_clean = k_cand.strip().strip("\"'")
                if YAML_KEY_RE.match(k_clean) and (r_cand == "" or r_cand.startswith(" ")):
                    is_mapping = True
                    key, rest = k_clean, r_cand.strip()
            if is_mapping:
                idx = list_counts.get(parent, 0)
                list_counts[parent] = idx + 1
                item_prefix = "%s[%d]" % (parent, idx) if parent else "[%d]" % idx
                stack.append((indent, item_prefix))
                full = "%s.%s" % (item_prefix, key)
                if rest == "":
                    stack.append((indent + 2, full))
                    continue
                value, _kind = scalar(rest.split(" #")[0].strip())
                params.append(_param(full, value, rest, i, "yaml"))
            elif item_body and parent:
                raw_val = item_body.split(" #")[0].strip() if item_body[0] not in "\"'" else item_body
                value, _kind = scalar(raw_val)
                params.append(_param(parent, value, item_body, i, "yaml"))
            continue
        elif ":" in body:
            key, _, rest = body.partition(":")
        else:
            errors.append({"issue": "无法解析的行", "line": i, "raw": line[:120]})
            continue
        key = key.strip().strip("\"'")
        rest = rest.strip()
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        prefix = stack[-1][1]
        full = "%s.%s" % (prefix, key) if prefix else key
        if rest == "":
            stack.append((indent, full))
            continue
        value, _kind = scalar(rest.split(" #")[0].strip())
        params.append(_param(full, value, rest, i, "yaml"))
    return params, errors


def _parse_sections(text, sep):
    """TOML/INI style: `[section]` headers, `key = value` lines, line numbers kept."""
    params, errors = [], []
    section = ""
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(";"):
            continue
        if s.startswith("[") and s.endswith("]"):
            section = s.strip("[]").strip().replace('"', "")
            continue
        if sep not in s:
            continue
        key, _, rest = s.partition(sep)
        key = key.strip().strip("\"'")
        rest = rest.strip()
        if not re.fullmatch(r"[\w.\-]{1,48}", key):
            errors.append({"issue": "键名无法解析", "line": i, "raw": line[:120]})
            continue
        full = "%s.%s" % (section, key) if section else key
        value, _kind = scalar(rest.split(" #")[0].strip())
        params.append(_param(full, value, rest, i, "toml" if sep == "=" else "ini"))
    return params, errors


def _toml_lines(text):
    exact, by_key = {}, {}
    section = ""
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("[") and s.endswith("]"):
            section = s.strip("[]").strip().replace('"', "").replace("'", "")
            continue
        m = re.match(r'^([A-Za-z0-9_.\-]+|"[^"]+"|\'[^\']+\')\s*=', s)
        if m:
            k = m.group(1).strip("\"'")
            full = "%s.%s" % (section, k) if section else k
            exact.setdefault(full, []).append(i)
            by_key.setdefault(k, []).append(i)
    return exact, by_key


def parse_toml(text):
    if tomllib is not None:
        try:
            data = _toml_jsonable(tomllib.loads(text))
            out = []
            _flatten(data, "", out)
            exact, by_key = _toml_lines(text)
            used_exact, used_key = {}, {}
            for p in out:
                p["format"] = "toml"
                k_clean = re.sub(r"\[\d+\]", "", str(p["key"]))
                if k_clean in exact and used_exact.get(k_clean, 0) < len(exact[k_clean]):
                    idx = used_exact.get(k_clean, 0)
                    p["line"] = exact[k_clean][idx]
                    used_exact[k_clean] = idx + 1
                    continue
                tail = k_clean.rsplit(".", 1)[-1]
                if tail in by_key and used_key.get(tail, 0) < len(by_key[tail]):
                    idx = used_key.get(tail, 0)
                    p["line"] = by_key[tail][idx]
                    used_key[tail] = idx + 1
            return out, []
        except Exception:
            pass
    return _parse_sections(text, "=")


def _toml_jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _toml_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_toml_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def parse_ini(text):
    parser = configparser.ConfigParser()
    try:
        parser.read_string(text)
    except configparser.Error:
        return _parse_sections(text, "=")
    out = []
    offset = {}
    for i, line in enumerate(text.splitlines(), 1):
        m = re.match(r"\s*([\w.\-]+)\s*[=:]", line)
        if m:
            offset.setdefault(m.group(1).lower(), i)
    for section in parser.sections():
        for key, value in parser.items(section):
            full = "%s.%s" % (section, key)
            line = offset.get(key.lower(), 0)
            typed, _kind = scalar(value)
            out.append(_param(full, typed, value, line, "ini"))
    for key, value in parser.defaults().items():
        typed, _kind = scalar(value)
        out.append(_param(key, typed, value, offset.get(key.lower(), 0), "ini"))
    return out, []


def parse_kv_text(text, fmt="env"):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"([A-Za-z_][\w.\-]{0,48})\s*=\s*(.+)$", s)
        if not m:
            continue
        value, _kind = scalar(m.group(2).split(" #")[0].strip())
        out.append(_param(m.group(1), value, m.group(2), i, fmt))
    return out, []


def detect_format(text, name=""):
    """Decide the config dialect from the suffix first, then from the text itself.

    Inline configs have no file name, so `[section]` + `=` must not be read as YAML, and a JSON
    blob must not be read line by line.
    """
    low = str(name or "").lower()
    for suffix, fmt in ((".json", "json"), (".toml", "toml"), (".ini", "ini"), (".cfg", "ini"),
                        (".conf", "ini"), (".yaml", "yaml"), (".yml", "yaml"), (".env", "env")):
        if low.endswith(suffix):
            return fmt
    body = (text or "").strip()
    if body[:1] in "{[":
        try:
            json.loads(body)
            return "json"
        except Exception:
            pass
    lines = [l.strip() for l in body.splitlines() if l.strip() and not l.strip().startswith(("#", ";"))]
    sections = sum(1 for l in lines if re.fullmatch(r"\[[\w.\-]+\]", l))
    equals = sum(1 for l in lines if re.search(r"^[\w.\-]+\s*=", l))
    colons = sum(1 for l in lines if re.search(r"^[\w.\-]+\s*:", l))
    if sections and equals >= 2:
        return "toml"
    if equals > colons:
        return "env" if ("=" in body and not sections and colons == 0) else "toml"
    return "yaml"


def parse_config(text, fmt="yaml"):
    fmt = (fmt or "yaml").lower()
    if fmt in ("json",):
        return parse_json(text)
    if fmt in ("toml",):
        return parse_toml(text)
    if fmt in ("ini", "cfg", "conf"):
        return parse_ini(text)
    if fmt in ("env", "dotenv"):
        return parse_kv_text(text)
    return parse_yaml(text)


def parse_log(text):
    """Pairs, epoch records, versions, devices, seeds and commands from a run log."""
    pairs, epochs, versions, devices, seeds, commands, stamps = [], [], [], [], [], [], []
    for i, line in enumerate(text.splitlines(), 1):
        m = STAMP_RE.match(line)
        if m:
            stamps.append({"value": m.group(1), "line": i})
        for vm in VERSION_RE.finditer(line):
            versions.append({"name": vm.group(1).lower(), "value": vm.group(2), "line": i})
        for sm in SOFT_RE.finditer(line):
            name = sm.group(1).lower().replace("pytorch", "torch").replace("scikit-learn", "sklearn")
            versions.append({"name": name, "value": sm.group(2), "line": i})
        dm = DEVICE_RE.search(line)
        if dm:
            devices.append({"value": dm.group(1).strip(), "line": i})
        sm = SEED_RE.search(line) or re.search(r"\bseed\s*[=: ]\s*(\d+)", line, re.I)
        if sm:
            seeds.append({"value": int(sm.group(1)), "line": i})
        cm = COMMAND_RE.search(line)
        if cm:
            candidate = (cm.group(1) or cm.group(2) or "").strip()
            if SCRIPT_HINT.search(candidate):
                commands.append({"value": candidate, "line": i})
        em = EPOCH_RE.search(line)
        if em:
            rec = {"epoch": int(em.group(1)), "line": i}
            if em.group(2):
                rec["total"] = int(em.group(2))
            for vm in re.finditer(r"([A-Za-z_][\w\-]{1,20})\s*[=:]\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)",
                                  line[em.end():]):
                rec[vm.group(1).lower()] = float(vm.group(2))
            epochs.append(rec)
        for km in KV_RE.finditer(line):
            key = km.group(1)
            if key.lower() in ("http", "https", "file"):
                continue
            value, kind = scalar(km.group(2))
            pairs.append(_param(key, value, km.group(2), i, "log"))
    return {"pairs": pairs, "epochs": epochs, "versions": versions, "devices": devices,
            "seeds": seeds, "commands": commands, "timestamps": stamps}


def parse_code(text):
    """argparse defaults, module constants and seed calls from a script."""
    defaults, constants, seeds = [], [], []
    lines = text.splitlines()
    for i, line in enumerate(lines, 1):
        if "add_argument" in line:
            window = " ".join(lines[i - 1:i + 3])
            flag = FLAG_RE.search(line)
            dm = DEFAULT_RE.search(window)
            if flag and dm:
                value, _kind = scalar(dm.group(1))
                defaults.append(_param(flag.group(1).replace("-", "_"), value, dm.group(1), i, "code"))
        cm = CONST_RE.match(line)
        if cm:
            value, _kind = scalar(cm.group(2))
            constants.append(_param(cm.group(1), value, cm.group(2), i, "code"))
        for sm in SEED_RE.finditer(line):
            seeds.append({"value": int(sm.group(1)), "line": i})
    return {"defaults": defaults, "constants": constants, "seeds": seeds}


def parse_table(text, delimiter=None):
    """Columns and row count of a CSV/TSV, enough to state dataset size."""
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        return {"columns": [], "rows": 0}
    delim = delimiter or ("\t" if "\t" in lines[0] else ",")
    head = [c.strip().strip('"') for c in lines[0].split(delim)]
    return {"columns": head, "rows": max(0, len(lines) - 1), "header": lines[0][:200]}
