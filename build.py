"""Assemble the website: each page in src/pages becomes a full standalone HTML file in docs/,
with the shared CSS and JS inlined (so it works on GitHub Pages and in a sandboxed preview)."""
import re
from pathlib import Path

ROOT = Path(__file__).parent
SRC = ROOT / "src"
OUT = ROOT / "docs"
THREE = '<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>'
FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
         '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500..800&family=Instrument+Sans:wght@400..700&family=JetBrains+Mono:wght@400;600&display=swap">')

css = (SRC / "style.css").read_text()
common = (SRC / "common.js").read_text()


def build_page(path):
    t = path.read_text()
    title = re.search(r"<!--TITLE:(.*?)-->", t).group(1)
    page = re.search(r"<!--PAGE:(.*?)-->", t).group(1)
    desc = re.search(r"<!--DESC:(.*?)-->", t).group(1)
    three = "<!--THREE-->" in t
    body = re.sub(r"<!--(TITLE|PAGE|DESC):.*?-->\n?|<!--THREE-->\n?", "", t)
    body = re.sub(r"/\*INCLUDE:(.*?)\*/", lambda m: (SRC / m.group(1)).read_text(), body)
    nav = "".join(f'<a href="{h}"{" aria-current=\"page\"" if h == page else ""}>{n}</a>' for h, n in [
        ("index.html", "Overview"), ("radar.html", "Risk Radar"), ("domino.html", "Domino Lab"),
        ("planner.html", "Response Planner"), ("evidence.html", "Evidence"), ("method.html", "Method")])
    head = f"""<title>{title}</title>
<meta name="description" content="{desc}">
{FONTS}
<style>{css}</style>
<script>{common}</script>
{THREE if three else ""}"""
    header = f"""<header class="top"><div class="wrap">
<a class="brand" href="index.html" aria-label="ShortageShield home"><span class="mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span>ShortageShield</a>
<nav class="nav" aria-label="Pages">{nav}</nav>
<button class="theme-btn" id="themeBtn" type="button" aria-label="Switch theme">&#9790;</button>
</div></header>"""
    footer = """<footer class="foot"><div class="wrap">
<span>Data: TGA Medicine Shortage Reports Database, exported 15 October 2026. Not medical advice; talk to your pharmacist or doctor before changing any medicine.</span>
<span>ShortageShield · Reihaneh Rahmati · Optimise 26</span>
</div></footer>"""
    full = f"""<!doctype html>
<html lang="en-AU">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
{head}
</head>
<body>
{header}
<main id="main">
{body}
</main>
{footer}
</body>
</html>
"""
    (OUT / page).write_text(full)
    return page


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for p in sorted((SRC / "pages").glob("*.html")):
        print("built", build_page(p))
