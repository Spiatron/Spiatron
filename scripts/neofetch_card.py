"""Build a neofetch-style profile card: ASCII portrait + terminal key/values.

The portrait comes from assets/portrait-*.txt (made once, locally).
Writes assets/neofetch-dark.svg and assets/neofetch-light.svg.
Stats are real: GitHub GraphQL + REST with GITHUB_TOKEN (in the workflow).
Usage: python scripts/neofetch_card.py [output_dir]
"""

import base64
import calendar
import datetime as dt
import html
import json
import os
import sys
import time
import urllib.error
import urllib.request

USER = os.environ.get("GH_USER", "Spiatron")
TOKEN = os.environ.get("GITHUB_TOKEN")
FONT = "assets/fonts/jbmono-500.woff2"

# ---- What the card says about you (edit here) ------------------------------
HEADER = "ahsan@spiatron"
BIRTHDAY = "2002-03-20"  # Uptime shows your age from this date
INFO = [
    ("OS", "Windows 11, Ubuntu Linux, iOS 26, Android 14"),
    ("Uptime", "{age}"),
    ("Kernel", "Full-Stack Engineer"),
    ("IDE", "VS Code"),
    None,
    ("Languages.Programming", "Python, TypeScript, Rust, JavaScript"),
    ("Languages.Frameworks", "FastAPI, React, Next.js, Tauri"),
    ("Languages.Real", "English, Urdu"),
    None,
    ("Hobbies.Building", "bots, scrapers, automations"),
    ("Hobbies.Gaming", "Valorant, Tekken"),
    ("Hobbies.Soulslike", "Sekiro, Elden Ring, Lies of P"),
    ("Hobbies.Action", "Black Myth: Wukong, Phantom Blade Zero"),
]
CONTACT = [
    ("LinkedIn", "ahsan-hafeez-116943278"),
    ("Discord", "Spiatron"),
    ("Email", "ahsanhafeez506@gmail.com"),
    ("GitHub", USER),
]

THEMES = {
    "dark": dict(bg="#161b22", text="#c9d1d9", key="#ffa657", value="#a5d6ff", dots="#616e7f",
                 border="#30363d", add="#3fb950", dele="#f85149"),
    "light": dict(bg="#f6f8fa", text="#24292f", key="#953800", value="#0a3069", dots="#c2cfde",
                  border="#d0d7de", add="#1a7f37", dele="#cf222e"),
}

W, LINE, X_ASCII, X_INFO, WIDTH_CH = 1015, 20, 18, 425, 60
ASCII_LINE = 12
ASCII_FONT = 10


# ---- GitHub data -------------------------------------------------------------
def http(url, data=None):
    headers = {"User-Agent": "spiatron-readme", "Accept": "application/vnd.github+json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, (json.load(r) if r.status != 204 else None)


def gql(query, **variables):
    _, body = http("https://api.github.com/graphql", {"query": query, "variables": variables})
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


def total_commits(created):
    """All-time commit contributions, one year at a time (GraphQL limit)."""
    q = """query($u:String!,$f:DateTime!,$t:DateTime!){user(login:$u){contributionsCollection(from:$f,to:$t){
           totalCommitContributions restrictedContributionsCount}}}"""
    total, now = 0, dt.datetime.now(dt.timezone.utc)
    for year in range(created.year, now.year + 1):
        frm = max(created, dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc))
        to = min(now, dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc))
        cc = gql(q, u=USER, f=frm.isoformat(), t=to.isoformat())["user"]["contributionsCollection"]
        total += cc["totalCommitContributions"] + cc["restrictedContributionsCount"]
    return total


def lines_of_code(repos):
    """Lines added / deleted by me, summed over the given repos (GitHub's contributor stats)."""
    added = deleted = 0
    for repo in repos:
        for attempt in range(6):  # GitHub answers 202 while it computes the stats
            try:
                status, body = http(f"https://api.github.com/repos/{repo}/stats/contributors")
            except urllib.error.HTTPError as e:
                print(f"LOC {repo}: {e}", file=sys.stderr)
                body = None
                break
            if status == 200:
                break
            time.sleep(3)
        for c in body or []:
            if (c.get("author") or {}).get("login", "").lower() == USER.lower():
                added += sum(w["a"] for w in c["weeks"])
                deleted += sum(w["d"] for w in c["weeks"])
    return added, deleted


def fetch_stats():
    q = """query($u:String!){user(login:$u){createdAt followers{totalCount}
           repositories(ownerAffiliations:OWNER,isFork:false,first:100){totalCount nodes{nameWithOwner stargazerCount}}
           repositoriesContributedTo(first:100,includeUserRepositories:false,
             contributionTypes:[COMMIT,PULL_REQUEST,REPOSITORY]){totalCount nodes{nameWithOwner}}}}"""
    u = gql(q, u=USER)["user"]
    created = dt.datetime.fromisoformat(u["createdAt"].replace("Z", "+00:00"))
    owned = u["repositories"]["nodes"]
    contributed = u["repositoriesContributedTo"]["nodes"]
    stats = {
        "repos": u["repositories"]["totalCount"],
        "contributed": u["repositoriesContributedTo"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in owned),
        "followers": u["followers"]["totalCount"],
    }
    for key, fn in (("commits", lambda: total_commits(created)),
                    ("loc", lambda: lines_of_code([r["nameWithOwner"] for r in owned + contributed]))):
        try:
            stats[key] = fn()
        except Exception as e:  # leave the line off rather than show a wrong number
            print(f"{key} failed: {e}", file=sys.stderr)
    return stats


