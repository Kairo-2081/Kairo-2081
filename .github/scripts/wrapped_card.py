"""Rebuild gitshine-wrapped.svg from live GitHub data.

Run by .github/workflows/wrapped-card.yml. Needs GITHUB_TOKEN in the environment.
Pass --data FILE to render from a saved JSON response instead of calling the API.
"""
import base64
import datetime as dt
import json
import os
import sys
import urllib.request
from collections import Counter
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont

USER = "Kairo-2081"
OUT = "gitshine-wrapped.svg"
TZ = dt.timezone(dt.timedelta(hours=6))  # Asia/Dhaka
FONTS = Path(__file__).resolve().parent.parent / "fonts"  # Geist, SIL OFL (see fonts/OFL.txt)
W, H, PAD = 956, 800, 44


@lru_cache(None)
def _font(name):
    return TTFont(FONTS / f"{name}.woff2")


@lru_cache(None)
def font_b64(name):
    return base64.b64encode((FONTS / f"{name}.woff2").read_bytes()).decode()


def measure(text, name, size, tracking=0.0):
    f = _font(name)
    cmap, hmtx, upm = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
    adv = sum(hmtx[cmap.get(ord(ch), cmap[ord("?")])][0] for ch in text)
    return adv * size / upm + tracking * max(len(text) - 1, 0)

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    name
    avatarUrl(size: 96)
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
      commitContributionsByRepository(maxRepositories: 100) {
        contributions { totalCount }
        repository { primaryLanguage { name } }
      }
    }
  }
}
"""


# Commits per repository per day. One node per repo per day, so a window of
# at most 92 days always fits in a single page of 100.
COMMITS_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      commitContributionsByRepository(maxRepositories: 100) {
        contributions(first: 100) {
          pageInfo { hasNextPage }
          nodes { occurredAt commitCount }
        }
      }
    }
  }
}
"""


def gql(query, start=None, end=None, **extra):
    variables = {**({"login": USER} if "$login" in query else {}), **extra}
    if start:
        variables.update({"from": f"{start.isoformat()}T00:00:00Z", "to": f"{end.isoformat()}T23:59:59Z"})
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
        "Authorization": f"bearer {os.environ['GITHUB_TOKEN']}",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if data.get("errors"):
        sys.exit(f"GraphQL error: {data['errors']}")
    return data["data"]["user"] if "user" in data["data"] else data["data"]


def commit_days(year, today):
    per_day = Counter()
    for q_start in (1, 4, 7, 10):
        start = dt.date(year, q_start, 1)
        if start > today:
            break
        end = min(dt.date(year + (q_start == 10), (q_start + 2) % 12 + 1, 1) - dt.timedelta(days=1), today)
        cc = gql(COMMITS_QUERY, start, end)["contributionsCollection"]
        for repo in cc["commitContributionsByRepository"]:
            conn = repo["contributions"]
            if conn["pageInfo"]["hasNextPage"]:
                sys.exit("Unexpected: more than 100 commit days for one repo in a quarter")
            for n in conn["nodes"]:
                per_day[n["occurredAt"][:10]] += n["commitCount"]
    return dict(per_day)


PROFILE_QUERY = """
query($login: String!) {
  user(login: $login) {
    id
    createdAt
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100) {
      nodes { stargazerCount primaryLanguage { name color } }
    }
    repositoriesContributedTo(first: 1, contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) {
      totalCount
    }
  }
}
"""

YEAR_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
      commitContributionsByRepository(maxRepositories: 100) {
        contributions { totalCount }
        repository { name owner { login } primaryLanguage { name color } }
      }
    }
  }
}
"""

HISTORY_QUERY = """
query($owner: String!, $name: String!, $author: ID!, $after: String) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 100, after: $after, author: {id: $author}) {
            pageInfo { hasNextPage endCursor }
            nodes { authoredDate }
          }
        }
      }
    }
  }
}
"""


PR_ISSUE_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!, $prAfter: String, $isAfter: String) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      pullRequestContributions(first: 100, after: $prAfter) {
        pageInfo { hasNextPage endCursor }
        nodes { occurredAt }
      }
      issueContributions(first: 100, after: $isAfter) {
        pageInfo { hasNextPage endCursor }
        nodes { occurredAt }
      }
    }
  }
}
"""


