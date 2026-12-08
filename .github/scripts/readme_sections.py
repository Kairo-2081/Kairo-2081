"""Draw the profile README's sections as SVGs in the same style as the Wrapped card.

Text lives in .github/readme/content.json; edit it and push to redraw.
Run by .github/workflows/wrapped-card.yml (GITHUB_TOKEN gives live star counts and the
hero's recent-activity grid). Pass --data FILE to use saved values instead of the API.
"""
import base64
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wrapped_card import QUERY, TZ, USER, esc, font_b64, gql, measure  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / ".github" / "readme"
OUT = ROOT / "assets" / "readme"
W = 956
GREEN, MUTED, FAINT, TEXT, SUB, LINE = "#3fb950", "#7d8590", "#484f58", "#f0f6fc", "#9da7b3", "#21262d"
BODY = "#b1bac4"

STARS_QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(ownerAffiliations: OWNER, first: 100) { nodes { name stargazerCount } }
  }
}
"""


# ---------------------------------------------------------------- shared drawing helpers

FONT_FILES = {  # css class -> (family, file, weight, style)
    "s": ("G", "geist-sans-600", 600, "normal"), "n": ("G", "geist-sans-500", 500, "normal"),
    "m": ("GM", "geist-mono-500", 500, "normal"), "h": ("GM", "geist-mono-400", 400, "normal"),
    "d": ("IS", "instrument-serif-400", 400, "normal"), "di": ("IS", "instrument-serif-400i", 400, "italic"),
}


def faces(body):
    """Embed only the fonts this image actually uses."""
    used = {tok for cls in re.findall(r'class="([^"]+)"', body) for tok in cls.split()}
    return "".join(
        f'@font-face{{font-family:"{fam}";font-weight:{w};font-style:{st};src:url(data:font/woff2;base64,{font_b64(file)}) format("woff2")}}'
        for k, (fam, file, w, st) in FONT_FILES.items() if k in used)


CSS = """
.s{font-family:"G",sans-serif;font-weight:600}.n{font-family:"G",sans-serif;font-weight:500}
.m{font-family:"GM",monospace;font-weight:500}.h{font-family:"GM",monospace;font-weight:400}
.d{font-family:"IS",serif;font-weight:400}.di{font-family:"IS",serif;font-weight:400;font-style:italic}
.f{animation:rise .7s cubic-bezier(.2,.8,.2,1) both}
.c{transform-box:fill-box;transform-origin:center;animation:pop .5s cubic-bezier(.2,.8,.2,1) both}
.ty{transform-box:fill-box;transform-origin:0 50%}
.blink{animation:blink 1.05s steps(1) infinite}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes pop{from{opacity:0;transform:scale(.4)}to{opacity:1;transform:none}}
@keyframes blink{50%{opacity:0}}
@media (prefers-reduced-motion:reduce){.f,.c,.ty,.tc,.blink{animation:none!important}}
"""


def panel(w, h, body, label, glow=(0.85, 0.2), extra_css="", rx=14):
    gx, gy = glow
    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">
<style>{faces(body)}{CSS}{extra_css}</style>
<defs><radialGradient id="glow" cx="{gx}" cy="{gy}" r="0.6"><stop offset="0" stop-color="#2ea043" stop-opacity="0.09"/><stop offset="1" stop-color="#2ea043" stop-opacity="0"/></radialGradient></defs>
<rect width="{w}" height="{h}" rx="{rx}" fill="#0d1117"/>
<rect width="{w}" height="{h}" rx="{rx}" fill="url(#glow)"/>
<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="{rx - 0.5}" fill="none" stroke="#f0f6fc" stroke-opacity="0.08"/>
{body}
</svg>
'''


def wrap(text, font, size, width, tracking=0.0):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and measure(trial, font, size, tracking) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + ([cur] if cur else [])


def t(x, y, text, cls, size, fill, ls=0.0, anchor="start", extra=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}" letter-spacing="{ls}" '
            f'fill="{fill}" text-anchor="{anchor}"{extra}>{esc(text)}</text>')


def rich_parts(text):
    return [(p[1:-1], True) if p.startswith("*") else (p, False) for p in re.split(r"(\*[^*]+\*)", text) if p]


def rich_width(text, size, ls=0.0):
    return sum(measure(p, "instrument-serif-400i" if it else "instrument-serif-400", size, ls) for p, it in rich_parts(text))


def rich(x, y, text, size, fill=TEXT, accent=GREEN, ls=0.0, anchor="start"):
    """Serif text; *words* become italic in the accent colour."""
    spans = "".join(f'<tspan class="di" fill="{accent}">{esc(p)}</tspan>' if it else esc(p) for p, it in rich_parts(text))
    return (f'<text x="{x:.1f}" y="{y:.1f}" class="d" font-size="{size}" letter-spacing="{ls}" fill="{fill}" '
            f'text-anchor="{anchor}" xml:space="preserve">{spans}</text>')


def fit_rich(text, size, width, ls=0.0, floor=0.7):
    """Shrink a serif line until it fits the width."""
    s = size
    while rich_width(text, s, ls) > width and s > size * floor:
        s -= 0.5
    return s


def star_badge(x, y, n, anchor="start"):
    """Drawn star + count (no font has a star glyph). Returns '' below MIN_STARS."""
    if n is None or n < MIN_STARS:
        return ""
    label = f"{n:,}"
    tw = measure(label, "geist-mono-500", 12, 0.6)
    total = 13 + 5 + tw
    sx = x - total if anchor == "end" else x
    import math
    pts = " ".join(f"{sx + 6.5 + (6.5 if k % 2 == 0 else 2.8) * math.sin(k * math.pi / 5):.2f},"
                   f"{y - 4.5 - (6.5 if k % 2 == 0 else 2.8) * math.cos(k * math.pi / 5):.2f}" for k in range(10))
    return f'<polygon points="{pts}" fill="#d29922"/>' + t(sx + 18, y, label, "m", 12, MUTED, 0.6)


def logo_image(logo, x, y):
    """An organisation's logo (WebP in .github/readme/logos), embedded so it shows inside the image."""
    data = (SRC / "logos" / f'{logo["file"]}.webp').read_bytes()
    return (f'<image x="{x:.1f}" y="{y:.1f}" width="{logo["w"]}" height="{logo["h"]}" '
            f'href="data:image/webp;base64,{base64.b64encode(data).decode()}"/>')


