#!/usr/bin/env python3
"""Zero-code dashboard for common file types, built with viewer_kit.

    quick_view.py INPUT [--out PAGE.html] [--title T] [--lang zh|en] [--limit N]

INPUT may be:
  .csv / .tsv            sortable table (+ image thumbnails for image-path cells)
  .json / .jsonl         flat records -> table; nested records -> one card each,
                         with facets for low-cardinality fields and status from
                         status/pass/success-like fields
  .log / .txt / .out     log table, rows tinted by level, level counts on top
  .md                    safely rendered Markdown document
  a directory            images grouped by sub-directory + file listing
  an image file          the image

The page is written next to the input by default (so relative image paths
resolve); serve that directory with serve_viewer.py. For anything this doesn't
render well, write a build script with viewer_kit instead.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import shlex
from collections import Counter, deque
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import viewer_kit as vk  # noqa: E402

IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".avif"}
CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".sh", ".bash", ".zsh", ".yaml", ".yml",
            ".toml", ".ini", ".cfg", ".sql", ".css", ".html", ".xml", ".go", ".rs", ".java",
            ".c", ".cpp", ".h", ".rb", ".php"}
TITLE_KEYS = ("title", "name", "prompt", "Prompt", "question", "query", "instruction",
              "input", "text", "case_id", "id", "ID")
STATUS_KEYS = ("status", "result", "verdict", "pass", "passed", "success", "ok", "correct", "label")
GOOD = {"ok", "pass", "passed", "success", "succeeded", "true", "correct", "done", "completed", "yes", "1"}
BAD = {"fail", "failed", "failure", "error", "false", "wrong", "incorrect", "timeout", "crash", "no", "0"}
WARN = {"warn", "warning", "partial", "skipped", "skip", "pending", "unknown", "running"}
LEVEL = re.compile(r"\b(CRITICAL|FATAL|ERROR|WARN(?:ING)?|INFO|DEBUG|TRACE)\b")
LEVEL_TONE = {"CRITICAL": "danger", "FATAL": "danger", "ERROR": "danger", "WARN": "warn",
              "WARNING": "warn", "INFO": "info", "DEBUG": "muted", "TRACE": "muted"}

QV_TEXT = {
    "zh": {
        "records": "记录数", "fields": "字段数", "ok": "通过", "fail": "失败",
        "warn": "警告", "other": "其他", "pass_rate": "通过率", "status_dist": "状态分布",
        "rows": "行", "columns": "列", "lines": "总行数", "level_dist": "日志级别分布",
        "showing_last": "当前展示末尾 {n} 行", "col_level": "级别", "col_line": "日志内容",
        "images": "图片", "img_folders": "含图目录", "other_files": "其他文件",
        "files": "文件列表", "col_path": "路径", "col_type": "类型",
        "col_size": "大小", "col_modified": "修改时间", "chars": "{n} 字符",
        "record_n": "记录 {n}",
    },
    "en": {
        "records": "records", "fields": "fields", "ok": "ok", "fail": "fail",
        "warn": "warn", "other": "other", "pass_rate": "pass rate", "status_dist": "status distribution",
        "rows": "rows", "columns": "columns", "lines": "lines", "level_dist": "log level distribution",
        "showing_last": "showing last {n}", "col_level": "level", "col_line": "line",
        "images": "images", "img_folders": "folders with images", "other_files": "other files",
        "files": "files", "col_path": "path", "col_type": "type",
        "col_size": "size", "col_modified": "modified", "chars": "{n} chars",
        "record_n": "record {n}",
    },
}


def _t(key: str) -> str:
    lang = "zh" if vk.UI.get("items") == vk.UI_TEXT["zh"]["items"] else "en"
    return QV_TEXT[lang][key]


def status_of(value) -> str | None:
    s = str(value).strip().lower()
    if s in GOOD:
        return "ok"
    if s in BAD:
        return "fail"
    if s in WARN:
        return "warn"
    return None


def image_path(value, base: Path) -> Path | None:
    if not isinstance(value, str) or len(value) > 1024 or Path(value).suffix.lower() not in IMG_EXT:
        return None
    p = Path(value)
    p = p if p.is_absolute() else base / p
    return p if p.exists() else None


def is_scalar(v) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


# --------------------------------------------------------------------- records

def load_records(path: Path, limit: int) -> list:
    if path.suffix.lower() == ".jsonl":
        out = []
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    out.append(json.loads(line))
                    if len(out) >= limit:
                        break
        return out
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        # {"items": [...]} style: use the biggest list of dicts if there is one
        lists = [v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if lists:
            return max(lists, key=len)[:limit]
        return [data]
    return data[:limit] if isinstance(data, list) else [{"value": data}]


def records_page(path: Path, root: Path, recs: list, title: str) -> str:
    dicts = [r if isinstance(r, dict) else {"value": r} for r in recs]
    keys = list(dict.fromkeys(k for r in dicts for k in r))
    flat = all(is_scalar(r.get(k)) for r in dicts for k in keys)
    base = path.parent

    # status / facet candidates
    status_key = next((k for k in keys if k in STATUS_KEYS or str(k).lower() in STATUS_KEYS), None)
    statuses = [status_of(r.get(status_key)) if status_key else None for r in dicts]
    facet_keys = []
    for k in keys:
        vals = [r.get(k) for r in dicts if isinstance(r.get(k), (str, bool))]
        distinct = set(map(str, vals))
        if len(dicts) >= 4 and 2 <= len(distinct) <= 8 and len(vals) >= 0.8 * len(dicts) \
                and all(len(v) <= 40 for v in distinct):
            facet_keys.append(k)
    facet_keys = facet_keys[:4]

    stats = [(_t("records"), len(dicts)), (_t("fields"), len(keys))]
    summary_parts = []
    if status_key:
        c = Counter(statuses)
        stats += [(_t("ok"), c["ok"], "ok"), (_t("fail"), c["fail"], "fail")]
        if c["warn"]:
            stats.append((_t("warn"), c["warn"], "warn"))
        judged = c["ok"] + c["fail"]
        if judged:
            rate = c["ok"] / judged
            stats.append((_t("pass_rate"), f"{rate:.1%}", "ok" if rate >= 0.8 else "warn" if rate >= 0.5 else "fail"))
        segs = [(_t("ok"), c["ok"], "ok"), (_t("warn"), c["warn"], "warn"),
                (_t("fail"), c["fail"], "fail"), (_t("other"), c[None], "muted")]
        if sum(x[1] for x in segs[:3]) > 0:
            summary_parts.append(vk.breakdown(segs, title=_t("status_dist")))
    summary = vk.raw(vk.stat_row(stats) + "".join(summary_parts))

    if flat and len(keys) <= 40:
        cols = keys
        rows = []
        for r in dicts:
            row = []
            for k in cols:
                v = r.get(k)
                img = image_path(v, base)
                if img:
                    row.append(vk.gallery([(img, "")], root, size=64))
                elif k == status_key and status_of(v):
                    row.append(vk.badge(v, status_of(v)))
                else:
                    row.append(v)
            rows.append(row)
        body = vk.table(cols, rows, max_rows=len(rows),
                        row_kinds=[("fail" if s == "fail" else "warn" if s == "warn" else "") for s in statuses])
        card = vk.card("table", "", path.name, body, chips=[(_t("rows"), len(dicts)), (_t("columns"), len(cols))])
        return vk.page(title, [card], subtitle=str(path), summary_html=summary, wide=True)

    cards, toc = [], []
    for n, r in enumerate(dicts, 1):
        title_key = next((k for k in TITLE_KEYS if isinstance(r.get(k), str) and r.get(k).strip()), None)
        head = (r[title_key].strip().splitlines()[0][:120] if title_key else _t("record_n").format(n=n))
        imgs, scalars, nested = [], [], []
        for k, v in r.items():
            if k == title_key and len(str(v)) <= 120:
                continue
            found = [image_path(x, base) for x in (v if isinstance(v, list) else [v])]
            found = [p for p in found if p]
            if found:
                imgs += [(p, f"{k}") for p in found]
            elif is_scalar(v) and len(str(v)) <= 200:
                scalars.append((k, vk.badge(v, status_of(v)) if k == status_key and status_of(v) else v))
            else:
                nested.append((k, v))
        body = vk.gallery(imgs, root, hero=len(imgs) == 1)
        if title_key and len(str(r[title_key])) > 120:
            body += vk.text(r[title_key], 800)
        if scalars:
            body += vk.kv(scalars)
        for k, v in nested:
            body += vk.section(k) + (vk.text(v, 800) if isinstance(v, str) else vk.code(v, 1500))
        status = statuses[n - 1]
        tags = [f"{k}:{r.get(k)}" for k in facet_keys if r.get(k) is not None]
        anchor = f"r{n}"
        meta = f"{title_key} · #{n}" if title_key else ""
        cards.append(vk.card(anchor, f"#{n}", head, body, meta=meta, status=status, tags=tags,
                             chips=[(_t("fields"), len(r))]))
        toc.append((anchor, head[:40], status))
    facets = [(k, sorted({str(r.get(k)) for r in dicts if r.get(k) is not None})) for k in facet_keys]
    return vk.page(title, cards, toc=toc if len(cards) > 1 else (), subtitle=str(path),
                   summary_html=summary, facets=facets)


# --------------------------------------------------------------------- tables / logs / text

def csv_page(path: Path, root: Path, title: str, limit: int) -> str:
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=delim)
        fields = reader.fieldnames or []
        if not fields or any(not field.strip() for field in fields) or len(set(fields)) != len(fields):
            raise ValueError("CSV/TSV needs nonempty, unique column names")
        recs = []
        for _, row in zip(range(limit), reader):
            if None in row:
                raise ValueError(f"CSV/TSV row {reader.line_num} has more cells than the header")
            recs.append(row)
    for r in recs:  # numbers sort as numbers
        for k, v in r.items():
            try:
                # Preserve identifiers such as 00123; parse only unambiguous numbers.
                if re.fullmatch(r"-?(?:0|[1-9]\d*)", v or ""):
                    r[k] = int(v)
                elif re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)(?:e[-+]?\d+)?|-?(?:0|[1-9]\d*)e[-+]?\d+", v or "", re.I):
                    r[k] = float(v)
            except (TypeError, ValueError):
                pass
    return records_page(path, root, recs, title)


def log_page(path: Path, root: Path, title: str, limit: int) -> str:
    lines = deque(maxlen=limit)
    total = 0
    with path.open(encoding="utf-8", errors="replace") as stream:
        for total, line in enumerate(stream, 1):
            lines.append((total, line.rstrip("\r\n")))
    start = max(0, total - limit)  # logs: the tail matters most
    rows, kinds, counts = [], [], Counter()
    for i, line in lines:
        m = LEVEL.search(line[:200])
        level = m.group(1) if m else ""
        counts[level or "—"] += 1
        t = LEVEL_TONE.get(level, "")
        rows.append([i, vk.badge(level, t) if level else "", vk.raw(f'<span class="log-line">{vk.esc(line)}</span>')])
        kinds.append("fail" if t == "danger" else "warning" if t == "warn" else "")
    ordered_levels = ("CRITICAL", "FATAL", "ERROR", "WARNING", "WARN", "INFO", "DEBUG", "TRACE")
    stats = [(_t("lines"), total)] + [(lv, counts[lv], LEVEL_TONE.get(lv, "muted"))
                                      for lv in ordered_levels if counts[lv]]
    segs = [(lv, counts[lv], LEVEL_TONE.get(lv, "muted")) for lv in ordered_levels if counts[lv]]
    if counts["—"] and segs:
        segs.append((_t("other"), counts["—"], "muted"))
    summary = vk.raw(vk.stat_row(stats) + (vk.breakdown(segs, title=_t("level_dist")) if segs else ""))
    shown = _t("showing_last").format(n=f"{len(rows):,}") if start else ""
    body = vk.table(["#", _t("col_level"), _t("col_line")], rows, row_kinds=kinds, max_rows=limit)
    card = vk.card("log", "", path.name, body, meta=shown, chips=[(_t("lines"), total)])
    return vk.page(title, [card], subtitle=str(path), summary_html=summary, wide=True)


def text_page(path: Path, root: Path, title: str) -> str:
    content = path.read_text(encoding="utf-8", errors="replace")
    ext = path.suffix.lower()
    if ext in (".md", ".markdown"):
        body = vk.markdown(content)
    elif ext in CODE_EXT:
        body = vk.code(content, limit=10**9, lang=ext.lstrip("."))
    else:
        body = vk.text(content, 10**9)
    card = vk.card("doc", "", path.name, body, meta=_t("chars").format(n=f"{len(content):,}"))
    return vk.page(title, [card], subtitle=str(path))


# --------------------------------------------------------------------- directories

def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _file_tone(ext: str) -> str:
    if ext in ("json", "jsonl", "csv", "tsv"):
        return "info"
    if ext in ("log", "err"):
        return "warn"
    if ext in ("md", "txt", "html"):
        return "success"
    return "muted"


def dir_page(path: Path, root: Path, title: str, limit: int, out: Path) -> str:
    groups: dict[Path, list[Path]] = {}
    files = []
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            p = Path(dirpath) / name
            if p.resolve() == out.resolve():
                continue
            if p.suffix.lower() in IMG_EXT:
                if "_thumb" in p.stem:
                    continue
                groups.setdefault(Path(dirpath), []).append(p)
            else:
                files.append(p)
            if sum(map(len, groups.values())) + len(files) >= limit:
                break
        if sum(map(len, groups.values())) + len(files) >= limit:
            break

    def thumb(p: Path):
        t = p.with_name(p.stem + "_thumb.jpg")
        return t if t.exists() else None

    cards, toc = [], []
    for n, (d, imgs) in enumerate(sorted(groups.items()), 1):
        label = str(d.relative_to(path)) if d != path else "."
        anchor = f"d{n}"
        body = vk.gallery([(p, p.name, thumb(p)) for p in imgs], root)
        cards.append(vk.card(anchor, "", label, body, chips=[(_t("images"), len(imgs))]))
        toc.append((anchor, label))
    if files:
        rows = []
        for p in files:
            ext = p.suffix.lstrip(".").lower()
            st = p.stat()
            rows.append([
                vk.link(vk.rel(p, root), str(p.relative_to(path))),
                vk.badge(ext, _file_tone(ext)) if ext else "—",
                vk.raw(f'<span data-v="{st.st_size}">{human(st.st_size)}</span>'),
                datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            ])
        cards.append(vk.card("files", "", _t("files"),
                             vk.table([_t("col_path"), _t("col_type"), _t("col_size"), _t("col_modified")],
                                      rows, max_rows=limit),
                             chips=[(_t("files"), len(files))]))
        toc.append(("files", _t("files")))
    n_img = sum(map(len, groups.values()))
    summary = vk.stat_row([(_t("images"), n_img), (_t("img_folders"), len(groups)), (_t("other_files"), len(files))])
    return vk.page(title, cards, toc=toc if len(toc) > 1 else (), subtitle=str(path), summary_html=summary)


# --------------------------------------------------------------------- main

def _positive_limit(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("--limit must be positive")
    return value


def _looks_like_log(path):
    with path.open(encoding="utf-8", errors="replace") as stream:
        return LEVEL.search(stream.read(20000))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("--out", type=Path, help="output HTML (default: next to the input)")
    ap.add_argument("--title")
    ap.add_argument("--lang", default="zh", choices=["zh", "en"])
    ap.add_argument("--limit", type=_positive_limit, default=2000, help="max records / lines / files (default 2000)")
    args = ap.parse_args()

    src = args.input.expanduser().resolve()
    if not src.exists():
        sys.exit(f"not found: {src}")
    vk.set_lang(args.lang)
    root_default = src if src.is_dir() else src.parent
    out = (args.out or root_default / f"{src.stem if src.is_file() else 'index'}.view.html").expanduser().resolve()
    if out == src:
        ap.error("--out must not overwrite the input")
    root = out.parent
    title = args.title or src.name
    ext = src.suffix.lower()

    if src.is_dir():
        html = dir_page(src, root, title, args.limit, out)
    elif ext in (".json", ".jsonl"):
        html = records_page(src, root, load_records(src, args.limit), title)
    elif ext in (".csv", ".tsv"):
        html = csv_page(src, root, title, args.limit)
    elif ext in (".log", ".out", ".err") or (ext == ".txt" and _looks_like_log(src)):
        html = log_page(src, root, title, args.limit)
    elif ext in IMG_EXT:
        html = vk.page(title, [vk.card("img", "", src.name, vk.gallery([(src, src.name)], root, hero=True))])
    else:
        html = text_page(src, root, title)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out}")
    print(f"selection: up to {args.limit} records/files, or the last {args.limit} log lines; counts describe the loaded selection")
    command = [sys.executable, str(Path(__file__).with_name("serve_viewer.py")),
               "--dir", str(root), "--page", out.name]
    print("serve with: " + " ".join(shlex.quote(part) for part in command))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        sys.exit(f"cannot build view: {exc}")
