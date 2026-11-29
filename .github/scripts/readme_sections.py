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

STARS_QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(ownerAffiliations: OWNER, first: 100) { nodes { name stargazerCount } }
  }
}
"""


# ---------------------------------------------------------------- shared drawing helpers

FONT_FILES = {"s": ("G", "geist-sans", 600), "n": ("G", "geist-sans", 500), "m": ("GM", "geist-mono", 500), "h": ("GM", "geist-mono", 400)}


def faces(body):
    """Embed only the font weights this image actually uses."""
    used = set(re.findall(r'class="(?:[^"]* )?([snmh])(?: [^"]*)?"', body))
    return "".join(
        f'@font-face{{font-family:"{fam}";font-weight:{w};src:url(data:font/woff2;base64,{font_b64(f"{file}-{w}")}) format("woff2")}}'
        for fam, file, w in (FONT_FILES[k] for k in sorted(used)))


CSS = """
.s{font-family:"G",sans-serif;font-weight:600}.n{font-family:"G",sans-serif;font-weight:500}
.m{font-family:"GM",monospace;font-weight:500}.h{font-family:"GM",monospace;font-weight:400}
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
    H = 290
    body = []
    body.append(fade(f'<circle cx="52" cy="66" r="4" fill="{GREEN}"/>' + t(64, 70, h["kicker"], "m", 11.5, GREEN, 1.8), 0))
    body.append(fade(t(44, 150, h["name"], "s", 64, TEXT, -2.8), 0.08))
    for i, line in enumerate(wrap(h["pitch"], "geist-sans-500", 21, 520)):
        body.append(fade(t(46, 194 + i * 28, line, "n", 21, SUB, -0.2), 0.16 + i * 0.05))

    # Terminal line, typed out once, with a blinking cursor.
    y = 252
    prefix = h["building_prefix"]
    names = h["building"]
    joined = prefix + ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1]
    full_w = measure(joined, "geist-mono-400", 14, 0)
    spans, x = [], 46.0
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

    # Recent activity: the last 13 weeks of your real contribution calendar.
    levels = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
    weeks = recent[-13:]
    nz = sorted(v for wk in weeks for v in wk if v > 0)
    q = [nz[int(len(nz) * f)] for f in (0.25, 0.5, 0.75)] if nz else [1, 1, 1]
    lvl = lambda v: 0 if v <= 0 else 1 if v <= q[0] else 2 if v <= q[1] else 3 if v <= q[2] else 4
    gx0, gy0, p, cs = W - 44 - 13 * 20 + 4, 56, 20, 16
    for ci, wk in enumerate(weeks):
        op = 0.18 + 0.82 * (ci / max(len(weeks) - 1, 1)) ** 1.4
        cells = "".join(f'<rect x="{gx0 + ci * p}" y="{gy0 + ri * p}" width="{cs}" height="{cs}" rx="3.5" fill="{levels[lvl(v)]}"/>'
                        for ri, v in enumerate(wk))
        body.append(f'<g opacity="{op:.2f}"><g class="c" style="animation-delay:{0.2 + ci * 0.04:.2f}s">{cells}</g></g>')
    body.append(t(W - 44, gy0 + 7 * p + 18, "LAST 13 WEEKS", "m", 10, FAINT, 1.4, "end"))

    css = (f"@keyframes type{{from{{transform:scaleX(0)}}to{{transform:none}}}}"
           f"@keyframes caret{{from{{transform:translateX(-{full_w + 3:.1f}px)}}to{{transform:none}}}}")
    label = f'{h["name"]}. {h["pitch"]} {joined.lstrip("> ")}.'
    return panel(W, H, "\n".join(body), label, extra_css=css)