def fade(body, delay):
    return f'<g class="f" style="animation-delay:{delay:.2f}s">{body}</g>'


def chip(x, y, label, dot=None, outline=None):
    """Rounded pill; returns (svg, width)."""
    tw = measure(label, "geist-mono-500", 10.5, 0.8)
    pad = 10
    w = tw + 2 * pad + (14 if dot else 0)
    stroke = outline or LINE
    fill = "none" if outline else "#161b22"
    s = f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="24" rx="12" fill="{fill}" stroke="{stroke}"/>'
    tx = x + pad
    if dot:
        s += f'<circle cx="{x + pad + 4:.1f}" cy="{y + 12}" r="4" fill="{dot}"/>'
        tx += 14
    s += t(tx, y + 16, label, "m", 10.5, outline or "#c9d1d9", 0.8)
    return s, w


def icon_image(name, x, y, size):
    data = (SRC / "icons" / f"{name}.svg").read_bytes()
    return (f'<image x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" '
            f'href="data:image/svg+xml;base64,{base64.b64encode(data).decode()}"/>')


# ---------------------------------------------------------------- sections

def hero(c, recent):
    h = c["hero"]
    body = []
    body.append(fade(f'<circle cx="52" cy="64" r="4" fill="{GREEN}"/>' + t(64, 68, h["kicker"], "m", 11.5, GREEN, 1.8), 0))
    name_size = fit_rich(h["name"], 80, 600, -1.2)
    body.append(fade(rich(42, 142, h["name"], name_size, TEXT, GREEN, -1.2), 0.08))
    pitch = wrap(h["pitch"], "geist-sans-500", 19, 560)
    for i, line in enumerate(pitch):
        body.append(fade(t(46, 184 + i * 27, line, "n", 19, SUB, -0.2), 0.16 + i * 0.05))

    # Terminal line, typed out once, with a blinking cursor.
    y = 184 + (len(pitch) - 1) * 27 + 44
    prefix, names = h["building_prefix"], h["building"]
    joined = prefix + ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1]
    full_w = measure(joined, "geist-mono-400", 14, 0)
    pieces = [(prefix, MUTED)]
    for i, n in enumerate(names):
        pieces.append((n, TEXT))
        if i < len(names) - 2:
            pieces.append((", ", MUTED))
        elif i == len(names) - 2:
            pieces.append((" and ", MUTED))
    tspans = "".join(f'<tspan fill="{col}">{esc(p)}</tspan>' for p, col in pieces)
    n = len(joined)
    dur = n * 0.045
    body.append(f'<clipPath id="typed"><rect class="ty" x="44" y="{y - 16}" width="{full_w + 4:.1f}" height="24" '
                f'style="animation:type {dur:.2f}s steps({n}) .9s both"/></clipPath>'
                f'<g clip-path="url(#typed)"><text x="46" y="{y}" class="h" font-size="14" xml:space="preserve">{tspans}</text></g>'
                f'<g class="tc" style="animation:caret {dur:.2f}s steps({n}) .9s both"><rect class="blink" x="{46 + full_w + 3:.1f}" '
                f'y="{y - 13}" width="8" height="16" rx="1" fill="{GREEN}"/></g>')
    H = y + 42

    # Recent activity: the last 13 weeks of your real contribution calendar.
    levels = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
    weeks = recent[-13:]
    nz = sorted(v for wk in weeks for v in wk if v > 0)
    q = [nz[int(len(nz) * f)] for f in (0.25, 0.5, 0.75)] if nz else [1, 1, 1]
    lvl = lambda v: 0 if v <= 0 else 1 if v <= q[0] else 2 if v <= q[1] else 3 if v <= q[2] else 4
    p, cs = 20, 16
    gx0, gy0 = W - 44 - 13 * p + 4, (H - 7 * p - 18) / 2
    for ci, wk in enumerate(weeks):
        op = 0.18 + 0.82 * (ci / max(len(weeks) - 1, 1)) ** 1.4
        cells = "".join(f'<rect x="{gx0 + ci * p}" y="{gy0 + ri * p:.1f}" width="{cs}" height="{cs}" rx="3.5" fill="{levels[lvl(v)]}"/>'
                        for ri, v in enumerate(wk))
        body.append(f'<g opacity="{op:.2f}"><g class="c" style="animation-delay:{0.2 + ci * 0.04:.2f}s">{cells}</g></g>')
    body.append(t(W - 44, gy0 + 7 * p + 16, "LAST 13 WEEKS", "m", 10, FAINT, 1.4, "end"))

    css = (f"@keyframes type{{from{{transform:scaleX(0)}}to{{transform:none}}}}"
           f"@keyframes caret{{from{{transform:translateX(-{full_w + 3:.1f}px)}}to{{transform:none}}}}")
    label = f'{h["name"].replace("*", "")}. {h["pitch"]} {joined.lstrip("> ")}.'
    return panel(W, H, "\n".join(body), label, extra_css=css)


