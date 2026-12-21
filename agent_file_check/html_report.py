"""Render the structured scan as a standalone, offline HTML document."""

from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import PureWindowsPath


_LEVELS = {"error": "Errors", "warning": "Warnings", "info": "Info"}


def _text(value):
    return escape(str(value))


def _path(value):
    # Scan paths are relative. Never expose an absolute source path by accident.
    source = PureWindowsPath(str(value))
    if source.root or source.drive or ".." in source.parts or "~" in source.parts:
        return _text(source.name or "file")
    return _text(value)


def _source_items(label, paths):
    if not paths:
        return ""
    items = "".join(f"<li><code>{_path(path)}</code></li>" for path in paths)
    return f'<div class="sources"><h2>{label}</h2><ul>{items}</ul></div>'


def _location(item):
    line = item.get("line")
    number = f":{_text(line)}" if line else ""
    return f'<code class="location">{_path(item["path"])}{number}</code>'


def _finding(item):
    level = item["level"] if item["level"] in _LEVELS else "info"
    related = " ".join(_location(loc) for loc in item.get("related", []))
    if related:
        related = f'<div class="related"><span>Related</span>{related}</div>'
    hint = ""
    if item.get("hint"):
        hint = f'<p class="hint"><span aria-hidden="true">↳</span> {_text(item["hint"])}</p>'
    return f"""
    <article data-level="{level}">
      <div class="meta">
        <span class="level {level}"><i></i>{level.capitalize()}</span>
        <code class="rule">{_text(item['rule'])}</code>
        {_location(item)}
      </div>
      <h3>{_text(item['message'])}</h3>{hint}{related}
    </article>"""


def _quantity(count, noun):
    return f"{count} {noun}" + ("" if count == 1 else "s")


def _hash(data):
    return "'sha256-" + b64encode(sha256(data.encode()).digest()).decode() + "'"


def render(report: dict) -> str:
    """Return complete UTF-8 HTML. Scan data is emitted only as escaped text."""
    files, manifests = report["files"], report["manifests"]
    findings, summary = report["findings"], report["summary"]
    total = len(findings)
    caption = _quantity(len(files), "instruction file")
    if manifests:
        caption += " and " + _quantity(len(manifests), "manifest")
    caption = "Checked " + caption + "."
    if not files:
        caption = "No instruction files found."
    clean_title = "No findings"
    clean_text = "The enabled checks found no issues in these files."
    if "baseline" in report:
        old = report["baseline"]
        caption += f" Baseline comparison · {_text(old['matched'])} known, {_text(old['unmatched'])} no longer matched."
        clean_title = "No new findings"
        clean_text = "All current findings were already in the baseline or filtered out."
    if total:
        controls = f'<button data-filter="all" aria-pressed="true">All <b>{total}</b></button>'
        for level, label in _LEVELS.items():
            count = int(summary.get(level, 0))
            controls += (
                f'<button data-filter="{level}" aria-pressed="false">'
                f'<i class="{level}"></i>{label} <b>{count}</b></button>'
            )
        result = f"""
        <div class="toolbar" id="tools" hidden>
          <div role="group" aria-label="Filter by severity">{controls}</div>
          <label><svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20"
               stroke="currentColor" stroke-width="1.8" fill="none">
            <circle cx="8" cy="8" r="5.8"/><path d="m12.3 12.3 5.5 5.5"/></svg>
            <input type="search" id="search" placeholder="Search findings" aria-label="Search findings">
          </label>
        </div>
        <div id="results">{"".join(map(_finding, findings))}</div>
        <section id="empty" hidden>
          <h3>No matching findings</h3>
          <button id="reset">Clear filters</button>
        </section>"""
    elif files:
        result = f"""
        <section class="clean"><h3>{clean_title}</h3>
          <p>{clean_text}</p>
        </section>"""
    else:
        result = """
        <section><h3>Nothing to check</h3>
          <p>Choose a directory containing instructions such as AGENTS.md or CLAUDE.md.</p>
        </section>"""
    policy = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; "
        f"style-src {_hash(_CSS)}; script-src {_hash(_JS)}"
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<title>Compatibility report · Agent File Check</title>
<style>{_CSS}</style>
</head>
<body>
<header>
  <svg width="34" height="34" viewBox="0 0 34 34" aria-hidden="true">
    <rect width="34" height="34" rx="9" fill="#103e3a"/>
    <g fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M21 7H9v17h3m1-13h12v16H13z" stroke="#fff"/>
      <path d="m16 19 2.3 2.5 4.2-5" stroke="#78efc8"/>
    </g>
  </svg>
  <strong>Agent File Check</strong>
  <small>v{_text(report['version'])}</small>
  <span>Offline report</span>
</header>
<main>
  <h1>Compatibility report</h1>
  <p class="caption">{caption}</p>
  {_source_items('Instructions', files)}
  {_source_items('Manifests', manifests)}
  <div class="section-title">
    <h2>Findings</h2>
    <output id="count" aria-live="polite">{_quantity(total, 'result')}</output>
  </div>
  {result}
