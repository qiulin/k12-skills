#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render a 5-page A4 "Word Energy" vocabulary workbook from a plan.json.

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
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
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
GROUP_COLORS = ["#D94C1C", "#2A63D8", "#5D3EE0", "#0B8579"]

THEMES = {
    1: dict(accent="#FF6B35", soft="#FFF1E8", soft2="#FFD9C6", dark="#C23F0F", shadow="#D94E1A", on="#FFFFFF", line="#FF6B35"),
    2: dict(accent="#0E9E8F", soft="#E4F7F4", soft2="#C1EBE4", dark="#076F64", shadow="#0A7F73", on="#FFFFFF", line="#0E9E8F"),
    3: dict(accent="#2E6BE0", soft="#EAF2FF", soft2="#CDDFFC", dark="#1C48AE", shadow="#2256C2", on="#FFFFFF", line="#2E6BE0"),
    4: dict(accent="#6C4CF1", soft="#F0ECFF", soft2="#D9CEFD", dark="#4A2CBE", shadow="#5435D2", on="#FFFFFF", line="#6C4CF1"),
    5: dict(accent="#FFC83D", soft="#FFF6DC", soft2="#FFE3A0", dark="#915E00", shadow="#D89A00", on="#17223B", line="#E7AE12"),
}

DAY_TITLES = {
    "lower": ["看图启动站", "分类归队站", "故事串联站", "密码破译站", "终极挑战站"],
    "upper": ["词义启动站", "语义归类站", "语境串联站", "拼写解码站", "综合通关站"],
}
CERT_PATH_LABELS = {
    "lower": ["看图启动", "归类归队", "故事串联", "密码破译", "终极挑战"],
    "upper": ["词义启动", "语义归类", "语境串联", "拼写解码", "综合通关"],
}
MEDAL_LABELS = {
    "lower": ["看图", "归类", "故事", "破译", "终极"],
    "upper": ["词义", "归类", "语境", "解码", "通关"],
}
PUZZLE_META = {
    "first_letter": ("首字母启动", "把单词补完整"),
    "missing": ("缺字母", "哪个字母被偷走了？"),
    "scramble": ("字母乱队", "把字母重新排队"),
    "fragments": ("单词碎片", "把碎片排成词组"),
}
PUZZLE_CYCLE = ["first_letter", "missing", "fragments", "scramble"]

PH_RE = re.compile(r"\{([^{}]+)\}")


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


def infer_band(stage: str) -> str:
    stage = stage.strip()
    lower_pat = r"(幼儿|学前|一年级|二年级|低年级|小学\s*[12]\s*年级|小学\s*[12]\b|grade\s*[12]\b)"
    if re.search(lower_pat, stage, flags=re.I):
        return "lower"
    return "upper"


def safe_filename(value: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "", value).strip(" .")
    return cleaned or "vocabulary"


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


def resolve_icon_spec(spec, word=None):
    """Return ('svg', id) | ('emoji', text) | ('mono', letter)."""
    if spec is None or str(spec).strip() == "":
        if word and word["en"].lower() in BUILTIN_ICONS:
            return ("svg", BUILTIN_ICONS[word["en"].lower()])
        return ("mono", first_letter(word["en"] if word else "?"))
    s = str(spec).strip()
    if s in ICON_IDS:
        return ("svg", s)
    if s.lower() in BUILTIN_ICONS:
        return ("svg", BUILTIN_ICONS[s.lower()])
    if s.startswith("i-"):
        raise PlanError(f"icon 使用了不存在的内置图标：{s}")
    if len(s) > 12:
        raise PlanError(f"icon 只能是内置图标 id、一个 emoji 或短标记，收到：{s!r}")
    return ("emoji", s)