def quote(c):
    """The cosmos quote: a dying star throwing off light, and the line in serif italic."""
    import math
    import random
    lines = c["quote"]["lines"]
    H = 300
    rnd = random.Random(2081)  # fixed seed: the same sky every build
    body = []
    # Starfield, denser away from the text, a few of them twinkling.
    stars = []
    for k in range(120):
        x, y = rnd.uniform(14, W - 14), rnd.uniform(14, H - 14)
        if 300 < x < 900 and 70 < y < 230 and rnd.random() < 0.75:
            continue
        r = rnd.choice((0.6, 0.7, 0.8, 1.0, 1.0, 1.3))
        op = rnd.uniform(0.25, 0.8)
        if k % 9 == 0:
            stars.append(f'<circle class="tw" style="animation-delay:{rnd.uniform(0, 4):.2f}s;animation-duration:{rnd.uniform(2.6, 4.8):.2f}s" '
                         f'cx="{x:.1f}" cy="{y:.1f}" r="{r + 0.3}" fill="#e6edf3" opacity="{op:.2f}"/>')
        else:
            stars.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="#c9d1d9" opacity="{op:.2f}"/>')
    body.append(fade("".join(stars), 0))
    # Two four-point glints.
    for gx, gy, gs in ((W - 86, 62, 7), (W - 132, 236, 9)):
        body.append(f'<path class="tw" style="animation-duration:5s" d="M{gx} {gy - gs}Q{gx} {gy} {gx + gs} {gy}Q{gx} {gy} {gx} {gy + gs}Q{gx} {gy} {gx - gs} {gy}Q{gx} {gy} {gx} {gy - gs}Z" fill="#c9d1d9" opacity="0.7"/>')

    # The star: core, halo, and shells of light rolling outward.
    sx, sy = 168, H / 2
    body.append(
        f'<circle cx="{sx}" cy="{sy}" r="120" fill="url(#halo)"/>'
        + "".join(f'<circle class="ring" style="animation-delay:{k * 2.2:.1f}s" cx="{sx}" cy="{sy}" r="22" fill="none" '
                  f'stroke="#9ecbff" stroke-width="1.2"/>' for k in range(3))
        + f'<circle class="core" cx="{sx}" cy="{sy}" r="30" fill="url(#corona)"/>'
        + f'<circle cx="{sx}" cy="{sy}" r="7" fill="#ffffff"/>')

    # Quote mark, the line itself, and a hairline under it.
    qx = 336
    body.append(fade(f'<text x="{qx - 6}" y="104" class="d" font-size="88" fill="#3fb950" opacity="0.35">“</text>', 0.2))
    y = 140
    for i, line in enumerate(lines):
        size = 40
        while measure(line.replace("*", ""), "instrument-serif-400i", size, -0.3) > W - qx - 52 and size > 28:
            size -= 0.5
        body.append(fade(_quote_line(qx, y + i * 50, line, size), 0.35 + i * 0.18))
    body.append(fade(f'<line x1="{qx + 2}" y1="{y + len(lines) * 50 - 14}" x2="{qx + 112}" y2="{y + len(lines) * 50 - 14}" stroke="#3fb950" stroke-opacity="0.55"/>', 0.8))

    css = """
.tw{animation:tw 3.6s ease-in-out infinite}
.ring{transform-box:fill-box;transform-origin:center;opacity:0;animation:ring 6.6s cubic-bezier(.15,.6,.3,1) infinite}
.core{transform-box:fill-box;transform-origin:center;animation:breathe 4.4s ease-in-out infinite}
@keyframes tw{0%,100%{opacity:.85}50%{opacity:.15}}
@keyframes ring{0%{opacity:.55;transform:scale(1)}100%{opacity:0;transform:scale(5.2)}}
@keyframes breathe{0%,100%{transform:scale(1)}50%{transform:scale(1.12)}}
@media (prefers-reduced-motion:reduce){.tw,.ring,.core{animation:none}}
"""
    defs = ('<defs><radialGradient id="halo"><stop offset="0" stop-color="#58a6ff" stop-opacity="0.34"/>'
            '<stop offset="0.35" stop-color="#1f6feb" stop-opacity="0.14"/><stop offset="1" stop-color="#1f6feb" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="corona"><stop offset="0" stop-color="#ffffff"/><stop offset="0.3" stop-color="#cae8ff" stop-opacity="0.9"/>'
            '<stop offset="1" stop-color="#58a6ff" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="sky" cx="0.18" cy="0.5" r="0.9"><stop offset="0" stop-color="#132341"/><stop offset="1" stop-color="#0d1117" stop-opacity="0"/></radialGradient></defs>'
            f'<rect width="{W}" height="{H}" rx="14" fill="url(#sky)"/>')
    label = " ".join(l.replace("*", "") for l in lines)
    return panel(W, H, defs + "\n".join(body), label, glow=(0.9, 0.9), extra_css=css)


