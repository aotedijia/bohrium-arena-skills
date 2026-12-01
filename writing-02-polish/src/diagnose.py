"""Sentence-level linting: hard errors, register problems, and translationese.

Precision over recall. Every rule fires on a form that is wrong or stylistically marked on its
own, so the change log never has to defend a judgement call. Rules run on text where citations,
maths, URLs and identifiers are masked out, so a comma inside `\\cite{a,b}` is not a punctuation
error. Numbers stay visible on purpose: unit spacing and article agreement with numerals are real
findings.
"""
from __future__ import annotations

import re
from collections import Counter

import hedge
from protect import find_spans, mask
from util import cjk_ratio, words

EN = [
    # code, severity, pattern, message, hint
    ("article_a_vowel", "hard", r"(?i)\ba\s+(?P<w>[aeiou][A-Za-z\-]*)",
     "元音音素前用了 a", "改为 an；注意 union/university/one 等以辅音音素开头者除外"),
    ("article_a_numeral", "hard", r"(?i)\ba\s+(?P<w>(?:8|11|18)\d*)\b",
     "数字 8/11/18 读作元音开头", "改为 an（an 8-week follow-up）"),
    ("article_an_consonant", "hard", r"(?i)\ban\s+(?P<w>[bcdfgjklmnpqrstvwxyz][A-Za-z\-]*)",
     "辅音音素前用了 an", "改为 a；MRI/RNA 等按字母读音开头的缩写除外"),
    ("article_an_u_sound", "hard", r"(?i)\ban\s+(?P<w>(?:uni|use|usu|eu|ubiq|uter)[a-z\-]*)",
     "u 读作 /juː/ 时该用 a", "a uniform / a unique / a user"),
    ("plural_noun_singular_verb", "hard", r"\b(?:data|datas|results|findings|analyses|criteria|phenomena)\s+(?:is|was|has)\b",
     "复数主语配了单数谓语", "data were / results were"),
    ("each_of_plural_verb", "hard", r"\beach of the\s+\w+\s+(?:are|were|have)\b",
     "each of 后接复数谓语", "改为单数谓语"),
    ("modal_base_form", "hard", r"\b(?:may|might|could|should|must|can|will|would)\s+(?:has|is|are|was|were|does|do)\b",
     "情态动词后未用动词原形", "may have / may be"),
    ("third_person_s", "soft", r"\b(?:this|it|which|that|our|the (?:study|panel|model|method|approach|analysis|result|effect|"
     r"group|cohort|patient|sample|figure|table|assay|dataset))\s+"
     r"(?:consist|show|suggest|indicate|provide|remain|depend|result|limit|reveal)\b",
     "第三人称单数缺 -s", "consists / shows / suggests"),
    ("collocation", "hard", r"\b(?:comprised by|consists in|comparing to|according to our knowledge|"
     r"different than|superior than|inferior than|between \w+ to \w+)\b",
     "搭配错误", "composed of / consists of / compared with / to our knowledge / different from"),
    ("et_al_period", "hard", r"\bet al\b(?!\.)", "et al 缺句点", "et al."),
    ("double_negative", "hard", r"\bnot\b[^.;]{0,20}\b(?:no|none|never)\b",
     "双重否定", "改写为肯定或单一否定"),
    ("dangling_modifier", "soft", r"^\s*(?:Using|Based on|Compared with|In order to)\b[^,]{3,60},\s*(?:it|they|we|this|these)\b",
     "分词/介词短语的逻辑主语与主句不一致", "补出主语或改写从句"),
    ("space_before_punct", "hard", r"\s+[,.;:](?=\s|$)", "标点前有空格", "删除空格"),
    ("double_space", "soft", r"(?<=\S) {2,}(?=\S)", "句中双空格", "合并为单空格"),
    ("missing_space_after_punct", "soft", r"[,;:](?=[A-Za-z])", "标点后缺空格", "补一个空格"),
    ("unit_no_space", "soft", r"\d(?:mg|kg|mL|ml|\u00b5L|\u03bcL|ng|\u00b5g|\u03bcg|mm|cm|nm|mM|\u00b5M|\u03bcM|nM|min|hr)\b",
     "数值与单位之间缺空格", "12 mg"),
    ("ug_ascii", "soft", r"\bug[/\s]", "ug 应为 µg", "µg"),
    ("hyphen_range", "soft", r"\d\s*-\s*\d", "数值区间用了连字符", "改用 en dash（0.65–0.91）"),
    ("promotional", "soft", r"\b(?:breakthrough|revolutionary|unprecedented|cutting-edge|groundbreaking|"
     r"paradigm-shifting|dramatically|remarkably|exciting|game-changing)\b",
     "宣传性措辞", "改为可核查的陈述"),
    ("absolute", "soft", r"\b(?:always|never|completely|totally|undoubtedly|definitely|certainly|conclusively|"
     r"unequivocally)\b",
     "绝对化表述", "按证据强度加限定（may/often/in this cohort）"),
    ("overclaim_verb", "soft", r"\bproves?\b|\bdemonstrates? conclusively\b|\bestablishes? that\b",
     "过强断言", "suggests / indicates / is consistent with"),
    ("colloquial", "soft", r"\b(?:a lot of|lots of|huge|stuff|kind of|sort of|pretty much|figure out|"
     r"a bit|big picture)\b",
     "口语化表达", "换用学术语域"),
    ("vague_quantifier", "soft", r"\b(?:very|really|quite|rather|extremely|highly)\s+\w+",
     "程度副词空泛", "用具体量级或删除"),
    ("empty_phrase", "soft", r"\b(?:it is (?:well )?known that|it should be noted that|it is worth noting that|"
     r"as we all know|needless to say)\b",
     "空话套语", "直接陈述内容"),
    ("nominal_style", "soft", r"\b(?:conduct|perform|carry out)\s+(?:an?\s+)?(?:analysis|investigation|experiment|study)\b",
     "动词被名词化", "直接用 analyse / investigate / test"),
    ("there_is_overuse", "soft", r"\bThere (?:is|are)\b", "there be 句式", "改用实义主语句"),
    ("with_development", "soft", r"\bwith the (?:rapid )?(?:development|growth|advancement|popularity) of\b",
     "中式开头", "直接陈述现象或问题"),
    ("more_and_more", "soft", r"\bmore and more\b", "直译腔", "increasing / a growing number of"),
    ("it_can_be_seen", "soft", r"\bit (?:can be|is|has been) (?:seen|noticed|observed|reported) that\b",
     "直译腔", "直接给出主语"),
    ("reason_is_because", "soft", r"\bthe reason is because\b", "冗余因果", "because"),
    ("pay_attention", "soft", r"\bpay (?:more |much )?attention to\b", "直译腔", "focus on / address"),
    ("make_study", "soft", r"\bmake (?:a )?(?:research|study|investigation|survey)\b", "搭配错误", "conduct a study"),
    ("have_effect", "soft", r"\bhas? (?:a )?(?:certain|some) (?:effect|influence|impact)\b",
     "影响方向不明", "说明方向、量级与对象"),
    ("in_field", "soft", r"\bin the field of\b", "冗余", "in / for"),
    ("etc_formal", "soft", r"\betc\.?(?=\s|$)", "etc. 在正式写作中尽量避免", "列出关键项或改用 such as"),
    ("and_so_on", "soft", r"\band so on\b", "含糊列举", "补全列举或删除"),
]