def normalize_plan(raw: dict):
    warnings: list[str] = []

    stage = norm_space(raw.get("stage", ""))
    if not stage:
        raise PlanError('缺少 "stage"，例如 "二年级上" 或 "小学五年级上"')
    if len(stage) > 18:
        raise PlanError('"stage" 太长（最多 18 个字符），请写短一些，例如 "五年级上"')

    band = raw.get("band") or infer_band(stage)
    band = str(band).strip().lower()
    if band not in ("lower", "upper"):
        raise PlanError('"band" 只能是 "lower" 或 "upper"')

    words_raw = raw.get("words")
    if not isinstance(words_raw, list):
        raise PlanError('"words" 必须是数组')
    if not (5 <= len(words_raw) <= 12):
        raise PlanError(f"一个 5 天周期支持 5–12 个单词/词组，当前 {len(words_raw)} 个。超过 12 个请拆成两轮生成。")

    words = []
    lookup = {}
    for i, item in enumerate(words_raw, 1):
        if not isinstance(item, dict):
            raise PlanError(f"words[{i}] 必须是对象")
        en = norm_space(item.get("en", ""))
        cn = norm_space(item.get("cn", ""))
        cue = norm_space(item.get("cue", ""))
        if not en:
            raise PlanError(f'words[{i}] 缺少 "en"')
        if not cn:
            raise PlanError(f'单词 "{en}" 缺少 "cn"（中文意思）')
        if not cue:
            raise PlanError(f'单词 "{en}" 缺少 "cue"（动作/用法提示）')
        if len(en) > 36:
            raise PlanError(f'"{en}" 太长（最多 36 个字符），请缩短或拆成两个词条')
        if any(ch in en for ch in "{}<>"):
            raise PlanError(f'"{en}" 不能包含花括号或尖括号')
        if not re.search(r"[A-Za-z]", en):
            raise PlanError(f'"{en}" 必须包含英文字母')
        if en.lower() in lookup:
            raise PlanError(f'单词重复："{en}"')
        if text_units(en) > 28:
            warnings.append(f'"{en}" 较长，Day 1 / Day 3 可能需要检查排版')
        if text_units(cn) > 16:
            warnings.append(f'"{en}" 的中文意思 "{cn}" 偏长，建议控制在 8 个汉字以内')
        if text_units(cue) > (44 if band == "lower" else 54):
            warnings.append(f'"{en}" 的 cue 偏长，卡片中可能显示不全，建议再精简')

        story_cn = norm_space(item.get("story_cn", "")) or cn
        word = {
            "en": en,
            "cn": cn,
            "cue": cue,
            "story_cn": story_cn,
            "puzzle": item.get("puzzle"),
        }
        word["_icon"] = resolve_icon_spec(item.get("icon"), word)
        if len(words) < len(PALETTE):
            word["_color"], word["_soft"] = PALETTE[len(words)]
        else:
            word["_color"], word["_soft"] = PALETTE[len(words) % len(PALETTE)]
        words.append(word)
        lookup[en.lower()] = word

    # ---- groups
    groups_raw = raw.get("groups")
    if not isinstance(groups_raw, list) or not (2 <= len(groups_raw) <= 4):
        raise PlanError('"groups" 需要 2–4 个分类，每个分组包含 title、sub、words')
    groups = []
    seen_in_groups = set()
    for gi, g in enumerate(groups_raw, 1):
        if not isinstance(g, dict):
            raise PlanError(f"groups[{gi}] 必须是对象")
        title = norm_space(g.get("title", ""))
        sub = norm_space(g.get("sub", ""))
        if not title:
            raise PlanError(f"groups[{gi}] 缺少 title")
        if text_units(title) > 16:
            warnings.append(f'分类标题 "{title}" 偏长，建议不超过 8 个汉字')
        glist = g.get("words")
        if not isinstance(glist, list) or not glist:
            raise PlanError(f'分类 "{title}" 的 words 不能为空')
        resolved = []
        for ref in glist:
            key = norm_space(ref).lower()
            if key not in lookup:
                raise PlanError(f'分类 "{title}" 里的 "{ref}" 不在 words 列表中')
            if key in seen_in_groups:
                raise PlanError(f'"{ref}" 在分组里出现了多次')
            seen_in_groups.add(key)
            resolved.append(lookup[key])
        color = g.get("color") or GROUP_COLORS[(gi - 1) % len(GROUP_COLORS)]
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise PlanError(f'分类 "{title}" 的 color 必须是 #RRGGBB')
        groups.append({"title": title, "sub": sub, "words": resolved, "color": color})
    missing_groups = [w["en"] for w in words if w["en"].lower() not in seen_in_groups]
    if missing_groups:
        raise PlanError("以下单词还没有分到 groups 里：" + "、".join(missing_groups))

    # ---- story
    story_raw = raw.get("story")
    if isinstance(story_raw, dict):
        scenes_raw = story_raw.get("scenes")
    else:
        scenes_raw = story_raw
    if not isinstance(scenes_raw, list) or not (3 <= len(scenes_raw) <= 6):
        raise PlanError('"story" 需要 3–6 个场景（建议 5 个），每个场景 1–3 个空')

    usage = {w["en"]: 0 for w in words}
    scenes = []
    for si, sc in enumerate(scenes_raw, 1):
        if isinstance(sc, str):
            text, icons_raw = sc, None
        elif isinstance(sc, dict):
            text, icons_raw = sc.get("text", ""), sc.get("icons")
        else:
            raise PlanError(f"story 第 {si} 个场景必须是字符串或对象")
        if not isinstance(text, str) or not text.strip():
            raise PlanError(f"story 第 {si} 个场景缺少 text")
        tokens = [norm_space(t) for t in PH_RE.findall(text)]
        if not (1 <= len(tokens) <= 3):
            raise PlanError(f"story 第 {si} 个场景需要 1–3 个 {{单词}} 空位，当前 {len(tokens)} 个")
        leftover = PH_RE.sub("", text)
        if "{" in leftover or "}" in leftover:
            raise PlanError(f"story 第 {si} 个场景有不成对的花括号：{text[:40]}…")
        canonical = []
        for tok in tokens:
            key = tok.lower()
            if key not in lookup:
                raise PlanError(f'story 第 {si} 个场景的占位符 "{{{tok}}}" 不在 words 列表中')
            canonical.append(lookup[key]["en"])
            usage[lookup[key]["en"]] += 1
        if icons_raw is None:
            refs = []
            for en in canonical:
                if en not in refs:
                    refs.append(en)
            refs = refs[:2]
        else:
            if not isinstance(icons_raw, list) or len(icons_raw) > 2:
                raise PlanError(f"story 第 {si} 个场景的 icons 最多 2 个")
            refs = [norm_space(x) for x in icons_raw]
        icon_kinds = []
        for ref in refs:
            key = ref.lower()
            if key in lookup:
                icon_kinds.append(lookup[key]["_icon"])
            else:
                icon_kinds.append(resolve_icon_spec(ref))

        # build html: escape literals, inject blank units
        parts = []
        pos = 0
        for m in PH_RE.finditer(text):
            parts.append(esc(text[pos:m.start()]))
            w = lookup[norm_space(m.group(1)).lower()]
            width = max(30.0, min(42.0, 12.0 + 2.1 * len(w["en"])))
            parts.append(
                f'<span class="blank-unit"><span class="blank" style="width:{width:.1f}mm"></span>'
                f'<span class="hint">（{esc(w["story_cn"])}）</span></span>'
            )
            pos = m.end()
        parts.append(esc(text[pos:]))
        scene_html = "".join(parts)
        scenes.append({"html": scene_html, "icons": icon_kinds, "raw_len": len(text)})

    unused = [en for en, c in usage.items() if c == 0]
    if unused:
        raise PlanError("以下单词没有出现在 story 里（每天必须覆盖全部单词）：" + "、".join(unused))
    repeated = [en for en, c in usage.items() if c > 1]
    if repeated:
        warnings.append("story 里重复使用了：" + "、".join(repeated))
    max_scene_len = 240 if len(scenes) <= 5 else 170
    for si, sc in enumerate(scenes, 1):
        if sc["raw_len"] > max_scene_len:
            warnings.append(f"story 第 {si} 个场景较长（{sc['raw_len']} 字符），可能挤压排版，建议精简")

    # ---- test order
    all_en = [w["en"] for w in words]
    if raw.get("test_order") is not None:
        order_raw = raw.get("test_order")
        if not isinstance(order_raw, list) or len(order_raw) != len(words):
            raise PlanError("test_order 必须列出全部单词，且每个一次")
        test_order = []
        seen_order = set()
        for ref in order_raw:
            key = norm_space(ref).lower()
            if key not in lookup:
                raise PlanError(f'test_order 里的 "{ref}" 不在 words 列表中')
            if key in seen_order:
                raise PlanError(f'test_order 里 "{ref}" 出现了多次')
            seen_order.add(key)
            test_order.append(lookup[key])
    else:
        seed_src = stage + "|" + "|".join(all_en)
        rng = random.Random(int(hashlib.sha1(seed_src.encode("utf-8")).hexdigest()[:8], 16))
        order = [lookup[x.lower()] for x in all_en]
        rng.shuffle(order)
        if [x["en"] for x in order] == all_en and len(order) > 1:
            order = order[1:] + order[:1]
        test_order = order

    # ---- Day 2 bank order (shuffled)
    rng2 = random.Random(int(hashlib.sha1(("bank|" + stage + "|" + "|".join(all_en)).encode("utf-8")).hexdigest()[:8], 16))
    bank_order = [lookup[x.lower()] for x in all_en]
    rng2.shuffle(bank_order)
    if [x["en"] for x in bank_order] == all_en and len(bank_order) > 1:
        bank_order = bank_order[1:] + bank_order[:1]

    return {
        "stage": stage,
        "band": band,
        "words": words,
        "groups": groups,
        "scenes": scenes,
        "test_order": test_order,
        "bank_order": bank_order,
        "warnings": warnings,
    }