def _quote_line(x, y, line, size):
    """Whole line in serif italic; *words* get the green accent."""
    spans = "".join(f'<tspan fill="{GREEN}">{esc(p)}</tspan>' if it else esc(p) for p, it in rich_parts(line))
    return (f'<text x="{x:.1f}" y="{y:.1f}" class="di" font-size="{size}" letter-spacing="-0.3" fill="#e6edf3" '
            f'xml:space="preserve">{spans}</text>')


ICON_PATHS = {
    "globe": '<circle cx="8" cy="8" r="6.6" fill="none" stroke="{c}" stroke-width="1.4"/><ellipse cx="8" cy="8" rx="2.9" ry="6.6" fill="none" stroke="{c}" stroke-width="1.2"/><path d="M1.6 8h12.8M2.6 4.6h10.8M2.6 11.4h10.8" stroke="{c}" stroke-width="1.1"/>',
    "linkedin": '<rect width="16" height="16" rx="3.2" fill="#0a66c2"/><rect x="3.3" y="6.3" width="2.1" height="6.4" fill="#fff"/><circle cx="4.35" cy="4.2" r="1.25" fill="#fff"/><path d="M7.2 6.3h2v.95c.35-.6 1.1-1.1 2.15-1.1 1.75 0 2.35 1.1 2.35 2.75v3.8h-2.1V9.3c0-.85-.2-1.5-1-1.5-.85 0-1.3.6-1.3 1.6v3.3H7.2z" fill="#fff"/>',
    "mail": '<rect x=".9" y="2.6" width="14.2" height="10.8" rx="2.2" fill="none" stroke="#ea4335" stroke-width="1.5"/><path d="M1.8 4l6.2 4.6L14.2 4" fill="none" stroke="#ea4335" stroke-width="1.5" stroke-linejoin="round"/>',
    "play": '<circle cx="8" cy="8" r="7.2" fill="none" stroke="#bc8cff" stroke-opacity="0.55"/><path d="M6.4 5.1v5.8L11 8z" fill="#bc8cff"/>',
    "live": '<circle class="blink" cx="8" cy="8" r="4" fill="{c}"/><circle cx="8" cy="8" r="7" fill="none" stroke="{c}" stroke-opacity="0.35"/>',
}
ARROW = '<path d="M0 8L8 0M2.2 0H8v5.8" fill="none" stroke="{c}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'


def button(link):
    label = link["label"]
    tw = measure(label, "geist-mono-500", 12, 1.6)
    arrow = link["icon"] in ("live", "play")
    w, h = int(tw + 16 + 10 + 2 * 20 + (20 if arrow else 0)), 46
    if link["icon"] == "github":
        ic = icon_image("github", 20, 15, 16)
    else:
        ic = f'<g transform="translate(20 15)">{ICON_PATHS[link["icon"]].format(c=GREEN)}</g>'
    if arrow:
        ic += f'<g transform="translate({46 + tw + 12:.1f} 19)">{ARROW.format(c=MUTED)}</g>'
    body = fade(ic + t(46, 27.5, label, "m", 12, TEXT, 1.6), 0.1)
    return panel(w, h, body, f'{label.title()}: {link["url"].replace("mailto:", "")}', rx=12)


def org_button(o):
    """Logo + web address + arrow; the whole image links to the organisation's site."""
    lw, lh = o["logo"]["w"], o["logo"]["h"]
    tw = measure(o["label"], "geist-mono-500", 11.5, 1.4)
    w, h = int(18 + lw + 12 + tw + 10 + 9 + 18), 46
    body = logo_image(o["logo"], 18, (h - lh) / 2)
    x = 18 + lw + 12
    body += t(x, 27.5, o["label"], "m", 11.5, SUB, 1.4)
    body += f'<g transform="translate({x + tw + 10:.1f} 19)">{ARROW.format(c=MUTED)}</g>'
    return panel(w, h, fade(body, 0.1), f'{o["name"]} website: {o["url"]}', rx=12)


def note_pill(n):
    """One pill: the claim on the left, a green link-style call to action on the right."""
    tw = measure(n["text"], "geist-mono-400", 11, 1.4)
    cw = measure(n["cta"], "geist-mono-500", 11.5, 1.4)
    w, h = int(20 + 16 + 12 + tw + 22 + 1 + 22 + cw + 10 + 9 + 20), 46
    gauge = (f'<g transform="translate(20 15)"><path d="M2 12a6.5 6.5 0 0 1 12 0" fill="none" stroke="{GREEN}" stroke-width="1.5" stroke-linecap="round"/>'
             f'<path d="M8 12l3.2-4.2" stroke="{GREEN}" stroke-width="1.5" stroke-linecap="round"/><circle cx="8" cy="12" r="1.4" fill="{GREEN}"/></g>')
    x = 48
    body = gauge + t(x, 27.5, n["text"], "h", 11, SUB, 1.4)
    x += tw + 22
    body += f'<line x1="{x:.1f}" y1="13" x2="{x:.1f}" y2="33" stroke="{LINE}"/>'
    x += 22
    body += t(x, 27.5, n["cta"], "m", 11.5, GREEN, 1.4)
    x += cw + 10
    body += f'<g transform="translate({x:.1f} 19)">{ARROW.format(c=GREEN)}</g>'
    label = f'{n["text"].capitalize()}. {n["cta"].capitalize()}.'
    return panel(w, h, fade(body, 0.1), label, rx=12)


