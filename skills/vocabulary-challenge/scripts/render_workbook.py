#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render a printable vocabulary memorization & dictation workbook from plan.json.

Design inputs (see references/plan-schema.md):
  - learner stage or age  (stage / age)
  - word or phrase list   (words; cn supplied by the skill when the user omitted it)
  - learning period       (days, arbitrary 1-30; a day may span multiple A4 pages)
  - optional notes/options

Usage:
    python render_workbook.py --plan plan.json
    python render_workbook.py --plan plan.json --out ../output/my-workbook.pdf
    python render_workbook.py --plan plan.json --html-only

Requires: Python 3.9+, and Chrome / Edge / Chromium for HTML -> PDF.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
ASSETS = SKILL_ROOT / "assets"

# ---------------------------------------------------------------- constants
BUILTIN_ICONS = {
    "phone": "i-phone",
    "easier": "i-easier",
    "simple": "i-simple",
    "energy": "i-energy",
    "pull or push": "i-pullpush",
    "swing": "i-swing",
    "make a list": "i-list",
    "camera": "i-camera",
    "lift": "i-lift",
    "lay the table": "i-table",
}
ICON_IDS = set(BUILTIN_ICONS.values()) | {"i-bolt", "mascot"}

PALETTE = [
    ("#2E6BE0", "#E7F0FF"),
    ("#0B9285", "#E0F6F2"),
    ("#C98400", "#FFF2CC"),
    ("#E85520", "#FFEBE1"),
    ("#6242E8", "#EEEAFE"),
    ("#D94578", "#FFE7EF"),
    ("#268F41", "#E5F6E8"),
    ("#127FA8", "#E2F4FA"),
    ("#D23C49", "#FFE9EA"),
    ("#8C4AC4", "#F3E9FB"),
]

THEMES = [
    dict(accent="#FF6B35", soft="#FFF1E8", soft2="#FFD9C6", dark="#C23F0F", shadow="#D94E1A", on="#FFFFFF", line="#FF6B35"),
    dict(accent="#0E9E8F", soft="#E4F7F4", soft2="#C1EBE4", dark="#076F64", shadow="#0A7F73", on="#FFFFFF", line="#0E9E8F"),
    dict(accent="#2E6BE0", soft="#EAF2FF", soft2="#CDDFFC", dark="#1C48AE", shadow="#2256C2", on="#FFFFFF", line="#2E6BE0"),
    dict(accent="#6C4CF1", soft="#F0ECFF", soft2="#D9CEFD", dark="#4A2CBE", shadow="#5435D2", on="#FFFFFF", line="#6C4CF1"),
    dict(accent="#FFC83D", soft="#FFF6DC", soft2="#FFE3A0", dark="#915E00", shadow="#D89A00", on="#17223B", line="#E7AE12"),
]

# Age/stage profiles. Day pages are compact sheets; SHEET_CAP controls words per daily page.
BANDS = {
    "preschool": dict(label="幼儿/学前", tracing=True, bank_context=True),
    "lower": dict(label="小学低年级", tracing=True, bank_context=True),
    "upper": dict(label="小学中高年级", tracing=False, bank_context=False),
    "secondary": dict(label="初高中", tracing=False, bank_context=False),
}
LOW_BANDS = {"preschool", "lower"}
# Stage-specific home advice printed in the parent guide (card ④).
BAND_HOME_ADVICE = {
    "preschool": "幼儿阶段先保兴趣：家长范读并带孩子指图、做动作；每天分 2 次、每次 5–10 分钟，写不动时可以只描红或口头回答。",
    "lower": "低年级先听读和拼读，再动笔：先听标准读音、拍手分音节，再完成默写；每天 10–15 分钟，可拆成两段，并额外做 3–5 个词的小听写。",
    "upper": "中高年级先理解词义和搭配，再记拼写：每天 15–20 分钟，用字母块、语境和错词订正把词记牢。",
    "secondary": "初高中侧重词性、搭配和词块：默写时同时回忆用法和易错字母；每天 20–25 分钟，错词隔天再测，通关后 3–7 天做一次延迟复测。",
}
# Words covered by one compact daily sheet. Up to this many words a day stays on one A4 page;
# larger lists split into balanced day sheets automatically.
SHEET_CAP = {"preschool": 6, "lower": 10, "upper": 10, "secondary": 10}
BAND_ALIASES = {
    "preschool": "preschool", "学前": "preschool", "幼儿": "preschool",
    "lower": "lower", "lower-primary": "lower", "低年级": "lower",
    "upper": "upper", "upper-primary": "upper", "高年级": "upper",
    "secondary": "secondary", "初高中": "secondary", "中学": "secondary",
}

ACTIVITY_TITLES = {
    "learn": {"preschool": "看图记词", "lower": "看图记词", "upper": "词义与搭配", "secondary": "词义与用法"},
    "recall_immediate": {"preschool": "学完就测", "lower": "学完就测", "upper": "学完就测", "secondary": "学完就测"},
    "recall_daily": {"preschool": "今日默写", "lower": "今日默写", "upper": "每日默写", "secondary": "每日默写"},
    "recall_final": {"preschool": "通关默写", "lower": "通关默写", "upper": "通关默写", "secondary": "通关默写"},
    "match": {"preschool": "词义配对", "lower": "词义配对", "upper": "词义配对", "secondary": "词义配对"},
    "context": {"preschool": "句子填空", "lower": "语境填空", "upper": "语境填空", "secondary": "语境填空"},
    "spell": {"preschool": "拼写拼图", "lower": "密码破译", "upper": "拼写解码", "secondary": "拼写解码"},
    "dictation_listen": {"preschool": "家长听写", "lower": "家长听写", "upper": "家长听写", "secondary": "家长听写"},
    "dictation_final": {"preschool": "通关听写", "lower": "通关听写", "upper": "通关听写", "secondary": "通关听写"},
    "victory": {"preschool": "通关时刻", "lower": "通关时刻", "upper": "通关时刻", "secondary": "通关时刻"},
}

META_OVERVIEW = {
    "learn": "学习卡片",
    "recall_immediate": "学完小测",
    "recall_daily": "每日默写",
    "recall_final": "通关默写",
    "match": "词义配对",
    "context": "语境填空",
    "spell": "拼写解码",
    "dictation_listen": "家长听写",
    "dictation_final": "通关听写",
    "victory": "错词急救+证书",
}

PUZZLE_META = {
    "first_letter": ("首字母拼写", "把单词补完整"),
    "missing": ("缺字母", "补出被遮住的字母"),
    "scramble": ("字母乱队", "把字母重新排队"),
    "fragments": ("词组碎片", "把碎片排成词组"),
}
PUZZLE_CYCLE = ["first_letter", "missing", "scramble", "fragments"]
FUNCTION_WORDS = {"a", "an", "the", "or", "and", "of", "to", "in", "on", "at", "for", "with"}

PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")


class PlanError(Exception):
    """A user-fixable problem in plan.json."""


# ---------------------------------------------------------------- small helpers
def esc(value) -> str:
    return html.escape(str(value), quote=False)


def esc_attr(value) -> str:
    return html.escape(str(value), quote=True)


def norm_space(value) -> str:
    return " ".join(str(value).split())


def text_units(value: str) -> int:
    """Rough visual length: CJK/full-width counts as 2, Latin as 1."""
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in value)


def first_letter(value: str) -> str:
    for ch in value:
        if ch.isalpha():
            return ch.upper()
    return value[:1].upper() if value else "?"


def safe_filename(value: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "", str(value)).strip(" .")
    return cleaned or "vocabulary"


def balanced_chunks(items, cap):
    """Split items into balanced pages, each no larger than cap."""
    if not items:
        return []
    cap = max(1, int(cap))
    n = len(items)
    pages = math.ceil(n / cap)
    base, extra = divmod(n, pages)
    out, i = [], 0
    for p in range(pages):
        size = base + (1 if p < extra else 0)
        out.append(list(items[i:i + size]))
        i += size
    return out