ICON_PATHS = {
    "globe": '<circle cx="8" cy="8" r="6.6" fill="none" stroke="{c}" stroke-width="1.4"/><ellipse cx="8" cy="8" rx="2.9" ry="6.6" fill="none" stroke="{c}" stroke-width="1.2"/><path d="M1.6 8h12.8M2.6 4.6h10.8M2.6 11.4h10.8" stroke="{c}" stroke-width="1.1"/>',
    "linkedin": '<rect width="16" height="16" rx="3.2" fill="#0a66c2"/><rect x="3.3" y="6.3" width="2.1" height="6.4" fill="#fff"/><circle cx="4.35" cy="4.2" r="1.25" fill="#fff"/><path d="M7.2 6.3h2v.95c.35-.6 1.1-1.1 2.15-1.1 1.75 0 2.35 1.1 2.35 2.75v3.8h-2.1V9.3c0-.85-.2-1.5-1-1.5-.85 0-1.3.6-1.3 1.6v3.3H7.2z" fill="#fff"/>',
    "mail": '<rect x=".9" y="2.6" width="14.2" height="10.8" rx="2.2" fill="none" stroke="#ea4335" stroke-width="1.5"/><path d="M1.8 4l6.2 4.6L14.2 4" fill="none" stroke="#ea4335" stroke-width="1.5" stroke-linejoin="round"/>',
}


def button(link):
    label = link["label"]
    tw = measure(label, "geist-mono-500", 12, 1.6)
    w, h = int(tw + 16 + 10 + 2 * 20), 46
    if link["icon"] == "github":
        ic = icon_image("github", 20, 15, 16)
    else:
        ic = f'<g transform="translate(20 15)">{ICON_PATHS[link["icon"]].format(c=GREEN)}</g>'
    body = fade(ic + t(46, 27.5, label, "m", 12, TEXT, 1.6), 0.1)
    return panel(w, h, body, f'{label.title()}: {link["url"].replace("mailto:", "")}', rx=12)


def now(c):
    n = c["now"]
    body, y = [], 70
    body.append(fade(t(44, y, "Now", "s", 26, TEXT, -0.6), 0))
    sw = measure(n["status"], "geist-mono-500", 10.5, 1.4)
    body.append(fade(f'<circle cx="{W - 44 - sw - 12:.1f}" cy="{y - 4.5}" r="4" fill="{GREEN}"/>'
                     + t(W - 44, y, n["status"], "m", 10.5, MUTED, 1.4, "end"), 0.08))
    y += 30
    for i, r in enumerate(n["rows"]):
        parts = [f'<line x1="44" y1="{y}" x2="{W - 44}" y2="{y}" stroke="{LINE}"/>']
        ty = y + 34
        parts.append(t(44, ty, r["label"], "m", 11, MUTED, 1.6))
        tl = wrap(r["title"], "geist-sans-600", 17, W - 44 - 236)
        for k, line in enumerate(tl):
            parts.append(t(236, ty + k * 24, line, "s", 17, TEXT, -0.2))
        dy = ty + (len(tl) - 1) * 24 + 26
        dl = wrap(r["detail"], "geist-sans-500", 14, W - 44 - 236)
        for k, line in enumerate(dl):
            parts.append(t(236, dy + k * 22, line, "n", 14, SUB))
        body.append(fade("".join(parts), 0.16 + i * 0.1))
        y = dy + (len(dl) - 1) * 22 + 28
    H = y + 14
    label = "Now. " + " ".join(f'{r["label"].title()}: {r["title"]}. {r["detail"]}' for r in n["rows"]) + f' {n["status"].title()}.'
    return panel(W, H, "\n".join(body), label, glow=(0.9, 0.1))


def header(title, note):
    body = fade(t(44, 50, title, "s", 26, TEXT, -0.6) + t(W - 44, 49, note, "m", 10.5, MUTED, 1.4, "end"), 0)
    return panel(W, 80, body, f"{title}. {note.title()}", glow=(0.9, 0.5))


MIN_STARS = 3  # below this a count reads as "unused", so leave it off the card


def stars_text(n):
    return f"★ {n:,}" if n is not None and n >= MIN_STARS else ""