def section_title(y, title, note=None):
    s = rich(42, y, title, 42, TEXT, GREEN, -0.6)
    if note:
        s += t(W - 44, y - 8, note, "m", 10.5, MUTED, 1.4, "end")
    return s


def now(c):
    n = c["now"]
    body = [fade(rich(42, 74, "*Now*", 44, TEXT, GREEN, -0.6), 0)]
    sw = measure(n["status"], "geist-mono-500", 10.5, 1.4)
    body.append(fade(f'<circle cx="{W - 44 - sw - 12:.1f}" cy="{66 - 4.5}" r="4" fill="{GREEN}"/>'
                     + t(W - 44, 66, n["status"], "m", 10.5, MUTED, 1.4, "end"), 0.08))
    y = 104
    cx, cw = 236, W - 44 - 236
    for i, r in enumerate(n["rows"]):
        parts = [f'<line x1="44" y1="{y}" x2="{W - 44}" y2="{y}" stroke="{LINE}"/>']
        ty = y + 44
        size = fit_rich(r["title"], 27, cw)
        parts.append(t(44, ty - 5, r["label"], "m", 11, MUTED, 1.6))
        if r.get("logo"):
            parts.append(logo_image(r["logo"], 44, ty + 12))
        parts.append(rich(cx, ty, r["title"], size, TEXT, SUB, -0.2))
        dl = wrap(r["detail"], "geist-sans-500", 15.5, cw)
        for k, line in enumerate(dl):
            parts.append(t(cx, ty + 30 + k * 24, line, "n", 15.5, BODY))
        body.append(fade("".join(parts), 0.16 + i * 0.1))
        y = max(ty + 30 + (len(dl) - 1) * 24 + 30, ty + 12 + (r["logo"]["h"] if r.get("logo") else 0) + 22)
    H = y + 12
    label = "Now. " + " ".join(f'{r["label"].title()}: {r["title"].replace("*", "")}. {r["detail"]}' for r in n["rows"]) + f' {n["status"].title()}.'
    return panel(W, H, "\n".join(body), label, glow=(0.9, 0.1))


NOW_LEFT = 200  # width of the label + logo column, cut out so each logo can carry its own link


def crop(svg, x, y, w, h):
    """The same drawing seen through a window: one piece of a panel.

    Embedded images (logos) that fall outside the window are dropped to keep the file small.
    """
    def keep(m):
        ix, iy, iw, ih = (float(m.group(k)) for k in (1, 2, 3, 4))
        return m.group(0) if (ix < x + w and ix + iw > x and iy < y + h and iy + ih > y) else ""
    svg = re.sub(r'<image x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"[^>]*/>', keep, svg)

    def keep_text(m):  # text that starts well outside the window can't reach into it
        tx, ty = float(m.group(1)), float(m.group(2))
        anchor_end = 'text-anchor="end"' in m.group(0)
        inside_x = (x - 150 <= tx < x + w) if not anchor_end else (x < tx <= x + w + 150)
        fs = float((re.search(r'font-size="([\d.]+)"', m.group(0)) or [0, 16])[1])
        inside_y = ty > y and ty - 0.8 * fs < y + h  # baseline below the top edge, cap height above the bottom
        return m.group(0) if inside_x and inside_y else ""
    svg = re.sub(r'<text x="([\d.-]+)" y="([\d.-]+)"[^>]*>.*?</text>', keep_text, svg, flags=re.S)
    used = {tok for cls in re.findall(r'class="([^"]+)"', svg.split("</style>", 1)[1]) for tok in cls.split()}
    wanted = {f'font-family:"{fam}";font-weight:{wt};font-style:{st}' for k, (fam, _, wt, st) in FONT_FILES.items() if k in used}
    svg = re.sub(r'@font-face\{(font-family:"[^"]+";font-weight:\d+;font-style:\w+);src:[^}]*\}',
                 lambda m: m.group(0) if m.group(1) in wanted else "", svg)
    return re.sub(r'(<svg[^>]*?) width="[\d.]+" height="[\d.]+" viewBox="[^"]*"',
                  lambda m: f'{m.group(1)} width="{w:g}" height="{h:g}" viewBox="{x:g} {y:g} {w:g} {h:g}"', svg, count=1)