# ---------------------------------------------------------------- icons / small html
def ico(symbol: str, cls: str = "ico") -> str:
    return f'<svg class="{cls}" aria-hidden="true"><use href="#{symbol}"/></svg>'


def icon_markup(kind, svg_cls: str = "ico") -> str:
    if kind[0] == "svg":
        return ico(kind[1], svg_cls)
    if kind[0] == "emoji":
        return f'<span class="emoji-ico">{esc(kind[1])}</span>'
    return f'<span class="mono-ico">{esc(kind[1])}</span>'


def theme_style(day: int) -> str:
    t = THEMES[day]
    return (
        f'--accent:{t["accent"]};--soft:{t["soft"]};--soft2:{t["soft2"]};--dark:{t["dark"]};'
        f'--shadow:{t["shadow"]};--on:{t["on"]};--line:{t["line"]};'
    )


def header(day: int) -> str:
    steps = "".join(
        f'<span class="step {"done" if i < day else ("current" if i == day else "")}">{i}</span>'
        for i in range(1, 6)
    )
    return f'''
    <div class="topbar">
      <div class="brand">
        <div class="logo">{ico("i-bolt", "logo-ico")}</div>
        <div>
          <div class="brand-en">WORD ENERGY</div>
          <div class="brand-cn">单词能量站</div>
        </div>
      </div>
      <div class="steps">{steps}</div>
      <div class="meta">姓名<span class="fill w-name"></span>日期<span class="fill w-date"></span>第<span class="fill w-round"></span>轮</div>
    </div>'''


def hero(day: int, title: str, subtitle_items, tip: str, stage: str, band: str) -> str:
    sep = '<span class="sep"></span>'
    sub = sep.join(f"<span>{esc(x)}</span>" for x in subtitle_items)
    label = "能量仔说" if band == "lower" else "今日提示"
    mascot = ico("mascot", "mascot") if band == "lower" else ""
    return f'''
    <div class="hero">
      <div class="day-stamp"><span class="d">DAY</span><span class="n">{day}</span></div>
      <div class="hero-text">
        <h1>{esc(title)}<span class="stage-tag">{esc(stage)}</span></h1>
        <div class="subtitle">{sub}</div>
      </div>
      <div class="tip">
        {mascot}
        <div class="tip-text"><b>{label}</b>{esc(tip)}</div>
      </div>
    </div>'''


def footer(n: int, band: str) -> str:
    cells = "".join(
        f'<div class="cell"><span>{i}</span>{ico("i-bolt", "cell-bolt")}</div>'
        for i in range(1, n + 1)
    )
    title = "今日能量条" if band == "lower" else "今日进度"
    many = " cells-many" if n >= 11 else ""
    return f'''
    <div class="energy-footer{many}">
      <div class="ef-title"><b>{title}</b><span>完成 1 个词，涂亮 1 格</span></div>
      <div class="ef-cells">{cells}</div>
      <div class="ef-sign">家长签字<span class="sig"></span></div>
    </div>'''


