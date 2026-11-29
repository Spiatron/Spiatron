"""Build assets/valorant-card.svg from real HenrikDev data.

Needs:
  HENRIKDEV_API_KEY  (repo secret)
  VALORANT_RIOT_ID   (repo variable or secret, full Riot ID like Name#TAG)

Every number on the card comes from the API. If a stat is missing from the
response, it is left off the card instead of being guessed. If the API fails,
the previous card is kept.

The Jett icon (assets/jett.png) is embedded as base64,
because GitHub does not load external images inside SVGs.
"""

import base64
import html
import json
import os
import sys
import urllib.parse
import urllib.request

HENRIK = "https://api.henrikdev.xyz/valorant"
OUT = "assets/valorant-card.svg"
MAINS = "DUELIST · JETT / REYNA / ISO"
AGENT_ICON = "assets/jett.png"  # 112px copy of Jett's icon from valorant-api.com
MATCHES = 10  # stats are averaged over this many recent matches
LAST_N = 5


def http(url, headers=None, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": "spiatron-readme", **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read()
    return body if raw else json.loads(body)


def henrik(path):
    return http(HENRIK + path, {"Authorization": os.environ["HENRIKDEV_API_KEY"]})["data"]


def data_uri(src):
    try:
        if src.startswith("http"):
            raw = http(src, raw=True)
        else:
            with open(src, "rb") as f:
                raw = f.read()
        return "data:image/png;base64," + base64.b64encode(raw).decode()
    except Exception as e:
        print(f"Image load failed ({src}): {e}", file=sys.stderr)
        return None


def collect(name, tag):
    q = lambda s: urllib.parse.quote(s, safe="")
    acct = henrik(f"/v1/account/{q(name)}/{q(tag)}")
    region = acct["region"]
    s = {"name": acct.get("name", name), "tag": acct.get("tag", tag), "level": acct.get("account_level")}

    try:
        mmr = henrik(f"/v2/mmr/{region}/{q(name)}/{q(tag)}")
        cur = mmr.get("current_data") or {}
        peak = mmr.get("highest_rank") or {}
        s["rank"] = cur.get("currenttierpatched")
        s["tier"] = cur.get("currenttier")
        s["rr"] = cur.get("ranking_in_tier")
        s["rr_change"] = cur.get("mmr_change_to_last_game")
        s["peak"] = peak.get("patched_tier")
    except Exception as e:
        print(f"MMR lookup failed: {e}", file=sys.stderr)

    matches = henrik(f"/v4/matches/{region}/pc/{q(name)}/{q(tag)}?size={MATCHES}")
    games = []
    for m in matches:
        me = next((p for p in m.get("players", []) if p.get("name", "").lower() == name.lower()), None)
        if not me:
            continue
        meta = m.get("metadata") or {}
        mode = (meta.get("queue") or {}).get("mode_type") or ""
        teams = m.get("teams") or []
        mine = next((t for t in teams if t.get("team_id") == me.get("team_id")), {})
        other = next((t for t in teams if t.get("team_id") != me.get("team_id")), {})
        won_r = (mine.get("rounds") or {}).get("won")
        lost_r = (mine.get("rounds") or {}).get("lost")
        st = me.get("stats") or {}

        # First bloods: the earliest kill of each round, if it was mine.
        fb = None
        kills = m.get("kills")
        if isinstance(kills, list) and kills:
            first = {}
            for kill in kills:
                r, t = kill.get("round"), kill.get("time_in_round_in_ms")
                if r is None or t is None:
                    continue
                if r not in first or t < first[r][0]:
                    first[r] = (t, ((kill.get("killer") or {}).get("name") or "").lower())
            if first:
                fb = sum(1 for _, who in first.values() if who == name.lower())

        games.append({
            "fb": fb,
            "dmg_in": (st.get("damage") or {}).get("received"),
            "won": None if mode == "Deathmatch" else bool(mine.get("won")),
            "map": (meta.get("map") or {}).get("name"),
            "agent": (me.get("agent") or {}).get("name"),
            "k": st.get("kills"), "d": st.get("deaths"), "a": st.get("assists"),
            "score": st.get("score"),
            "hs": st.get("headshots"), "bs": st.get("bodyshots"), "ls": st.get("legshots"),
            "dmg": (st.get("damage") or {}).get("dealt"),
            "rounds": (won_r + lost_r) if isinstance(won_r, int) and isinstance(lost_r, int) else None,
            "won_r": won_r, "lost_r": lost_r,
        })
    if not games:
        return s

    def total(key, gs):
        vals = [g[key] for g in gs]
        return sum(vals) if all(isinstance(v, (int, float)) for v in vals) else None

    k, d = total("k", games), total("d", games)
    if k is not None and d:
        s["kd"] = f"{k / d:.2f}"
    hs, bs, ls = total("hs", games), total("bs", games), total("ls", games)
    if None not in (hs, bs, ls) and hs + bs + ls:
        s["hs_pct"] = f"{round(100 * hs / (hs + bs + ls))}%"
    rounds = total("rounds", games)
    dmg, score = total("dmg", games), total("score", games)
    if rounds:
        if dmg is not None:
            s["adr"] = str(round(dmg / rounds))
        if score is not None:
            s["acs"] = str(round(score / rounds))
    decided = [g for g in games if g["won"] is not None]
    if decided:
        s["winrate"] = f"{round(100 * sum(g['won'] for g in decided) / len(decided))}%"
        s["form"] = ["W" if g["won"] else "L" for g in decided[:LAST_N]]
    s["sample"] = len(games)

    fb = total("fb", games)
    if fb is not None:
        s["first_bloods"] = str(fb)
    dmg_in = total("dmg_in", games)
    if rounds and dmg is not None and dmg_in is not None:
        s["dmg_delta"] = f"{round((dmg - dmg_in) / rounds):+d}"

    best = max((g for g in games if isinstance(g["k"], int)), key=lambda g: g["k"], default=None)
    if best and None not in (best["d"], best["a"]):
        s["best_game"] = " · ".join(p for p in (best["map"], best["agent"]) if p)
        s["best_kda"] = f"{best['k']}/{best['d']}/{best['a']}"

    maps = [g["map"] for g in games if g["map"]]
    if maps:
        top = max(set(maps), key=maps.count)
        on_map = [g for g in decided if g["map"] == top]
        s["top_map"] = top
        s["top_map_note"] = f"{maps.count(top)} games" + (
            f" · {round(100 * sum(g['won'] for g in on_map) / len(on_map))}% won" if on_map else "")

    g = games[0]
    parts = [p for p in (g["map"], g["agent"]) if p]
    if g["won_r"] is not None and g["lost_r"] is not None:
        parts.append(f"{g['won_r']}–{g['lost_r']}")
    s["last_game"] = " · ".join(parts) or None
    if None not in (g["k"], g["d"], g["a"]):
        s["last_kda"] = f"{g['k']}/{g['d']}/{g['a']}"
    return s


RANK_COLORS = {
    "iron": "#9a9a9a", "bronze": "#c08a5b", "silver": "#d5dde0", "gold": "#e8c26b",
    "platinum": "#5fc0cf", "diamond": "#d39af0", "ascendant": "#4cd391",
    "immortal": "#ff6b7d", "radiant": "#fff2a8",
}


def rank_badge(rank):
    """'Gold 1' -> ('G1', gold color). Immortal -> 'IM', Ascendant -> 'A'."""
    parts = rank.split()
    tier = parts[0].lower()
    num = parts[1] if len(parts) > 1 else ""
    letter = {"immortal": "IM", "radiant": "R"}.get(tier, tier[:1].upper())
    return letter + num, RANK_COLORS.get(tier, "#ece8e1")


def font_face(family, path, weight):
    try:
        with open(path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        return f"@font-face{{font-family:'{family}';font-weight:{weight};src:url(data:font/woff2;base64,{b64}) format('woff2')}}"
    except OSError:
        return ""


def render(s):
    """Same layout as mockup A (900x260). Blocks with no real data are left out."""
    e = lambda v: html.escape(str(v))
    agent_img = data_uri(AGENT_ICON)

    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 260" width="900" height="260" role="img" aria-label="Valorant stats">',
        "<style>",
        font_face("Chakra Petch", "assets/fonts/chakra-700.woff2", 700),
        font_face("JetBrains Mono", "assets/fonts/jbmono-500.woff2", 500),
        ".t{font-family:'Chakra Petch','Segoe UI',sans-serif;font-weight:700}",
        ".m{font-family:'JetBrains Mono',Consolas,monospace;font-weight:500}",
        ".lab{font-size:12px;fill:#8b949e;letter-spacing:2px}",
        ".val{font-size:30px;fill:#ece8e1}",
        ".bar{animation:grow 1.2s .3s cubic-bezier(.2,.8,.2,1) both;transform-box:fill-box;transform-origin:left}",
        "@keyframes grow{from{transform:scaleX(0)}}",
        ".pop{animation:pop .5s both}",
        "@keyframes pop{from{opacity:0;transform:translateY(6px)}}",
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}}",
        "</style>",
        '<clipPath id="card"><rect width="900" height="260" rx="8"/></clipPath>',
        '<g clip-path="url(#card)">',
        '<rect width="900" height="260" fill="#0f1923"/>',
        '<polygon points="0,0 230,0 180,260 0,260" fill="#ff4655"/>',
        '<polygon points="240,0 262,0 212,260 190,260" fill="#ff4655" opacity=".35"/>',
        "</g>",
        '<rect x=".5" y=".5" width="899" height="259" rx="8" fill="none" stroke="#30363d"/>',
    ]

    # Left panel: hex badge, rank, peak, RR bar
    if s.get("rank"):
        short, color = rank_badge(s["rank"])
        size = 26 if len(short) <= 2 else 21
        out += [
            '<g transform="translate(95,95)">',
            '<polygon points="0,-48 42,-24 42,24 0,48 -42,24 -42,-24" fill="#0f1923" opacity=".9"/>',
            f'<polygon points="0,-34 30,-17 30,17 0,34 -30,17 -30,-17" fill="none" stroke="{color}" stroke-width="4"/>',
            f'<text y="9" text-anchor="middle" class="t" font-size="{size}" fill="{color}">{e(short)}</text>',
            "</g>",
            f'<text x="95" y="178" text-anchor="middle" class="t" font-size="22" fill="#0f1923">{e(s["rank"].upper())}</text>',
        ]
    if s.get("peak") and s.get("peak") != s.get("rank"):
        out.append(f'<text x="95" y="200" text-anchor="middle" class="m" font-size="12" fill="#0f1923">PEAK {e(s["peak"].upper())}</text>')
    if isinstance(s.get("rr"), int):
        w = round(140 * max(0, min(100, s["rr"])) / 100)
        out += [
            f'<text x="30" y="228" class="m" font-size="11" fill="#0f1923">RR {s["rr"]}/100</text>',
            '<rect x="30" y="236" width="140" height="6" fill="#0f1923" opacity=".35"/>',
            f'<rect x="30" y="236" width="{w}" height="6" fill="#0f1923" class="bar"/>',
        ]

    # Header: Jett icon, Riot ID, mains
    x = 290
    if agent_img:
        out.append(f'<image href="{agent_img}" x="290" y="20" width="44" height="44"/>')
        x = 346
    out.append(f'<text x="{x}" y="48" class="t" font-size="26" fill="#ece8e1">{e(s["name"].upper())}<tspan fill="#8b949e" font-size="18">#{e(s["tag"])}</tspan></text>')
    out.append(f'<text x="{x}" y="72" class="m" font-size="13" fill="#ff4655" letter-spacing="2">{e(MAINS)}</text>')

    # Stat row: K/D, HS%, ADR, WIN RATE (same four as the mockup)
    stats = [(lab, s.get(key)) for lab, key in (("K/D", "kd"), ("HS%", "hs_pct"), ("ADR", "adr"), ("WIN RATE", "winrate"))]
    for i, (lab, val) in enumerate([(l, v) for l, v in stats if v]):
        sx = 290 + i * 130
        out.append(f'<text x="{sx}" y="108" class="m lab">{e(lab)}</text>')
        out.append(f'<text x="{sx}" y="144" class="t val">{e(val)}</text>')

    # Last 5 tiles
    if s.get("form"):
        out.append('<text x="290" y="196" class="m lab">LAST 5</text>')
        for i, r in enumerate(s["form"]):
            fill = "#3fb950" if r == "W" else "#ff4655"
            tx = 290 + i * 42
            out.append(f'<rect class="pop" style="animation-delay:{0.5 + i * 0.1:.1f}s" x="{tx}" y="206" width="34" height="30" rx="3" fill="{fill}"/>')
            out.append(f'<text x="{tx + 17}" y="227" text-anchor="middle" class="t" font-size="16" fill="#0f1923">{r}</text>')

    # Last game
    if s.get("last_game"):
        out.append('<text x="520" y="196" class="m lab">LAST GAME</text>')
        out.append(f'<text x="520" y="222" class="t" font-size="18" fill="#ece8e1">{e(s["last_game"])}</text>')
        bits = []
        if isinstance(s.get("rr_change"), int):
            bits.append(f'{s["rr_change"]:+d} RR')
        if s.get("last_kda"):
            bits.append(s["last_kda"])
        if bits:
            color = "#3fb950" if (s.get("rr_change") or 0) >= 0 else "#ff4655"
            out.append(f'<text x="520" y="242" class="m" font-size="12" fill="{color}">{e(" · ".join(bits))}</text>')

    out.append('<text x="870" y="248" text-anchor="end" class="m" font-size="10" fill="#8b949e">updated daily</text>')
    out.append("</svg>")
    return "\n".join(out)


def main():
    riot_id = os.environ.get("VALORANT_RIOT_ID", "")
    name, _, tag = riot_id.strip().rpartition("#")
    if not (name and tag and os.environ.get("HENRIKDEV_API_KEY")):
        print("Valorant config missing, skipping")
        return
    try:
        stats = collect(name, tag)
    except Exception as e:  # API down or rate-limited: keep the old card
        print(f"Valorant API failed: {e}", file=sys.stderr)
        return
    print("Stats:", {k: v for k, v in stats.items() if k != "tier"})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    svg = render(stats)
    old = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else None
    if svg != old:
        with open(OUT, "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
        print(f"{OUT} updated")


if __name__ == "__main__":
    main()