def now_pieces(c, svg):
    """Cut the Now panel into a header and, per row, a logo cell and a text cell.

    GitHub allows one link per image, so this is what lets each logo link to its
    organisation. Returns {file: svg} and the README markup that reassembles them.
    """
    n = c["now"]
    H = float(re.search(r'<svg[^>]* height="([\d.]+)"', svg).group(1))
    lines = sorted({float(y) for y in re.findall(r'<line x1="44" y1="([\d.]+)" x2="%d"' % (W - 44), svg)})
    cuts = [y + 1 for y in lines] + [H]          # cut just below each divider so it stays whole
    files = {"now-top.svg": crop(svg, 0, 0, W, cuts[0])}
    lp, rp = f"{100 * NOW_LEFT / W:.3f}%", f"{100 * (W - NOW_LEFT) / W:.3f}%"
    rows = []
    for i, r in enumerate(n["rows"]):
        y0, y1 = cuts[i], cuts[i + 1]
        lf, rf = f"now-row{i + 1}-logo.svg", f"now-row{i + 1}-text.svg"
        files[lf] = crop(svg, 0, y0, NOW_LEFT, y1 - y0)
        files[rf] = crop(svg, NOW_LEFT, y0, W - NOW_LEFT, y1 - y0)
        logo = r.get("logo") or {}
        left = f'<img src="assets/readme/{lf}" width="{lp}" alt="{esc(logo.get("name", r["label"].title()))}{" website" if logo.get("url") else ""}" />'
        if logo.get("url"):
            left = f'<a href="{logo["url"]}">{left}</a>'
        text = esc(f'{r["label"].title()}: {r["title"].replace("*", "")}. {r["detail"]}')
        rows.append(f'{left}<img src="assets/readme/{rf}" width="{rp}" alt="{text}" />')
    top = f'<img src="assets/readme/now-top.svg" width="100%" alt="Now. {esc(n["status"].title())}." />'
    # No whitespace between the images: any space would show as a gap between the pieces.
    markup = '<p align="center">' + top + "<br>" + "<br>".join(rows) + "</p>"
    return files, markup


def write_readme_block(name, markup):
    """Replace the README between <!-- name:start --> and <!-- name:end -->."""
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    pat = re.compile(rf"<!-- {name}:start -->.*?<!-- {name}:end -->", re.S)
    if pat.search(text):
        block = f"<!-- {name}:start -->\n{markup}\n<!-- {name}:end -->"
        readme.write_text(pat.sub(lambda m: block, text), encoding="utf-8")


def header(title, note):
    body = fade(section_title(62, title, note), 0)
    return panel(W, 92, body, f'{title.replace("*", "")}. {note.title()}', glow=(0.9, 0.5))


METRIC_H = 70  # height a metrics row adds to a card


def metrics_row(x, y, width, items, size=30):
    """Measured numbers in a row: a big serif value over a small mono label, split by hairlines.
    y is the top of the row. Each value can use *accent* like rich()."""
    if not items:
        return ""
    col = width / len(items)
    parts = [f'<line x1="{x}" y1="{y}" x2="{x + width:.1f}" y2="{y}" stroke="{LINE}"/>']
    for i, m in enumerate(items):
        cx = x + i * col + (14 if i else 0)
        if i:
            parts.append(f'<line x1="{x + i * col:.1f}" y1="{y + 14}" x2="{x + i * col:.1f}" y2="{y + 60}" stroke="{LINE}"/>')
        vs = fit_rich(m["value"], size, col - 18, -0.4)
        parts.append(rich(cx - 1, y + 40, m["value"], vs, TEXT, GREEN, -0.4))
        label, ls = m["label"].upper(), 9.5
        while measure(label, "geist-mono-500", ls, 0.9) > col - 20 and ls > 7.5:
            ls -= 0.25
        parts.append(t(cx, y + 58, label, "m", ls, MUTED, 0.9))
    return "".join(parts)


def metrics_text(items):
    return " " + " ".join(f'{m["value"].replace("*", "")} {m["label"]}.' for m in items) if items else ""


MIN_STARS = 3  # below this a count reads as "unused", so leave it off the card


def featured(c, stars, gif_b64):
    f = c["featured"]
    colors = c["languageColors"]
    lx = 44
    dl = wrap(f["description"], "geist-sans-500", 15, 410)
    mh = METRIC_H if f.get("metrics") else 0
    H = max(310, 186 + (len(dl) - 1) * 24 + 34 + 24 + 40 + mh)
    body = [fade(t(lx, 66, f["kicker"], "m", 11, "#bc8cff", 1.8), 0)]
    nw = rich_width(f["name"], 54, -0.8)
    body.append(fade(rich(lx - 2, 122, f["name"], 54, TEXT, GREEN, -0.8) + star_badge(lx + nw + 16, 118, stars.get(f["repo"])), 0.06))
    body.append(fade(rich(lx, 154, "*" + f["tagline"] + "*", 21, TEXT, SUB), 0.1))
    body.append(fade("".join(t(lx, 186 + k * 24, line, "n", 15, BODY) for k, line in enumerate(dl)), 0.14))
    if mh:
        body.append(fade(metrics_row(lx, 186 + (len(dl) - 1) * 24 + 22, 410, f["metrics"], 28), 0.17))
    x, chips = lx, []
    for i, tag in enumerate(f["tags"]):
        s, w = chip(x, H - 64, tag.upper(), colors.get(f["language"]) if i == 0 else None)
        chips.append(s)
        x += w + 8
    body.append(fade("".join(chips), 0.2))
    gw, gh = 420, 236
    gx, gy = W - 44 - gw, (H - gh) / 2
    body.append(fade(f'<clipPath id="gif"><rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="10"/></clipPath>'
                     f'<image x="{gx}" y="{gy}" width="{gw}" height="{gh}" preserveAspectRatio="xMidYMid slice" clip-path="url(#gif)" '
                     f'href="data:image/gif;base64,{gif_b64}"/>'
                     f'<rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="10" fill="none" stroke="#f0f6fc" stroke-opacity="0.12"/>', 0.25))
    label = f'{f["name"]}: {f["tagline"]} {f["description"]}' + metrics_text(f.get("metrics"))
    return panel(W, H, "\n".join(body), label, glow=(0.3, 0.1))


