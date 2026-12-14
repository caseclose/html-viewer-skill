"""Shared look and building blocks for html-viewer pages and dashboards.

Build scripts import this and only decide *what* to show; the kit decides how it
looks. Output is one self-contained HTML file: CSS and JS are inlined, nothing is
loaded from a CDN, images are linked by path relative to the served directory.

    import os, sys
    sys.path.insert(0, os.path.expanduser("~/.claude/skills/html-viewer/scripts"))
    import viewer_kit as vk

    root = Path(__file__).resolve().parent          # the directory you serve
    body = vk.table(["name", "score"], [["a", 0.91], ["b", 0.42]])
    cards = [vk.card("c1", "1", "Results", body, status="ok")]
    Path("index.html").write_text(vk.page("Dashboard", cards, toc=[("c1", "Results", "ok")]),
                                  encoding="utf-8")

Every helper returns an `Html` string and escapes plain text it is given. Pass raw
data in; to put markup somewhere that expects text (a table cell, a kv value), wrap
it with `vk.raw(...)` or pass another helper's output (already `Html`).

Python 3.8+, standard library only.
"""
from __future__ import annotations

import html as _html
import json
import math
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence
from urllib.parse import quote
from uuid import uuid4

# --------------------------------------------------------------------- tones
# Colour is semantic. Pick the tone by what the thing *is*, not to decorate.
TONES = ("info", "success", "accent", "warn", "highlight", "danger", "muted")

# Convenience presets: map domain words to tones so build scripts stay readable.
# Extend per use; unknown names fall back to "muted".
TONE_ALIASES = {
    # status
    "ok": "success", "pass": "success", "bad": "danger", "fail": "danger",
    "error": "danger", "warning": "warn", "neutral": "muted", "note": "muted",
    # log levels
    "debug": "muted", "info_level": "info", "critical": "danger",
    # conversations / agent traces
    "user": "info", "assistant": "success", "model": "success", "tool": "accent",
    "plan": "warn", "final": "highlight", "system": "muted",
    # diffs / comparisons
    "added": "success", "removed": "danger", "changed": "warn", "baseline": "muted",
}


def tone(name: str | None) -> str:
    name = (name or "").lower()
    return name if name in TONES else TONE_ALIASES.get(name, "muted")


UI_TEXT = {
    "zh": {
        "search": "搜索…", "expand": "展开全文", "chars": "字符", "items": "项",
        "no_match": "没有匹配的内容", "expand_all": "全部展开", "collapse_all": "全部收起",
        "theme": "切换深浅色", "copy": "复制", "copied": "已复制", "generated": "生成于",
        "rows": "行", "more_rows": "还有 {n} 行未显示", "all": "全部", "toc": "目录",
        "clear_filters": "重置筛选",
        "keys": "快捷键：/ 搜索 · j/k 上下条 · ←/→ 切图 · Esc 关闭",
    },
    "en": {
        "search": "Search…", "expand": "Show all", "chars": "chars", "items": "items",
        "no_match": "Nothing matches", "expand_all": "Expand all", "collapse_all": "Collapse all",
        "theme": "Toggle theme", "copy": "Copy", "copied": "Copied", "generated": "Generated",
        "rows": "rows", "more_rows": "{n} more rows not shown", "all": "All", "toc": "Contents",
        "clear_filters": "Reset",
        "keys": "Keys: / search · j/k next/prev · ←/→ images · Esc close",
    },
}
UI = dict(UI_TEXT["zh"])  # active labels


def set_lang(lang: str) -> None:
    """Switch UI labels ("zh" default, "en"). Call before building any content."""
    UI.clear()
    UI.update(UI_TEXT.get(lang, UI_TEXT["en"]))


class Html(str):
    """Marks a string as markup that must not be escaped again."""


def raw(markup: str) -> Html:
    return Html(markup)


def esc(value: Any) -> str:
    if isinstance(value, Html):
        return value
    return _html.escape("" if value is None else str(value))


def rel(path: str | os.PathLike, root: str | os.PathLike) -> str:
    """Absolute path on disk -> URL relative to the served directory."""
    try:
        return quote(Path(os.path.relpath(path, root)).as_posix(), safe="/")
    except ValueError as exc:
        raise ValueError("asset and page must be on the same filesystem drive") from exc


def fmt(value: Any) -> str:
    """Human formatting for numbers; everything else str()."""
    if isinstance(value, bool):
        return "✓" if value else "✗"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        if value != value:  # NaN
            return "—"
        return f"{value:,.4g}" if abs(value) < 1e6 else f"{value:,.0f}"
    return "—" if value is None else str(value)


# --------------------------------------------------------------------- inline icons