ZH = [
    ("zh_halfwidth_comma", "soft", r"[\u4e00-\u9fff],", "中文句中用了半角逗号", "改为，"),
    ("zh_redundant_verb", "soft", r"进行(?:了)?[^，。；]{0,10}(?:研究|分析|检测|比较|评估)",
     "“进行+名词”冗余", "直接用动词：研究/分析/检测"),
    ("zh_reason", "soft", r"由于[^，。；]{1,20}的原因", "“由于…的原因”冗余", "由于…／…的原因是…"),
    ("zh_way", "soft", r"通过[^，。；]{1,20}的方式", "“通过…的方式”冗余", "通过…／以…"),
    ("zh_known", "soft", r"众所周知", "空话套语", "删除或改为具体共识及引用"),
    ("zh_more_more", "soft", r"越来越多的", "直译腔", "日益增多／大量"),
    ("zh_passive", "soft", r"被[^，。；]{0,10}(?:认为|发现|证明|证实)", "被动式弱化责任主体", "补出施事或改为主动"),
    ("zh_absolute", "soft", r"(?:完全|必然|所有|从未|总是)(?:[^，。；]{0,6})", "绝对化表述", "按证据强度加限定"),
    ("zh_fullwidth_space", "soft", r"[\u4e00-\u9fff]\s+[\u4e00-\u9fff]", "中文之间多余空格", "删除"),
]

NOMINAL = re.compile(r"\b\w{4,}(?:tion|ment|ance|ence|ity|ness|ization|isation)\b", re.I)
CONNECTIVE = re.compile(r"^\s*(?:Moreover|Furthermore|Additionally|However|Therefore|Thus|In addition|"
                        r"Nevertheless|Consequently|Overall)\b", re.I)
LOWER_OK = ("scRNA", "mRNA", "cDNA", "lncDNA", "p53", "eGFR", "iPSC", "lncRNA", "siRNA", "miRNA",
            "e.g.", "i.e.", "n-3", "\u03b1", "\u03b2", "vs.")