CARD_W = 471
CARD_BODY = 15


def card_layout(p):
    x0 = 28
    size = fit_rich(p["name"], 30, CARD_W - 2 * x0 - 64)
    dl = wrap(p["description"], "geist-sans-500", CARD_BODY, CARD_W - 2 * x0)
    return size, dl


def card_height(p):
    _, dl = card_layout(p)
    return 54 + 36 + (len(dl) - 1) * 23 + 34 + 48 + 4 + (METRIC_H if p.get("metrics") else 0)


def project_card(p, colors, stars, height):
    w, x0 = CARD_W, 28
    size, dl = card_layout(p)
    body = [rich(x0 - 1, 56, p["name"], size, TEXT, GREEN, -0.4),
            star_badge(w - x0, 52, stars.get(p["repo"]), "end")]
    for k, line in enumerate(dl):
        body.append(t(x0, 92 + k * 23, line, "n", CARD_BODY, BODY))
    if p.get("metrics"):
        body.append(metrics_row(x0, 92 + (len(dl) - 1) * 23 + 22, w - 2 * x0, p["metrics"]))
    x, cy = x0, height - 48
    s, cw = chip(x, cy, p["language"].upper(), colors.get(p["language"], "#8b949e"))
    body.append(s)
    x += cw + 8
    for tag in p["tags"]:
        s, cw = chip(x, cy, tag)
        body.append(s)
        x += cw + 8
    if p.get("runLive"):
        lw = measure("RUN LIVE", "geist-mono-500", 10.5, 0.8) + 36
        body.append(f'<rect x="{w - x0 - lw:.1f}" y="{cy}" width="{lw:.1f}" height="24" rx="12" fill="#8957e5" fill-opacity="0.14" stroke="#bc8cff" stroke-opacity="0.5"/>'
                    f'<path d="M{w - x0 - lw + 10:.1f} {cy + 7.5}v9l7-4.5z" fill="#bc8cff"/>'
                    + t(w - x0 - lw + 24, cy + 16, "RUN LIVE", "m", 10.5, "#bc8cff", 0.8))
    if p.get("live"):
        lw = measure("LIVE", "geist-mono-500", 10.5, 0.8) + 34
        body.append(f'<rect x="{w - x0 - lw:.1f}" y="{cy}" width="{lw:.1f}" height="24" rx="12" fill="#2ea043" fill-opacity="0.12" stroke="#2ea043" stroke-opacity="0.5"/>'
                    f'<circle class="blink" cx="{w - x0 - lw + 13:.1f}" cy="{cy + 12}" r="3.5" fill="{GREEN}"/>'
                    + t(w - x0 - lw + 23, cy + 16, "LIVE", "m", 10.5, GREEN, 0.8))
    label = f'{p["name"]}. {p["description"]} Built with {p["language"]}, {", ".join(p["tags"]).lower()}.' + (" Live site available." if p.get("live") else "") + (" Can be run live in the browser." if p.get("runLive") else "") + metrics_text(p.get("metrics"))
    return panel(w, height, fade("".join(body), 0.05), label, glow=(0.95, 0.0))


def stack(c):
    body = [fade(rich(42, 74, "*Stack*", 44, TEXT, GREEN, -0.6), 0)]
    y = 104
    lx, maxx = 236, W - 44
    for i, row in enumerate(c["stack"]):
        parts = [f'<line x1="44" y1="{y}" x2="{W - 44}" y2="{y}" stroke="{LINE}"/>']
        cx, cy = lx, y + 18
        for name, ic in row["items"]:
            cw = measure(name, "geist-sans-500", 14) + 18 + 10 + 22
            if cx + cw > maxx:
                cx, cy = lx, cy + 44
            parts.append(f'<rect x="{cx:.1f}" y="{cy}" width="{cw:.1f}" height="34" rx="9" fill="#11161d" stroke="{LINE}"/>'
                         + icon_image(ic, cx + 11, cy + 8, 18) + t(cx + 38, cy + 22, name, "n", 14, "#e6edf3"))
            cx += cw + 8
        rows_h = cy + 34 - (y + 18)
        parts.append(t(44, y + 18 + rows_h / 2 + 4, row["label"], "m", 11, MUTED, 1.6))
        body.append(fade("".join(parts), 0.08 + i * 0.08))
        y = cy + 34 + 18
    H = y + 12
    label = "Stack. " + " ".join(f'{r["label"].title()}: {", ".join(n for n, _ in r["items"])}.' for r in c["stack"])
    return panel(W, H, "\n".join(body), label, glow=(0.95, 0.05))