def quarters(start, end):
    """Windows of at most one calendar quarter covering start..end."""
    q = dt.date(start.year, (start.month - 1) // 3 * 3 + 1, 1)
    while q <= end:
        nxt = dt.date(q.year + (q.month == 10), (q.month + 2) % 12 + 1, 1)
        yield max(q, start), min(nxt - dt.timedelta(days=1), end)
        q = nxt


def daily_activity(created, today):
    """Commits, pull requests and issues per day since the account was created."""
    commits, prs, issues = Counter(), Counter(), Counter()
    day = lambda iso: dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ).date().isoformat()
    for a, b in quarters(created, today):
        cc = gql(COMMITS_QUERY, a, b)["contributionsCollection"]
        for repo in cc["commitContributionsByRepository"]:
            for n in repo["contributions"]["nodes"]:
                commits[n["occurredAt"][:10]] += n["commitCount"]
        pr_after = is_after = None
        pr_done = is_done = False
        while not (pr_done and is_done):
            cc = gql(PR_ISSUE_QUERY, a, b, prAfter=pr_after, isAfter=is_after)["contributionsCollection"]
            for key, counter, done in (("pullRequestContributions", prs, pr_done), ("issueContributions", issues, is_done)):
                if not done:
                    for n in cc[key]["nodes"]:
                        counter[day(n["occurredAt"])] += 1
            pi, ii = cc["pullRequestContributions"]["pageInfo"], cc["issueContributions"]["pageInfo"]
            if not pr_done:
                pr_done, pr_after = not pi["hasNextPage"], pi["endCursor"]
            if not is_done:
                is_done, is_after = not ii["hasNextPage"], ii["endCursor"]
    return dict(commits), dict(prs), dict(issues)