def seeded_shuffle(items, label):
    arr = list(items)
    if len(arr) <= 1:
        return arr
    seed = int.from_bytes(hashlib.sha256(str(label).encode("utf-8")).digest()[:12], "big")
    rng = random.Random(seed)
    rng.shuffle(arr)
    if arr == list(items):
        arr = arr[1:] + arr[:1]
    return arr


def have_chunks(items):
    return bool(items)


# ---------------------------------------------------------------- icons / html bits
def ico(symbol: str, cls: str = "ico") -> str:
    return f'<svg class="{cls}" aria-hidden="true"><use href="#{symbol}"/></svg>'


def icon_markup(kind, cls: str = "") -> str:
    if kind[0] == "svg":
        return ico(kind[1], ("ico " + cls).strip())
    if kind[0] == "emoji":
        return f'<span class="emoji-ico {cls}">{esc(kind[1])}</span>'
    return f'<span class="mono-ico {cls}">{esc(kind[1])}</span>'


def resolve_icon(spec, en: str):
    if spec is None or str(spec).strip() == "":
        key = en.strip().lower()
        if key in BUILTIN_ICONS:
            return ("svg", BUILTIN_ICONS[key])
        return ("mono", first_letter(en))
    s = str(spec).strip()
    low = s.lower()
    if s in ICON_IDS:
        return ("svg", s)
    if low in BUILTIN_ICONS:
        return ("svg", BUILTIN_ICONS[low])
    if low.startswith("i-"):
        raise PlanError(f'"{en}" 的 icon 使用了不存在的内置图标 id "{s}"；可用内置图标：{", ".join(sorted(ICON_IDS))}')
    if len(s) > 12:
        raise PlanError(f'"{en}" 的 icon 应写单个 emoji 或内置图标 id，而不是长文本："{s}"')
    return ("emoji", s)