def recognition(c):
    items = c["recognition"]
    colw = (W - 88) / len(items)
    dmax = max(len(wrap(a["detail"], "geist-sans-500", 14, colw - 40)) for a in items)
    H = 226 + dmax * 21 + 28
    body = [fade(rich(42, 74, "*Recognition*", 44, TEXT, GREEN, -0.6), 0)]
    for i, a in enumerate(items):
        x = 44 + i * colw
        parts = []
        if i:
            parts.append(f'<line x1="{x - 24:.1f}" y1="112" x2="{x - 24:.1f}" y2="{H - 34}" stroke="{LINE}"/>')
        parts.append(f'<path d="M{x + 4:.1f} 118l4 4-4 4-4-4z" fill="#d29922"/>' + t(x + 16, 126, a["kind"], "m", 10.5, "#d29922", 1.6))
        bw = rich_width(a["big"], 58, -0.8)
        parts.append(rich(x - 2, 182, a["big"], 58, TEXT, GREEN, -0.8) + t(x + bw + 10, 182, a["small"], "n", 15, FAINT))
        if a.get("logo"):
            parts.append(logo_image(a["logo"], x, 214 - a["logo"]["h"] + 5) + t(x + a["logo"]["w"] + 9, 214, a["title"], "s", 16.5, TEXT, -0.2))
        else:
            parts.append(t(x, 214, a["title"], "s", 16.5, TEXT, -0.2))
        for k, line in enumerate(wrap(a["detail"], "geist-sans-500", 14, colw - 40)):
            parts.append(t(x, 238 + k * 21, line, "n", 14, BODY))
        body.append(fade("".join(parts), 0.1 + i * 0.1))
    label = "Recognition. " + " ".join(f'{a["kind"].title()}, {a["title"]} ({a["big"]} {a["small"]}): {a["detail"]}.' for a in items)
    return panel(W, H, "\n".join(body), label, glow=(0.1, 0.1))


HERO_GIF = "https://raw.githubusercontent.com/Kairo-2081/LiveNiro/main/docs/media/hero.gif"
HERO_FILE = OUT / "liveniro-hero.gif"


def liveniro_video(offline=False):
    """LiveNiro's latest hero recording, embedded byte for byte.

    LiveNiro's GIF is already tightly optimised; every WebP re-encode came out larger.
    If the download fails, the copy from the last successful run is used.
    """
    if not offline:
        try:
            import urllib.request
            with urllib.request.urlopen(HERO_GIF, timeout=60) as r:
                data = r.read()
            if data[:6] in (b"GIF87a", b"GIF89a"):
                OUT.mkdir(parents=True, exist_ok=True)
                HERO_FILE.write_bytes(data)
        except Exception as e:  # keep the last good copy
            print(f"Could not refresh LiveNiro's recording ({e}); using the saved one.")
    return base64.b64encode(HERO_FILE.read_bytes()).decode()


# ---------------------------------------------------------------- data + build

def fetch_live(today):
    stars = {r["name"]: r["stargazerCount"] for r in gql(STARS_QUERY)["repositories"]["nodes"]}
    start = today - dt.timedelta(days=13 * 7 + 7)
    cal = gql(QUERY, start, today)["contributionsCollection"]["contributionCalendar"]["weeks"]
    recent = [[d["contributionCount"] for d in w["contributionDays"]] for w in cal]
    return stars, recent


def build(data=None):
    c = json.loads((SRC / "content.json").read_text(encoding="utf-8"))
    today = dt.datetime.now(TZ).date()
    if data:
        stars, recent = data["stars"], data["recent"]
    else:
        stars, recent = fetch_live(today)
    # Pad weeks to 7 days so the hero grid stays rectangular.
    recent = [wk + [0] * (7 - len(wk)) if len(wk) < 7 else wk for wk in recent]
    gif_b64 = liveniro_video(offline=bool(data))
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "hero.svg": hero(c, recent),
        "now.svg": now(c),
        "quote.svg": quote(c),
        "projects-header.svg": header("*Projects*", f'{len(c["projects"]) + 1} REPOS · {sum(stars.get(p["repo"], 0) for p in c["projects"] + [c["featured"]]):,} STARS'),
        "featured.svg": featured(c, stars, gif_b64),
        "stack.svg": stack(c),
        "stats-header.svg": header("*Stats*", "UPDATED EVERY NIGHT"),
        "recognition.svg": recognition(c),
    }
    pieces, now_markup = now_pieces(c, files["now.svg"])
    files.update(pieces)
    for o in c.get("orgLinks", []):
        files[f'{o["id"]}.svg'] = org_button(o)
    if c.get("measuredNote"):
        files["measured-note.svg"] = note_pill(c["measuredNote"])
    for link in c["links"] + c.get("liveLinks", []):
        files[f'btn-{link["id"]}.svg'] = button(link)
    ps = c["projects"]
    for i in range(0, len(ps), 2):
        pair = ps[i:i + 2]
        hgt = max(card_height(p) for p in pair)
        for p in pair:
            files[f'project-{p["repo"].lower().replace(".", "")}.svg'] = project_card(p, c["languageColors"], stars, hgt)
    for name, svg in files.items():
        (OUT / name).write_text(svg, encoding="utf-8")
    write_readme_block("now", now_markup)
    print(f"Wrote {len(files)} section images to {OUT.relative_to(ROOT)}")
    return files


if __name__ == "__main__":
    data = None
    if "--data" in sys.argv:
        data = json.load(open(sys.argv[sys.argv.index("--data") + 1]))
    build(data)