def page(day: int, hero_html: str, main_html: str, plan: dict) -> str:
    n = len(plan["words"])
    density = "n-dense" if n >= 11 else ("n-sparse" if n <= 6 else "n-normal")
    return f'''
  <section class="page d{day} band-{plan["band"]} {density}" style="{theme_style(day)}">
    {header(day)}
    {hero_html}
    <div class="main">{main_html}</div>
    {footer(n, plan["band"])}
  </section>'''


def bank_chips(words_list: list) -> str:
    n = len(words_list)
    if n <= 8:
        per_row = (n + 1) // 2
    elif n <= 10:
        per_row = 5
    else:
        per_row = 4
    rows = []
    for start in range(0, n, per_row):
        row = "".join(
            f'<span class="chip-word" style="--wc:{w["_color"]}"><i></i>{esc(w["en"])}</span>'
            for w in words_list[start:start + per_row]
        )
        rows.append(f'<div class="chip-row">{row}</div>')
    return "".join(rows)


def bank_block(words_list: list, hint: str) -> str:
    return f'''
    <div class="bank">
      <div class="bank-head">
        <span class="bank-title">{ico("i-bolt", "bt-ico")}单词银行</span>
        <span class="bank-hint">{esc(hint)}</span>
      </div>
      <div class="bank-chips">{bank_chips(words_list)}</div>
    </div>'''


def bonus_card(day: int, band: str) -> str:
    if day == 1:
        kicker = "能量仔加油站" if band == "lower" else "记忆小提示"
        text = ("读完 3 遍再描红，手、口、眼一起动，记得更牢！"
                if band == "lower" else "先读准，再记用法，最后独立写一遍——三步记牢一个词。")
    elif day == 4:
        kicker = "能量补给站" if band == "lower" else "复盘小提示"
        text = ("全部开锁后，按顺序大声读一遍，边读边做动作！"
                if band == "lower" else "全部开锁后，按顺序大声读一遍，边读边想词义和用法。")
    else:
        kicker = "检查小口诀" if band == "lower" else "检查提示"
        text = ("看中文 → 想读音 → 写单词 → 拼读检查。"
                if band == "lower" else "看中文 → 想词形 → 写答案 → 查拼写和搭配。")
    return f'''
      <div class="bonus-card">
        <div class="wc-icon">{ico("i-bolt")}</div>
        <div class="wc-body">
          <div class="bonus-kicker">{kicker}</div>
          <div class="bonus-text">{text}</div>
        </div>
      </div>'''


# ---------------------------------------------------------------- day 1
def build_day1(plan: dict) -> str:
    band, n, stage = plan["band"], len(plan["words"]), plan["stage"]
    cards = []
    for w in plan["words"]:
        if band == "lower":
            practice = f'<div class="wc-trace"><span class="trace-tag">描 1 遍</span><span class="trace-word">{esc(w["en"])}</span></div>'
        else:
            practice = '<div class="wc-trace"><span class="trace-tag">写 1 遍</span><span class="trace-blank"></span></div>'
        cards.append(f'''
      <div class="word-card" style="--wc:{w["_color"]};--wsoft:{w["_soft"]}">
        <div class="wc-icon">{icon_markup(w["_icon"])}</div>
        <div class="wc-body">
          <div class="wc-top">
            <div class="wc-word">{esc(w["en"])}</div>
            <div class="read3"><span class="lbl">读 3 遍</span><span class="dots"><i></i><i></i><i></i></span></div>
          </div>
          <div class="wc-sub"><span class="wc-cn">{esc(w["cn"])}</span><span class="wc-act">{esc(w["cue"])}</span></div>
          {practice}
        </div>
      </div>''')
    if n % 2 == 1:
        cards.append(bonus_card(1, band))
    rows = (n + 1) // 2
    if band == "lower":
        sub = ["看图标猜意思", "做动作记单词", "读 3 遍", "描 1 遍"]
        tip = "先让眼睛、嘴巴和手一起动起来！每张卡片读完 3 遍，再把灰字描 1 遍。"
    else:
        sub = ["看词义和用法", "读 3 遍", "写 1 遍", "圈出难词"]
        tip = "先读准每个词，再记词义和用法。读完 3 遍后，在横线上独立写 1 遍。"
    h = hero(1, DAY_TITLES[band][0], sub, tip, stage, band)
    main = f'<div class="d1-grid" style="grid-template-rows:repeat({rows},1fr)">{"".join(cards)}</div>'
    return page(1, h, main, plan)