# ---- Rendering ---------------------------------------------------------------
def age(birthday):
    """Years, months, days since the birthday."""
    if not birthday:
        return "set BIRTHDAY in neofetch_card.py"
    today, d = dt.date.today(), dt.date.fromisoformat(birthday)
    total_months = (today.year - d.year) * 12 + (today.month - d.month) - (today.day < d.day)
    years, months = divmod(total_months, 12)
    y, m = divmod(d.month - 1 + total_months, 12)
    anchor = dt.date(d.year + y, m + 1, min(d.day, calendar.monthrange(d.year + y, m + 1)[1]))
    plural = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
    return f"{plural(years, 'year')}, {plural(months, 'month')}, {plural((today - anchor).days, 'day')}"


def dotted(key, value):
    dots = max(2, WIDTH_CH - len(key) - len(value) - 4)
    return key, " " + "." * dots + " ", value


def kv(key, value):
    k, dots, v = dotted(key, value)
    return [(". ", "dots"), (k, "key"), (":", "text"), (dots, "dots"), (v, "value")]


def render(theme, rows, stats):
    c = THEMES[theme]
    e = html.escape
    font = base64.b64encode(open(FONT, "rb").read()).decode()
    rule = lambda title: [(title, "text"), ("—" * (WIDTH_CH - len(title)), "text")]
    lines = [[(HEADER, "text"), (" " + "—" * (WIDTH_CH - len(HEADER) - 1), "text")]]
    for item in INFO:
        lines.append([(".", "dots")] if item is None else kv(item[0], item[1].format(age=age(BIRTHDAY))))
    lines.append([(".", "dots")])
    lines.append(rule("- Contact "))
    lines += [kv(k, v) for k, v in CONTACT]
    lines.append([(".", "dots")])
    lines.append(rule("- GitHub Stats "))

    def cell(k, v, width):
        return [(k, "key"), (": ", "text"), (str(v).ljust(width - len(k)), "value")]

    repos = f"{stats['repos']}" + (f" {{Contributed: {stats['contributed']}}}" if stats.get("contributed") is not None else "")
    lines.append([(". ", "dots")] + cell("Repos", repos, 30) + [("| ", "dots")] + cell("Stars", stats["stars"], 0))
    if stats.get("commits") is not None:
        lines.append([(". ", "dots")] + cell("Commits", f"{stats['commits']:,}", 30) + [("| ", "dots")]
                     + cell("Followers", stats["followers"], 0))
    else:
        lines.append([(". ", "dots")] + cell("Followers", stats["followers"], 0))
    if stats.get("loc"):
        a, d = stats["loc"]
        lines.append([(". ", "dots"), ("Lines of Code on GitHub", "key"), (": ", "text"), (f"{a - d:,}", "value"),
                      (" ( ", "text"), (f"{a:,}++", "add"), (", ", "text"), (f"{d:,}--", "dele"), (" )", "text")])

    H = max(len(rows) * ASCII_LINE + 30, len(lines) * LINE + 40)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-size="16px" role="img" aria-label="{e(HEADER)} profile card">',
        "<style>",
        f"@font-face{{font-family:'JBM';src:url(data:font/woff2;base64,{font}) format('woff2')}}",
        "text,tspan{font-family:'JBM',Consolas,monospace;white-space:pre;font-variant-ligatures:none;font-feature-settings:'liga' 0,'calt' 0}",
        f".text{{fill:{c['text']}}}.key{{fill:{c['key']}}}.value{{fill:{c['value']}}}.dots{{fill:{c['dots']}}}"
        f".add{{fill:{c['add']}}}.dele{{fill:{c['dele']}}}",
        f".ascii{{font-size:{ASCII_FONT}px}}",
        ".cur{animation:b 1s steps(1) infinite}@keyframes b{50%{opacity:0}}",
        "@media (prefers-reduced-motion:reduce){.cur{animation:none}}",
        "</style>",
        f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="15" fill="{c["bg"]}" stroke="{c["border"]}"/>',
        f'<text class="ascii text" x="{X_ASCII}" y="30">',
    ]
    top = (H - len(rows) * ASCII_LINE) // 2 + 8
    out += [f'<tspan x="{X_ASCII}" y="{top + i * ASCII_LINE}">{e(r)}</tspan>' for i, r in enumerate(rows)]
    out.append("</text>")
    out.append(f'<text x="{X_INFO}" y="30">')
    for i, parts in enumerate(lines):
        spans = "".join(f'<tspan class="{cls}">{e(t)}</tspan>' for t, cls in parts)
        out.append(f'<tspan x="{X_INFO}" y="{30 + i * LINE}">{spans}</tspan>')
    out.append("</text>")
    out.append(f'<rect class="cur" x="{X_INFO}" y="{30 + (len(lines) - 1) * LINE + 8}" width="9" height="16" fill="{c["text"]}"/>')
    out.append("</svg>")
    return "\n".join(out)


def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else "assets"
    stats = json.loads(os.environ["STATS_JSON"]) if os.environ.get("STATS_JSON") else fetch_stats()
    portraits = {}
    for t in THEMES:
        with open(f"assets/portrait-{t}.txt", encoding="utf-8") as f:
            portraits[t] = f.read().rstrip().splitlines()
    print("Stats:", stats)
    os.makedirs(outdir, exist_ok=True)
    for theme in THEMES:
        path = os.path.join(outdir, f"neofetch-{theme}.svg")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(render(theme, portraits[theme], stats))
        print("wrote", path)


if __name__ == "__main__":
    main()
