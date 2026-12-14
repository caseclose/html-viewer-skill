---
name: html-viewer
description: Build and serve local HTML views of data, logs, images, evaluation results, and traces. Use for requests such as “用网页展示”, “起个 HTTP 服务看看”, or a local dashboard; also list or stop existing viewers. Supports loopback and LAN URLs, optional session keys, and no external upload. Not for deploying a public website.
---

# HTML viewer

Turn local content into a readable, interactive page using Python 3.8+ and the
standard library. Locate `scripts/` relative to this file, independent of the
installation directory. Quote filesystem paths in shell commands.

## Choose the view

Inspect representative records and the user's question before choosing a layout.
Identify the record unit, outcome fields, long/nested values, and local assets.

For CSV/TSV, JSON/JSONL, logs, text, images, or a directory, use:

```bash
python3 "$SKILL_DIR/scripts/quick_view.py" "<input>" --lang zh --limit 2000
```

The output defaults to `<input-stem>.view.html` next to a file, or
`index.view.html` inside a directory. The command prints the exact serve command.
`--out`, `--title`, and `--lang en` customize output. JSON/CSV select the first N
records, logs the last N lines, and directories at most N files; displayed counts
and rates describe that selection. Markdown renders headings, lists, quotes,
tables, and fenced code safely with raw HTML escaped.

For comparisons, joined sources, or ordered traces, write a reproducible build
script beside the output and import `viewer_kit` from this skill's `scripts/`.
Read [references/page-recipe.md](references/page-recipe.md) for the API and
examples. Use a custom build directly when quick_view cannot express the task.
Do not modify the installed skill just to style one report.

## Make the first screen useful

- Put the requested conclusion and relevant counts/metrics first (`callout` +
  `stat_row` + `breakdown` when outcomes split into categories). Identify any
  sampling, truncation, missing records, or incomplete runs.
- Use a sortable table (with `meter` / `sparkline` / `badge`) for comparable
  rows, `bar_chart` for ranked metrics, cards for heterogeneous records, stable
  columns for A/B comparisons, and a timeline for ordered events.
- Give cards readable titles; keep identifiers and paths in metadata. Add facets
  where they genuinely narrow the data.
- Collapse raw JSON, long prompts, and secondary configuration with `fold`.
  Leave primary results visible. Omit empty sections and move constant fields
  out of tables.
- Use existing thumbnails and linked assets. The kit embeds CSS/JS and needs no
  CDN; images remain separate files. For custom charts beyond `bar_chart`,
  `breakdown`, and `sparkline`, embed locally generated SVG or another local
  asset; no additional skill is required.

## Design discipline (avoid generic AI styling)

- **Always build with `viewer_kit` instead of hand-writing standalone HTML/CSS
  from scratch.** The kit already encodes the surface hierarchy, typography,
  alignment, and light/dark themes. If a report needs a small domain widget
  (such as a heatmap or overlay), pass scoped `extra_css=` to `page()` using the
  kit's CSS variables (`--surface`, `--surface-2`, `--border`, `--text`,
  `--muted`, `--info`, `--success`, `--warn`, `--danger`) rather than hardcoded
  hex colours or theme overrides.
- **Keep colour restrained (90% neutral, semantic colour only for meaning).**
  Leave neutral KPI tiles (`total`, `models`, `duration`) untoned (`""`);
  reserve `ok`/`warn`/`fail` strictly for real outcomes or thresholds. Never
  flood neutral blocks with rainbow pastel fills, purple/indigo gradients, or
  glowing glassmorphism.
- **No decorative emoji or raw Unicode icons in UI chrome.** Do not prefix card
  titles, KPI labels, tabs, chips, or badges with `🚀`, `📊`, `✅`, `❌`, etc.
  Use concise plain labels and `viewer_kit`'s built-in status badges and dots.
- **No filler copy or badge clutter.** Do not put promotional hero banners or
  hollow slogans above the data; lead with factual scope and findings. Keep
  header `chips` concise (typically ≤ 5 per card) and place longer metadata in
  `kv()` or `fold()`.
- **Make custom SVGs theme-safe and sized.** Give inline/file SVGs an explicit
  `viewBox` and readable proportions, and style strokes/labels with
  `currentColor` or kit CSS variables so charts stay crisp in both light and
  dark themes.

## Serve and verify

Check existing viewers before starting one; reuse only when its directory and
access mode suit this task:

```bash
python3 "$SKILL_DIR/scripts/serve_viewer.py" --list
python3 "$SKILL_DIR/scripts/serve_viewer.py" --dir "<view-directory>" --page "<page.html>"
```

Use the environment's supported background process mechanism, keeping its
process/session handle and startup output. `--page` is a literal relative disk
path, including Chinese, spaces, `#`, `?`, or `%`; do not URL-encode it yourself.
The entry must exist. Default ports are 8800–8899; `--port N` selects one.

The default remains **all IPv4 interfaces (`0.0.0.0`), no authentication**.
Anyone able to reach the port can read the served directory, including through
VPN/public interfaces if routing and firewalls allow it. Use a trusted network
and the smallest directory containing the page and intended assets. Check
symlink targets too; hidden files are not blocked by the HTTP server.

- `--local-only`: listen on `127.0.0.1`, without LAN URLs.
- `--require-key`: require a random session key; the first keyed browser request
  sets a cookie so relative assets work. Cookies are host scoped: open the keyed
  entry on each hostname used. HTTP and keyed URLs remain plaintext credentials.
- `--lan-ip IP`: supplement detection with an IPv4 address assigned to this host.

Fetch `VIEWER_URL` and one representative asset. In key mode, use a cookie jar
or append the session key to the asset request. Never upload source content to
an external rendering or hosting service.

When browser tools are available, run a real visual self-check before handover:
capture and inspect **both light and dark themes** (toggle `#hv-theme`), and
fix any defects you see — specifically check container alignment, clipped or
collapsed images/SVGs, dark-mode contrast on custom charts, table column
balance, stray scrollbars, lightbox viewing, and interactive controls (search,
tabs, sorting, and facets) relevant to the page.

Hand over the loopback URL, available `LAN_URL` values, a brief description,
regeneration command if custom-built, and the stop command. A LAN URL means
**a HEAD probe succeeded on the serving host**, not that another device reached
it. State this limit unless cross-device access was actually tested. If there
is no LAN URL or `--local-only` was chosen, say so; do not invent a working link
or widen access to satisfy a handover rule.

For remote hosts, port forwarding and common failures are described in
[references/serving.md](references/serving.md). Keep the key when forwarding a
keyed URL. When finished, stop only the viewer(s) belonging to the task:

```bash
python3 "$SKILL_DIR/scripts/serve_viewer.py" --stop <PORT>
# --stop all only when the user wants every listed viewer stopped
```