# ---------------------------------------------------------------- day 2
def build_day2(plan: dict) -> str:
    band, n, stage, words = plan["band"], len(plan["words"]), plan["stage"], plan["words"]
    bank = bank_block(plan["bank_order"], "先大声读一遍；每用掉一个词，就在词上画一条斜线。")

    def slot(w):
        first = next((ch for ch in w["en"] if ch.isalpha()), w["en"][:1])
        return f'''
        <div class="slot" style="--wc:{w["_color"]};--wsoft:{w["_soft"]}">
          <div class="slot-icon">{icon_markup(w["_icon"])}</div>
          <div class="slot-body">
            <div class="slot-cn">{esc(w["cn"])}</div>
            <div class="write-row"><span class="letter-box">{esc(first)}</span><span class="write-line"></span></div>
          </div>
        </div>'''

    def bin_html(g, style=""):
        slots = "".join(slot(w) for w in g["words"])
        return f'''
      <div class="bin"{style}>
        <div class="bin-head" style="--bin:{g["color"]}">
          <div class="bh-ico">{ico("i-bolt")}</div>
          <div class="bh-text"><b>{esc(g["title"])}</b><span>{esc(g["sub"])}</span></div>
          <div class="bh-count">{len(g["words"])} 个</div>
        </div>
        <div class="bin-body">{slots}</div>
      </div>'''

    groups = plan["groups"]
    if len(groups) == 2:
        bins_html = f'<div class="d2-bins bins-2">{"".join(bin_html(g) for g in groups)}</div>'
    elif len(groups) == 4:
        bins_html = f'<div class="d2-bins bins-4">{"".join(bin_html(g) for g in groups)}</div>'
    else:
        main_idx = max(range(3), key=lambda i: len(groups[i]["words"]))
        left = groups[main_idx]
        rest = [g for i, g in enumerate(groups) if i != main_idx]
        right = "".join(bin_html(g, f' style="flex:{len(g["words"])}"') for g in rest)
        bins_html = f'''
    <div class="d2-bins bins-3">
      {bin_html(left)}
      <div class="bin-col">{right}</div>
    </div>'''

    if band == "lower":
        quick_title, quick_sub = "30 秒闪电复述", "家长指，孩子读"
        steps = [
            f"遮住银行，按舱位顺序读 {n} 个词",
            "倒着从后往前再读一遍",
            "打乱顺序，指哪个读哪个",
        ]
    else:
        quick_title, quick_sub = "30 秒快速复述", "家长指，孩子读"
        steps = [
            f"遮住银行，按分类顺序读 {n} 个词",
            "倒着从后往前再读一遍",
            "打乱顺序，指哪个读哪个",
        ]
    step_html = "".join(
        f'<div class="q-step"><span class="cb"></span><em>{i}</em>{esc(s)}</div>'
        for i, s in enumerate(steps, 1)
    )
    quick = f'''
    <div class="d2-quick">
      <div class="q-title">
        <div class="qb">{ico("i-bolt")}</div>
        <div><b>{quick_title}</b><span>{quick_sub}</span></div>
      </div>
      <div class="q-steps">{step_html}</div>
    </div>'''

    sub = ["先读单词银行", "按意思送词归队", "首字母帮忙", "闪电复述" if band == "lower" else "快速复述"]
    if band == "lower":
        tip = f"{n} 个词混在一起啦！看图标和中文，把它们送回 {len(groups)} 个能量舱，每个舱位写 1 个词。"
    else:
        tip = f"{n} 个词混在一起啦！按词义或用法把它们送回 {len(groups)} 个分类舱，每个舱位写 1 个词。"
    h = hero(2, DAY_TITLES[band][1], sub, tip, stage, band)
    return page(2, h, bank + bins_html + quick, plan)


# ---------------------------------------------------------------- day 3
def build_day3(plan: dict) -> str:
    band, n, stage, words = plan["band"], len(plan["words"]), plan["stage"], plan["words"]
    bank_list = sorted(words, key=lambda w: w["en"].lower())
    chips = bank_chips(bank_list)
    bank = f'''
    <div class="bank">
      <div class="bank-head">
        <span class="bank-title">{ico("i-bolt", "bt-ico")}单词工具箱</span>
        <span class="bank-hint">按字母排队，不是故事顺序哦！用掉一个，划掉一个。</span>
      </div>
      <div class="bank-chips">{chips}</div>
    </div>'''

    rows = []
    for i, sc in enumerate(plan["scenes"], 1):
        pics = "".join(
            f'<span class="pic-chip">{icon_markup(kind, "pic-ico")}</span>'
            for kind in sc["icons"]
        )
        rows.append(f'''
      <div class="story-row">
        <div class="scene-pic"><span class="scene-no">{i}</span>{pics}</div>
        <div class="story-text">{sc["html"]}</div>
      </div>''')

    if band == "lower":
        rs_extra = f'<b>终极挑战：</b>合上讲，故事里夹进 {n} 个英文词！'
        steps = ["自己小声读一遍", "大声读给家长听", "遮住工具箱再读一遍"]
        sub = ["读情境故事", "从工具箱选词", f"{n} 词进故事", "朗读三连击"]
        tip = f"把 {n} 个词放进故事里，每空填一个词或词组，填完大声读一读。"
    else:
        rs_extra = "<b>进阶挑战：</b>合上讲，用 3 个词各说一句话！"
        steps = ["自己默读一遍", "大声读一遍", "遮住工具箱再读一遍"]
        sub = ["读情境短文", "从工具箱选词", f"{n} 词进语境", "朗读三连击"]
        tip = f"把 {n} 个词放回语境里，每空填一个词或词组，填完通读并检查拼写。"
    step_html = "".join(
        f'<div class="rs-item"><span class="cb"></span><em>{i}</em>{esc(s)}</div>'
        for i, s in enumerate(steps, 1)
    )
    read = f'''
    <div class="read-strip">
      <div class="rs-title"><b>朗读三连击</b><span>读一次，打一个勾</span></div>
      <div class="rs-items">{step_html}</div>
      <div class="rs-extra">{rs_extra}</div>
    </div>'''
    h = hero(3, DAY_TITLES[band][2], sub, tip, stage, band)
    return page(3, h, bank + f'<div class="story-list scenes-{len(plan["scenes"])}">{"".join(rows)}</div>' + read, plan)


# ---------------------------------------------------------------- day 4
def _gap() -> str:
    return '<span class="gap"></span>'


FUNCTION_WORDS = {"a", "an", "the", "or", "and", "of", "to", "in", "on", "at", "for", "with"}