def featured(c, stars, gif_b64):
    f = c["featured"]
    dl = wrap(f["description"], "geist-sans-500", 13.5, 420)
    H = max(300, 172 + (len(dl) - 1) * 21 + 30 + 24 + 40)
    colors = c["languageColors"]
    lx = 44
    body = [fade(t(lx, 66, f["kicker"], "m", 11, "#bc8cff", 1.8), 0)]
    st = stars.get(f["repo"])
    body.append(fade(t(lx, 112, f["name"], "s", 34, TEXT, -1.2)
                     + (t(lx + measure(f["name"], "geist-sans-600", 34, -1.2) + 14, 112, stars_text(st), "m", 12, MUTED, 0.6) if stars_text(st) else ""), 0.06))
    body.append(fade(t(lx, 140, f["tagline"], "n", 16, TEXT, -0.1), 0.1))
    body.append(fade("".join(t(lx, 172 + k * 21, line, "n", 13.5, SUB) for k, line in enumerate(dl)), 0.14))
    x, chips = lx, []
    for i, tag in enumerate(f["tags"]):
        s, w = chip(x, H - 64, tag.upper(), colors.get(f["language"]) if i == 0 else None)
        chips.append(s)
        x += w + 8
    body.append(fade("".join(chips), 0.2))
    # The GIF, framed on the right.
    gw, gh = 420, 236
    gx, gy = W - 44 - gw, (H - gh) / 2
    body.append(fade(f'<clipPath id="gif"><rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="10"/></clipPath>'
                     f'<image x="{gx}" y="{gy}" width="{gw}" height="{gh}" preserveAspectRatio="xMidYMid slice" clip-path="url(#gif)" '
                     f'href="data:image/gif;base64,{gif_b64}"/>'
                     f'<rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="10" fill="none" stroke="#f0f6fc" stroke-opacity="0.12"/>', 0.25))
    label = f'{f["name"]}: {f["tagline"]} {f["description"]}'
    return panel(W, H, "\n".join(body), label, glow=(0.3, 0.1))


CARD_W = 471


def project_card(p, colors, stars, height):
    w, x0 = CARD_W, 28
    body = []
    title_lines = wrap(p["name"], "geist-sans-600", 21, w - 2 * x0 - 70)
    for k, line in enumerate(title_lines):
        body.append(t(x0, 50 + k * 26, line, "s", 21, TEXT, -0.5))
    st = stars.get(p["repo"])
    if stars_text(st):
        body.append(t(w - x0, 50, stars_text(st), "m", 12, MUTED, 0.6, "end"))
    y = 50 + (len(title_lines) - 1) * 26 + 30
    for k, line in enumerate(wrap(p["description"], "geist-sans-500", 14, w - 2 * x0)):
        body.append(t(x0, y + k * 22, line, "n", 14, SUB))
    x, cy = x0, height - 48
    s, cw = chip(x, cy, p["language"].upper(), colors.get(p["language"], "#8b949e"))
    body.append(s)
    x += cw + 8
    for tag in p["tags"]:
        s, cw = chip(x, cy, tag)
        body.append(s)
        x += cw + 8
    if p.get("live"):
        lw = measure("LIVE", "geist-mono-500", 10.5, 0.8) + 34
        body.append(f'<rect x="{w - x0 - lw:.1f}" y="{cy}" width="{lw:.1f}" height="24" rx="12" fill="#2ea043" fill-opacity="0.12" stroke="#2ea043" stroke-opacity="0.5"/>'
                    f'<circle class="blink" cx="{w - x0 - lw + 13:.1f}" cy="{cy + 12}" r="3.5" fill="{GREEN}"/>'
                    + t(w - x0 - lw + 23, cy + 16, "LIVE", "m", 10.5, GREEN, 0.8))
    label = f'{p["name"]}. {p["description"]} Built with {p["language"]}, {", ".join(p["tags"]).lower()}.' + (" Live site available." if p.get("live") else "")
    return panel(w, height, fade("".join(body), 0.05), label, glow=(0.95, 0.0))


def card_height(p):
    tl = len(wrap(p["name"], "geist-sans-600", 21, CARD_W - 56 - 70))
    dl = len(wrap(p["description"], "geist-sans-500", 14, CARD_W - 56))
    return 50 + (tl - 1) * 26 + 30 + (dl - 1) * 22 + 34 + 48 + 6


