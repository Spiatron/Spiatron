"""Refresh the Valorant line in README.md.

Same HenrikDev endpoints PlaySync uses. Needs:
  HENRIKDEV_API_KEY  (repo secret)
  VALORANT_RIOT_ID  (repo variable, full Riot ID like Name#TAG)
If any are missing or the API fails, the README is left as it is.
"""

import json
import os
import re
import sys
import urllib.parse
import urllib.request

BASE = "https://api.henrikdev.xyz/valorant"
README = "README.md"
START, END = "<!-- VALO:START -->", "<!-- VALO:END -->"
LAST_N = 5
MAINS = "Duelist: Jett / Reyna / Iso"
ICON = '<img src="https://cdn.simpleicons.org/valorant/FF4655" alt="" width="14" height="14" />'


def get(path):
    req = urllib.request.Request(
        BASE + path,
        headers={"Authorization": os.environ["HENRIKDEV_API_KEY"], "User-Agent": "profile-readme"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)["data"]


def get_ranks(region, name, tag):
    """Current and peak competitive rank. Returns (None, None) if unavailable."""
    q = lambda s: urllib.parse.quote(s, safe="")
    try:
        d = get(f"/v2/mmr/{region}/{q(name)}/{q(tag)}")
    except Exception as e:
        print(f"MMR lookup failed: {e}", file=sys.stderr)
        return None, None
    current = (d.get("current_data") or {}).get("currenttierpatched")
    peak = (d.get("highest_rank") or {}).get("patched_tier")
    clean = lambda r: None if not r or r.lower() == "unrated" else r
    return clean(current), clean(peak)


def build(name, tag):
    q = lambda s: urllib.parse.quote(s, safe="")
    region = get(f"/v1/account/{q(name)}/{q(tag)}")["region"]
    matches = get(f"/v4/matches/{region}/pc/{q(name)}/{q(tag)}?size=10")

    games = []
    for m in matches:
        me = next((p for p in m.get("players", []) if p.get("name", "").lower() == name.lower()), None)
        if not me:
            continue
        mode = (m.get("metadata", {}).get("queue") or {}).get("mode_type") or ""
        team = next((t for t in m.get("teams", []) if t.get("team_id") == me.get("team_id")), {})
        games.append({
            "competitive": (m.get("metadata", {}).get("queue") or {}).get("id") == "competitive",
            "won": bool(team.get("won")) if mode != "Deathmatch" else None,
            "agent": (me.get("agent") or {}).get("name"),
            "rank": (me.get("tier") or {}).get("name"),
            "k": (me.get("stats") or {}).get("kills", 0),
            "d": (me.get("stats") or {}).get("deaths", 0),
        })
    if not games:
        return None

    rank, peak = get_ranks(region, name, tag)
    rank = rank or next((g["rank"] for g in games if g["competitive"] and g["rank"]), None)
    recent = [g for g in games if g["won"] is not None][:LAST_N]
    form = " ".join("W" if g["won"] else "L" for g in recent)
    kills = sum(g["k"] for g in games[:LAST_N])
    deaths = sum(g["d"] for g in games[:LAST_N]) or 1

    parts = [f"{ICON} **Valorant**"]
    if rank:
        parts.append(rank)
    if peak and peak != rank:
        parts.append(f"peak {peak}")
    parts.append(MAINS)
    if form:
        parts.append(f"last {len(recent)}: `{form}`")
    parts.append(f"K/D {kills / deaths:.2f}")
    return " · ".join(parts)


def main():
    riot_id = os.environ.get("VALORANT_RIOT_ID", "")
    name, _, tag = riot_id.strip().rpartition("#")
    if not (name and tag and os.environ.get("HENRIKDEV_API_KEY")):
        print("Valorant config missing, skipping")
        return
    try:
        line = build(name, tag)
    except Exception as e:  # API down or rate-limited: keep the old line
        print(f"Valorant API failed: {e}", file=sys.stderr)
        return
    if not line:
        print("No matches found, skipping")
        return

    with open(README, encoding="utf-8") as f:
        text = f.read()
    new = re.sub(re.escape(START) + r".*?" + re.escape(END),
                 lambda _: f"{START}\n{line}\n{END}", text, flags=re.S)
    if new != text:
        with open(README, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        print("README updated")


if __name__ == "__main__":
    main()