def fetch_alltime(today):
    """Everything since the account was created: totals, languages, hours, months."""
    prof = gql(PROFILE_QUERY)
    created = dt.datetime.fromisoformat(prof["createdAt"].replace("Z", "+00:00")).astimezone(TZ).date()
    out = {
        "created": created.isoformat(),
        "stars": sum(r["stargazerCount"] for r in prof["repositories"]["nodes"]),
        "contributedTo": prof["repositoriesContributedTo"]["totalCount"],
        "reposByLang": {}, "commitsByLang": {}, "colors": {},
        "commits": 0, "prs": 0, "issues": 0, "days": {}, "hours": [0] * 24,
    }
    for r in prof["repositories"]["nodes"]:
        lang = r["primaryLanguage"]
        if lang:
            out["reposByLang"][lang["name"]] = out["reposByLang"].get(lang["name"], 0) + 1
            out["colors"][lang["name"]] = lang["color"] or "#8b949e"

    repos = set()
    for y in range(created.year, today.year + 1):
        start, end = max(created, dt.date(y, 1, 1)), min(dt.date(y, 12, 31), today)
        cc = gql(YEAR_QUERY, start, end)["contributionsCollection"]
        out["commits"] += cc["totalCommitContributions"]
        out["prs"] += cc["totalPullRequestContributions"]
        out["issues"] += cc["totalIssueContributions"]
        for w in cc["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                if start.isoformat() <= d["date"] <= end.isoformat():
                    out["days"][d["date"]] = d["contributionCount"]
        for r in cc["commitContributionsByRepository"]:
            repo, n = r["repository"], r["contributions"]["totalCount"]
            repos.add((repo["owner"]["login"], repo["name"]))
            lang = repo["primaryLanguage"]
            if lang:
                out["commitsByLang"][lang["name"]] = out["commitsByLang"].get(lang["name"], 0) + n
                out["colors"][lang["name"]] = lang["color"] or "#8b949e"

    # Hour of day (Dhaka time) of every commit you authored on those repos' default branches.
    for owner, name in sorted(repos):
        after = None
        for _ in range(50):  # at most 5,000 commits per repo
            repo = gql(HISTORY_QUERY, owner=owner, name=name, author=prof["id"], after=after)["repository"]
            target = ((repo or {}).get("defaultBranchRef") or {}).get("target") or {}
            hist = target.get("history")
            if not hist:
                break
            for n in hist["nodes"]:
                t = dt.datetime.fromisoformat(n["authoredDate"].replace("Z", "+00:00")).astimezone(TZ)
                out["hours"][t.hour] += 1
            if not hist["pageInfo"]["hasNextPage"]:
                break
            after = hist["pageInfo"]["endCursor"]
    out["commitDaily"], out["prDaily"], out["issueDaily"] = daily_activity(created, today)
    return out


def fetch(year, today):
    user = gql(QUERY, dt.date(year, 1, 1), today)
    user["commitDays"] = commit_days(year, today)
    user["alltime"] = fetch_alltime(today)
    with urllib.request.urlopen(user["avatarUrl"], timeout=30) as r:
        user["avatarData"] = f"data:{r.headers.get_content_type()};base64,{base64.b64encode(r.read()).decode()}"
    return user


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def longest_streak(days):
    best = run = 0
    prev = None
    for k in sorted(days):
        d = dt.date.fromisoformat(k)
        if days[k] > 0:
            run = run + 1 if prev and (d - prev).days == 1 and days[prev.isoformat()] > 0 else 1
            best = max(best, run)
        prev = d
    return best


def render_alltime(at, today):
    """The 'All time' section under the grid: totals row and three small charts."""
    created = dt.date.fromisoformat(at["created"])
    parts = []
    delay = 1.25

    # Section header and divider
    parts.append(f'<line x1="{PAD}" y1="428" x2="{W - PAD}" y2="428" stroke="#21262d"/>')
    parts.append(f'<g class="f" style="animation-delay:{delay:.2f}s"><text x="{PAD}" y="470" class="m" font-size="11.5" letter-spacing="1.6">'
                 f'<tspan fill="#f0f6fc">ALL TIME</tspan><tspan fill="#7d8590"> · SINCE {MONTHS[created.month - 1]} {created.year}</tspan></text></g>')

    # Totals row
    totals = [
        (f'{sum(at["days"].values()):,}', "CONTRIBUTIONS"),
        (f'{at["commits"]:,}', "COMMITS"),
        (f'{at["prs"]:,}', "PULL REQUESTS"),
        (f'{at["issues"]:,}', "ISSUES"),
        (f'{at["stars"]:,}', "STARS EARNED"),
        (f'{at["contributedTo"]:,}', "CONTRIBUTED TO"),
        (f'{longest_streak(at["days"])}d', "LONGEST STREAK"),
    ]
    colw = (W - 2 * PAD) / len(totals)
    for i, (v, lb) in enumerate(totals):
        x = PAD + i * colw
        div = f'<line x1="{x - 16:.1f}" y1="494" x2="{x - 16:.1f}" y2="542" stroke="#21262d"/>' if i else ""
        parts.append(f'<g class="f" style="animation-delay:{delay + 0.08 + i * 0.05:.2f}s">{div}'
                     f'<text x="{x:.1f}" y="520" class="s" font-size="28" letter-spacing="-0.6" fill="#f0f6fc">{v}</text>'
                     f'<text x="{x:.1f}" y="540" class="m" font-size="10" letter-spacing="1.2" fill="#7d8590">{lb}</text></g>')

    gap = 36
    pw = (W - 2 * PAD - 2 * gap) / 3
    px = [PAD + i * (pw + gap) for i in range(3)]
    title_y, base_y, axis_y, top_y = 592, 744, 764, 628
    pdelay = delay + 0.45

    def title(i, text):
        return (f'<text x="{px[i]:.1f}" y="{title_y}" class="m" font-size="10.5" letter-spacing="1.4" '
                f'fill="#7d8590">{text}</text>')

    # 1. Languages: by commits and by repos
    colors = at["colors"]
    by_c, by_r = Counter(at["commitsByLang"]), Counter(at["reposByLang"])
    top = [l for l, _ in by_c.most_common(4)] or [l for l, _ in by_r.most_common(4)]
    lang_svg = [title(0, "LANGUAGES")]
    for j, (label, counter, y) in enumerate((("BY COMMITS", by_c, 610), ("BY REPOS", by_r, 652))):
        total = sum(counter.values()) or 1
        lang_svg.append(f'<text x="{px[0]:.1f}" y="{y + 12}" class="h" font-size="10" letter-spacing="1" fill="#7d8590">{label}</text>')
        segs, x = [], px[0]
        for l in top + ["Other"]:
            n = counter[l] if l != "Other" else total - sum(counter[t] for t in top)
            if n <= 0:
                continue
            w = pw * n / total
            segs.append(f'<rect x="{x:.1f}" y="{y + 20}" width="{w:.1f}" height="10" fill="{colors.get(l, "#30363d") if l != "Other" else "#30363d"}"/>')
            x += w
        lang_svg.append(f'<clipPath id="lb{j}"><rect x="{px[0]:.1f}" y="{y + 20}" width="{pw:.1f}" height="10" rx="5"/></clipPath>'
                        f'<g clip-path="url(#lb{j})"><g class="gx" style="animation-delay:{pdelay + j * 0.12:.2f}s">'
                        f'<rect x="{px[0]:.1f}" y="{y + 20}" width="{pw:.1f}" height="10" fill="#161b22"/>{"".join(segs)}</g></g>')
    ctot = sum(by_c.values()) or 1
    for k, l in enumerate(top + (["Other"] if ctot > sum(by_c[t] for t in top) else [])):
        cx, cy = px[0] + (k // 3) * pw / 2, 712 + (k % 3) * 22
        n = by_c[l] if l != "Other" else ctot - sum(by_c[t] for t in top)
        col = colors.get(l, "#30363d") if l != "Other" else "#484f58"
        lang_svg.append(f'<circle cx="{cx + 4:.1f}" cy="{cy - 4}" r="4" fill="{col}"/>'
                        f'<text x="{cx + 14:.1f}" y="{cy}" class="n" font-size="12.5" fill="#f0f6fc">{esc(l)}'
                        f'<tspan class="h" font-size="10.5" fill="#7d8590"> {100 * n / ctot:.0f}%</tspan></text>')
    parts.append(f'<g class="f" style="animation-delay:{pdelay:.2f}s">{"".join(lang_svg)}</g>')

    def bars(i, values, peak_label, axis, d0):
        n = len(values)
        pitch = pw / n
        bw = max(2.0, pitch * (0.66 if n > 24 else 0.7))
        vmax = max(values) or 1
        out = []
        for k, v in enumerate(values):
            x = px[i] + k * pitch + (pitch - bw) / 2
            h = max(2.0, (base_y - top_y) * v / vmax)
            fill = "#39d353" if v == vmax and v else ("#26a641" if v else "#21262d")
            out.append(f'<rect class="gy" style="animation-delay:{d0 + k * min(0.025, 0.6 / n):.3f}s" x="{x:.1f}" y="{base_y - h:.1f}" '
                       f'width="{bw:.1f}" height="{h:.1f}" rx="{min(2.5, bw / 2):.1f}" fill="{fill}"/>')
        kmax = values.index(vmax)
        lx = min(max(px[i] + kmax * pitch + pitch / 2, px[i] + 18), px[i] + pw - 18)
        out.append(f'<g class="f" style="animation-delay:{d0 + 0.7:.2f}s"><text x="{lx:.1f}" y="{top_y - 8}" '
                   f'class="m" font-size="10.5" letter-spacing="0.6" text-anchor="middle" fill="#3fb950">{peak_label(kmax, vmax)}</text></g>')
        for k, txt, anchor in axis:
            ax = px[i] + k * pitch + (pitch / 2 if anchor == "middle" else 0) + (pitch if anchor == "end" else 0)
            out.append(f'<text x="{ax:.1f}" y="{axis_y}" class="h" font-size="10" letter-spacing="0.6" text-anchor="{anchor}" fill="#484f58">{txt}</text>')
        return "".join(out)

    # 2. Most active hours (Dhaka time)
    hours = at["hours"]
    parts.append(f'<g class="f" style="animation-delay:{pdelay + 0.1:.2f}s">{title(1, "MOST ACTIVE HOURS")}</g>')
    parts.append(bars(1, hours, lambda k, v: f"{k:02d}:00",
                      [(0, "00", "middle"), (6, "06", "middle"), (12, "12", "middle"), (18, "18", "middle"), (23, "23", "middle")],
                      pdelay + 0.2))

    # 3. Contributions per month since joining
    months, m = [], dt.date(created.year, created.month, 1)
    while m <= today:
        months.append(m)
        m = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    per = Counter()
    for k, v in at["days"].items():
        per[k[:7]] += v
    mvals = [per[f"{mm.year}-{mm.month:02d}"] for mm in months]
    lab = lambda mm: f"{MONTHS[mm.month - 1]} {mm.year % 100:02d}"
    parts.append(f'<g class="f" style="animation-delay:{pdelay + 0.2:.2f}s">{title(2, "CONTRIBUTIONS PER MONTH")}</g>')
    parts.append(bars(2, mvals, lambda k, v: f"{v:,}",
                      [(0, lab(months[0]), "start"), (len(months) - 1, lab(months[-1]), "end")],
                      pdelay + 0.3))
    return "\n".join(parts)


def render(user, year, today):
    cc = user["contributionsCollection"]
    counts = {}
    for w in cc["contributionCalendar"]["weeks"]:
        for d in w["contributionDays"]:
            day = dt.date.fromisoformat(d["date"])
            if day.year == year:
                counts[day] = d["contributionCount"]

    total = sum(counts.values())

    # Current streak; a day with nothing yet doesn't break it until it's over.
    d = today if counts.get(today, 0) > 0 else today - dt.timedelta(days=1)
    streak = 0
    while counts.get(d, 0) > 0:
        streak += 1
        d -= dt.timedelta(days=1)

    langs = Counter()
    for r in cc["commitContributionsByRepository"]:
        lang = (r["repository"]["primaryLanguage"] or {}).get("name")
        if lang:
            langs[lang] += r["contributions"]["totalCount"]
    top_lang = langs.most_common(1)[0][0] if langs else "-"

    nz = sorted(v for v in counts.values() if v)
    q = [nz[int(len(nz) * f)] for f in (0.25, 0.5, 0.75)] if nz else [0, 0, 0]

    def level(v):
        if v <= 0:
            return 0
        return 1 if v <= q[0] else 2 if v <= q[1] else 3 if v <= q[2] else 4

    colors = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
    pitch = (W - 2 * PAD + 3) / 53
    cell = pitch - 3
    x0, y0 = PAD, 282
    jan1 = dt.date(year, 1, 1)
    start = jan1 - dt.timedelta(days=(jan1.weekday() + 1) % 7)
    columns, day, pulse = {}, jan1, ""
    while day.year == year:
        col, row = (day - start).days // 7, (day.weekday() + 1) % 7
        c = colors[level(counts.get(day, 0))] if day <= today else colors[0]
        x, y = x0 + col * pitch, y0 + row * pitch
        columns.setdefault(col, []).append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="3" fill="{c}"/>')
        if day == today:  # soft "live" ring around today's square
            pulse = (f'<rect class="p" x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" '
                     f'rx="3" fill="none" stroke="#39d353" stroke-width="1.5"/>')
        day += dt.timedelta(days=1)
    # Each week column sweeps in, left to right.
    rects = [f'<g class="c" style="animation-delay:{0.35 + col * 0.018:.3f}s">{"".join(r)}</g>'
             for col, r in sorted(columns.items())]
    rects.append(pulse)

    name = esc(user.get("name") or USER)
    avatar = user["avatarData"]
    so_far = " so far" if today.year == year and today < dt.date(year, 12, 31) else ""
    grid = "\n".join(rects)

    # Type scale
    big = f"{total:,}"
    big_w = measure(big, "geist-sans-600", 96, -4.5)
    cap = f"CONTRIBUTIONS IN {year}{so_far.upper()}"
    cap_w = measure(cap, "geist-mono-500", 11.5, 1.6)
    best = max(user.get("commitDays", {}).values(), default=0)
    items = [(str(streak), "DAY STREAK"), (top_lang, "TOP LANGUAGE"), (f"{best:,}", "MOST COMMITS IN A DAY")]

    # Fit the stats row inside the card: shrink the gaps first, then the type.
    left = PAD + max(big_w, cap_w)
    room = W - PAD - left
    scale = 1.0
    while True:
        widths = [max(measure(v, "geist-sans-600", 36 * scale, -1 * scale),
                      measure(lb, "geist-mono-500", 11.5 * scale, 1.6 * scale)) for v, lb in items]
        gap = min(56.0, (room - sum(widths)) / len(items))
        if gap >= 36 or scale <= 0.6:
            break
        scale -= 0.04
    stats, x = [], left + gap
    for (value, label), w in zip(items, widths):
        stats.append(
            f'<line x1="{x - gap / 2:.1f}" y1="160" x2="{x - gap / 2:.1f}" y2="244" stroke="#21262d"/>\n'
            f'<text x="{x:.1f}" y="208" class="s" font-size="{36 * scale:.1f}" letter-spacing="{-1 * scale:.2f}" fill="#f0f6fc">{esc(value)}</text>\n'
            f'<text x="{x:.1f}" y="240" class="m" font-size="{11.5 * scale:.2f}" letter-spacing="{1.6 * scale:.2f}" fill="#7d8590">{label}</text>')
        x += w + gap

    faces = "".join(
        f'@font-face{{font-family:"{fam}";font-weight:{w};src:url(data:font/woff2;base64,{font_b64(f"{file}-{w}")}) format("woff2")}}'
        for fam, file, ws in (("G", "geist-sans", (500, 600)), ("GM", "geist-mono", (400, 500))) for w in ws)

    alltime = render_alltime(user["alltime"], today) if user.get("alltime") else ""
    stats_svg = "\n".join(f'<g class="f" style="animation-delay:{0.22 + i * 0.1:.2f}s">{st}</g>'
                          for i, st in enumerate(stats))

    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{USER}'s {year} on GitHub: {total:,} contributions, {streak} day streak, top language {esc(top_lang)}, {best:,} commits on the best day">
<style>{faces}
.s{{font-family:"G",sans-serif;font-weight:600}}.n{{font-family:"G",sans-serif;font-weight:500}}
.m{{font-family:"GM",monospace;font-weight:500}}.h{{font-family:"GM",monospace;font-weight:400}}
.c,.f{{transform-box:fill-box;transform-origin:center}}
.c{{animation:pop .5s cubic-bezier(.2,.8,.2,1) both}}
.f{{animation:rise .7s cubic-bezier(.2,.8,.2,1) both}}
.gx{{transform-box:fill-box;transform-origin:0 50%;animation:gx .9s cubic-bezier(.2,.8,.2,1) both}}
.gy{{transform-box:fill-box;transform-origin:50% 100%;animation:gy .6s cubic-bezier(.2,.8,.2,1) both}}
@keyframes gx{{from{{transform:scaleX(0)}}to{{transform:none}}}}
@keyframes gy{{from{{transform:scaleY(0)}}to{{transform:none}}}}
.p{{opacity:0;transform-box:fill-box;transform-origin:center;animation:ping 2.4s ease-out 2s infinite}}
@keyframes pop{{from{{opacity:0;transform:scale(.4)}}to{{opacity:1;transform:none}}}}
@keyframes rise{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:none}}}}
@keyframes ping{{0%{{opacity:.9;transform:scale(1)}}70%,100%{{opacity:0;transform:scale(2.1)}}}}
@media (prefers-reduced-motion:reduce){{.c,.f,.p,.gx,.gy{{animation:none}}}}</style>
<defs>
<clipPath id="av"><circle cx="66" cy="70" r="22"/></clipPath>
<radialGradient id="glow" cx="0.82" cy="0.78" r="0.55"><stop offset="0" stop-color="#2ea043" stop-opacity="0.10"/><stop offset="1" stop-color="#2ea043" stop-opacity="0"/></radialGradient>
</defs>
<rect width="{W}" height="{H}" rx="14" fill="#0d1117"/>
<rect width="{W}" height="{H}" rx="14" fill="url(#glow)"/>
<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="13.5" fill="none" stroke="#f0f6fc" stroke-opacity="0.08"/>
<g class="f" style="animation-delay:0s">
<image x="44" y="48" width="44" height="44" clip-path="url(#av)" xlink:href="{avatar}" href="{avatar}"/>
<circle cx="66" cy="70" r="22.5" fill="none" stroke="#f0f6fc" stroke-opacity="0.15"/>
<text x="102" y="66" class="s" font-size="18" letter-spacing="-0.2" fill="#f0f6fc">{name}</text>
<text x="102" y="87" class="h" font-size="13" fill="#7d8590">@{USER}</text>
</g>
<g class="f" style="animation-delay:.12s">
<text x="{PAD - 4}" y="208" class="s" font-size="96" letter-spacing="-4.5" fill="#f0f6fc">{big}</text>
<text x="{PAD}" y="240" class="m" font-size="11.5" letter-spacing="1.6" fill="#7d8590">{cap}</text>
</g>
{stats_svg}
{grid}
{alltime}
</svg>
''', total, streak, top_lang


GRAPH_OUT = "all-time-graph.svg"
DASH = ' stroke-dasharray="2 5"'


def smooth_path(pts):
    """Monotone cubic (Fritsch-Carlson) through pts, so cumulative lines never dip."""
    n = len(pts)
    if n < 2:
        return f"M{pts[0][0]:.1f},{pts[0][1]:.1f}" if pts else ""
    dx = [pts[i + 1][0] - pts[i][0] for i in range(n - 1)]
    sl = [(pts[i + 1][1] - pts[i][1]) / dx[i] if dx[i] else 0 for i in range(n - 1)]
    m = [sl[0]] + [0 if sl[i - 1] * sl[i] <= 0 else (sl[i - 1] + sl[i]) / 2 for i in range(1, n - 1)] + [sl[-1]]
    for i in range(n - 1):
        if sl[i] == 0:
            m[i] = m[i + 1] = 0
        else:
            a, b = m[i] / sl[i], m[i + 1] / sl[i]
            h = a * a + b * b
            if h > 9:
                t = 3 / h ** 0.5
                m[i], m[i + 1] = t * a * sl[i], t * b * sl[i]
    d = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(n - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        h = dx[i] / 3
        d.append(f"C{x0 + h:.1f},{y0 + m[i] * h:.1f} {x1 - h:.1f},{y1 - m[i + 1] * h:.1f} {x1:.1f},{y1:.1f}")
    return "".join(d)


def nice_ticks(vmax, most=5):
    """Smallest round step that covers vmax in at most `most` gridlines."""
    vmax = max(vmax, 1)
    mag = 10 ** (len(str(int(vmax))) - 2)
    for step in (k * mag * 10 ** e for e in range(0, 4) for k in (1, 2, 2.5, 5)):
        n = -(-vmax // step)
        if n <= most:
            n = max(int(n), 2)
            return [step * i for i in range(n + 1)], step * n
    return [0, vmax], vmax


def short(n):
    return f"{n / 1000:g}k" if n >= 1000 else f"{n:g}"


def render_graph(at, today):
    """Cumulative all-time activity: contributions, commits and pull requests."""
    W2, H2 = 956, 470
    created = dt.date.fromisoformat(at["created"])
    series = [
        ("CONTRIBUTIONS", at["days"], "#39d353"),
        ("COMMITS", at.get("commitDaily", {}), "#58a6ff"),
        ("PULL REQUESTS", at.get("prDaily", {}), "#bc8cff"),
    ]
    # Weekly cumulative samples, plus today as the last point.
    samples, d = [], created
    while d < today:
        samples.append(d)
        d += dt.timedelta(days=7)
    samples.append(today)
    days_total = max((today - created).days, 1)
    x0, x1, y_top, y_bot = 92, W2 - PAD, 150, 392

    cums = []
    for _, daily, _ in series:
        acc, run, i, out = 0, [], 0, []
        keys = sorted(k for k in daily if k >= created.isoformat())
        for sd in samples:
            iso = sd.isoformat()
            while i < len(keys) and keys[i] <= iso:
                acc += daily[keys[i]]
                i += 1
            out.append(acc)
        cums.append(out)
    ticks, top = nice_ticks(max(max(c) for c in cums))

    X = lambda sd: x0 + (x1 - x0) * (sd - created).days / days_total
    Y = lambda v: y_bot - (y_bot - y_top) * v / top

    faces = "".join(
        f'@font-face{{font-family:"{fam}";font-weight:{w};src:url(data:font/woff2;base64,{font_b64(f"{file}-{w}")}) format("woff2")}}'
        for fam, file, ws in (("G", "geist-sans", (600,)), ("GM", "geist-mono", (400, 500))) for w in ws) + "".join(
        f'@font-face{{font-family:"IS";font-style:{st};src:url(data:font/woff2;base64,{font_b64(f)}) format("woff2")}}'
        for f, st in (("instrument-serif-400", "normal"), ("instrument-serif-400i", "italic")))
    out = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W2}" height="{H2}" viewBox="0 0 {W2} {H2}" role="img" aria-label="{USER}'s all-time activity since {MONTHS[created.month - 1].title()} {created.year}: {", ".join(f"{c[-1]:,} {n.lower()}" for (n, _, _), c in zip(series, cums))}">
<style>{faces}
.s{{font-family:"G",sans-serif;font-weight:600}}.m{{font-family:"GM",monospace;font-weight:500}}.h{{font-family:"GM",monospace;font-weight:400}}
.d{{font-family:"IS",serif;font-weight:400}}.di{{font-family:"IS",serif;font-weight:400;font-style:italic}}
.f{{animation:rise .7s cubic-bezier(.2,.8,.2,1) both}}
.ln{{stroke-dasharray:1;stroke-dashoffset:1;animation:draw 1.8s cubic-bezier(.5,0,.15,1) forwards}}
.ar{{animation:fade 1.2s ease-out both}}
.dt{{transform-box:fill-box;transform-origin:center;animation:pop .45s cubic-bezier(.2,.8,.2,1.4) both}}
.p{{opacity:0;transform-box:fill-box;transform-origin:center;animation:ping 2.4s ease-out 2.6s infinite}}
@keyframes rise{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:none}}}}
@keyframes draw{{to{{stroke-dashoffset:0}}}}
@keyframes fade{{from{{opacity:0}}to{{opacity:1}}}}
@keyframes pop{{from{{opacity:0;transform:scale(0)}}to{{opacity:1;transform:none}}}}
@keyframes ping{{0%{{opacity:.8;transform:scale(1)}}70%,100%{{opacity:0;transform:scale(3)}}}}
@media (prefers-reduced-motion:reduce){{.f,.ar,.dt,.p{{animation:none}}.ln{{animation:none;stroke-dashoffset:0}}}}</style>
<defs>
<radialGradient id="gglow" cx="0.85" cy="0.2" r="0.6"><stop offset="0" stop-color="#2ea043" stop-opacity="0.09"/><stop offset="1" stop-color="#2ea043" stop-opacity="0"/></radialGradient>
<filter id="blur" x="-10%" y="-30%" width="120%" height="160%"><feGaussianBlur stdDeviation="5"/></filter>
<clipPath id="plot"><rect x="{x0}" y="{y_top - 12}" width="{x1 - x0 + 12}" height="{y_bot - y_top + 14}"/></clipPath>
</defs>
<rect width="{W2}" height="{H2}" rx="14" fill="#0d1117"/>
<rect width="{W2}" height="{H2}" rx="14" fill="url(#gglow)"/>
<rect x="0.5" y="0.5" width="{W2 - 1}" height="{H2 - 1}" rx="13.5" fill="none" stroke="#f0f6fc" stroke-opacity="0.08"/>
<g class="f"><text x="{PAD - 2}" y="70" class="d" font-size="40" letter-spacing="-0.6" fill="#f0f6fc" xml:space="preserve">All-time <tspan class="di" fill="#3fb950">activity</tspan></text>
<text x="{PAD}" y="96" class="m" font-size="11" letter-spacing="1.6" fill="#7d8590">CUMULATIVE · SINCE {MONTHS[created.month - 1]} {created.year}</text></g>''']

    # Legend: totals, right-aligned
    lx = W2 - PAD
    legend = []
    for k, ((name, _, col), c) in enumerate(reversed(list(zip(series, cums)))):
        val = f"{c[-1]:,}"
        w = max(measure(val, "geist-sans-600", 24, -0.6), measure(name, "geist-mono-500", 10, 1.3) + 14)
        lx -= w
        legend.append(f'<g class="f" style="animation-delay:{0.1 + (len(series) - 1 - k) * 0.08:.2f}s">'
                      f'<text x="{lx:.1f}" y="68" class="s" font-size="24" letter-spacing="-0.6" fill="#f0f6fc">{val}</text>'
                      f'<circle cx="{lx + 3.5:.1f}" cy="87.5" r="3.5" fill="{col}"/>'
                      f'<text x="{lx + 14:.1f}" y="91" class="m" font-size="10" letter-spacing="1.3" fill="#7d8590">{name}</text></g>')
        lx -= 40
    out += legend

    # Grid and y labels
    for t in ticks:
        y = Y(t)
        out.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="#f0f6fc" stroke-opacity="{0.10 if t == 0 else 0.05}"'
                   f'{"" if t == 0 else DASH}/>')
        out.append(f'<text x="{x0 - 14}" y="{y + 3.5:.1f}" class="h" font-size="10.5" text-anchor="end" fill="#484f58">{short(t)}</text>')

    # Month labels along the bottom (thinned to fit)
    months, m = [], dt.date(created.year, created.month, 1)
    while m <= today:
        if m >= created.replace(day=1):
            months.append(m)
        m = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    step = max(1, -(-len(months) // 8))
    for k, mm in enumerate(months):
        x = X(max(mm, created))
        if k % step or x > x1 - 30:
            continue
        lab = MONTHS[mm.month - 1] if (mm.month != 1 and k) else f"{MONTHS[mm.month - 1]} {mm.year % 100:02d}"
        out.append(f'<text x="{x:.1f}" y="{y_bot + 26}" class="h" font-size="10.5" letter-spacing="0.8" fill="#484f58">{lab}</text>')
    out.append(f'<text x="{x1}" y="{y_bot + 26}" class="m" font-size="10.5" letter-spacing="0.8" text-anchor="end" fill="#7d8590">TODAY</text>')

    # Lines: area under the top series, a soft glow, then the crisp line and an end dot.
    plot = ['<g clip-path="url(#plot)">']
    for k, ((name, _, col), c) in enumerate(zip(series, cums)):
        pts = [(X(sd), Y(v)) for sd, v in zip(samples, c)]
        path = smooth_path(pts)
        gid = f"ga{k}"
        out.append(f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
                   f'<stop offset="0" stop-color="{col}" stop-opacity="{0.28 if k == 0 else 0.12}"/>'
                   f'<stop offset="1" stop-color="{col}" stop-opacity="0"/></linearGradient></defs>')
        delay = 0.35 + k * 0.18
        plot.append(f'<path class="ar" style="animation-delay:{delay + 0.9:.2f}s" d="{path}L{pts[-1][0]:.1f},{y_bot}L{pts[0][0]:.1f},{y_bot}Z" fill="url(#{gid})"/>')
        plot.append(f'<path class="ln" style="animation-delay:{delay:.2f}s" pathLength="1" d="{path}" fill="none" stroke="{col}" '
                    f'stroke-width="6" stroke-opacity="0.35" filter="url(#blur)"/>')
        plot.append(f'<path class="ln" style="animation-delay:{delay:.2f}s" pathLength="1" d="{path}" fill="none" stroke="{col}" '
                    f'stroke-width="{2.4 if k == 0 else 2}" stroke-linecap="round" stroke-linejoin="round"/>')
        ex, ey = pts[-1]
        plot.append(f'<circle class="p" cx="{ex:.1f}" cy="{ey:.1f}" r="4" fill="none" stroke="{col}" stroke-width="1.5"/>'
                    f'<circle class="dt" style="animation-delay:{delay + 1.7:.2f}s" cx="{ex:.1f}" cy="{ey:.1f}" r="4.5" fill="{col}" stroke="#0d1117" stroke-width="2"/>')
    plot.append("</g>")
    out += plot
    out.append("</svg>\n")
    return "\n".join(out)


def main():
    today = dt.datetime.now(TZ).date()
    year = today.year
    if "--data" in sys.argv:
        user = json.load(open(sys.argv[sys.argv.index("--data") + 1]))
        today = dt.date.fromisoformat(user.pop("today"))
        year = today.year
    else:
        user = fetch(year, today)
    svg, total, streak, lang = render(user, year, today)
    open(OUT, "w", encoding="utf-8").write(svg)
    if user.get("alltime"):
        open(GRAPH_OUT, "w", encoding="utf-8").write(render_graph(user["alltime"], today))
    print(f"{year}: {total} contributions, {streak} day streak, top language {lang}")


if __name__ == "__main__":
    main()