def stack(c):
    body = [fade(t(44, 70, "Stack", "s", 26, TEXT, -0.6), 0)]
    y = 100
    lx, maxx = 236, W - 44
    for i, row in enumerate(c["stack"]):
        parts = [f'<line x1="44" y1="{y}" x2="{W - 44}" y2="{y}" stroke="{LINE}"/>']
        cx, cy = lx, y + 18
        for name, ic in row["items"]:
            cw = measure(name, "geist-sans-500", 13.5) + 18 + 10 + 22
            if cx + cw > maxx:
                cx, cy = lx, cy + 44
            parts.append(f'<rect x="{cx:.1f}" y="{cy}" width="{cw:.1f}" height="34" rx="9" fill="#11161d" stroke="{LINE}"/>'
                         + icon_image(ic, cx + 11, cy + 8, 18) + t(cx + 38, cy + 22, name, "n", 13.5, "#e6edf3"))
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
    H = 208 + max(len(wrap(a["detail"], "geist-sans-500", 13, colw - 40)) for a in items) * 19 + 26
    body = [fade(t(44, 62, "Recognition", "s", 26, TEXT, -0.6), 0)]
    colw = (W - 88) / len(items)
    for i, a in enumerate(items):
        x = 44 + i * colw
        parts = []
        if i:
            parts.append(f'<line x1="{x - 24:.1f}" y1="96" x2="{x - 24:.1f}" y2="{H - 34}" stroke="{LINE}"/>')
        parts.append(f'<path d="M{x + 4:.1f} 104l4 4-4 4-4-4z" fill="#d29922"/>' + t(x + 16, 112, a["kind"], "m", 10.5, "#d29922", 1.6))
        bw = measure(a["big"], "geist-sans-600", 40, -1.4)
        parts.append(t(x, 160, a["big"], "s", 40, TEXT, -1.4) + t(x + bw + 8, 160, a["small"], "n", 16, FAINT))
        parts.append(t(x, 188, a["title"], "s", 15.5, TEXT, -0.2))
        for k, line in enumerate(wrap(a["detail"], "geist-sans-500", 13, colw - 40)):
            parts.append(t(x, 208 + k * 19, line, "n", 13, SUB))
        body.append(fade("".join(parts), 0.1 + i * 0.1))
    label = "Recognition. " + " ".join(f'{a["kind"].title()}, {a["title"]} ({a["big"]} {a["small"]}): {a["detail"]}.' for a in items)
    return panel(W, H, "\n".join(body), label, glow=(0.1, 0.1))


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
    gif_b64 = base64.b64encode((SRC / "liveniro-hero.gif").read_bytes()).decode()
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "hero.svg": hero(c, recent),
        "now.svg": now(c),
        "projects-header.svg": header("Projects", f'{len(c["projects"]) + 1} REPOS · ★ {sum(stars.get(p["repo"], 0) for p in c["projects"] + [c["featured"]]):,} STARS'),
        "featured.svg": featured(c, stars, gif_b64),
        "stack.svg": stack(c),
        "stats-header.svg": header("Stats", "UPDATED EVERY NIGHT"),
        "recognition.svg": recognition(c),
    }
    for link in c["links"]:
        files[f'btn-{link["id"]}.svg'] = button(link)
    ps = c["projects"]
    for i in range(0, len(ps), 2):
        pair = ps[i:i + 2]
        hgt = max(card_height(p) for p in pair)
        for p in pair:
            files[f'project-{p["repo"].lower().replace(".", "")}.svg'] = project_card(p, c["languageColors"], stars, hgt)
    for name, svg in files.items():
        (OUT / name).write_text(svg, encoding="utf-8")
    print(f"Wrote {len(files)} section images to {OUT.relative_to(ROOT)}")
    return files


if __name__ == "__main__":
    data = None
    if "--data" in sys.argv:
        data = json.load(open(sys.argv[sys.argv.index("--data") + 1]))
    build(data)