def _first_letter_puzzle(en: str):
    tokens = en.split()
    parts = []
    est = 0
    for tok in tokens:
        if len(tok) <= 2 or tok.lower() in FUNCTION_WORDS:
            parts.append(esc(tok))
            est += 13 * len(tok)
        else:
            parts.append(esc(tok[0]) + _gap() * (len(tok) - 1))
            est += 12 + (len(tok) - 1) * 17 + 4
    html_out = "&nbsp;&nbsp;".join(parts)
    return html_out, est


def _missing_puzzle(en: str, seed: int):
    tokens = en.split()
    idx = next((j for j, t in enumerate(tokens) if len(t) >= 3), None)
    if idx is None:
        idx = next((j for j, t in enumerate(tokens) if len(t) >= 2), None)
    if idx is None:
        return _first_letter_puzzle(en)
    tok = tokens[idx]
    alpha_pos = [k for k, ch in enumerate(tok) if ch.isalpha() and k > 0]
    vowel_pos = [k for k in alpha_pos if tok[k].lower() in "aeiou"]
    cand = vowel_pos or alpha_pos or [k for k, ch in enumerate(tok) if ch.isalpha()]
    hide = cand[seed % len(cand)]
    shown = esc(tok[:hide]) + _gap() + esc(tok[hide + 1:])
    out_tokens = tokens[:idx] + [shown] + tokens[idx + 1:]
    return " ".join(out_tokens), len(en) * 11 + 16


def _scramble_puzzle(en: str, seed: int):
    token = en.split()[0]
    rng = random.Random(seed)
    chars = list(token)
    arr = chars[:]
    for _ in range(20):
        rng.shuffle(arr)
        if arr != chars:
            break
    if arr == chars:
        arr = chars[::-1]
    if arr == chars:
        return None
    html_out = " ".join(esc(ch) for ch in arr)
    return html_out, len(token) * 12 + 14


def _fragments_puzzle(en: str, seed: int):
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
            parts.append('<span class="frag-sep">+</span>')
        parts.append(f'<span class="frag">{esc(tok)}</span>')
    est = sum(len(t) * 8 + 22 for t in tokens) + (len(tokens) - 1) * 14
    return "".join(parts), est, len(tokens)


def build_puzzles(words: list) -> list:
    counts = {k: 0 for k in PUZZLE_META}
    result = []
    for i, w in enumerate(words):
        en = w["en"]
        tokens = en.split()
        is_phrase = len(tokens) > 1
        # allowed puzzle types for this shape
        allowed = ["first_letter", "missing", "fragments"] if is_phrase else ["first_letter", "missing"]
        if not is_phrase and len(tokens[0]) >= 3:
            allowed.append("scramble")
        explicit = w.get("puzzle")
        if explicit is not None:
            explicit = str(explicit).strip().lower()
            if explicit not in PUZZLE_META:
                raise PlanError(f'"{en}" 的 puzzle 只能是 first_letter / missing / scramble / fragments')
            if explicit not in allowed:
                shape = "词组" if is_phrase else "单个单词"
                raise PlanError(f'"{en}" 是{shape}，不能使用 puzzle="{explicit}"')
            typ = explicit
        else:
            desired = PUZZLE_CYCLE[i % len(PUZZLE_CYCLE)]
            if desired in allowed:
                min_count = min(counts[a] for a in allowed)
                typ = desired if counts[desired] <= min_count else min(allowed, key=lambda t: (counts[t], allowed.index(t)))
            else:
                typ = min(allowed, key=lambda t: (counts[t], allowed.index(t)))

        seed = 31 + i * 17
        classes = []
        wrap = False
        if typ == "first_letter":
            puzzle_html, est = _first_letter_puzzle(en)
            if est > 330:
                classes.append("tiny")
            elif est > 280:
                classes.append("small")
        elif typ == "missing":
            puzzle_html, est = _missing_puzzle(en, seed)
            if len(en) > 30:
                classes.append("tiny")
            elif len(en) > 22:
                classes.append("small")
        elif typ == "scramble":
            res = _scramble_puzzle(en, seed)
            if res is None:
                typ = "missing"
                puzzle_html, est = _missing_puzzle(en, seed)
            else:
                puzzle_html, est = res
                if est > 230:
                    classes.append("tiny")
                elif est > 170:
                    classes.append("small")
        else:  # fragments
            puzzle_html, est, ntok = _fragments_puzzle(en, seed)
            if ntok >= 4 or est > 310:
                wrap = True
            if est > 380:
                classes.append("tiny")
            elif est > 270:
                classes.append("small")

        counts[typ] = counts.get(typ, 0) + 1
        type_name, hint = PUZZLE_META[typ]
        if typ == "first_letter":
            hint = "把每个词补完整" if is_phrase else "把单词补完整"
        cls_list = ["puzzle"] + classes + (["wrap"] if wrap else [])
        result.append({
            "word": w,
            "type": typ,
            "type_name": type_name,
            "hint": hint,
            "html": puzzle_html,
            "class": " ".join(cls_list),
        })
    return result