# "a" before a vowel letter that is pronounced with a consonant glide
EXCEPT_A = {
    "union", "unique", "uniform", "universal", "university", "user", "users", "use", "used", "using",
    "usual", "usually", "useful", "one", "once", "euler", "european", "ubiquitous", "unit", "units",
    "univariate", "utility", "urine", "ureter", "uterine", "uk", "us", "usa", "utero", "unicellular",
}
# "an" before a consonant letter that is pronounced with a vowel sound, or a vowel-letter acronym
EXCEPT_AN = {
    "hour", "hours", "honest", "honor", "honour", "heir", "mri", "rna", "nmr", "lc", "ms", "x-ray",
    "faq", "snp", "icu", "ecg", "hiv", "hbv", "hcv", "llm", "api", "suv", "hr", "hplc",
}
VOWEL_SOUND_LETTERS = set("aefhilmnorsxAEFHILMNORSX")


def _issue(uid, pid, start, end, code, severity, message, hint, surface):
    return {"unit_id": uid, "pid": pid, "start": start, "end": end, "code": code,
            "severity": severity, "message": message, "hint": hint, "text": surface}


def run(units, language="en"):
    issues = []
    for u in units:
        text = u["text"]
        spans = find_spans(text)
        masked = mask(text, spans, keep=("num", "stat", "ci"))
        for code, severity, pattern, message, hint in EN:
            for m in re.finditer(pattern, masked, re.M):
                surface = text[m.start():m.end()]
                if not surface.strip():
                    continue
                if code in ("article_a_vowel", "article_an_consonant", "article_a_numeral"):
                    word = m.group("w") or ""
                    low = word.lower()
                    acronym = bool(word) and word[0].isupper() and (len(word) == 1 or not word[1].islower())
                    if code == "article_a_vowel":
                        if low in EXCEPT_A:
                            continue
                        if acronym and word[0] in "UYO":
                            continue
                    if code == "article_an_consonant":
                        if low in EXCEPT_AN:
                            continue
                        if acronym and word[0] in VOWEL_SOUND_LETTERS:
                            continue
                issues.append(_issue(u["unit_id"], u["pid"], m.start(), m.end(), code,
                                     severity, message, hint, surface))
        if cjk_ratio(text) > 0.2:
            for code, severity, pattern, message, hint in ZH:
                for m in re.finditer(pattern, text):
                    issues.append(_issue(u["unit_id"], u["pid"], m.start(), m.end(), code,
                                         severity, message, hint, text[m.start():m.end()]))

        n_words = words(text)
        if n_words > 42:
            issues.append(_issue(u["unit_id"], u["pid"], 0, len(text), "long_sentence", "soft",
                                 "句子 %d 词，超过 42 词" % n_words, "在分句处断开", text[:60] + "..."))
        nominal = len(NOMINAL.findall(text))
        if n_words >= 8 and nominal * 100.0 / max(n_words, 1) > 12:
            issues.append(_issue(u["unit_id"], u["pid"], 0, len(text), "nominalization_density", "soft",
                                 "名词化密度 %d/%d 词" % (nominal, n_words), "把动作还原为动词", text[:60]))
        if re.match(r"^[a-z]", text) and not text.startswith(LOWER_OK):
            issues.append(_issue(u["unit_id"], u["pid"], 0, 1, "lowercase_start", "hard",
                                 "句首小写", "句首字母大写", text[:40]))
        tier, surfaces = hedge.tier(text, language)
        u["hedge"] = {"tier": tier, "surface": surfaces[:6]}

    # Paragraph-level: three consecutive sentences opened by the same connective.
    by_pid = {}
    for u in units:
        by_pid.setdefault(u["pid"], []).append(u)
    for pid, group in by_pid.items():
        streak, last = 0, None
        for u in group:
            m = CONNECTIVE.match(u["text"])
            word = m.group(0).strip().lower() if m else None
            if word and word == last:
                streak += 1
            else:
                streak, last = 1 if word else 0, word
            if streak == 3:
                issues.append(_issue(u["unit_id"], pid, 0, 0, "connective_overuse", "soft",
                                     "连续三句以同一连接词开头（%s）" % word, "删除或换用其他衔接方式", word))

    seen, uniq = set(), []
    for issue in sorted(issues, key=lambda i: (i["unit_id"], i["start"], i["code"])):
        sig = (issue["unit_id"], issue["code"], issue["start"])
        if sig in seen:
            continue
        seen.add(sig)
        uniq.append(issue)
    return uniq


def summarize(issues, units):
    by_sev = Counter(i["severity"] for i in issues)
    by_code = Counter(i["code"] for i in issues)
    lengths = [words(u["text"]) for u in units] or [0]
    return {
        "hard": by_sev.get("hard", 0),
        "soft": by_sev.get("soft", 0),
        "flag": by_sev.get("flag", 0),
        "by_code": dict(by_code.most_common()),
        "units": len(units),
        "edited_units": sum(1 for u in units if u.get("edited")),
        "avg_sentence_words": round(sum(lengths) / float(len(lengths)), 1),
        "long_sentences": sum(1 for n in lengths if n > 42),
    }


def hard_codes(issues):
    return Counter(i["code"] for i in issues if i["severity"] == "hard")