# ---------------------------------------------------------------- plan loading / validation
def load_plan(path: Path) -> dict:
    if not path.exists():
        raise PlanError(f"找不到 plan 文件：{path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise PlanError(f"plan.json 不是合法 JSON：{exc}") from exc
    if not isinstance(raw, dict):
        raise PlanError("plan.json 顶层必须是对象")
    return raw


def parse_days(raw_value):
    if isinstance(raw_value, bool) or raw_value is None:
        raise PlanError('缺少 "days"（学习周期天数，1–30 的整数）')
    if isinstance(raw_value, int):
        days = raw_value
    elif isinstance(raw_value, float) and raw_value.is_integer():
        days = int(raw_value)
    elif isinstance(raw_value, str) and re.fullmatch(r"\s*\d+\s*", raw_value):
        days = int(raw_value.strip())
    else:
        raise PlanError(f'"days" 必须是 1–30 的整数（学习周期天数），收到：{raw_value!r}')
    if not (1 <= days <= 30):
        raise PlanError(f'"days" 必须在 1–30 之间（收到 {days}）；长周期可以拆成多个阶段计划')
    return days


def infer_band(stage: str, age: str, override=None) -> str:
    if override is not None and str(override).strip():
        key = str(override).strip().lower()
        if key in BAND_ALIASES:
            return BAND_ALIASES[key]
        raise PlanError(f'"band" 只能是 preschool / lower / upper / secondary，收到：{override!r}')
    stage_text = str(stage or "").strip()
    if stage_text:
        if re.search(r"(幼儿|学前|幼儿园|托班|小班|中班|大班|preschool|kindergarten)", stage_text, flags=re.I):
            return "preschool"
        if re.search(r"(初中|初[一二三]|高中|高[一二三]|七[年级上下]|八年级|九年级|junior|senior|middle\s*school|high\s*school)", stage_text, flags=re.I):
            return "secondary"
        if re.search(r"(一年级|二年级|低年级|小学\s*[12一二]\s*年级|grade\s*[12]\b)", stage_text, flags=re.I):
            return "lower"
        if re.search(r"(三年级|四年级|五年级|六年级|中年级|高年级|小学|grade\s*[3-6]\b)", stage_text, flags=re.I):
            return "upper"
    age_text = str(age or "").strip()
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", age_text)]
    if nums:
        avg = sum(nums) / len(nums)
        if avg <= 5.5:
            return "preschool"
        if avg <= 8:
            return "lower"
        if avg <= 12.5:
            return "upper"
        return "secondary"
    if not stage_text and not age_text:
        raise PlanError('缺少 "stage" 或 "age"（学习阶段或年龄段，例如 "小学四年级上" / "9-10岁"）')
    return "upper"


def validate_sentence(sentence: str, en: str):
    if not sentence:
        return
    placeholders = PLACEHOLDER_RE.findall(sentence)
    leftover = PLACEHOLDER_RE.sub("", sentence)
    if "{" in leftover or "}" in leftover:
        raise PlanError(f'"{en}" 的 sentence 占位符大括号不成对：{sentence}')
    if len(placeholders) != 1 or placeholders[0].strip().lower() != en.lower():
        raise PlanError(f'"{en}" 的 sentence 必须且只能包含一个占位符 {{{en}}}，收到：{sentence}')
    clean = PLACEHOLDER_RE.sub("", sentence)
    if "{" in clean or "}" in clean:
        raise PlanError(f'"{en}" 的 sentence 占位符异常：{sentence}')


def normalize_plan(raw: dict) -> dict:
    warnings = []
    stage_raw = raw.get("stage")
    age_raw = raw.get("age")
    stage_text = str(stage_raw).strip() if stage_raw not in (None, "") else ""
    age_text = str(age_raw).strip() if age_raw not in (None, "") else ""
    if not stage_text and not age_text:
        raise PlanError('缺少 "stage" 或 "age"（学习阶段或年龄段，例如 "小学四年级上" / "9-10岁"）')
    if not stage_text:
        if isinstance(age_raw, (int, float)) and not isinstance(age_raw, bool):
            display_stage = f"{age_raw}岁"
        else:
            display_stage = age_text
    else:
        display_stage = stage_text
    if len(display_stage) > 24:
        raise PlanError(f'阶段显示最多 24 个字符：{display_stage}')
    band = infer_band(stage_text, age_text, raw.get("band"))
    days = parse_days(raw.get("days"))

    raw_words = raw.get("words")
    if not isinstance(raw_words, list) or not raw_words:
        raise PlanError('"words" 必须是至少包含 1 个单词或词组的列表')
    if len(raw_words) > 60:
        raise PlanError(f"一个计划最多支持 60 个词条（收到 {len(raw_words)} 个）；更多请拆成多份计划")

    words = []
    seen = {}
    for i, entry in enumerate(raw_words):
        if isinstance(entry, str):
            entry = {"en": entry}
        if not isinstance(entry, dict):
            raise PlanError(f"words 第 {i + 1} 项必须是对象或字符串，收到：{entry!r}")
        en = norm_space(entry.get("en", ""))
        if not en:
            raise PlanError(f"words 第 {i + 1} 项缺少 en")
        if len(en) > 30:
            raise PlanError(f'"{en}" 太长（上限 30 字符），请缩短或拆分')
        if re.search(r"[{}<>]", en):
            raise PlanError(f'"{en}" 不能包含 {{ }} < > 字符')
        low = en.lower()
        if low in seen:
            raise PlanError(f"单词重复：{en}（与第 {seen[low] + 1} 项重复，忽略大小写）")
        seen[low] = i

        cn = norm_space(entry.get("cn", ""))
        if not cn:
            raise PlanError(f'"{en}" 缺少 "cn"；若用户只提供了英文列表，请由技能按学生阶段补写简洁中文意思后再生成')
        if len(cn) > 30:
            raise PlanError(f'"{en}" 的中文意思太长（上限 30 字符）：{cn}')

        cue_raw = entry.get("cue")
        cue = norm_space(cue_raw) if cue_raw not in (None, "") else ""
        if not cue:
            cue = "跟读 3 遍，记住样子" if band in LOW_BANDS else "朗读 3 遍，记住拼写"
        if len(cue) > 80:
            raise PlanError(f'"{en}" 的 cue 太长（上限 80 字符）')
        if text_units(cue) > 34:
            warnings.append(f'"{en}" 的 cue 偏长，卡片上可能换行：{cue}')

        chunks_raw = entry.get("chunks")
        if isinstance(chunks_raw, list):
            chunks = "·".join(norm_space(x) for x in chunks_raw if str(x).strip())
        else:
            chunks = norm_space(chunks_raw) if chunks_raw not in (None, "") else ""
        if len(chunks) > 40:
            raise PlanError(f'"{en}" 的 chunks 太长（上限 40 字符）')

        sentence = norm_space(entry.get("sentence", "")) if entry.get("sentence") not in (None, "") else ""
        validate_sentence(sentence, en)
        if len(sentence) > 220:
            raise PlanError(f'"{en}" 的 sentence 太长（上限 220 字符）')
        if sentence and len(sentence) > 150:
            warnings.append(f'"{en}" 的 sentence 偏长，语境填空页可能拥挤：{sentence}')

        puzzle_raw = entry.get("puzzle")
        puzzle = str(puzzle_raw).strip().lower() if puzzle_raw not in (None, "") else None
        tokens = en.split()
        if puzzle is not None:
            if puzzle not in PUZZLE_META:
                raise PlanError(f'"{en}" 的 puzzle 只能是 first_letter / missing / scramble / fragments')
            if puzzle == "scramble" and (len(tokens) > 1 or not (3 <= len(tokens[0]) <= 8)):
                raise PlanError(f'"{en}" 不能使用 puzzle="scramble"：仅单个 3–8 字母单词可用，其余请用 first_letter / missing / fragments')
            if puzzle == "fragments" and len(tokens) < 2:
                raise PlanError(f'"{en}" 不能使用 puzzle="fragments"：仅词组（至少 2 个词）可用')

        icon_kind = resolve_icon(entry.get("icon"), en)
        fg, bg = PALETTE[i % len(PALETTE)]
        words.append({
            "en": en,
            "cn": cn,
            "cue": cue,
            "chunks": chunks,
            "sentence": sentence,
            "puzzle": puzzle,
            "icon": entry.get("icon"),
            "_icon": icon_kind,
            "_idx": i,
            "_fg": fg,
            "_bg": bg,
        })

    notes_raw = raw.get("notes", "")
    if notes_raw is None:
        notes = ""
    elif isinstance(notes_raw, str):
        notes = notes_raw.strip()
    else:
        raise PlanError('"notes" 必须是字符串')
    if len(notes) > 1000:
        raise PlanError('"notes" 太长（上限 1000 字符）')

    options_raw = raw.get("options") or {}
    if not isinstance(options_raw, dict):
        raise PlanError('"options" 必须是对象')
    allowed_options = {"dictation", "tracing", "certificate"}
    unknown = set(options_raw) - allowed_options
    if unknown:
        raise PlanError(f"未知 options 字段：{', '.join(sorted(unknown))}；可用：dictation / tracing / certificate")
    for key, value in options_raw.items():
        if not isinstance(value, bool):
            raise PlanError(f"options.{key} 必须是 true 或 false")
    dictation = options_raw.get("dictation", True)
    tracing = options_raw.get("tracing", BANDS[band]["tracing"])
    certificate = options_raw.get("certificate", True)

    provided_sentences = [bool(w["sentence"]) for w in words]
    has_sentences = all(provided_sentences)
    if any(provided_sentences) and not has_sentences:
        missing = ", ".join(w["en"] for w in words if not w["sentence"])
        warnings.append(f"部分词缺少 sentence（{missing}），语境填空页会被跳过")

    return {
        "stage": display_stage,
        "band": band,
        "days": days,
        "words": words,
        "notes": notes,
        "options": {
            "dictation": dictation,
            "tracing": tracing,
            "certificate": certificate,
        },
        "has_sentences": has_sentences,
        "warnings": warnings,
    }


# ---------------------------------------------------------------- exercise bodies
def word_style(w) -> str:
    return f"--wcolor:{w['_fg']};--wsoft:{w['_bg']};"


def word_size_class(en: str) -> str:
    u = text_units(en)
    if u > 24:
        return "w-xs"
    if u > 18:
        return "w-sm"
    if u > 14:
        return "w-md"
    return ""


def gap_span() -> str:
    return '<i class="pz-gap"></i>'


def mask_first_letter(en: str) -> str:
    parts = []
    for tok in en.split():
        if len(tok) <= 2 or tok.lower() in FUNCTION_WORDS:
            parts.append(esc(tok))
        else:
            parts.append(esc(tok[0]) + gap_span() * (len(tok) - 1))
    return "&nbsp;&nbsp;".join(parts)


def chunks_markup(chunks: str) -> str:
    if not chunks:
        return ""
    parts = [p.strip() for p in re.split(r"[·|/]", chunks) if p.strip()]
    if len(parts) <= 1:
        return f'<div class="lc-chunks"><span class="chunk">{esc(chunks)}</span></div>'
    inner = '<span class="chunk-dot">·</span>'.join(f'<span class="chunk">{esc(p)}</span>' for p in parts)
    return f'<div class="lc-chunks">{inner}</div>'


def learn_body(words, band: str, tracing: bool) -> str:
    cards = []
    for w in words:
        word_cls = word_size_class(w["en"])
        trace_html = ""
        if tracing:
            trace_html = (
                f'<div class="lc-trace"><span class="trace-tag">描 1 遍</span>'
                f'<span class="trace-word {word_cls}">{esc(w["en"])}</span></div>'
            )
        cards.append(f'''
      <div class="learn-card" style="{word_style(w)}">
        <div class="lc-icon">{icon_markup(w["_icon"])}</div>
        <div class="lc-body">
          <div class="lc-top">
            <div class="lc-word {word_cls}">{esc(w["en"])}</div>
            <div class="read3"><span class="lbl">读 3 遍</span><span class="dots"><i></i><i></i><i></i></span></div>
          </div>
          {chunks_markup(w["chunks"])}
          <div class="lc-sub"><span class="lc-cn">{esc(w["cn"])}</span><span class="lc-cue">{esc(w["cue"])}</span></div>
          {trace_html}
          <div class="lc-write"><span class="trace-tag">写 1 遍</span><span class="write-line"></span></div>
        </div>
      </div>''')
    return f'<div class="learn-grid">{"".join(cards)}</div>'


def recall_body(words, start_no: int, hint: bool) -> str:
    items = []
    for off, w in enumerate(words):
        no = start_no + off
        hint_html = f'<div class="ri-hint">{mask_first_letter(w["en"])}</div>' if hint else ""
        items.append(f'''
      <div class="recall-item">
        <div class="ri-head">
          <span class="ri-no">{no:02d}</span>
          <div class="ri-prompt">
            <span class="ri-cn">{esc(w["cn"])}</span>
            {hint_html}
          </div>
          <span class="ri-check" aria-hidden="true"></span>
        </div>
        <div class="ri-lines"><div class="ri-line"></div></div>
      </div>''')
    return f'<div class="recall-grid">{"".join(items)}</div>'


def dictation_body(words, start_no: int) -> str:
    items = []
    for off, w in enumerate(words):
        no = start_no + off
        items.append(f'''
      <div class="recall-item dict-item">
        <div class="ri-head">
          <span class="ri-no">{no:02d}</span>
          <div class="di-prompt">写下听到的单词或词组</div>
          <span class="ri-check" aria-hidden="true"></span>
        </div>
        <div class="ri-lines"><div class="ri-line"></div></div>
      </div>''')
    return f'<div class="recall-grid">{"".join(items)}</div>'


def bank_block(wordlist, hint: str) -> str:
    chips = "".join(
        f'<span class="chip-word" style="--wc:{w["_fg"]}"><i></i>{esc(w["en"])}</span>'
        for w in wordlist
    )
    return f'''
    <div class="bank">
      <div class="bank-head">
        <span class="bank-title">{ico("i-bolt")}单词银行</span>
        <span class="bank-hint">{esc(hint)}</span>
      </div>
      <div class="bank-chips">{chips}</div>
    </div>'''


def match_body(words, band: str, label: str) -> str:
    bank_words = seeded_shuffle(words, label + ":bank")
    item_words = seeded_shuffle(words, label + ":items")
    bank = bank_block(bank_words, "先读一遍单词银行，再选词写到对应的中文旁。")
    items = []
    for i, w in enumerate(item_words):
        items.append(f'''
      <div class="recall-item">
        <div class="ri-head">
          <span class="ri-no">{i + 1:02d}</span>
          <div class="ri-prompt"><span class="ri-cn">{esc(w["cn"])}</span></div>
          <span class="ri-check" aria-hidden="true"></span>
        </div>
        <div class="ri-lines"><div class="ri-line"></div></div>
      </div>''')
    return f'<div class="exercise-wrap">{bank}<div class="recall-grid">{"".join(items)}</div></div>'


def render_sentence(sentence: str, cn: str) -> str:
    out = []
    for part in re.split(r"(\{[^{}]*\})", sentence):
        if part.startswith("{") and part.endswith("}"):
            out.append(f'<span class="blank"></span><span class="ci-hint">（{esc(cn)}）</span>')
        elif part:
            out.append(esc(part))
    return "".join(out)


def context_body(words, band: str, plan_seed: str, day: int, include_bank: bool) -> str:
    label = ",".join(w["en"] for w in words)
    ordered = seeded_shuffle(words, f"{plan_seed}:{day}:context:{label}")
    rows = []
    for i, w in enumerate(ordered):
        icon_html = ""
        if band in LOW_BANDS:
            icon_html = f'<div class="ci-icon" style="{word_style(w)}">{icon_markup(w["_icon"])}</div>'
        rows.append(f'''
      <div class="context-item">
        <span class="ci-no">{i + 1:02d}</span>
        {icon_html}
        <div class="ci-text">{render_sentence(w["sentence"], w["cn"])}</div>
      </div>''')
    bank = ""
    if include_bank:
        bank_words = seeded_shuffle(words, f"{plan_seed}:{day}:context-bank:{label}")
        bank = bank_block(bank_words, "下面的词会用到；先读一遍，再填空。")
    return f'<div class="exercise-wrap">{bank}<div class="context-list">{"".join(rows)}</div></div>'


def _puzzle_seed(plan_seed: str, day: int, en: str) -> int:
    digest = hashlib.sha256(f"{plan_seed}:{day}:{en}".encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def allowed_puzzles(w) -> list:
    tokens = w["en"].split()
    if len(tokens) > 1:
        return ["first_letter", "missing", "fragments"]
    allowed = ["first_letter", "missing"]
    if 3 <= len(tokens[0]) <= 8:
        allowed.append("scramble")
    return allowed


def first_letter_puzzle(en: str) -> str:
    return mask_first_letter(en)


def missing_puzzle(en: str, seed: int) -> str:
    tokens = en.split()
    idx = next((j for j, t in enumerate(tokens) if len(t) >= 3), None)
    if idx is None:
        idx = next((j for j, t in enumerate(tokens) if len(t) >= 2), None)
    if idx is None:
        return first_letter_puzzle(en)
    tok = tokens[idx]
    alpha_pos = [k for k, ch in enumerate(tok) if ch.isalpha() and k > 0]
    vowel_pos = [k for k in alpha_pos if tok[k].lower() in "aeiou"]
    cand = vowel_pos or alpha_pos or [k for k, ch in enumerate(tok) if ch.isalpha()]
    hide = cand[seed % len(cand)]
    shown = esc(tok[:hide]) + gap_span() + esc(tok[hide + 1:])
    out_tokens = tokens[:idx] + [shown] + tokens[idx + 1:]
    return " ".join(out_tokens)


def scramble_puzzle(en: str, seed: int):
    token = en.split()[0]
    rng = random.Random(seed)
    chars = list(token)
    arr = chars[:]
    for _ in range(30):
        rng.shuffle(arr)
        if arr != chars:
            break
    if arr == chars:
        arr = chars[::-1]
    if arr == chars:
        return None
    return "".join(f'<span class="pz-char">{esc(ch)}</span>' for ch in arr)


def fragments_puzzle(en: str, seed: int) -> str:
    tokens = en.split()
    rng = random.Random(seed)
    arr = tokens[:]
    rng.shuffle(arr)
    if arr == tokens:
        arr = tokens[::-1]
    if arr == tokens:
        arr = tokens[1:] + tokens[:1]
    parts = []
    for i, tok in enumerate(arr):
        if i:
            parts.append('<span class="pz-sep">+</span>')
        parts.append(f'<span class="pz-frag">{esc(tok)}</span>')
    return "".join(parts)


def make_puzzle(w, day: int, plan_seed: str, counts: dict, idx: int) -> dict:
    allowed = allowed_puzzles(w)
    explicit = w.get("puzzle")
    if explicit:
        typ = explicit
    else:
        desired = PUZZLE_CYCLE[(idx + day) % len(PUZZLE_CYCLE)]
        if desired in allowed and counts[desired] <= min(counts[a] for a in allowed):
            typ = desired
        else:
            typ = min(allowed, key=lambda a: (counts[a], allowed.index(a)))
    counts[typ] = counts.get(typ, 0) + 1
    seed = _puzzle_seed(plan_seed, day, w["en"])
    if typ == "first_letter":
        markup = first_letter_puzzle(w["en"])
    elif typ == "missing":
        markup = missing_puzzle(w["en"], seed)
    elif typ == "scramble":
        markup = scramble_puzzle(w["en"], seed)
        if markup is None:
            typ = "missing"
            markup = missing_puzzle(w["en"], seed)
    else:
        markup = fragments_puzzle(w["en"], seed)
    type_name, hint = PUZZLE_META[typ]
    if typ == "first_letter":
        hint = "把每个词补完整" if len(w["en"].split()) > 1 else "把单词补完整"
    return {"type": typ, "type_name": type_name, "hint": hint, "html": markup}


def spell_body(words, band: str, day: int, plan_seed: str) -> str:
    label = ",".join(w["en"] for w in words)
    ordered = seeded_shuffle(words, f"{plan_seed}:{day}:spell-order:{label}")
    counts = {k: 0 for k in PUZZLE_META}
    items = []
    for i, w in enumerate(ordered):
        pz = make_puzzle(w, day, plan_seed, counts, i)
        items.append(f'''
      <div class="spell-item" style="{word_style(w)}">
        <div class="sp-head">
          <span class="ri-no">{i + 1:02d}</span>
          <span class="si-cn">{esc(w["cn"])}</span>
          <span class="si-type">{esc(pz["type_name"])}</span>
        </div>
        <div class="si-puzzle">{pz["html"]}</div>
        <div class="si-answer"><span>完整答案</span><span class="line"></span></div>
      </div>''')
    return f'<div class="spell-grid">{"".join(items)}</div>'


def error_box_html() -> str:
    cards = []
    for _ in range(4):
        cards.append('''
      <div class="error-card">
        <div class="error-row"><span class="er-label">错词</span><span class="line"></span><span class="er-read">读3遍<i></i><i></i><i></i></span></div>
        <div class="error-row"><span class="er-label">订正 1</span><span class="line"></span></div>
        <div class="error-row"><span class="er-label">订正 2</span><span class="line"></span></div>
        <div class="error-row"><span class="er-label">重默</span><span class="line"></span></div>
      </div>''')
    return f'''
    <div class="error-box">
      <div class="error-head">
        <span class="error-title">{ico("i-bolt")}错词急救站</span>
        <span class="error-hint">写错的词：读 3 遍 → 订正 2 遍 → 再默写 1 遍；超过 4 个错词写到背面继续。</span>
      </div>
      <div class="error-grid">{"".join(cards)}</div>
    </div>'''


def victory_body(plan: dict) -> str:
    N = plan["days"]
    M = len(plan["words"])
    opts = plan["options"]
    error_html = error_box_html()
    if not opts["certificate"]:
        return f'''
    <div class="victory-main">
      {error_html}
      <div class="finish-card"><b>完成 {N} 天 · {M} 个单词的挑战！</b><span>记得在答案页核对默写与听写成绩，并请家长签字。</span></div>
    </div>'''
    score_html = f'<div class="score-box"><span>看中文默写</span><span class="line"></span><span>/ {M}</span></div>'
    if opts["dictation"]:
        score_html += f'<div class="score-box"><span>家长听写</span><span class="line"></span><span>/ {M}</span></div>'
    return f'''
    <div class="victory-main">
      {error_html}
      <div class="certificate">
        <div class="cert-content">
          <div class="cert-kicker">VOCABULARY CHALLENGE · CERTIFICATE</div>
          <h2>默写通关证书</h2>
          <div class="cert-text">兹证明 <span class="cert-line"></span> 同学，在 <b>{N}</b> 天里完成 <b>{M}</b> 个单词/词组的挑战，坚持学习、认真订正，特发此证。</div>
          <div class="cert-scores">{score_html}</div>
          <div class="cert-pills">
            <span class="cert-pill">共 {N} 天</span>
            <span class="cert-pill">{M} 个单词</span>
            <span class="cert-pill">每日默写</span>
            <span class="cert-pill">错词订正</span>
          </div>
          <div class="cert-bottom">
            <div class="cert-motto">每一次主动回忆，都在把单词记得更牢！</div>
            <div class="cert-sign">家长 / 老师签字 <span class="sign-line"></span><br>颁发日期 <span class="sign-line"></span></div>
          </div>
        </div>
        <div class="seal"><span>单词挑战</span><b>{N}</b><small>DAYS DONE</small></div>
      </div>
    </div>'''


# ---------------------------------------------------------------- scheduling
def activity_meta(meta: str, band: str):
    title = ACTIVITY_TITLES[meta][band]
    low = band in LOW_BANDS
    if meta == "learn":
        if band == "preschool":
            subs = ["看图标听读音", "读 3 遍", "描 1 遍 · 写 1 遍"]
            tip = "家长先读一遍，孩子指图跟读 3 遍，再描一描、写一写：眼看、口读、手写一起记。"
        elif band == "lower":
            subs = ["读准每个词", "读 3 遍", "描 1 遍 · 写 1 遍"]
            tip = "先听标准读音、拍手分音节，再读 3 遍、描 1 遍、写 1 遍：眼看、口读、手写一起记。"
        elif band == "upper":
            subs = ["读准读音和词义", "读 3 遍", "写 1 遍"]
            tip = "先读准，再记词义和搭配，最后独立写一遍；字母块能帮你看清拼写。"
        else:
            subs = ["读准读音和词性", "读 3 遍", "写 1 遍"]
            tip = "先读准，再记词性、搭配和词块，最后独立拼写一遍；注意易错字母和词尾变化。"
    elif meta == "recall_immediate":
        subs = ["合上学习页", "看中文和首字母", "写完再核对"]
        tip = "这是第一次主动回忆：想不起来就先空着，全部做完后再翻看学习页核对。"
    elif meta == "recall_daily":
        subs = ["先默写，再练习", "看中文写英文", "独立完成，不翻前页"]
        tip = "默写是今天的第一件事；不会的先跳过，全部做完再请家长对照答案页批改。"
    elif meta == "recall_final":
        subs = ["闭卷独立完成", "看中文写全部单词", "完成后请家长批改"]
        tip = "通关默写不看前面几页；先写完，再统计正确数量，错词交给下一关的急救站。"
    elif meta == "match":
        subs = ["读一遍单词银行", "选词配对到中文", "把完整单词写下来"]
        if band == "secondary":
            tip = "先读单词银行，再根据中文意思和词性找词，最后把完整拼写写到横线上。"
        else:
            tip = "先读单词银行，再根据中文意思找词，最后按拼写完整写到横线上。"
    elif meta == "context":
        subs = ["读完整句子", "根据语境和中文提示", "写出空格里的单词"]
        if low:
            tip = "先读完整句子，再想空格里缺哪个词；写完把整句读一遍检查。"
        elif band == "upper":
            tip = "先读整句理解语境，再根据中文提示写出正确形式，注意拼写。"
        else:
            tip = "先读整句理解语境，再根据中文提示写出正确词形，注意时态、词形变化与搭配。"
    elif meta == "spell":
        subs = ["看中文和拼写线索", "按字母块/顺序拼出", "写出完整单词"]
        if band == "preschool":
            tip = "先看图说词，再按线索拼一拼；可以边读字母边写，不确定时大声拼读检查。"
        elif band == "lower":
            tip = "先想读音，再按字母块和线索拼写；不确定时大声拼读检查。"
        elif band == "upper":
            tip = "先想读音，再按线索拼写；不确定时大声拼读检查。"
        else:
            tip = "先想读音和词族，再按线索拼写；注意词根、词缀和易错字母。"
    elif meta in ("dictation_listen", "dictation_final"):
        subs = ["请家长读英文", "孩子独立写出单词", "写完对照答案页批改"]
        tip = "家长按答案页的听写词序朗读：每个词读 2 遍，不报拼写、不提示中文。"
    else:  # victory
        subs = ["错词急救", "通关证书"]
        tip = "先订正错词，再填写通关证书；错误是记忆开始变牢的信号！"
    return title, subs, tip


def middle_themes(k: int, has_sentences: bool, want_dictation: bool) -> list:
    if k <= 0:
        return []
    if k == 1:
        return ["spell"]
    if k == 2:
        return ["context" if has_sentences else "match", "spell"]
    if k == 3:
        base = ["match", "context" if has_sentences else "spell", "spell"]
        if not has_sentences and want_dictation:
            base[2] = "listen"
        return base
    base = ["match", "context", "spell", "listen"]
    out = []
    for i in range(k):
        theme = base[i % len(base)]
        if theme == "context" and not has_sentences:
            theme = "spell" if (not out or out[-1] != "spell") else "match"
        if theme == "listen" and not want_dictation:
            theme = "spell" if (not out or out[-1] != "spell") else "match"
        out.append(theme)
    return out


def make_seed(plan: dict) -> str:
    key = "|".join([plan["stage"], str(plan["days"]), ",".join(w["en"].lower() for w in plan["words"])])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def add_day_spec(specs, day: int, meta: str, body: str):
    specs.append({"group": "day", "day": day, "meta": meta, "body": body})


def build_specs(plan: dict):
    """Return (specs, day_summary). Specs are ordered: day sheets, then admin pages.

    Each day is composed of compact A4 sheets. Up to SHEET_CAP[band] words fit on one sheet
    (learning + recall, daily recall + practice, or final test + dictation + victory); larger
    lists are split into balanced sheets while keeping continuous numbering and answer order.
    """
    words = plan["words"]
    M = len(words)
    N = plan["days"]
    band = plan["band"]
    cfg = BANDS[band]
    opts = plan["options"]
    seed = make_seed(plan)
    cap = SHEET_CAP[band]
    specs = []
    answer_blocks = []
    daily_meta = defaultdict(list)

    def note_meta(day, meta):
        if meta not in daily_meta[day]:
            daily_meta[day].append(meta)

    def sec(meta, body, count=None, weight=1.0, note=None):
        if note is None:
            note = f"{count} 词" if count is not None else ""
        return {"meta": meta, "body": body, "note": note, "weight": weight}

    def add_sheet(day, sections):
        for s in sections:
            note_meta(day, s["meta"])
        specs.append({"group": "day", "day": day, "meta": sections[0]["meta"], "sections": sections})

    def add_answer(day, kind, label, ordered):
        answer_blocks.append({"day": day, "kind": kind, "label": label, "order": [w["en"] for w in ordered]})

    # ---- Day 1: compact learning cards + immediate recall on the same sheet(s)
    learn_slices = balanced_chunks(words, cap)
    ordered_imm = seeded_shuffle(words, f"{seed}:1:recall_immediate")
    imm_slices = balanced_chunks(ordered_imm, cap)
    add_answer(1, "recall", "Day 1 · 学完小测", ordered_imm)
    start = 1
    for i, ls in enumerate(learn_slices):
        rs = imm_slices[i]
        add_sheet(1, [
            sec("learn", learn_body(ls, band, opts["tracing"]), len(ls), weight=1.3),
            sec("recall_immediate", recall_body(rs, start, True), len(rs), weight=1.0),
        ])
        start += len(rs)

    def add_final_sheets(day):
        """通关默写 + 通关听写（若开启）+ 通关时刻；单词多时均衡拆成多张日页，通关时刻放在最后一张。"""
        ordered_r = seeded_shuffle(words, f"{seed}:{day}:recall_final")
        r_slices = balanced_chunks(ordered_r, cap)
        add_answer(day, "recall", f"Day {day} · 通关默写", ordered_r)
        d_slices = None
        if opts["dictation"]:
            ordered_d = seeded_shuffle(words, f"{seed}:{day}:dictation_final")
            d_slices = balanced_chunks(ordered_d, cap)
            add_answer(day, "dictation", f"Day {day} · 通关听写", ordered_d)
        victory = victory_body(plan)
        victory_note = "错词 + 证书" if opts["certificate"] else "错词订正"
        rstart, dstart = 1, 1
        p = len(r_slices)
        for i, rs in enumerate(r_slices):
            sections = [sec("recall_final", recall_body(rs, rstart, False), len(rs))]
            rstart += len(rs)
            if d_slices is not None:
                ds = d_slices[i]
                sections.append(sec("dictation_final", dictation_body(ds, dstart), len(ds)))
                dstart += len(ds)
            if i == p - 1:
                sections.append(sec("victory", victory, weight=1.3 if d_slices is not None else 1.0, note=victory_note))
            add_sheet(day, sections)

    if N == 1:
        add_final_sheets(1)
    else:
        K = N - 2
        themes = middle_themes(K, plan["has_sentences"], opts["dictation"])
        for offset, day in enumerate(range(2, N)):
            theme = themes[offset]
            hint = (band == "preschool") or (band == "lower" and day == 2)
            ordered_r = seeded_shuffle(words, f"{seed}:{day}:recall_daily")
            r_slices = balanced_chunks(ordered_r, cap)
            add_answer(day, "recall", f"Day {day} · 每日默写", ordered_r)
            if theme == "listen":
                ordered_d = seeded_shuffle(words, f"{seed}:{day}:dictation_listen")
                theme_slices = balanced_chunks(ordered_d, cap)
                add_answer(day, "dictation", f"Day {day} · 家长听写", ordered_d)
            else:
                theme_slices = r_slices
            rstart, dstart = 1, 1
            for i, rs in enumerate(r_slices):
                ts = theme_slices[i]
                sections = [sec("recall_daily", recall_body(rs, rstart, hint), len(rs))]
                rstart += len(rs)
                if theme == "match":
                    label = f"{seed}:{day}:match:{i}:{','.join(w['en'] for w in ts)}"
                    sections.append(sec("match", match_body(ts, band, label), len(ts)))
                elif theme == "context":
                    sections.append(sec("context", context_body(ts, band, seed, day, cfg["bank_context"]), len(ts)))
                elif theme == "spell":
                    sections.append(sec("spell", spell_body(ts, band, day, seed), len(ts)))
                elif theme == "listen":
                    sections.append(sec("dictation_listen", dictation_body(ts, dstart), len(ts)))
                    dstart += len(ts)
                add_sheet(day, sections)
        add_final_sheets(N)

    # ---- Parent / admin pages
    day_summary = []
    for day in range(1, N + 1):
        metas = daily_meta[day]
        day_summary.append({
            "day": day,
            "items": [META_OVERVIEW[m] for m in metas],
            "pages": sum(1 for s in specs if s["group"] == "day" and s["day"] == day),
        })

    admin_body = guide_body(plan, day_summary)
    specs.append({
        "group": "admin", "kind": "guide", "footer_title": "使用指南",
        "title": "家长使用指南", "subtitle": "每天怎么用 · 批改与错词订正 · 听写说明 · 这本册子的记忆设计",
        "body": admin_body,
    })

    table_pages = word_table_pages(plan)
    for body in table_pages:
        specs.append({
            "group": "admin", "kind": "words", "footer_title": "单词总表",
            "title": "单词总表（参考答案）", "subtitle": "批改默写时对照此表；字母块和例句帮助孩子记拼写、记用法。",
            "body": body,
        })

    answer_page_bodies = answer_pages(plan, answer_blocks)
    for body in answer_page_bodies:
        specs.append({
            "group": "admin", "kind": "answers", "footer_title": "答案与听写词序",
            "title": "答案序号与听写词序",
            "subtitle": "默写页按题号核对；听写页请按下列序号顺序朗读英文（每个词读 2 遍）。",
            "body": body,
        })

    return specs, day_summary


# ---------------------------------------------------------------- admin page bodies
def guide_body(plan: dict, day_summary: list) -> str:
    N = plan["days"]
    M = len(plan["words"])
    opts = plan["options"]
    day1_items = "、".join(day_summary[0]["items"])
    final_items = "、".join(day_summary[-1]["items"])

    has_dict = opts["dictation"]
    has_cert = opts["certificate"]
    if has_dict:
        dictation_card = '''
        <div class="guide-card">
          <h3>③ 家长听写怎么读</h3>
          <ul>
            <li>在答案页找到对应 Day 的“听写”词序，按序号从上到下朗读英文。</li>
            <li>每个词用正常语速读 2 遍：先只读英文，不报拼写、不提示中文。</li>
            <li>孩子写完按序号批改；读错或没听清可在订正后放慢速度再读一次。</li>
          </ul>
        </div>'''
    else:
        dictation_card = '''
        <div class="guide-card">
          <h3>③ 关于家长听写</h3>
          <ul>
            <li>本册未包含“家长听写”页（生成时关闭了听写）。</li>
            <li>每天按顺序完成默写和练习页，对照答案页批改即可。</li>
            <li>如果需要听写环节，可以在生成时开启听写，重新打印带听写页的版本。</li>
          </ul>
        </div>'''

    final_steps = "通关默写" + (" + 家长听写" if has_dict else "") + " + 错词急救"
    if N == 1:
        step1 = (
            "本册为 1 天冲刺：先按顺序完成学习卡片，再遮住上面做“学完小测”；"
            "然后独立完成“通关默写”" + ("和“通关听写”" if has_dict else "") + "。"
        )
        step2 = "完成后请家长对照答案页批改；默写和听写都只看孩子独立写出的结果。"
        step3 = (
            "写错的词按下方“读 3 遍 → 订正 2 遍 → 再默写 1 遍”处理，并在错词急救站完成订正"
            + ("，再填写通关证书。" if has_cert else "。")
        )
        design_list = f'''
          <li>共 <b>1</b> 天、{M} 个单词/词组：先学后测，再闭卷通关，一次完成“记 → 测 → 订正”闭环。</li>
          <li>学习卡片用字母块和读音帮助看清拼写；学完立即小测，能及时暴露没记住的词。</li>
          <li>{esc(BAND_HOME_ADVICE[plan["band"]])}</li>
          <li>完成小测后闭卷{final_steps}，错词写进急救站，比单纯多抄几遍记得更牢。</li>'''
    else:
        practice = "配对、语境、拼写或听写" if has_dict else "配对、语境或拼写"
        step1 = "每天按页码顺序做。第 1 天先完成第 1 部分“学习卡片”，再遮住上面做第 2 部分“学完小测”；第 2 天起先独立完成当天页面的“每日默写”（不翻看前面几页），再完成后面的练习。"
        step2 = f"完成默写后，再完成同一页（或后续页）的练习部分：{practice}，最后请家长批改。"
        final_line = "通关默写" + ("、通关听写" if has_dict else "") + "，再填写错词急救站" + ("和证书。" if has_cert else "。")
        step3 = f"写错的词当天订正；最后一天完成{final_line}"
        design_list = f'''
          <li>共 <b>{N}</b> 天、{M} 个单词/词组：每天至少一次“看中文写英文”的主动回忆，多天间隔复习。</li>
          <li>第 1 天先学后测；中间每天“先默写、再练习”，用配对、语境和拼写线索加固拼写。</li>
          <li>{esc(BAND_HOME_ADVICE[plan["band"]])}</li>
          <li>最后一天闭卷{final_steps}，从有提示逐步走向独立默写。</li>'''

    notes_html = ""
    if plan["notes"]:
        notes_html = f'<div class="guide-note"><b>特别说明：</b>{esc(plan["notes"]).replace(chr(10), "<br>")}</div>'

    chips = []
    if N <= 10:
        for s in day_summary:
            chips.append(f'<span class="outline-chip"><b>Day {s["day"]}</b>{esc(" · ".join(s["items"]))}</span>')
    else:
        mid_themes = []
        for s in day_summary[1:-1]:
            for item in s["items"]:
                if item not in ("每日默写", "错词急救+证书"):
                    mid_themes.append(item)
                    break
        mid_unique = " / ".join(dict.fromkeys(mid_themes))
        chips.append(f'<span class="outline-chip"><b>Day 1</b>{esc(day1_items)}</span>')
        chips.append(f'<span class="outline-chip"><b>Day 2–{N - 1}</b>每日默写 + 练习轮换（{esc(mid_unique)}）</span>')
        chips.append(f'<span class="outline-chip"><b>Day {N}</b>{esc(final_items)}</span>')

    return f'''
    <div class="guide-grid">
      <div class="guide-card">
        <h3>① 每天怎么用</h3>
        <ol>
          <li>{esc(step1)}</li>
          <li>{esc(step2)}</li>
          <li>{esc(step3)}</li>
        </ol>
      </div>
      <div class="guide-card">
        <h3>② 批改与错词订正</h3>
        <ul>
          <li>默写页每题旁有小方框，家长对照答案页的《单词总表》或对应题号打勾 / 打叉。</li>
          <li>写错的词按“读 3 遍 → 订正 2 遍 → 再默写 1 遍”处理；只统计孩子独立完成的成绩。</li>
          <li>翻看后写对、或经提示才想起来的词，第二天请优先复习。</li>
        </ul>
      </div>
      {dictation_card}
      <div class="guide-card">
        <h3>④ 为什么这样安排</h3>
        <ul>{design_list}
        </ul>
      </div>
    </div>
    <div class="guide-outline"><b>本册安排</b><div class="outline-chips">{"".join(chips)}</div></div>
    {notes_html}
    <div class="print-note">打印建议：A4 · 100% 实际大小 · 单面。每天通常 1 页（词多或一天冲刺时自动分多页），按页码顺序完成；注意力下降时可以拆成几段，但默写部分尽量一次独立完成。答案页请在批改时使用，建议单独收好或最后再给孩子。</div>'''


def format_example_sentence(w) -> str:
    if not w["sentence"]:
        return '<span class="muted">—</span>'
    out = []
    for part in re.split(r"(\{[^{}]*\})", w["sentence"]):
        if part.startswith("{") and part.endswith("}"):
            out.append(f'<b class="sen-word">{esc(w["en"])}</b>')
        elif part:
            out.append(esc(part))
    return "".join(out)


def word_table_pages(plan: dict) -> list:
    words = plan["words"]
    bodies = []
    for sl in balanced_chunks(words, 14):
        rows = []
        for w in sl:
            chunks_html = f'<span class="tbl-chunks">{esc(w["chunks"])}</span>' if w["chunks"] else ""
            rows.append(f'''
          <tr>
            <td class="tbl-no">{w["_idx"] + 1:02d}</td>
            <td><span class="tbl-en">{esc(w["en"])}</span>{chunks_html}</td>
            <td class="tbl-cn">{esc(w["cn"])}</td>
            <td><span class="tbl-cue">{esc(w["cue"])}</span><span class="tbl-sen">{format_example_sentence(w)}</span></td>
          </tr>''')
        bodies.append(f'''
    <div class="table-wrap">
      <table class="data-table">
        <thead><tr>
          <th style="width:10mm">#</th>
          <th style="width:40mm">单词 / 字母块</th>
          <th style="width:30mm">中文</th>
          <th>记法提示与例句</th>
        </tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
    </div>''')
    return bodies


def answer_block_height(block: dict) -> float:
    order = block["order"]
    rows = 0
    for i in range(0, len(order), 2):
        u1 = text_units(order[i])
        l1 = max(1, math.ceil(u1 / 20))
        l2 = max(1, math.ceil(text_units(order[i + 1]) / 20)) if i + 1 < len(order) else 1
        rows += max(l1, l2)
    return 8.5 + rows * 4.8


def answer_pages(plan: dict, blocks: list) -> list:
    if not blocks:
        return []
    cap = 224.0  # mm per column
    columns = []
    col, used = [], 0.0
    for b in blocks:
        h = answer_block_height(b)
        if col and used + h > cap:
            columns.append(col)
            col, used = [], 0.0
        col.append(b)
        used += h
    if col:
        columns.append(col)

    pages = []
    for i in range(0, len(columns), 2):
        group = columns[i:i + 2]
        col_html = []
        for col_blocks in group:
            blocks_html = []
            for b in col_blocks:
                items = "".join(
                    f'<span class="ans-item"><b>{idx + 1:02d}</b>{esc(en)}</span>'
                    for idx, en in enumerate(b["order"])
                )
                blocks_html.append(
                    f'<div class="answer-block"><h4><span>{esc(b["label"])}</span>'
                    f'<span class="ab-meta">{len(b["order"])} 词</span></h4>'
                    f'<div class="answer-items">{items}</div></div>'
                )
            col_html.append(f'<div class="answer-col">{"".join(blocks_html)}</div>')
        pages.append(f'<div class="answer-grid">{"".join(col_html)}</div>')
    return pages


# ---------------------------------------------------------------- page rendering
def theme_style(day: int) -> str:
    t = THEMES[(day - 1) % len(THEMES)]
    return (
        f'--accent:{t["accent"]};--soft:{t["soft"]};--soft2:{t["soft2"]};--dark:{t["dark"]};'
        f'--shadow:{t["shadow"]};--on:{t["on"]};--line:{t["line"]};'
    )


def topbar_brand() -> str:
    return f'''
      <div class="brand">
        <div class="logo">{ico("i-bolt", "logo-ico")}</div>
        <div>
          <div class="brand-en">VOCABULARY CHALLENGE</div>
          <div class="brand-cn">单词挑战</div>
        </div>
      </div>'''


def sheet_header(spec: dict, band: str):
    metas = []
    for s in spec["sections"]:
        if s["meta"] not in metas:
            metas.append(s["meta"])
    if len(metas) == 1:
        return activity_meta(metas[0], band)
    if "learn" in metas and "recall_immediate" in metas:
        title = f"{ACTIVITY_TITLES['learn'][band]} + {ACTIVITY_TITLES['recall_immediate'][band]}"
    elif "victory" in metas and "recall_final" in metas:
        title = "通关检测 + 通关时刻"
    elif "recall_daily" in metas:
        theme_meta = next((m for m in metas if m != "recall_daily"), metas[0])
        title = f"{ACTIVITY_TITLES['recall_daily'][band]} + {ACTIVITY_TITLES[theme_meta][band]}"
    else:
        title = " + ".join(ACTIVITY_TITLES[m][band] for m in metas[:2])
    _, subs, tip = activity_meta(metas[0], band)
    return title, subs, tip


def section_html(sec: dict, band: str, idx: int) -> str:
    t, subs, _ = activity_meta(sec["meta"], band)
    subs_txt = " · ".join(subs)
    note = sec.get("note") or ""
    note_html = f'<span class="sec-note">{esc(note)}</span>' if note else ""
    weight = sec.get("weight", 1.0)
    return f'''
      <section class="day-section sec-{esc_attr(sec["meta"])}" style="--w:{weight}">
        <div class="sec-head">
          <span class="sec-no">{idx}</span>
          <span class="sec-title">{esc(t)}</span>
          <span class="sec-subs">{esc(subs_txt)}</span>
          {note_html}
        </div>
        <div class="sec-body">{sec["body"]}</div>
      </section>'''


def render_day_page(spec: dict, plan: dict, page_no: int, page_total: int) -> str:
    day = spec["day"]
    N = plan["days"]
    band = plan["band"]
    meta = spec["meta"]
    sections = spec.get("sections")
    if sections:
        title, subs, tip = sheet_header(spec, band)
        body_html = '<div class="sheet">' + "".join(section_html(s, band, i + 1) for i, s in enumerate(sections)) + "</div>"
        page_cls = "page sheet"
    else:
        title, subs, tip = activity_meta(meta, band)
        body_html = spec["body"]
        page_cls = "page"
    sub_html = '<span class="sep"></span>'.join(f"<span>{esc(x)}</span>" for x in subs)
    tip_label = "能量仔说" if band in LOW_BANDS else "今日提示"
    mascot = ico("mascot", "mascot") if band in LOW_BANDS else ""
    pct = max(4.0, min(100.0, day / N * 100.0))
    return f'''
  <section class="{page_cls} band-{band} act-{meta}" style="{theme_style(day)}">
    <div class="topbar">
      {topbar_brand()}
      <div class="day-progress">
        <span class="day-label">DAY {day} / {N}</span>
        <span class="progress-track"><span class="progress-fill" style="width:{pct:.1f}%"></span></span>
      </div>
      <div class="meta">姓名<span class="fill w-name"></span>日期<span class="fill w-date"></span></div>
    </div>
    <div class="hero">
      <div class="day-stamp"><span class="d">DAY</span><span class="n">{day}</span></div>
      <div class="hero-text">
        <h1>{esc(title)}<span class="stage-tag">{esc(plan["stage"])}</span></h1>
        <div class="subtitle">{sub_html}</div>
      </div>
      <div class="tip">
        {mascot}
        <div class="tip-text"><b>{tip_label}</b>{esc(tip)}</div>
      </div>
    </div>
    <div class="main">{body_html}</div>
    <div class="page-footer">
      <div class="pf-title"><b>今日打卡</b><span>Day {day} / {N} · 本日第 {page_no} / {page_total} 页</span></div>
      <div class="pf-checks">
        <span><i></i>学习 / 复习</span><span><i></i>默写自测</span><span><i></i>错词订正</span>
      </div>
      <div class="pf-sign">家长签字<span class="sig"></span></div>
    </div>
  </section>'''


def render_admin_page(spec: dict, plan: dict, page_no: int, page_total: int) -> str:
    band = plan["band"]
    return f'''
  <section class="page admin band-{band} admin-{spec["kind"]}">
    <div class="topbar">
      {topbar_brand()}
      <div class="admin-tag">家长专用 · 答案页</div>
      <div class="meta admin-meta">请于批改时使用</div>
    </div>
    <div class="admin-hero">
      <div class="ah-icon">{ico("i-bolt")}</div>
      <div>
        <h1>{esc(spec["title"])}</h1>
        <p>{esc(spec["subtitle"])}</p>
      </div>
    </div>
    <div class="main">{spec["body"]}</div>
    <div class="page-footer admin-footer">
      <div class="pf-title"><b>{esc(spec["footer_title"])}</b><span>家长参考答案 · 第 {page_no} / {page_total} 页</span></div>
      <div class="pf-checks admin-check">答案页建议单独收好，孩子完成后供家长批改核对。</div>
    </div>
  </section>'''


def build_html(plan: dict, specs: list, day_summary: list) -> str:
    css = (ASSETS / "theme.css").read_text(encoding="utf-8")
    symbols = (ASSETS / "icons.svg").read_text(encoding="utf-8")

    day_totals = {s["day"]: s["pages"] for s in day_summary}
    admin_total = sum(1 for s in specs if s["group"] == "admin")

    pages_html = []
    day_seen = defaultdict(int)
    admin_seen = 0
    for spec in specs:
        if spec["group"] == "day":
            day_seen[spec["day"]] += 1
            pages_html.append(render_day_page(spec, plan, day_seen[spec["day"]], day_totals[spec["day"]]))
        else:
            admin_seen += 1
            pages_html.append(render_admin_page(spec, plan, admin_seen, admin_total))

    title = f"单词挑战 · {plan['days']}天默写训练（{plan['stage']}）"
    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<style>{css}</style>
</head>
<body>
{symbols}
{"".join(pages_html)}
</body>
</html>'''


# ---------------------------------------------------------------- pdf export
def find_browser() -> str:
    env = os.environ.get("CHROME_PATH") or os.environ.get("BROWSER_PATH")
    candidates = []
    if env:
        candidates.append(env)
    if os.name == "nt":
        candidates += [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
        ]
    elif sys.platform == "darwin":
        candidates += [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
    else:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "msedge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise RuntimeError(
        "找不到 Chrome / Edge / Chromium。请安装浏览器，或设置环境变量 CHROME_PATH 指向浏览器可执行文件。"
    )


def verify_pdf(pdf_path: Path, expected_pages: int) -> int:
    data = pdf_path.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page(?!s)", data))
    boxes = re.findall(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", data)
    if pages != expected_pages:
        raise RuntimeError(f"PDF 校验失败：应有 {expected_pages} 页，实际解析到 {pages} 页（{pdf_path}）")
    if boxes:
        w_pt, h_pt = float(boxes[0][2]), float(boxes[0][3])
        w_mm, h_mm = w_pt * 25.4 / 72, h_pt * 25.4 / 72
        if not (207 <= w_mm <= 213 and 294 <= h_mm <= 300):
            raise RuntimeError(f"PDF 校验失败：页面不是 A4（{w_mm:.1f} × {h_mm:.1f} mm）")
    return pages


def export_pdf(html_path: Path, pdf_path: Path, expected_pages: int) -> int:
    browser = find_browser()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists():
        pdf_path.unlink()
    profile_dir = tempfile.mkdtemp(prefix="vocabulary-challenge-chrome-")
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--hide-scrollbars",
        "--no-first-run",
        "--disable-extensions",
        "--no-pdf-header-footer",
        f"--user-data-dir={profile_dir}",
        f"--print-to-pdf={pdf_path.resolve()}",
        html_path.resolve().as_uri(),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    finally:
        shutil.rmtree(profile_dir, ignore_errors=True)
    if proc.returncode != 0 or not pdf_path.exists():
        detail = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise RuntimeError(f"浏览器打印 PDF 失败（exit={proc.returncode}）。{detail}")
    return verify_pdf(pdf_path, expected_pages)


# ---------------------------------------------------------------- cli
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render a printable vocabulary memorization & dictation workbook (A4 PDF) from plan.json")
    ap.add_argument("--plan", required=True, help="path to plan.json")
    ap.add_argument("--out", help="output PDF path (default: ./output/单词挑战_<stage>_<N>词_<D>天默写册.pdf)")
    ap.add_argument("--html", help="path for the intermediate HTML (default: next to PDF, same stem + .html)")
    ap.add_argument("--html-only", action="store_true", help="only build HTML; do not print PDF")
    ap.add_argument("--quiet", action="store_true", help="suppress warnings")
    args = ap.parse_args(argv)

    try:
        raw = load_plan(Path(args.plan))
        plan = normalize_plan(raw)
        specs, day_summary = build_specs(plan)
        html_text = build_html(plan, specs, day_summary)

        n = len(plan["words"])
        if args.out:
            out_pdf = Path(args.out).resolve()
        else:
            out_pdf = (Path.cwd() / "output" /
                       f"单词挑战_{safe_filename(plan['stage'])}_{n}词_{plan['days']}天默写册.pdf").resolve()
        html_path = Path(args.html).resolve() if args.html else out_pdf.with_suffix(".html")
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(html_text, encoding="utf-8")

        if not args.quiet:
            for w in plan["warnings"]:
                print(f"WARN: {w}", file=sys.stderr)

        print(f"HTML: {html_path}")
        print(f"STAGE: {plan['stage']} | BAND: {plan['band']} | DAYS: {plan['days']} | WORDS: {n}")
        for s in day_summary:
            print(f"DAY {s['day']}: {s['pages']} pages ({', '.join(s['items'])})")
        admin_pages = sum(1 for s in specs if s["group"] == "admin")
        print(f"ADMIN: {admin_pages} pages (guide / word table / answer keys)")
        if args.html_only:
            print(f"TOTAL PAGES: {len(specs)} (html-only)")
            print("Done (html-only).")
            return 0

        pages = export_pdf(html_path, out_pdf, len(specs))
        print(f"PDF: {out_pdf}")
        print(f"PAGES: {pages} (A4, 210 × 297 mm)")
        print(f"SIZE: {out_pdf.stat().st_size / 1024:.0f} KB")
        return 0
    except PlanError as exc:
        print(f"PLAN ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - user-facing CLI
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