def build_day4(plan: dict) -> str:
    band, n, stage = plan["band"], len(plan["words"]), plan["stage"]
    puzzles = build_puzzles(plan["words"])
    cards = []
    for i, pz in enumerate(puzzles, 1):
        w = pz["word"]
        cards.append(f'''
      <div class="lock-card" style="--wc:{w["_color"]};--wsoft:{w["_soft"]}">
        <div class="lock-top">
          <div class="lock-ico">{ico("i-bolt")}</div>
          <div class="lock-no">LOCK {i:02d}</div>
          <div class="lock-type">{esc(pz["type_name"])}</div>
        </div>
        <div class="lock-clue"><span class="lock-cn">{esc(w["cn"])}</span><span class="lock-tag">{esc(pz["hint"])}</span></div>
        <div class="{pz["class"]}">{pz["html"]}</div>
        <div class="answer-row"><span class="ans-label">完整答案</span><span class="ans-line"></span></div>
      </div>''')
    if n % 2 == 1:
        cards.append(bonus_card(4, band))
    rows = (n + 1) // 2

    if band == "lower":
        rule1 = f"按 1 → {n} 大声读出 {n} 个词，边读边做动作，读对一题涂亮 1 格能量条。"
    else:
        rule1 = f"按 1 → {n} 大声读出 {n} 个词，边读边想词义，读对一题涂亮 1 格进度条。"
    rule = f'''
    <div class="d4-rule">
      <div class="rule-title">
        <div class="rb">{ico("i-bolt")}</div>
        <div><b>开锁口令</b><span>破完 {n} 道锁，再闯最后一关</span></div>
      </div>
      <div class="rule-text">
        <div class="row"><span class="cb"></span><span><em>1</em> {esc(rule1)}</span></div>
        <div class="row"><span class="cb"></span><span><em>2</em> 写完先对照 Day 1 自查：错词用红笔圈出来，大声读 3 遍，再重新拼一次。</span></div>
      </div>
    </div>'''
    sub = [f"{n} 把单词密码锁", "乱队 · 缺字母 · 碎片", "全部开锁才算赢"]
    if band == "lower":
        tip = "每把锁的答案都要写完整的单词或词组！先看中文线索，再动脑筋把密码拼回来。"
    else:
        tip = "每把锁的答案都要写完整的单词或词组。先看中文线索，再根据字母或词块把答案拼回来。"
    h = hero(4, DAY_TITLES[band][3], sub, tip, stage, band)
    main = f'<div class="d4-grid" style="grid-template-rows:repeat({rows},1fr)">{"".join(cards)}</div>' + rule
    return page(4, h, main, plan)


# ---------------------------------------------------------------- day 5
def build_day5(plan: dict) -> str:
    band, n, stage = plan["band"], len(plan["words"]), plan["stage"]
    cards = []
    for i, w in enumerate(plan["test_order"], 1):
        cards.append(f'''
      <div class="test-item">
        <div class="ti-head"><span class="ti-no">{i:02d}</span><span class="ti-cn">{esc(w["cn"])}</span><span class="ti-check"></span></div>
        <div class="ti-line"></div>
      </div>''')
    if n % 2 == 1:
        kicker = "检查小口诀" if band == "lower" else "检查提示"
        text = ("看中文 → 想读音 → 写单词 → 拼读检查。"
                if band == "lower" else "看中文 → 想词形 → 写答案 → 查拼写和搭配。")
        cards.append(f'<div class="test-item bonus-test"><div class="bonus-kicker">{kicker}</div><div class="bonus-text">{text}</div></div>')
    note = (f"不翻看前面几页！独立写完 {n} 个词，再自己拼读检查一遍。"
            if band == "lower" else f"不翻看前面几页！独立写完 {n} 个词，再检查拼写和词形。")
    test_panel = f'''
    <div class="test-panel">
      <div class="sec-head">
        <span class="sec-no">{ico("i-bolt")}第一关</span>
        <span class="sec-title">看中文 · 写英文</span>
        <span class="sec-note">{esc(note)}</span>
      </div>
      <div class="test-grid">{"".join(cards)}</div>
    </div>'''

    rescue_boxes = "".join('''
      <div class="rescue-box">
        <div class="rb-top"><span>错词</span><i></i></div>
        <div class="rb-line"></div>
        <div class="rb-line"></div>
        <div class="rb-read">读 3 遍 <i></i><i></i><i></i></div>
      </div>''' for _ in range(4))
    if band == "lower":
        rescue_note = "写错的词：每个抄 2 遍、读 3 遍，再默写一次。全对？就在格子里画一道闪电，挑 2 个词说一句酷话！"
    else:
        rescue_note = "写错的词：每个抄 2 遍、读 3 遍，再重新默写一次。全对？在格子里打一个勾，再挑 2 个词各说一句完整的英文句子。"
    rescue = f'''
    <div class="rescue">
      <div class="sec-head">
        <span class="sec-no">{ico("i-bolt")}第二关</span>
        <span class="sec-title">错词急救站</span>
        <span class="sec-note">{esc(rescue_note)}</span>
      </div>
      <div class="rescue-grid">{rescue_boxes}</div>
    </div>'''

    if band == "lower":
        cert_title = "单词能量王"
        cert_text = f"兹证明 <span class=\"name-line\"></span> 同学，连续 5 天完成全部 {n} 个单词挑战，能量满格，特发此证！"
        cheer = f"<b>太棒了！</b>5 天坚持，{n} 词全通，给自己一个大大的击掌！"
        seal_sub = "能量满格"
        hero_sub = ["合上前面几页", f"独立 {n} 词挑战", "错词急救站", "领取能量王认证"]
        tip = "先写，再读，最后把错词送进急救站。别怕写错，救回来的词才是你真正的能量！"
    else:
        cert_title = "词汇通关王"
        cert_text = f"兹证明 <span class=\"name-line\"></span> 同学，连续 5 天完成全部 {n} 个词汇挑战，全部通关，特发此证！"
        cheer = f"<b>太棒了！</b>5 天坚持，{n} 词全通，给自己点个赞！"
        seal_sub = "全部通关"
        hero_sub = ["合上前面几页", f"独立 {n} 词挑战", "错词急救站", "领取通关认证"]
        tip = "先独立完成，再核对、订正。错词抄 2 遍、读 3 遍，最后重新默写一次。"

    medals = "".join(
        f'<div class="medal"><i>{i}</i><em>{esc(lab)}</em></div>'
        for i, lab in enumerate(MEDAL_LABELS[band], 1)
    )
    path = '<em>›</em>'.join(f"<span>{esc(x)}</span>" for x in CERT_PATH_LABELS[band])
    cert = f'''
    <div class="cert">
      <div class="cert-main">
        <div>
          <div class="cert-kicker">WORD ENERGY · CERTIFICATE</div>
          <div class="cert-title"><b>{cert_title}</b><span>5 天通关认证</span></div>
          <div class="cert-text">{cert_text}</div>
          <div class="cert-path">{path}</div>
        </div>
        <div class="cert-cheer">{ico("i-bolt")}<span>{cheer}</span></div>
        <div class="cert-bottom">
          <div class="medals">{medals}</div>
          <div class="cert-sign">
            <div class="sign-row">家长 / 老师签字<i></i></div>
            <div class="sign-row">颁发日期<i class="short"></i></div>
          </div>
        </div>
      </div>
      <div class="seal">
        <div class="seal-inner">{ico("i-bolt")}<b>{n}/{n}</b><span>{seal_sub}</span><small>5 DAYS</small></div>
      </div>
    </div>'''

    h = hero(5, DAY_TITLES[band][4], hero_sub, tip, stage, band)
    return page(5, h, test_panel + rescue + cert, plan)


