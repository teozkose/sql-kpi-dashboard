"""The report page: a small markdown converter for the subset README.template.md uses, and the HTML shell."""

from __future__ import annotations

import html
import re
from pathlib import Path


def _inline(text: str) -> str:
    """Bold, code and links inside one line of escaped text."""
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)


def markdown_to_html(md: str, figure_prefix: str = "figures/") -> str:
    """Convert headings, paragraphs, lists, images, code fences and ready-made HTML tables."""
    out: list[str] = []
    para: list[str] = []
    items: list[str] = []
    lines = iter(md.splitlines())

    def flush() -> None:
        if para:
            out.append("<p>" + " ".join(_inline(p) for p in para) + "</p>")
            para.clear()
        if items:
            out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    for line in lines:
        s = line.strip()
        if s.startswith("- "):
            if para:
                flush()
            items.append(s[2:])
            continue
        if s and not s.startswith(("```", "<table", "#", "![")):
            para.append(s)
            continue
        flush()
        if s.startswith("```"):
            body = []
            for inner in lines:
                if inner.strip().startswith("```"):
                    break
                body.append(inner)
            cls = ' class="mermaid"' if s == "```mermaid" else ""
            out.append(f"<pre{cls}>" + html.escape("\n".join(body)) + "</pre>")
        elif s.startswith("<table"):
            out.append(s)
        elif m := re.match(r"^(#{1,3}) (.*)$", s):
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
        elif m := re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", s):
            src = figure_prefix + Path(m.group(2)).name
            out.append(f'<figure><img alt="{html.escape(m.group(1))}" src="{src}"></figure>')
    flush()
    return "\n".join(out)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root {{ color-scheme: light dark; --fg:#191919; --muted:#666666; --bg:#ffffff; --line:#e2e8f0; --accent:#2370cd;
  --card:#f7f9fc; }}
@media (prefers-color-scheme: dark) {{ :root {{ --fg:#efefef; --muted:#a8a8a8; --bg:#191919; --line:#383838;
  --accent:#6aabf1; --card:#232323; }} }}
body {{ background:var(--bg); color:var(--fg); font:16px/1.6 system-ui,-apple-system,sans-serif;
  max-width:980px; margin:0 auto; padding:24px 16px 64px; }}
h1 {{ margin-bottom:4px; }} h2 {{ margin-top:40px; border-bottom:1px solid var(--line); padding-bottom:4px; }}
a {{ color:var(--accent); }}
.kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin:20px 0; }}
.kpi {{ background:var(--card); border:1px solid var(--line); border-radius:6px; padding:12px; }}
.kpi b {{ display:block; font-size:24px; color:var(--accent); }}
.kpi span {{ color:var(--muted); font-size:14px; }}
table {{ border-collapse:collapse; width:100%; font-size:14px; margin:12px 0; display:block; overflow-x:auto; }}
th,td {{ border-bottom:1px solid var(--line); padding:6px 8px; text-align:left; white-space:nowrap; }}
figure {{ margin:16px 0; }} img {{ max-width:100%; height:auto; background:#fff; border-radius:4px; }}
pre {{ background:var(--card); padding:12px; overflow-x:auto; border-radius:4px; }}
code {{ background:var(--card); padding:1px 4px; border-radius:3px; }}
</style></head><body>
{body}
<script type="module">
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
mermaid.initialize({{ startOnLoad: true, theme: "neutral" }});
</script>
</body></html>
"""