_IC_SEARCH = (
    '<svg class="ic search-ic" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
    '<circle cx="7.2" cy="7.2" r="4.7" stroke="currentColor" stroke-width="1.5"/>'
    '<path d="M10.9 10.9 14 14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>'
)
_IC_SUN = (
    '<svg class="ic ic-sun" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
    '<circle cx="8" cy="8" r="3" stroke="currentColor" stroke-width="1.4"/>'
    '<path d="M8 1.7v1.4M8 12.9v1.4M1.7 8h1.4M12.9 8h1.4M3.55 3.55l1 1M11.45 11.45l1 1'
    'M12.45 3.55l-1 1M4.55 11.45l-1 1" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>'
)
_IC_MOON = (
    '<svg class="ic ic-moon" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
    '<path d="M12.8 9.9A5.4 5.4 0 0 1 6.1 3.2a5.5 5.5 0 1 0 6.7 6.7Z" '
    'stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>'
)
_IC_CALL = (
    '<svg class="ic" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
    '<path d="M5.2 4.5 2.2 8l3 3.5M10.8 4.5 13.8 8l-3 3.5M9.1 3.2 6.9 12.8" '
    'stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
_IC_CLOSE = (
    '<svg class="ic" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
    '<path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>'
)
_IC_PREV = (
    '<svg class="ic" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
    '<path d="M9.8 3.5 5.3 8l4.5 4.5" stroke="currentColor" stroke-width="1.7" '
    'stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
_IC_NEXT = (
    '<svg class="ic" viewBox="0 0 16 16" fill="none" aria-hidden="true">'
    '<path d="M6.2 3.5 10.7 8l-4.5 4.5" stroke="currentColor" stroke-width="1.7" '
    'stroke-linecap="round" stroke-linejoin="round"/></svg>'
)


# --------------------------------------------------------------------- text & markdown

def text(value: Any, limit: int = 700) -> Html:
    """Prose. Long text shows a preview with the full text one click away."""
    value = "" if value is None else str(value)
    if len(value) <= limit:
        return Html(f'<div class="prose">{esc(value)}</div>')
    return Html(
        f'<div class="prose">{esc(value[:limit].rstrip())}<span class="fade">…</span></div>'
        f'<details class="more"><summary>{UI["expand"]} · {len(value):,} {UI["chars"]}</summary>'
        f'<div class="prose">{esc(value)}</div></details>'
    )


_JSON_TOKEN = re.compile(
    r'("(?:\\.|[^"\\])*")(\s*:)?'
    r"|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"|\b(true|false|null)\b"
)


def _highlight_json(src: str) -> str:
    out, pos = [], 0
    for m in _JSON_TOKEN.finditer(src):
        out.append(esc(src[pos:m.start()]))
        string, colon, number, literal = m.groups()
        if string is not None:
            cls = "j-key" if colon else "j-str"
            out.append(f'<span class="{cls}">{esc(string)}</span>{esc(colon or "")}')
        elif number is not None:
            out.append(f'<span class="j-num">{esc(number)}</span>')
        else:
            out.append(f'<span class="j-lit">{esc(literal)}</span>')
        pos = m.end()
    out.append(esc(src[pos:]))
    return "".join(out)


def code(value: Any, limit: int = 1200, lang: str = "") -> Html:
    """Monospace block with a copy button. dict/list are pretty-printed and
    highlighted as JSON; strings that parse as JSON are too."""
    if isinstance(value, (dict, list)):
        src, is_json = json.dumps(value, ensure_ascii=False, indent=2, default=str), True
    else:
        src = "" if value is None else str(value)
        is_json = False
        stripped = src.strip()
        if stripped[:1] in ("{", "["):
            try:
                src, is_json = json.dumps(json.loads(stripped), ensure_ascii=False, indent=2), True
            except ValueError:
                pass
    render = _highlight_json if is_json else esc
    label = lang or ("json" if is_json else "")
    tag = f'<span class="lang">{esc(label)}</span>' if label else ""
    bar = f'<div class="codebar">{tag}</div>'
    if len(src) <= limit:
        return Html(f'<div class="codewrap">{bar}<pre class="code">{render(src)}</pre></div>')
    return Html(
        f'<div class="codewrap">{bar}<pre class="code">{render(src[:limit])}<span class="fade">…</span></pre></div>'
        f'<details class="more"><summary>{UI["expand"]} · {len(src):,} {UI["chars"]}</summary>'
        f'<div class="codewrap"><div class="codebar">{tag}</div><pre class="code">{render(src)}</pre></div></details>'
    )


_MD_INLINE = re.compile(
    r"`([^`\n]+)`"
    r"|\[([^\]]+)\]\(([^)\s]+)\)"
    r"|\*\*([^*\n]+)\*\*"
    r"|__([^_\n]+)__"
    r"|~~([^~\n]+)~~"
    r"|(?<!\*)\*([^*\n]+)\*(?!\*)"
)
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_MD_FENCE = re.compile(r"^```([A-Za-z0-9_+-]*)\s*$")
_MD_UL = re.compile(r"^\s*[-*+]\s+(.*)$")
_MD_OL = re.compile(r"^\s*\d+\.\s+(.*)$")
_MD_HR = re.compile(r"^\s*(?:---+|\*\*\*+|___+)\s*$")
_MD_TABLE_SEP = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$")


def _safe_href(href: str) -> str | None:
    href = href.strip()
    if not href:
        return None
    low = re.sub(r"[\x00-\x20]+", "", href).lower()
    if ":" in low:
        scheme = low.split(":", 1)[0]
        if scheme not in ("http", "https", "mailto"):
            return None
    return href


def _md_inline(line: str) -> str:
    out, pos = [], 0
    for m in _MD_INLINE.finditer(line):
        out.append(esc(line[pos:m.start()]))
        code_s, link_lbl, link_href, b1, b2, strike, italic = m.groups()
        if code_s is not None:
            out.append(f'<code class="inline-code">{esc(code_s)}</code>')
        elif link_lbl is not None:
            safe = _safe_href(link_href)
            if safe is not None:
                out.append(f'<a href="{esc(safe)}">{esc(link_lbl)}</a>')
            else:
                out.append(esc(m.group(0)))
        elif b1 is not None or b2 is not None:
            out.append(f"<strong>{esc(b1 if b1 is not None else b2)}</strong>")
        elif strike is not None:
            out.append(f"<del>{esc(strike)}</del>")
        elif italic is not None:
            out.append(f"<em>{esc(italic)}</em>")
        pos = m.end()
    out.append(esc(line[pos:]))
    return "".join(out)


def _split_md_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [cell.strip() for cell in s.split("|")]


def markdown(value: Any) -> Html:
    """Safe, stdlib-only Markdown renderer. Raw HTML is strictly escaped."""
    lines = ("" if value is None else str(value)).splitlines()
    out: list[str] = []
    i, n = 0, len(lines)

    def flush_para(buf: list[str]) -> None:
        if buf:
            out.append("<p>" + "<br>".join(_md_inline(x) for x in buf) + "</p>")
            buf.clear()

    para: list[str] = []
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush_para(para)
            i += 1
            continue

        fm = _MD_FENCE.match(stripped)
        if fm:
            flush_para(para)
            lang = fm.group(1)
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            if i < n:
                i += 1
            out.append(code("\n".join(buf), limit=10**9, lang=lang))
            continue

        hm = _MD_HEADING.match(stripped)
        if hm:
            flush_para(para)
            lvl = min(6, len(hm.group(1)))
            out.append(f"<h{lvl}>{_md_inline(hm.group(2).strip())}</h{lvl}>")
            i += 1
            continue

        if _MD_HR.match(line):
            flush_para(para)
            out.append("<hr>")
            i += 1
            continue

        if "|" in line and i + 1 < n and _MD_TABLE_SEP.match(lines[i + 1]):
            flush_para(para)
            headers = _split_md_row(line)
            i += 2
            trows = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                trows.append(_split_md_row(lines[i]))
                i += 1
            th = "".join(f"<th>{_md_inline(h)}</th>" for h in headers)
            tb = "".join(
                "<tr>" + "".join(
                    f"<td>{_md_inline(r[c] if c < len(r) else '')}</td>"
                    for c in range(len(headers))
                ) + "</tr>"
                for r in trows
            )
            out.append(f'<div class="table-wrap"><table class="md-table"><thead><tr>{th}</tr></thead>'
                       f'<tbody>{tb}</tbody></table></div>')
            continue

        if stripped.startswith(">"):
            flush_para(para)
            qbuf = []
            while i < n and lines[i].strip().startswith(">"):
                qline = lines[i].strip()[1:]
                qbuf.append(qline[1:] if qline.startswith(" ") else qline)
                i += 1
            out.append("<blockquote>" + "<br>".join(_md_inline(x) for x in qbuf) + "</blockquote>")
            continue

        if _MD_UL.match(line):
            flush_para(para)
            items = []
            while i < n:
                um = _MD_UL.match(lines[i])
                if not um:
                    break
                items.append(f"<li>{_md_inline(um.group(1))}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue

        if _MD_OL.match(line):
            flush_para(para)
            items = []
            while i < n:
                om = _MD_OL.match(lines[i])
                if not om:
                    break
                items.append(f"<li>{_md_inline(om.group(1))}</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue

        para.append(line)
        i += 1

    flush_para(para)
    return Html(f'<div class="md">{"".join(out)}</div>')


def fold(summary: str, body_html: str, open_: bool = False) -> Html:
    """Collapsed-by-default panel for secondary detail (configs, raw dumps, prompts)."""
    return Html(f'<details class="fold"{" open" if open_ else ""}><summary>{esc(summary)}</summary>'
                f'<div class="fold-body">{body_html}</div></details>')


def callout(body_html: str, *, title: str = "", kind: str = "info") -> Html:
    """Editorial callout / takeaway banner. Pass Html or plain text as body_html."""
    t = tone(kind)
    body = body_html if isinstance(body_html, Html) else f'<div class="prose">{esc(body_html)}</div>'
    head = (f'<div class="callout-head"><span class="dot t-{t}"></span>'
            f'<span class="callout-title">{esc(title)}</span></div>') if title else ""
    return Html(f'<div class="callout t-{t}">{head}<div class="callout-body">{body}</div></div>')


# --------------------------------------------------------------------- images

def img(path: str | os.PathLike, root: str | os.PathLike, caption: str = "",
        thumb: str | os.PathLike | None = None) -> Html:
    """One figure. `thumb` (e.g. an existing *_thumb.jpg) is shown inline; the
    full file opens in the lightbox."""
    full = esc(rel(path, root))
    shown = esc(rel(thumb, root)) if thumb else full
    cap = f"<figcaption>{esc(caption)}</figcaption>" if caption else ""
    return Html(f'<figure><div class="fig-frame"><img loading="lazy" decoding="async" src="{shown}" '
                f'data-full="{full}" alt="{esc(caption)}" data-caption="{esc(caption)}"></div>{cap}</figure>')


def gallery(items: Iterable[tuple], root: str | os.PathLike, hero: bool = False,
            size: int = 168) -> Html:
    """items: (path, caption) or (path, caption, thumb). Empty -> ''.
    `size` is the thumbnail height in px; `hero` shows one large image."""
    figs = [img(it[0], root, *it[1:]) for it in items if it and it[0]]
    if not figs:
        return Html("")
    style = "" if hero or size == 168 else f' style="--thumb:{int(size)}px"'
    return Html(f'<div class="gallery{" hero" if hero else ""}"{style}>{"".join(figs)}</div>')


# --------------------------------------------------------------------- small pieces & charts

def chip(label: str, value: Any = None) -> Html:
    if value is None:
        return Html(f'<span class="chip">{esc(label)}</span>')
    return Html(f'<span class="chip"><span class="chip-k">{esc(label)}</span><b>{esc(fmt(value))}</b></span>')


def badge(label: Any, kind: str = "muted") -> Html:
    """kind: a tone or alias (ok, fail, warn, info, ...)."""
    return Html(f'<span class="badge t-{tone(kind)}">{esc(fmt(label))}</span>')


def meter(value: float, maximum: float = 1.0, label: str | None = None, kind: str = "") -> Html:
    """Inline progress bar with its number; good in table cells (pass rate, usage).
    kind '' picks a tone from the ratio: >=.8 success, >=.5 warn, else danger."""
    ratio = 0.0 if not maximum else max(0.0, min(1.0, float(value) / float(maximum)))
    t = tone(kind) if kind else ("success" if ratio >= 0.8 else "warn" if ratio >= 0.5 else "danger")
    shown = label if label is not None else (f"{ratio:.0%}" if maximum == 1.0 else f"{fmt(value)}/{fmt(maximum)}")
    return Html(f'<span class="meter t-{t}" data-v="{ratio:.6f}"><span class="meter-track">'
                f'<span class="meter-fill" style="width:{ratio * 100:.1f}%"></span></span>'
                f'<span class="meter-v">{esc(shown)}</span></span>')


def breakdown(segments: Iterable[tuple], *, title: str = "") -> Html:
    """Segmented horizontal distribution bar: [(label, count[, kind]), ...]."""
    parsed = []
    for seg in segments:
        label, count = seg[0], float(seg[1])
        if count <= 0 or math.isnan(count):
            continue
        kind = tone(seg[2]) if len(seg) > 2 and seg[2] else "muted"
        parsed.append((label, seg[1], count, kind))
    total = sum(p[2] for p in parsed)
    if total <= 0:
        return Html("")
    bars = "".join(
        f'<span class="bd-seg t-{k}" style="flex:{c:.6g} 0 0%" '
        f'title="{esc(lbl)}: {esc(fmt(raw_c))} ({c / total:.1%})"></span>'
        for lbl, raw_c, c, k in parsed
    )
    legend = "".join(
        f'<span class="bd-item"><span class="dot t-{k}"></span>'
        f'<span class="bd-lbl">{esc(lbl)}</span>'
        f'<b class="bd-val">{esc(fmt(raw_c))}</b>'
        f'<span class="bd-pct">{c / total:.1%}</span></span>'
        for lbl, raw_c, c, k in parsed
    )
    head = f'<div class="bd-title">{esc(title)}</div>' if title else ""
    return Html(f'<div class="breakdown">{head}<div class="bd-track">{bars}</div>'
                f'<div class="bd-legend">{legend}</div></div>')


def bar_chart(items: Iterable[tuple], *, title: str = "", unit: str = "",
              max_value: float | None = None) -> Html:
    """Horizontal bar comparison chart: [(label, value[, kind[, hint]]), ...]."""
    parsed = []
    for it in items:
        label, raw_val = it[0], it[1]
        try:
            num = float(raw_val)
        except (TypeError, ValueError):
            continue
        if math.isnan(num):
            continue
        kind = tone(it[2]) if len(it) > 2 and it[2] else "info"
        hint = str(it[3]) if len(it) > 3 and it[3] else ""
        parsed.append((label, raw_val, max(0.0, num), kind, hint))
    if not parsed:
        return Html("")
    top = float(max_value) if max_value is not None else max((p[2] for p in parsed), default=0.0)
    rows = []
    for label, raw_val, num, kind, hint in parsed:
        pct = 0.0 if top <= 0 else min(100.0, num / top * 100.0)
        val_txt = f"{fmt(raw_val)}{unit}"
        hint_html = f'<span class="bc-hint">{esc(hint)}</span>' if hint else ""
        rows.append(
            f'<div class="bc-row t-{kind}">'
            f'<div class="bc-label" title="{esc(label)}">{esc(label)}</div>'
            f'<div class="bc-track"><div class="bc-fill" style="width:{pct:.1f}%"></div></div>'
            f'<div class="bc-val"><span class="bc-num">{esc(val_txt)}</span>{hint_html}</div></div>'
        )
    has_hints = any(p[4] for p in parsed)
    head = f'<div class="bc-title">{esc(title)}</div>' if title else ""
    return Html(f'<div class="barchart{" has-hints" if has_hints else ""}">{head}{"".join(rows)}</div>')


def sparkline(values: Sequence[float | int], *, kind: str = "info",
              width: int = 112, height: int = 26, show_last: bool = True) -> Html:
    """Crisp inline SVG sparkline. Includes data-v for table sorting."""
    pts: list[float] = []
    for v in values:
        if v is None or isinstance(v, bool):
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if not math.isnan(fv) and not math.isinf(fv):
            pts.append(fv)
    if not pts:
        return Html("")
    w, h = max(24, int(width)), max(14, int(height))
    pad = 3.0
    t = tone(kind)
    if len(pts) == 1:
        cx, cy = w / 2.0, h / 2.0
        svg = (f'<svg class="spark t-{t}" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
               f'aria-hidden="true"><circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="var(--k)"/></svg>')
        return Html(f'<span class="spark-wrap" data-v="{pts[-1]:.6g}">{svg}</span>')
    lo, hi = min(pts), max(pts)
    span = hi - lo
    coords = []
    for idx, v in enumerate(pts):
        x = pad + (w - 2 * pad) * idx / (len(pts) - 1)
        y = (h / 2.0) if span == 0 else (h - pad - (h - 2 * pad) * (v - lo) / span)
        coords.append((x, y))
    line_d = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area_d = f"M {coords[0][0]:.1f},{h - pad:.1f} L " + " L ".join(
        f"{x:.1f},{y:.1f}" for x, y in coords
    ) + f" L {coords[-1][0]:.1f},{h - pad:.1f} Z"
    dot = (f'<circle cx="{coords[-1][0]:.1f}" cy="{coords[-1][1]:.1f}" r="2.4" '
           f'fill="var(--k)"/>') if show_last else ""
    svg = (f'<svg class="spark t-{t}" viewBox="0 0 {w} {h}" width="{w}" height="{h}" aria-hidden="true">'
           f'<path d="{area_d}" fill="var(--k)" opacity="0.14"/>'
           f'<polyline points="{line_d}" fill="none" stroke="var(--k)" stroke-width="1.65" '
           f'stroke-linecap="round" stroke-linejoin="round"/>{dot}</svg>')
    return Html(f'<span class="spark-wrap" data-v="{pts[-1]:.6g}">{svg}</span>')


def section(title: str) -> Html:
    return Html(f'<div class="section-title">{esc(title)}</div>')


def kv(pairs: Iterable[tuple[str, Any]]) -> Html:
    """Key/value table for metadata. Values may be Html (badges, links)."""
    rows = "".join(f"<tr><th>{esc(k)}</th><td>{esc(v) if isinstance(v, Html) else esc(fmt(v))}</td></tr>"
                   for k, v in pairs)
    return Html(f'<table class="kv">{rows}</table>')


def link(href: str, label: str) -> Html:
    return Html(f'<a href="{esc(href)}">{esc(label)}</a>')


# --------------------------------------------------------------------- structure

def block(kind: str, label: str, body_html: str, aside: str = "") -> Html:
    """One step of a timeline (log line, event, message, stage). `kind` is a tone
    or alias: info / success / warn / danger / user / tool / error / ..."""
    aside_html = f'<span class="aside">{esc(aside)}</span>' if aside else ""
    return Html(f'<div class="block t-{tone(kind)}"><div class="label">'
                f'<span class="block-tag">{esc(label)}</span>{aside_html}</div>'
                f'<div class="block-body">{body_html}</div></div>')


def timeline(blocks: Sequence[str]) -> Html:
    return Html(f'<div class="timeline">{"".join(blocks)}</div>')


def call(name: str, arguments: Any, aside: str = "") -> Html:
    """A function/API/tool call: name header + highlighted arguments."""
    aside_html = f'<span class="aside">{esc(aside)}</span>' if aside else ""
    return Html(f'<div class="call"><div class="call-head"><span class="call-icon">{_IC_CALL}</span>'
                f'<span class="call-name">{esc(name)}</span>{aside_html}</div>{code(arguments, 900)}</div>')


def compare(columns: Sequence[tuple[str, str]]) -> Html:
    """Side-by-side columns: [(title, html), ...]. Keep column order stable."""
    cols = "".join(
        f'<div class="col"><div class="col-head"><span class="col-idx">{i}</span>'
        f'<span class="col-title">{esc(t)}</span></div><div class="col-body">{h}</div></div>'
        for i, (t, h) in enumerate(columns, 1)
    )
    return Html(f'<div class="compare" style="--cols:{len(columns)}">{cols}</div>')


def grid(items: Sequence[str], min_width: int = 280) -> Html:
    """Responsive grid of tiles/cards (e.g. one compact card per image or run)."""
    return Html(f'<div class="grid" style="--min:{int(min_width)}px">{"".join(items)}</div>')


def tabs(panels: Sequence[tuple[str, str]], tab_id: str = "") -> Html:
    """Tabbed panels: [(label, html), ...]. First tab open."""
    tab_id = esc(tab_id or f"tabs-{uuid4().hex}")
    heads = "".join(f'<button type="button" class="tab{" on" if i == 0 else ""}" data-tab="{tab_id}-{i}">{esc(lbl)}</button>'
                    for i, (lbl, _) in enumerate(panels))
    bodies = "".join(f'<div class="tab-panel" id="{tab_id}-{i}"{"" if i == 0 else " hidden"}>{h}</div>'
                     for i, (_, h) in enumerate(panels))
    return Html(f'<div class="tabs"><div class="tab-bar">{heads}</div>{bodies}</div>')


def table(columns: Sequence[str], rows: Iterable[Sequence[Any]], *, max_rows: int = 2000,
          align: dict | None = None, row_kinds: Sequence[str] | None = None, caption: str = "") -> Html:
    """Sortable table (click a header). Cells may be numbers, text, None, or Html
    (badge/meter/img/link). The page search also filters rows.
    row_kinds: optional per-row tone to tint a row (e.g. 'fail')."""
    rows = list(rows)
    shown = rows[:max_rows]
    numeric = [all(isinstance(r[i], (int, float)) and not isinstance(r[i], bool)
                   for r in shown if i < len(r) and r[i] is not None) and any(
                   i < len(r) and r[i] is not None for r in shown) for i in range(len(columns))]
    align = align or {}
    head = "".join(
        f'<th class="{"num" if numeric[i] else ""}" style="{"text-align:" + align[c] if c in align else ""}">'
        f'<button type="button" class="sort" data-col="{i}"><span>{esc(c)}</span><span class="arrow"></span></button></th>'
        for i, c in enumerate(columns))
    body = []
    for n, r in enumerate(shown):
        cells = []
        for i in range(len(columns)):
            v = r[i] if i < len(r) else None
            if isinstance(v, Html):
                m = re.search(r'data-v="([^"]*)"', v)
                sort_v = m.group(1) if m else re.sub(r"<[^>]+>", "", v)
                cells.append(f'<td data-v="{esc(sort_v)}">{v}</td>')
            elif numeric[i]:
                cells.append(f'<td class="num" data-v="{"" if v is None else v}">{esc(fmt(v))}</td>')
            elif isinstance(v, (dict, list)):
                s = json.dumps(v, ensure_ascii=False, default=str)
                cells.append(f'<td data-v="{esc(s[:200])}" class="mono"><span class="cell-code">'
                             f'{esc(s if len(s) <= 160 else s[:160] + "…")}</span></td>')
            else:
                s = fmt(v)
                cells.append(f'<td data-v="{esc(s[:200])}">{esc(s if len(s) <= 300 else s[:300] + "…")}</td>')
        kind = f' class="t-{tone(row_kinds[n])} tinted"' if row_kinds and n < len(row_kinds) and row_kinds[n] else ""
        body.append(f'<tr data-row{kind}>{"".join(cells)}</tr>')
    more = (f'<div class="table-more">{UI["more_rows"].format(n=f"{len(rows) - len(shown):,}")}</div>'
            if len(rows) > len(shown) else "")
    cap = (f'<div class="table-cap"><span>{esc(caption)}</span>'
           f'<span class="table-rows">{len(rows):,} {UI["rows"]}</span></div>') if caption else ""
    return Html(f'{cap}<div class="table-wrap"><table class="data"><thead><tr>{head}</tr></thead>'
                f'<tbody>{"".join(body)}</tbody></table></div>{more}')


def stat_row(stats: Iterable[tuple]) -> Html:
    """Big-number tiles: (label, value) or (label, value, kind) or (label, value, kind, hint)."""
    tiles = []
    for s in stats:
        label, value = s[0], s[1]
        kind = tone(s[2]) if len(s) > 2 and s[2] else ""
        hint = f'<div class="stat-h">{esc(s[3])}</div>' if len(s) > 3 and s[3] else ""
        dot = f'<span class="dot t-{kind}"></span>' if kind else ""
        val_html = value if isinstance(value, Html) else esc(fmt(value))
        tiles.append(
            f'<div class="stat{" t-" + kind if kind else ""}">'
            f'<div class="stat-k"><span>{esc(label)}</span>{dot}</div>'
            f'<div class="stat-v">{val_html}</div>{hint}</div>'
        )
    return Html(f'<div class="stats">{"".join(tiles)}</div>')


def card(anchor: str, index: str, title: str, body_html: str, *, meta: str = "",
         chips: Iterable = (), status: str | None = None, status_label: str = "",
         tags: Iterable[str] = (), compact: bool = False) -> Html:
    """One record / panel. `status` (a tone or alias) adds a badge and colours the
    TOC dot. `tags` like "group:value" drive the facet filters in page()."""
    chip_html = "".join(chip(*c) if isinstance(c, tuple) else chip(c) for c in chips)
    badge_html = badge(status_label or status, status) if status else ""
    tag_attr = f' data-tags="{esc("|".join(tags))}"' if tags else ""
    idx = f'<span class="card-index">{esc(index)}</span>' if index else ""
    body_part = f'<div class="card-body">{body_html}</div>' if body_html else ""
    return Html(
        f'<article class="card{" compact" if compact else ""}" id="{esc(anchor)}"{tag_attr}>'
        f'<header class="card-head"><div class="card-head-top"><div class="card-title">{idx}'
        f"<h2>{esc(title)}</h2></div>{badge_html}</div>"
        + (f'<div class="meta">{esc(meta)}</div>' if meta else "")
        + (f'<div class="chips">{chip_html}</div>' if chip_html else "")
        + f"</header>{body_part}</article>"
    )


# --------------------------------------------------------------------- page

def page(title: str, cards: Sequence[str], *, toc: Sequence[tuple] = (), subtitle: str = "",
         summary_html: str = "", facets: Sequence[tuple[str, Sequence[str]]] = (),
         footer: str = "", wide: bool = False, extra_css: str = "") -> str:
    """Whole document.

    toc:       (anchor, label) or (anchor, label, status) per card -> sidebar.
    facets:    [(group, [values...]), ...] -> filter pills; cards opt in with
               tags=["group:value", ...]. OR within a group, AND across groups.
    wide:      full-width main column (tables, grids) instead of reading width.
    extra_css: optional scoped CSS for small domain widgets; use kit CSS vars.
    Labels follow set_lang().
    """
    lang = "zh" if UI["items"] == UI_TEXT["zh"]["items"] else "en"
    toc_links = "".join(
        f'<a href="#{esc(t[0])}"><span class="dot t-{tone(t[2]) if len(t) > 2 and t[2] else "none"}"></span>'
        f'<span class="toc-label">{esc(t[1])}</span></a>'
        for t in toc
    )
    toc_html = (
        f'<aside class="toc-rail"><div class="toc-head">{esc(UI["toc"])}</div>'
        f'<nav class="toc">{toc_links}</nav></aside>'
    ) if toc else ""
    facet_html = ""
    if facets:
        groups = "".join(
            f'<div class="facet" data-group="{esc(g)}"><span class="facet-name">{esc(g)}</span>'
            f'<div class="facet-pills">'
            f'<button type="button" class="pill on" data-val="">{UI["all"]}</button>'
            + "".join(f'<button type="button" class="pill" data-val="{esc(v)}">{esc(v)}</button>' for v in vals)
            + "</div></div>"
            for g, vals in facets)
        facet_html = f'<div class="facets">{groups}</div>'
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    foot = f'{UI["generated"]} {stamp}' + (f" · {esc(footer)}" if footer else "")
    body_cls = ("no-toc" if not toc else "has-toc") + (" wide" if wide else "")
    layout_cls = "layout" + ("" if toc else " no-toc") + (" wide" if wide else "")
    js = JS
    for key in ("copy", "copied", "expand_all", "collapse_all", "items"):
        js = js.replace(f"__{key.upper()}__", UI[key])
    subtitle_html = f'<p class="page-sub">{esc(subtitle)}</p>' if subtitle else ""
    safe_extra = "\n" + re.sub(r"</style", "<\\/style", extra_css, flags=re.I) if extra_css else ""
    return f"""<!doctype html>
<html lang="{esc(lang)}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<script>try{{document.documentElement.dataset.theme=localStorage.getItem("hv-theme")||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light")}}catch(_){{}}</script>
<style>{CSS}{safe_extra}</style></head>
<body class="{body_cls}">
<header class="topbar" id="hv-topbar"><div class="topbar-in">
  <div class="brand"><span class="brand-mark" aria-hidden="true"></span><span class="title">{esc(title)}</span></div>
  <div class="tools">
    <span class="count" id="hv-count">{len(cards)} {UI["items"]}</span>
    <div class="search-box">{_IC_SEARCH}<input id="hv-search" type="search" placeholder="{esc(UI["search"])}" autocomplete="off"><kbd class="search-kbd">/</kbd></div>
    <button class="btn" id="hv-expand" type="button">{UI["expand_all"]}</button>
    <button class="btn icon" id="hv-theme" type="button" title="{UI["theme"]}" aria-label="{UI["theme"]}">{_IC_SUN}{_IC_MOON}</button>
  </div>
</div></header>
<div class="{layout_cls}">
  {toc_html}
  <main>
    <header class="page-head">
      <h1>{esc(title)}</h1>
      {subtitle_html}
    </header>
    {summary_html}
    {facet_html}
    {"".join(cards)}
    <div class="empty" id="hv-empty" hidden><div class="empty-ic" aria-hidden="true">∅</div><div>{UI["no_match"]}</div></div>
    <footer class="foot"><div>{foot}</div><div class="keys">{UI["keys"]}</div></footer>
  </main>
</div>
<div class="lightbox" id="hv-lb" hidden>
  <button class="lb-close" type="button" aria-label="close">{_IC_CLOSE}</button>
  <button class="lb-nav lb-prev" type="button" aria-label="previous">{_IC_PREV}</button>
  <button class="lb-nav lb-next" type="button" aria-label="next">{_IC_NEXT}</button>
  <img alt="">
  <div class="lb-bar"><span class="lb-cap"></span><span class="lb-pos"></span></div>
</div>
<script>{js}</script>
</body></html>"""


# --------------------------------------------------------------------- theme

CSS = r"""
:root{
  --bg:#f7f6f3;--surface:#ffffff;--surface-2:#f1efe9;--surface-hover:#eae7df;
  --border:#e6e3db;--border-strong:#d3cfc4;--border-subtle:#efede7;
  --text:#18181b;--text-2:#3f3f46;--muted:#686872;--faint:#94949e;
  --ink-btn:#18181b;--ink-btn-fg:#fafaf9;
  --accent-ui:#2454e8;--accent-ui-soft:rgba(36,84,232,.08);
  --info:#1d5bbf;--info-bg:#eff5ff;
  --success:#0f7b5c;--success-bg:#edf9f4;
  --accent:#6b42c4;--accent-bg:#f4f0ff;
  --warn:#b45309;--warn-bg:#fef8ec;
  --highlight:#be185d;--highlight-bg:#fdf2f7;
  --danger:#c82828;--danger-bg:#fef2f2;
  --muted-t:#52525b;--muted-bg:#f3f3f4;
  --radius:13px;--radius-sm:9px;
  --shadow:0 1px 2px rgba(24,24,27,.035),0 2px 8px rgba(24,24,27,.03);
  --shadow-hover:0 2px 6px rgba(24,24,27,.05),0 8px 24px rgba(24,24,27,.055);
  --top-sheen:none;
  --page-max:1360px;--pad-x:28px;
  --sans:-apple-system,BlinkMacSystemFont,"Inter","SF Pro Text","PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",system-ui,sans-serif;
  --mono:"SF Mono",ui-monospace,"JetBrains Mono","Cascadia Code",Menlo,Consolas,monospace;
  color-scheme:light;
}
[data-theme=dark]{
  --bg:#0c0d10;--surface:#13151b;--surface-2:#1a1d25;--surface-hover:#222631;
  --border:#232732;--border-strong:#343a49;--border-subtle:#1c202a;
  --text:#eceef2;--text-2:#c4c8d2;--muted:#8f96a6;--faint:#636a7a;
  --ink-btn:#f1f3f6;--ink-btn-fg:#111318;
  --accent-ui:#6ea3ff;--accent-ui-soft:rgba(110,163,255,.12);
  --info:#6ea3ff;--info-bg:rgba(110,163,255,.10);
  --success:#38d39f;--success-bg:rgba(56,211,159,.10);
  --accent:#a78bfa;--accent-bg:rgba(167,139,250,.11);
  --warn:#f5b742;--warn-bg:rgba(245,183,66,.10);
  --highlight:#f472b6;--highlight-bg:rgba(244,114,182,.10);
  --danger:#f87171;--danger-bg:rgba(248,113,113,.10);
  --muted-t:#9ca3b3;--muted-bg:rgba(156,163,179,.10);
  --shadow:0 1px 2px rgba(0,0,0,.36),0 4px 14px rgba(0,0,0,.22);
  --shadow-hover:0 4px 12px rgba(0,0,0,.45),0 12px 32px rgba(0,0,0,.35);
  --top-sheen:inset 0 1px 0 rgba(255,255,255,.045);
  color-scheme:dark;
}
.hv-switching *,.hv-switching *::before,.hv-switching *::after{transition:none!important}
.t-info{--k:var(--info);--k-bg:var(--info-bg)}.t-success{--k:var(--success);--k-bg:var(--success-bg)}
.t-accent{--k:var(--accent);--k-bg:var(--accent-bg)}.t-warn{--k:var(--warn);--k-bg:var(--warn-bg)}
.t-highlight{--k:var(--highlight);--k-bg:var(--highlight-bg)}.t-danger{--k:var(--danger);--k-bg:var(--danger-bg)}
.t-muted{--k:var(--muted-t);--k-bg:var(--muted-bg)}

body.no-toc{--page-max:1040px}
body.wide{--page-max:1640px}
body.no-toc.wide{--page-max:1400px}

*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--text);font:14.5px/1.68 var(--sans);
  background-image:radial-gradient(ellipse 75% 280px at 50% -110px,color-mix(in srgb,var(--accent-ui) 5%,transparent),transparent);
  background-repeat:no-repeat;
  -webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale;text-rendering:optimizeLegibility}
a{color:var(--accent-ui);text-decoration:none}
a:hover{text-decoration:underline;text-underline-offset:3px}
::selection{background:color-mix(in srgb,var(--accent-ui) 22%,transparent)}
.ic{width:15px;height:15px;display:block;flex:none}
[data-theme=dark] .ic-moon,[data-theme=light] .ic-sun{display:none}
:root:not([data-theme]) .ic-sun{display:none}

/* top bar */
.topbar{position:sticky;top:0;z-index:30;border-bottom:1px solid transparent;
  background:color-mix(in srgb,var(--bg) 84%,transparent);
  backdrop-filter:saturate(160%) blur(14px);-webkit-backdrop-filter:saturate(160%) blur(14px);
  transition:border-color .18s,box-shadow .18s}
.topbar.scrolled{border-bottom-color:var(--border);box-shadow:0 1px 12px rgba(0,0,0,.04)}
[data-theme=dark] .topbar.scrolled{box-shadow:0 1px 16px rgba(0,0,0,.35)}
.topbar-in{max-width:var(--page-max);margin:0 auto;padding:10px var(--pad-x);display:flex;align-items:center;gap:16px}
.brand{min-width:0;flex:1;display:flex;align-items:center;gap:9px}
.brand-mark{width:8px;height:8px;border-radius:2.5px;flex:none;background:var(--accent-ui);
  box-shadow:0 0 0 3px var(--accent-ui-soft)}
.brand .title{font-size:13.5px;font-weight:600;letter-spacing:-.01em;color:var(--muted);
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transition:color .18s}
.topbar.scrolled .brand .title{color:var(--text)}
.tools{display:flex;align-items:center;gap:8px;flex:none}
.count{font:500 12px var(--mono);color:var(--muted);font-variant-numeric:tabular-nums;
  padding:3px 9px;border-radius:999px;background:var(--surface-2);border:1px solid var(--border);white-space:nowrap}
.count.filtered{color:var(--accent-ui);background:var(--accent-ui-soft);
  border-color:color-mix(in srgb,var(--accent-ui) 24%,transparent)}
.search-box{position:relative;display:flex;align-items:center}
.search-ic{position:absolute;left:10px;color:var(--faint);pointer-events:none;width:14px;height:14px}
#hv-search{width:236px;height:33px;padding:0 30px 0 31px;border-radius:var(--radius-sm);
  border:1px solid var(--border);background:var(--surface);color:var(--text);
  font:inherit;font-size:13px;outline:none;box-shadow:var(--top-sheen);
  transition:border-color .15s,box-shadow .15s,width .18s}
#hv-search::placeholder{color:var(--faint)}
#hv-search:focus{border-color:var(--accent-ui);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent-ui) 16%,transparent)}
.search-kbd{position:absolute;right:8px;min-width:19px;height:19px;padding:0 5px;border-radius:5px;
  display:grid;place-items:center;font:600 10.5px var(--mono);color:var(--faint);
  background:var(--surface-2);border:1px solid var(--border);pointer-events:none}
.search-box:focus-within .search-kbd,.search-box.has-val .search-kbd{opacity:0}
.btn{height:33px;padding:0 12px;border-radius:var(--radius-sm);border:1px solid var(--border);
  background:var(--surface);color:var(--text-2);font:500 12.5px var(--sans);cursor:pointer;
  display:inline-flex;align-items:center;justify-content:center;gap:6px;white-space:nowrap;
  box-shadow:var(--top-sheen);transition:border-color .14s,color .14s,background .14s}
.btn:hover{color:var(--text);border-color:var(--border-strong);background:var(--surface-2)}
.btn.icon{width:33px;padding:0;color:var(--muted)}
.btn.icon:hover{color:var(--text)}

/* layout & editorial TOC rail */
.layout{max-width:var(--page-max);margin:0 auto;padding:18px var(--pad-x) 44px;
  display:grid;grid-template-columns:224px minmax(0,1fr);gap:36px}
.layout.no-toc{grid-template-columns:minmax(0,1fr)}
.toc-rail{position:sticky;top:70px;align-self:start;max-height:calc(100vh - 96px);
  display:flex;flex-direction:column;min-width:0}
.toc-head{font-size:11px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;
  color:var(--faint);padding:2px 0 10px 12px}
.toc{overflow:auto;padding-right:6px;border-left:1px solid var(--border)}
.toc::-webkit-scrollbar{width:4px}
.toc::-webkit-scrollbar-thumb{background:var(--border-strong);border-radius:4px}
.toc a{position:relative;display:flex;align-items:center;gap:9px;padding:6px 10px 6px 12px;margin:0 0 2px -1px;
  border-left:2px solid transparent;border-radius:0 7px 7px 0;font-size:12.8px;line-height:1.4;
  color:var(--muted);text-decoration:none;transition:background .12s,color .12s,border-color .12s}
.toc a:hover{background:var(--surface-2);color:var(--text);text-decoration:none}
.toc a.active{border-left-color:var(--accent-ui);background:var(--accent-ui-soft);color:var(--text);font-weight:600}
.toc a.hidden{display:none}
.toc-label{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.dot{width:6px;height:6px;border-radius:50%;flex:none;background:var(--k,var(--border-strong))}
.toc a.active .dot{box-shadow:0 0 0 3px color-mix(in srgb,var(--k,var(--accent-ui)) 20%,transparent)}

/* page header */
.page-head{padding:6px 0 22px;margin-bottom:22px;border-bottom:1px solid var(--border)}
.page-head h1{margin:0;font-size:26px;font-weight:600;letter-spacing:-.025em;line-height:1.28;color:var(--text)}
.page-sub{margin:7px 0 0;font-size:13.5px;color:var(--muted);line-height:1.55;word-break:break-word}

/* summary tiles */
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(164px,1fr));gap:12px;margin-bottom:20px}
.stat{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  padding:15px 18px 16px;box-shadow:var(--shadow),var(--top-sheen);position:relative;overflow:hidden;
  transition:border-color .15s,box-shadow .15s}
.stat:hover{border-color:var(--border-strong)}
.stat[class*=" t-"]::before{content:"";position:absolute;left:0;right:0;top:0;height:2px;
  background:var(--k);opacity:.85}
.stat-k{display:flex;align-items:center;justify-content:space-between;gap:8px;
  font-size:12px;font-weight:500;color:var(--muted);margin-bottom:6px}
.stat-v{font-size:27px;font-weight:600;letter-spacing:-.03em;font-variant-numeric:tabular-nums;
  line-height:1.2;color:var(--text)}
.stat.t-danger .stat-v,.stat.t-success .stat-v,.stat.t-warn .stat-v{color:var(--k)}
.stat-h{font-size:11.5px;color:var(--faint);margin-top:6px;line-height:1.4}

/* breakdown bar */
.breakdown{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  padding:14px 18px;margin-bottom:20px;box-shadow:var(--shadow),var(--top-sheen)}
.card-body .breakdown{background:var(--surface-2);box-shadow:none;margin:0 0 14px}
.bd-title{font-size:12px;font-weight:600;color:var(--muted);margin-bottom:9px}
.bd-track{display:flex;gap:3px;height:8px;border-radius:999px;overflow:hidden;background:var(--surface-2)}
.bd-seg{display:block;min-width:4px;border-radius:3px;background:var(--k)}
.bd-legend{display:flex;flex-wrap:wrap;gap:10px 18px;margin-top:10px;font-size:12.5px}
.bd-item{display:inline-flex;align-items:center;gap:6px;color:var(--muted)}
.bd-lbl{color:var(--text-2)}
.bd-val{font-weight:600;color:var(--text);font-variant-numeric:tabular-nums}
.bd-pct{font:500 11.5px var(--mono);color:var(--faint);font-variant-numeric:tabular-nums}

/* horizontal bar chart */
.barchart{display:flex;flex-direction:column;gap:9px;margin:6px 0}
.bc-title{font-size:12px;font-weight:600;color:var(--muted);margin-bottom:2px}
.bc-row{display:grid;grid-template-columns:minmax(96px,180px) minmax(80px,1fr) auto;align-items:center;gap:12px;
  padding:3px 0;font-size:13px}
.bc-label{color:var(--text-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bc-track{height:8px;border-radius:999px;background:color-mix(in srgb,var(--text) 7%,transparent);overflow:hidden}
.bc-fill{height:100%;border-radius:999px;background:var(--k)}
.bc-val{display:flex;align-items:baseline;justify-content:flex-end;gap:8px;white-space:nowrap}
.bc-num{font:600 12.5px var(--mono);color:var(--text);font-variant-numeric:tabular-nums;text-align:right}
.bc-hint{font:400 11.5px var(--sans);color:var(--faint);min-width:54px;text-align:right}

/* sparkline */
.spark-wrap{display:inline-flex;align-items:center;vertical-align:middle}
.spark{display:block;overflow:visible}

/* callout */
.callout{border:1px solid color-mix(in srgb,var(--k) 22%,var(--border));
  border-left:3px solid var(--k);border-radius:11px;padding:14px 18px;margin-bottom:20px;
  background:color-mix(in srgb,var(--k) 5%,var(--surface));box-shadow:var(--top-sheen)}
.callout-head{display:flex;align-items:center;gap:8px;margin-bottom:5px}
.callout-title{font-size:13px;font-weight:600;color:var(--text)}
.callout-body{font-size:13.8px;color:var(--text-2)}
.callout-body .prose{font-size:13.8px}

/* facets */
.facets{display:flex;flex-direction:column;gap:9px;padding:12px 16px;margin-bottom:22px;
  background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  box-shadow:var(--shadow),var(--top-sheen)}
.facet{display:flex;align-items:center;gap:10px}
.facet-name{font-size:11.5px;font-weight:600;color:var(--faint);letter-spacing:.03em;
  min-width:58px;flex:none;text-transform:uppercase}
.facet-pills{display:flex;flex-wrap:wrap;gap:6px}
.pill{height:27px;padding:0 11px;border-radius:999px;border:1px solid var(--border);
  background:var(--surface-2);color:var(--muted);font:500 12.2px var(--sans);cursor:pointer;
  transition:border-color .12s,color .12s,background .12s}
.pill:hover{border-color:var(--border-strong);color:var(--text);background:var(--surface-hover)}
.pill.on{background:var(--ink-btn);border-color:var(--ink-btn);color:var(--ink-btn-fg)}

/* cards */
.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);
  box-shadow:var(--shadow),var(--top-sheen);margin-bottom:22px;scroll-margin-top:76px;
  transition:box-shadow .2s,border-color .2s;min-width:0;overflow:hidden}
.card:hover{border-color:var(--border-strong);box-shadow:var(--shadow-hover),var(--top-sheen)}
.card.hidden{display:none}
.card-head{padding:20px 24px 16px;border-bottom:1px solid var(--border-subtle)}
.card-head:last-child{border-bottom:0}
.card-head-top{display:flex;align-items:flex-start;justify-content:space-between;gap:14px}
.card-title{display:flex;align-items:center;gap:10px;flex-wrap:wrap;min-width:0}
.card-index{font:600 11.5px var(--mono);color:var(--muted);padding:2px 7px;border-radius:6px;
  background:var(--surface-2);border:1px solid var(--border);font-variant-numeric:tabular-nums;flex:none}
.card h2{margin:0;font-size:17px;font-weight:600;letter-spacing:-.015em;line-height:1.4;
  color:var(--text);word-break:break-word}
.card-body{padding:20px 24px 22px}
.card.compact{margin-bottom:0;border-radius:11px}
.card.compact .card-head{padding:13px 15px 10px}
.card.compact .card-body{padding:11px 15px 13px}
.card.compact h2{font-size:14px}
/* nested cards gain recessed surface depth */
.card .card{background:var(--surface-2);box-shadow:none;border-color:var(--border)}
.card .card:hover{background:var(--surface);border-color:var(--border-strong);box-shadow:var(--shadow)}
.meta{margin-top:6px;font:12px/1.5 var(--mono);color:var(--faint);word-break:break-all}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:11px}
.chip{display:inline-flex;align-items:center;gap:5px;padding:2px 9px;border-radius:7px;font-size:12px;
  color:var(--muted);background:var(--surface-2);border:1px solid var(--border)}
.chip b{color:var(--text);font-weight:600;font-variant-numeric:tabular-nums}
.badge{display:inline-flex;align-items:center;gap:5px;padding:2px 9px;border-radius:999px;
  font-size:11.5px;font-weight:600;letter-spacing:.01em;color:var(--k);
  background:var(--k-bg);border:1px solid color-mix(in srgb,var(--k) 22%,transparent);
  white-space:nowrap;flex:none}
.badge::before{content:"";width:5px;height:5px;border-radius:50%;background:var(--k)}
.section-title{margin:22px 0 12px;font-size:11px;font-weight:600;letter-spacing:.08em;
  text-transform:uppercase;color:var(--faint);display:flex;align-items:center;gap:10px}
.card-body>.section-title:first-child{margin-top:0}
.section-title::after{content:"";flex:1;height:1px;background:var(--border)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(var(--min,260px),1fr));gap:14px;margin-bottom:4px}
.grid .gallery img{height:auto;max-height:220px;max-width:100%}

/* tabs */
.tab-bar{display:flex;gap:4px;border-bottom:1px solid var(--border);margin:-4px 0 16px;overflow-x:auto;overflow-y:hidden}
.tab{position:relative;padding:8px 13px 10px;border:0;background:none;font:500 13px var(--sans);
  color:var(--muted);cursor:pointer;white-space:nowrap;border-radius:7px 7px 0 0;transition:color .14s,background .14s}
.tab:hover{color:var(--text);background:var(--surface-2)}
.tab.on{color:var(--text);font-weight:600}
.tab.on::after{content:"";position:absolute;left:10px;right:10px;bottom:0;height:2px;
  border-radius:2px 2px 0 0;background:var(--accent-ui)}

/* tables */
.table-cap{display:flex;align-items:center;justify-content:space-between;gap:12px;
  font-size:12.5px;color:var(--muted);margin:0 0 10px}
.table-rows{font:500 11.5px var(--mono);color:var(--faint);font-variant-numeric:tabular-nums}
.table-wrap{overflow:auto;max-height:70vh;border:1px solid var(--border);border-radius:10px;background:var(--surface)}
table.data{border-collapse:separate;border-spacing:0;width:100%;font-size:13.2px}
table.data th{position:sticky;top:0;z-index:2;background:var(--surface-2);text-align:left;
  border-bottom:1px solid var(--border);padding:0;white-space:nowrap}
table.data th.num{text-align:right}
.sort{all:unset;display:flex;align-items:center;gap:5px;width:100%;box-sizing:border-box;
  padding:9px 13px;cursor:pointer;font-size:11.5px;font-weight:600;color:var(--muted);
  letter-spacing:.03em;text-transform:uppercase;transition:color .12s}
th.num .sort{justify-content:flex-end}
.sort:hover,th[aria-sort] .sort{color:var(--text)}
.arrow::after{content:"↕";opacity:.3;font-size:10.5px}
th[aria-sort=ascending] .arrow::after{content:"↑";opacity:1;color:var(--accent-ui)}
th[aria-sort=descending] .arrow::after{content:"↓";opacity:1;color:var(--accent-ui)}
table.data td{padding:10px 13px;border-bottom:1px solid var(--border-subtle);vertical-align:middle;
  color:var(--text-2);word-break:break-word;max-width:520px;line-height:1.5}
table.data td:first-child{color:var(--text);font-weight:500}
table.data td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;
  font-family:var(--mono);font-size:12.5px;color:var(--text)}
table.data td.mono{font:12px var(--mono)}
.cell-code{display:inline-block;padding:2px 7px;border-radius:6px;background:var(--surface-2);
  border:1px solid var(--border);font:11.8px/1.45 var(--mono);color:var(--text-2)}
.log-line{display:block;font:12.4px/1.55 var(--mono);white-space:pre-wrap;word-break:break-word;color:var(--text)}
table.data td:has(.log-line){max-width:none;width:100%}
table.data tbody tr:hover td{background:color-mix(in srgb,var(--surface-2) 72%,transparent)}
table.data tr:last-child td{border-bottom:0}
table.data tr.tinted td{background:color-mix(in srgb,var(--k) 5.5%,transparent)}
table.data tr.tinted td:first-child{box-shadow:inset 3px 0 0 var(--k)}
table.data tr.tinted:hover td{background:color-mix(in srgb,var(--k) 9%,transparent)}
table.data tr.hidden{display:none}
table.data td .gallery{margin:0}table.data td .gallery img{height:56px}
.table-more{font-size:12px;color:var(--faint);margin-top:8px}
.meter{display:inline-flex;align-items:center;gap:9px;min-width:128px}
.meter-track{flex:1;height:6px;border-radius:999px;background:color-mix(in srgb,var(--text) 8%,transparent);
  overflow:hidden;min-width:64px}
.meter-fill{display:block;height:100%;border-radius:999px;background:var(--k)}
.meter-v{font:500 12px var(--mono);font-variant-numeric:tabular-nums;color:var(--text-2);min-width:38px;text-align:right}

/* timeline */
.timeline{position:relative;padding-left:26px}
.timeline::before{content:"";position:absolute;left:8px;top:15px;bottom:15px;width:2px;
  border-radius:2px;background:var(--border-strong)}
.block{position:relative;margin:0 0 12px;padding:13px 16px 14px;border-radius:11px;
  background:var(--surface-2);border:1px solid var(--border);border-left:3px solid var(--k)}
.block:last-child{margin-bottom:0}
.block::before{content:"";position:absolute;left:-26px;top:16px;width:12px;height:12px;border-radius:50%;
  background:var(--surface);border:2.5px solid var(--k);box-shadow:0 0 0 3px var(--surface)}
.block.t-danger,.block.t-highlight{background:color-mix(in srgb,var(--k) 6%,var(--surface));
  border-color:color-mix(in srgb,var(--k) 22%,var(--border));border-left-color:var(--k)}
.block .label{display:flex;align-items:center;gap:8px;margin-bottom:8px}
.block-tag{display:inline-flex;align-items:center;padding:1px 8px;border-radius:6px;
  font-size:11px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;
  color:var(--k);background:var(--k-bg);border:1px solid color-mix(in srgb,var(--k) 20%,transparent)}
.block .aside{margin-left:auto;font:500 11px var(--mono);font-variant-numeric:tabular-nums;
  color:var(--faint)}
.block-body{color:var(--text)}

/* text, markdown & code */
.prose{white-space:pre-wrap;word-break:break-word;font-size:14.2px;line-height:1.72;color:var(--text-2)}
.fade{color:var(--faint)}
.md{font-size:14.5px;line-height:1.75;color:var(--text-2)}
.md>*:first-child{margin-top:0}.md>*:last-child{margin-bottom:0}
.md h1,.md h2,.md h3,.md h4,.md h5,.md h6{color:var(--text);font-weight:600;letter-spacing:-.015em;
  line-height:1.35;margin:1.5em 0 .55em}
.md h1{font-size:22px;padding-bottom:8px;border-bottom:1px solid var(--border)}
.md h2{font-size:18px;padding-bottom:6px;border-bottom:1px solid var(--border-subtle)}
.md h3{font-size:15.5px}
.md p{margin:0 0 .9em}
.md ul,.md ol{margin:0 0 1em;padding-left:1.5em}
.md li{margin:.28em 0}
.md blockquote{margin:1em 0;padding:10px 16px;border-left:3px solid var(--accent-ui);
  background:var(--surface-2);border-radius:0 9px 9px 0;color:var(--muted)}
.md blockquote .inline-code{background:var(--surface)}
.md hr{border:0;height:1px;background:var(--border);margin:1.6em 0}
.md .inline-code{font:12.5px var(--mono);padding:1.5px 6px;border-radius:5px;
  background:var(--surface-2);border:1px solid var(--border);color:var(--text)}
.md .table-wrap{margin:1em 0}
table.md-table{border-collapse:collapse;width:100%;font-size:13.2px}
table.md-table th{background:var(--surface-2);text-align:left;font-weight:600;color:var(--text);
  padding:8px 12px;border-bottom:1px solid var(--border)}
table.md-table td{padding:8px 12px;border-bottom:1px solid var(--border-subtle)}
table.md-table tr:last-child td{border-bottom:0}

.codewrap{position:relative;margin-top:8px;border-radius:10px;border:1px solid var(--border);
  background:var(--surface-2);overflow:hidden}
.codebar{position:absolute;top:7px;right:8px;z-index:2;display:flex;align-items:center;gap:6px}
.code{margin:0;padding:13px 15px;font:12.5px/1.62 var(--mono);white-space:pre-wrap;
  word-break:break-word;overflow:auto;max-height:560px;color:var(--text)}
.block .codewrap{background:var(--surface)}
.lang{font:600 10px var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--faint);
  padding:2px 6px;border-radius:5px;background:var(--surface);border:1px solid var(--border)}
.copy{height:23px;padding:0 8px;border-radius:6px;border:1px solid var(--border);
  background:var(--surface);color:var(--muted);font:500 11px var(--sans);cursor:pointer;
  opacity:.65;transition:opacity .15s,color .15s,border-color .15s}
.codewrap:hover .copy,.copy:focus-visible{opacity:1}
.copy:hover{color:var(--text);border-color:var(--border-strong)}
.copy.ok{opacity:1;color:var(--success);border-color:color-mix(in srgb,var(--success) 40%,var(--border))}
.j-key{color:var(--accent)}.j-str{color:var(--success)}.j-num{color:var(--warn)}.j-lit{color:var(--info);font-weight:600}

.call{margin-top:8px;border:1px solid var(--border);border-radius:10px;background:var(--surface);overflow:hidden}
.call-head{display:flex;align-items:center;gap:8px;padding:8px 12px;font-size:12.5px;
  background:color-mix(in srgb,var(--accent) 5%,var(--surface));border-bottom:1px solid var(--border)}
.call-icon{display:inline-grid;place-items:center;width:21px;height:21px;border-radius:6px;
  color:var(--accent);background:var(--accent-bg);border:1px solid color-mix(in srgb,var(--accent) 22%,transparent)}
.call-icon .ic{width:13px;height:13px}
.call-name{font:600 12.5px var(--mono);color:var(--text)}
.call .aside{margin-left:auto;font:500 11px var(--mono);padding:1px 7px;border-radius:5px;
  background:var(--surface);border:1px solid var(--border);color:var(--muted);font-variant-numeric:tabular-nums}
.call .codewrap{margin:0;border:0;border-radius:0;background:transparent}

details>summary{list-style:none;cursor:pointer;user-select:none}
details>summary::-webkit-details-marker{display:none}
.more>summary{display:inline-flex;align-items:center;gap:6px;margin-top:7px;font-size:12.5px;
  font-weight:500;color:var(--accent-ui)}
.more>summary::before,.fold>summary::before{content:"";width:5.5px;height:5.5px;
  border-right:1.6px solid currentColor;border-bottom:1.6px solid currentColor;
  transform:rotate(-45deg);transition:transform .15s;margin-right:3px;flex:none}
details[open]>summary::before{transform:rotate(45deg)}
.more[open]>summary{margin-bottom:6px}
.fold{margin:10px 0 0;border:1px solid var(--border);border-radius:10px;background:var(--surface-2);overflow:hidden}
.block .fold{background:var(--surface)}
.fold>summary{display:flex;align-items:center;gap:7px;padding:9px 14px;font-size:12.8px;
  font-weight:500;color:var(--muted);transition:color .12s,background .12s}
.fold>summary:hover{color:var(--text);background:color-mix(in srgb,var(--surface-hover) 50%,transparent)}
.fold-body{padding:2px 14px 14px}

.kv{border-collapse:collapse;font-size:13px;width:100%;margin-top:2px}
.kv tr{border-bottom:1px solid var(--border-subtle)}
.kv tr:last-child{border-bottom:0}
.kv th{text-align:left;font-weight:500;color:var(--muted);padding:7px 18px 7px 0;
  white-space:nowrap;vertical-align:top;width:1%}
.kv td{padding:7px 0;font-family:var(--mono);font-size:12.5px;color:var(--text);word-break:break-all}

/* images & compare */
.gallery{display:flex;flex-wrap:wrap;gap:14px;margin-top:8px}
.gallery:first-child{margin-top:0}
.gallery figure{margin:0;display:flex;flex-direction:column;min-width:0}
.fig-frame{border-radius:10px;border:1px solid var(--border);overflow:hidden;background:var(--surface-2);
  display:flex;align-items:center;justify-content:center;transition:transform .18s,box-shadow .18s,border-color .18s}
.fig-frame:hover{transform:translateY(-2px);border-color:var(--border-strong);box-shadow:var(--shadow-hover)}
.gallery img{display:block;height:var(--thumb,168px);width:auto;max-width:300px;object-fit:contain;cursor:zoom-in;
  background:repeating-conic-gradient(color-mix(in srgb,var(--text) 4%,transparent) 0 25%,transparent 0 50%) 0 0/14px 14px}
.gallery figcaption{margin-top:6px;font:11.5px var(--mono);color:var(--faint);max-width:300px;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.gallery.hero{margin:4px 0 12px}
.gallery.hero figure{width:100%}
.gallery.hero .fig-frame{width:100%}
.gallery.hero img{width:100%;height:auto;max-height:560px;max-width:100%}

.compare{display:grid;grid-template-columns:repeat(var(--cols,2),minmax(0,1fr));gap:16px}
.compare .col{min-width:0;border:1px solid var(--border);border-radius:11px;background:var(--surface-2);
  overflow:hidden;display:flex;flex-direction:column}
.compare .col-head{display:flex;align-items:center;gap:8px;padding:10px 14px;
  background:var(--surface);border-bottom:1px solid var(--border)}
.compare .col-idx{display:inline-grid;place-items:center;width:19px;height:19px;border-radius:6px;
  font:600 11px var(--mono);color:var(--muted);background:var(--surface-2);border:1px solid var(--border)}
.compare .col-title{font-size:12.5px;font-weight:600;letter-spacing:.01em;color:var(--text)}
.compare .col-body{padding:14px;display:flex;flex-direction:column;gap:12px}
.compare .gallery{margin:0}
.compare .gallery figure,.compare .gallery .fig-frame{width:100%}
.compare .gallery img{width:100%;height:auto;max-height:420px;max-width:100%}
.compare .gallery figcaption{max-width:none}

/* lightbox */
.lightbox{position:fixed;inset:0;z-index:100;display:flex;flex-direction:column;align-items:center;
  justify-content:center;gap:14px;padding:24px;
  background:rgba(9,10,14,.92);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);
  animation:fade .15s ease-out}
.lightbox[hidden]{display:none}
.lightbox img{display:block;max-width:88vw;max-height:78vh;width:auto;height:auto;border-radius:11px;
  box-shadow:0 24px 72px rgba(0,0,0,.6);background:var(--surface)}
.lightbox img.is-svg{width:min(78vw,960px);max-height:78vh;object-fit:contain}
.lb-bar{display:inline-flex;align-items:center;gap:12px;padding:6px 14px;border-radius:999px;
  background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.12);
  font:12.5px var(--mono);color:#e4e7ee;max-width:86vw}
.lb-cap{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lb-pos{color:#9ca3b3;font-variant-numeric:tabular-nums;flex:none}
.lb-close,.lb-nav{position:absolute;width:40px;height:40px;border-radius:50%;
  border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.08);color:#fff;
  display:grid;place-items:center;cursor:pointer;transition:background .14s,transform .14s}
.lb-close:hover,.lb-nav:hover{background:rgba(255,255,255,.18)}
.lb-close{top:18px;right:22px}
.lb-nav{top:50%;transform:translateY(-50%)}
.lb-prev{left:20px}.lb-next{right:20px}
.lb-nav[hidden]{display:none}
@keyframes fade{from{opacity:0}to{opacity:1}}

/* empty & footer */
.empty{padding:64px 20px;text-align:center;color:var(--faint);font-size:14px}
.empty-ic{font-size:28px;line-height:1;margin-bottom:8px;opacity:.5}
.foot{margin:40px 0 8px;padding-top:18px;border-top:1px solid var(--border);
  display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 18px;
  font-size:12px;color:var(--faint)}
.keys{font-family:var(--mono);font-size:11.5px;opacity:.85}

/* responsive */
@media (max-width:980px){
  :root{--pad-x:18px}
  .layout{grid-template-columns:minmax(0,1fr);gap:20px}
  .toc-rail{display:none}
  #hv-search{width:168px}
  #hv-expand{display:none}
}
@media (max-width:720px){
  .compare{grid-template-columns:minmax(0,1fr)}
  .page-head h1{font-size:22px}
  .card-head{padding:16px 18px 14px}
  .card-body{padding:16px 18px 18px}
  .bc-row{grid-template-columns:minmax(80px,120px) minmax(60px,1fr) auto}
  .facet{flex-direction:column;align-items:flex-start;gap:6px}
  .foot{flex-direction:column;text-align:center}
  #hv-search{width:136px}
  .lb-prev{left:10px}.lb-next{right:10px}
}
@media print{
  .topbar,.toc-rail,.copy,.facets{display:none!important}
  body{background:#fff;color:#111}
  .layout{display:block;padding:0;max-width:none}
  .card{box-shadow:none;break-inside:avoid;border-color:#ddd}
  .table-wrap{max-height:none;overflow:visible}
}
"""

JS = r"""
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = document.documentElement;

  // theme toggle without transition flicker
  $("#hv-theme").onclick = () => {
    root.classList.add("hv-switching");
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    void root.offsetHeight;
    root.classList.remove("hv-switching");
    try { localStorage.setItem("hv-theme", root.dataset.theme); } catch (_) {}
  };

  // topbar scroll elevation
  const topbar = $("#hv-topbar");
  const syncTopbar = () => topbar && topbar.classList.toggle("scrolled", window.scrollY > 14);
  window.addEventListener("scroll", syncTopbar, {passive: true});
  syncTopbar();

  // copy buttons
  $$(".codewrap").forEach(w => {
    const bar = $(".codebar", w) || w;
    const b = document.createElement("button");
    b.className = "copy"; b.type = "button"; b.textContent = "__COPY__";
    b.onclick = async () => {
      const value = $("pre", w).innerText;
      let copied = false;
      try { await navigator.clipboard.writeText(value); copied = true; } catch (_) {
        // LAN HTTP is not a secure context; use the browser's legacy copy path.
        const area = document.createElement("textarea"); area.value = value;
        area.style.cssText = "position:fixed;opacity:0"; document.body.appendChild(area);
        area.select();
        try { copied = document.execCommand("copy"); } catch (_) {}
        area.remove(); b.focus();
      }
      if (copied) {
        b.textContent = "__COPIED__"; b.classList.add("ok");
        setTimeout(() => { b.textContent = "__COPY__"; b.classList.remove("ok"); }, 1200);
      } else {
        const selection = window.getSelection(), range = document.createRange();
        range.selectNodeContents($("pre", w)); selection.removeAllRanges(); selection.addRange(range);
      }
    };
    bar.appendChild(b);
  });

  // expand / collapse all
  const ex = $("#hv-expand"); let open = false;
  ex.onclick = () => { open = !open; $$("details").forEach(d => d.open = open);
    ex.textContent = open ? "__COLLAPSE_ALL__" : "__EXPAND_ALL__"; };

  // tabs
  $$(".tab").forEach(t => t.onclick = () => {
    const bar = t.parentElement;
    $$(".tab", bar).forEach(x => { x.classList.toggle("on", x === t); document.getElementById(x.dataset.tab).hidden = x !== t; });
  });

  // sortable tables
  $$("table.data").forEach(tbl => $$("th", tbl).forEach((th, col) => $(".sort", th).onclick = () => {
    const dir = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
    $$("th", tbl).forEach(x => x.removeAttribute("aria-sort")); th.setAttribute("aria-sort", dir);
    const body = tbl.tBodies[0], rows = [...body.rows], s = dir === "ascending" ? 1 : -1;
    const val = r => r.cells[col]?.dataset.v ?? "";
    rows.sort((a, b) => { const x = val(a), y = val(b), nx = parseFloat(x), ny = parseFloat(y);
      if (x === "" && y !== "") return 1; if (y === "" && x !== "") return -1;
      return (!isNaN(nx) && !isNaN(ny) && /^-?[\d.eE+-]+$/.test(x) && /^-?[\d.eE+-]+$/.test(y))
        ? s * (nx - ny) : s * x.localeCompare(y, undefined, {numeric: true}); });
    rows.forEach(r => body.appendChild(r));
  }));

  // filtering: search (cards + table rows) and facets (cards)
  const allCards = $$(".card"), cards = allCards.filter(c => !$(".card", c)),
        containers = allCards.filter(c => $(".card", c)),
        rows = $$("tr[data-row]"), q = $("#hv-search"),
        searchBox = q.closest(".search-box"),
        count = $("#hv-count"), empty = $("#hv-empty");
  const tocFor = id => $(`.toc a[href="#${CSS.escape(id)}"]`);
  const sel = {};  // group -> Set(values)
  $$(".facet").forEach(f => { const g = f.dataset.group; sel[g] = new Set();
    $$(".pill", f).forEach(p => p.onclick = () => {
      const v = p.dataset.val;
      if (!v) sel[g].clear(); else sel[g].has(v) ? sel[g].delete(v) : sel[g].add(v);
      $$(".pill", f).forEach(x => x.classList.toggle("on", x.dataset.val ? sel[g].has(x.dataset.val) : !sel[g].size));
      apply();
    }); });
  const facetOk = c => {
    const tags = [];
    for (let node = c; node; node = node.parentElement?.closest(".card")) {
      tags.push(...(node.dataset.tags || "").split("|"));
    }
    return Object.entries(sel).every(([g, vs]) => !vs.size || [...vs].some(v => tags.includes(`${g}:${v}`)));
  };
  function apply() {
    const term = q.value.trim().toLowerCase(); let n = 0;
    searchBox?.classList.toggle("has-val", !!q.value);
    cards.forEach(c => { const hit = facetOk(c) && (!term || c.textContent.toLowerCase().includes(term));
      c.classList.toggle("hidden", !hit); tocFor(c.id)?.classList.toggle("hidden", !hit); n += hit; });
    // Wrappers around grids must remain visible when a descendant matches a facet.
    containers.slice().reverse().forEach(c => {
      const hit = $$(".card", c).some(child => !child.classList.contains("hidden"));
      c.classList.toggle("hidden", !hit); tocFor(c.id)?.classList.toggle("hidden", !hit);
    });
    rows.forEach(r => r.classList.toggle("hidden", !!term && !r.textContent.toLowerCase().includes(term)));
    const filtered = !!(term || Object.values(sel).some(s => s.size));
    count.textContent = filtered ? `${n} / ${cards.length} __ITEMS__` : `${cards.length} __ITEMS__`;
    count.classList.toggle("filtered", filtered);
    empty.hidden = n > 0;
  }
  let t; q.oninput = () => { clearTimeout(t); t = setTimeout(apply, 120); };
  apply();

  // active TOC entry
  if ($(".toc")) {
    const activateToc = id => {
      $$(".toc a.active").forEach(a => a.classList.remove("active"));
      const a = id ? tocFor(id) : $(".toc a:not(.hidden)");
      if (a && !a.classList.contains("hidden")) { a.classList.add("active"); }
    };
    activateToc(null);
    if ("IntersectionObserver" in window) {
      const io = new IntersectionObserver(es => es.forEach(e => {
        if (e.isIntersecting) {
          activateToc(e.target.id);
          const a = tocFor(e.target.id);
          if (a) a.scrollIntoView({block: "nearest"});
        }
      }), {rootMargin: "-82px 0px -65% 0px"});
      allCards.forEach(c => { if (tocFor(c.id)) io.observe(c); });
    }
  }

  // lightbox
  const lb = $("#hv-lb"), lbImg = $("img", lb), lbCap = $(".lb-cap", lb), lbPos = $(".lb-pos", lb),
        lbPrev = $(".lb-prev", lb), lbNext = $(".lb-next", lb);
  let group = [], idx = 0;
  const show = i => {
    idx = (i + group.length) % group.length;
    const im = group[idx];
    const src = im.dataset.full || im.src;
    lbImg.src = src;
    lbImg.classList.toggle("is-svg", /\.svg(?:$|[?#])/i.test(src));
    lbCap.textContent = im.dataset.caption || "";
    lbPos.textContent = `${idx + 1} / ${group.length}`;
    const multi = group.length > 1;
    lbPrev.hidden = !multi; lbNext.hidden = !multi;
  };
  document.addEventListener("click", e => {
    const im = e.target.closest(".gallery img"); if (!im) return;
    group = $$(".gallery img", im.closest(".card") || document); show(group.indexOf(im)); lb.hidden = false;
  });
  lbPrev.onclick = e => { e.stopPropagation(); show(idx - 1); };
  lbNext.onclick = e => { e.stopPropagation(); show(idx + 1); };
  lb.onclick = e => { if (e.target !== lbImg && !e.target.closest(".lb-nav,.lb-bar")) lb.hidden = true; };

  // keyboard
  const visible = () => cards.filter(c => !c.classList.contains("hidden"));
  document.addEventListener("keydown", e => {
    if (!lb.hidden) { if (e.key === "Escape") lb.hidden = true;
      if (e.key === "ArrowRight") show(idx + 1); if (e.key === "ArrowLeft") show(idx - 1); return; }
    if (e.target.matches("input,textarea")) { if (e.key === "Escape") { q.value = ""; apply(); q.blur(); } return; }
    if (e.key === "/") { e.preventDefault(); q.focus(); return; }
    if (e.key === "j" || e.key === "k") {
      const vs = visible(), y = window.scrollY + 96;
      let i = e.key === "j" ? vs.findIndex(c => c.offsetTop > y + 5)
                            : vs.map(c => c.offsetTop < y - 5).lastIndexOf(true);
      if (i === -1) i = e.key === "j" ? vs.length - 1 : 0;
      vs[i]?.scrollIntoView({behavior: "smooth"});
    }
  });
})();
"""