# ---------------------------------------------------------------- assemble
EXTRA_CSS = r'''
.wc-act {
  overflow: visible; text-overflow: clip; white-space: normal;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  line-height: 1.38;
}
.energy-footer.cells-many .ef-cells { gap: .8mm; }
.energy-footer.cells-many .cell { width: 6.7mm; height: 6.5mm; }
.page.n-sparse .d2-bins.bins-4 .slot-icon { width: 9mm; height: 9mm; }
.page.n-sparse .d2-bins.bins-4 .slot-cn { font-size: 10.5px; }
.page.n-sparse .d2-bins.bins-4 .letter-box { width: 4.2mm; height: 4.6mm; font-size: 11px; }
.page.n-sparse .d2-bins.bins-4 .write-line { height: 4.6mm; }
'''


def build_html(plan: dict) -> str:
    css = (ASSETS / "theme.css").read_text(encoding="utf-8") + "\n" + EXTRA_CSS
    symbols = (ASSETS / "icons.svg").read_text(encoding="utf-8")
    pages = [
        build_day1(plan), build_day2(plan), build_day3(plan),
        build_day4(plan), build_day5(plan),
    ]
    title = f"单词能量站 · 5天闯关（{plan['stage']}）"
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
{"".join(pages)}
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


def verify_pdf(pdf_path: Path) -> int:
    data = pdf_path.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page(?!s)", data))
    boxes = re.findall(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", data)
    if pages != 5:
        raise RuntimeError(f"PDF 校验失败：应有 5 页，实际解析到 {pages} 页（{pdf_path}）")
    if boxes:
        w_pt, h_pt = float(boxes[0][2]), float(boxes[0][3])
        w_mm, h_mm = w_pt * 25.4 / 72, h_pt * 25.4 / 72
        if not (207 <= w_mm <= 213 and 294 <= h_mm <= 300):
            raise RuntimeError(f"PDF 校验失败：页面不是 A4（{w_mm:.1f} × {h_mm:.1f} mm）")
    return pages


def export_pdf(html_path: Path, pdf_path: Path) -> int:
    browser = find_browser()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists():
        pdf_path.unlink()
    profile_dir = tempfile.mkdtemp(prefix="word-energy-chrome-")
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
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    finally:
        shutil.rmtree(profile_dir, ignore_errors=True)
    if proc.returncode != 0 or not pdf_path.exists():
        detail = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise RuntimeError(f"浏览器打印 PDF 失败（exit={proc.returncode}）。{detail}")
    return verify_pdf(pdf_path)


# ---------------------------------------------------------------- cli
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render a 5-day printable vocabulary workbook (A4 PDF) from plan.json")
    ap.add_argument("--plan", required=True, help="path to plan.json")
    ap.add_argument("--out", help="output PDF path (default: ./output/单词能量站_<stage>_<n>词_5天闯关.pdf)")
    ap.add_argument("--html", help="path for the intermediate HTML (default: next to PDF, same stem + .html)")
    ap.add_argument("--html-only", action="store_true", help="only build HTML; do not print PDF")
    ap.add_argument("--quiet", action="store_true", help="suppress warnings")
    args = ap.parse_args(argv)

    try:
        raw = load_plan(Path(args.plan))
        plan = normalize_plan(raw)
        html_text = build_html(plan)

        n = len(plan["words"])
        if args.out:
            out_pdf = Path(args.out).resolve()
        else:
            out_pdf = (Path.cwd() / "output" / f"单词能量站_{safe_filename(plan['stage'])}_{n}词_5天闯关.pdf").resolve()
        html_path = Path(args.html).resolve() if args.html else out_pdf.with_suffix(".html")
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(html_text, encoding="utf-8")

        if not args.quiet:
            for w in plan["warnings"]:
                print(f"WARN: {w}", file=sys.stderr)

        print(f"HTML: {html_path}")
        print(f"STAGE: {plan['stage']} | BAND: {plan['band']} | WORDS: {n}")
        if args.html_only:
            print("Done (html-only).")
            return 0

        pages = export_pdf(html_path, out_pdf)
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
    raise SystemExit(main())