</main>
<footer>Agent File Check · Static analysis</footer>
<script>{_JS}</script>
</body>
</html>
"""


_JS = r"""
const tools = document.getElementById("tools");
if (tools) {
  const rows = Array.from(document.querySelectorAll("article"));
  const texts = rows.map(row => row.textContent.toLowerCase());
  const controls = Array.from(tools.querySelectorAll("button"));
  const search = document.getElementById("search");
  const empty = document.getElementById("empty");
  let level = "all";
  function filter() {
    let visible = 0;
    const terms = search.value.toLowerCase().trim().split(/\s+/);
    rows.forEach((row, index) => {
      row.hidden = (level !== "all" && level !== row.dataset.level)
        || !terms.every(term => texts[index].includes(term));
      if (!row.hidden) visible++;
    });
    controls.forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.filter === level));
    });
    document.getElementById("count").textContent =
      visible + " of " + rows.length + (rows.length === 1 ? " result" : " results");
    empty.hidden = visible !== 0;
  }
  controls.forEach(button => button.addEventListener("click", () => {
    level = button.dataset.filter;
    filter();
  }));
  search.addEventListener("input", filter);
  document.getElementById("reset").addEventListener("click", () => {
    level = "all";
    search.value = "";
    filter();
    search.focus();
  });
  tools.hidden = false;
  filter();
}
"""


_CSS = """
:root {
  color-scheme: light;
  --ink:#182f34; --muted:#526970; --line:#d8e2e2; --teal:#116357;
  font: 15px/1.5 system-ui, -apple-system, sans-serif; color:var(--ink); background:#f7f9f9;
}
* { box-sizing:border-box }
[hidden] { display:none !important }
body { max-width:1030px; padding:0 32px; margin:auto; overflow-wrap:anywhere }
header, .toolbar, .meta, .section-title, .related, .sources, ul, [role=group], label, button {
  display:flex; align-items:center; gap:10px;
}
header { padding:24px 0; border-bottom:1px solid var(--line) }
header strong { font-size:17px; letter-spacing:-.45px }
header span, output, footer { color:var(--muted); font-size:13px }
header span, output { margin-left:auto }
small, code { font:13px/1.45 ui-monospace, "SFMono-Regular", Consolas, monospace }
small { color:var(--muted) }
h1, h2, h3, p, ul { margin:0 }
h1 { font-size:clamp(29px,5vw,41px); letter-spacing:-.045em; line-height:1.17; margin:34px 0 8px }
h2 { font-size:21px; line-height:1.4; letter-spacing:-.035em }
h3 { font-size:17px; line-height:1.45; letter-spacing:-.015em; font-weight:630 }
.caption { margin-bottom:20px; font-size:16px; color:var(--muted) }
.sources { align-items:baseline; margin-top:7px }
.sources h2, .related span {
  font:600 12px/1.5 system-ui, sans-serif; letter-spacing:.015em; color:var(--muted)
}
.sources h2 { flex:0 0 87px }
ul { padding:0; list-style:none; gap:5px; flex-wrap:wrap }
li { padding:3px 9px; background:#e7efef; border-radius:5px; font-size:12px }
li code, .related code { font-size:12px }
.section-title { margin:30px 0 15px; border-top:1px solid var(--line); padding-top:24px }
.toolbar { flex-wrap:wrap; justify-content:space-between; margin-bottom:16px }
[role=group] { flex-wrap:wrap; gap:5px }
button, input { color:inherit; font:inherit; border:0; background:none; min-width:0 }
button, label { border:1px solid var(--line); height:38px; border-radius:8px;
  padding:0 12px; font-size:13px; background:white; gap:7px }
button { cursor:pointer; font-weight:550 }
button:hover { border-color:var(--teal) }
button:focus-visible, label:focus-within { outline:3px solid #339586; outline-offset:2px }
button[aria-pressed=true] { color:white; background:#153e3c; border-color:#153e3c }
b { font-variant-numeric:tabular-nums; opacity:.85 }
label { color:var(--muted); min-width:0 }
input { width:190px; outline:none; color:var(--ink) }
input::placeholder { color:var(--muted) }
article, section { border:1px solid var(--line); background:white; border-radius:12px;
  padding:19px 22px; margin-bottom:12px; break-inside:avoid }
.meta, .related { flex-wrap:wrap; gap:7px 11px }
.meta { margin-bottom:12px }
.rule { color:var(--muted); font-size:12px; font-weight:650 }
.location { color:#135f58 }
.meta .location { margin-left:auto }
.error { --fg:#a1222d; --bg:#ffeced; --tone:#d84254 }
.warning { --fg:#8e4b05; --bg:#fff2d7; --tone:#dd8a09 }
.info { --fg:#29599c; --bg:#eaf2ff; --tone:#4478ce }
i { display:inline-block; width:7px; height:7px; border-radius:50%; background:var(--tone) }
.level { display:inline-flex; align-items:center; gap:6px; color:var(--fg); background:var(--bg);
  border-radius:6px; font-size:12px; font-weight:650; padding:3px 9px }
.hint { margin-top:5px; color:var(--muted); font-size:14px }
.hint span { color:var(--teal); font-weight:bold; margin-right:4px }
.related { border-top:1px dashed var(--line); margin-top:13px; padding-top:12px }
section { display:grid; justify-items:center; text-align:center; padding:44px 16px; gap:9px }
section p { color:var(--muted) }
.clean { background:#effaf5; color:var(--teal); border-color:#bcded5 }
footer { text-align:center; padding:20px 0 36px }
@media (max-width:720px) {
  body { padding:0 17px }
  header { padding:18px 0; gap:8px }
  h1 { margin-top:23px }
  .sources { display:block }
  .sources h2 { margin:13px 0 5px }
  label, input { width:100% }
  button { padding:0 10px }
  article { padding:16px }
  .meta .location { flex-basis:100% }
}
@media (max-width:440px) {
  [role=group] { width:100%; display:grid; grid-template-columns:1fr 1fr }
  b { margin-left:auto }
  header span { display:none }
}
@media print {
  :root { background:white }
  body { padding:0 }
  .toolbar, #empty, output { display:none }
  article[hidden] { display:block !important }
  article { padding:12px; break-inside:avoid }
  h1, .section-title { margin-top:15px }
}
"""
