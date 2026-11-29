"""Refresh the open-source section of README.md.

Lists issues and pull requests I opened on repositories I don't own,
newest first, and writes them between the OSS markers in README.md.
Uses only the standard library so the workflow needs no install step.
"""

import json
import os
import re
import urllib.request

USER = os.environ.get("GH_USER", "Spiatron")
LIMIT = 8
# Owners to leave out of the list (my own orgs, not real upstream work).
EXCLUDE_OWNERS = ["insaightful"]
README = "README.md"
START, END = "<!-- OSS:START -->", "<!-- OSS:END -->"


def fetch():
    url = (
        "https://api.github.com/search/issues"
        f"?q=author:{USER}+-user:{USER}"
        + "".join(f"+-user:{o}" for o in EXCLUDE_OWNERS)
        + f"&sort=created&order=desc&per_page={LIMIT}"
    )
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)["items"]


def render(items):
    lines = []
    for it in items:
        repo = it["repository_url"].split("/repos/")[1]
        kind = "PR" if "pull_request" in it else "Issue"
        if kind == "PR" and it.get("pull_request", {}).get("merged_at"):
            state = "merged"
        else:
            state = it["state"]
        title = it["title"].replace("|", "\\|").strip()
        if len(title) > 80:
            title = title[:77].rstrip() + "..."
        lines.append(
            f"- **{repo}**: [{title}]({it['html_url']}) "
            f"<sub>{kind.lower()} · {state} · {it['created_at'][:7]}</sub>"
        )
    return "\n".join(lines) if lines else "_Nothing yet._"


def main():
    with open(README, encoding="utf-8") as f:
        text = f.read()
    block = f"{START}\n{render(fetch())}\n{END}"
    new = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, text, flags=re.S)
    if new != text:
        with open(README, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        print("README updated")
    else:
        print("No changes")


if __name__ == "__main__":
    main()
