"""Refresh public GitHub metrics. Run from the profile repository root."""
import json
import os
import re
from collections import Counter, defaultdict
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

USER = "prajwal-vl"
SEARCH = f"is:pr is:merged is:public author:{USER}"
LINK = "https://github.com/search?type=pullrequests&q=" + urlencode({"q": SEARCH})[2:]


def fetch(url, api=False):
    headers = {"User-Agent": "prajwal-vl-profile"}
    if api and os.getenv("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        return response.read().decode()


def pages(endpoint, **params):
    for page in range(1, 101):
        query = urlencode(dict(params, page=page, per_page=100))
        data = json.loads(fetch(f"https://api.github.com/{endpoint}?{query}", api=True))
        if isinstance(data, dict):
            if data["incomplete_results"] or data["total_count"] > 1000:
                raise RuntimeError("Incomplete PR search. Split the query by date.")
            data = data["items"]
        yield from data
        if len(data) < 100:
            return
    raise RuntimeError("Unexpected pagination limit")


def load_data():
    repos = list(pages(f"users/{USER}/repos", type="owner"))
    merged = defaultdict(set)
    for item in pages("search/issues", q=SEARCH):
        repo = item["repository_url"].split("/repos/")[1]
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            raise ValueError("Unexpected repository name")
        merged[repo].add(int(item["number"]))
    html = fetch(f"https://github.com/users/{USER}/contributions")
    days = sorted(dict(re.findall(r'data-date="([\d-]+)"[^>]*?data-level="([0-4])"', html)).items())
    if not repos or not merged or not 365 <= len(days) <= 371:
        raise RuntimeError("Missing profile data. Keeping previous results.")
    return repos, merged, days


def chart(repos, merged, days):
    own = [r for r in repos if not r["fork"]]
    languages = Counter(r["language"] for r in own if r["language"])
    total = sum(map(len, merged.values()))
    active = streak = best = 0
    for _, level in days:
        streak = streak + 1 if int(level) else 0
        active += int(level) > 0
        best = max(best, streak)
    start, end = [date.fromisoformat(day).strftime("%d %b %Y") for day, _ in (days[0], days[-1])]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="330" viewBox="0 0 960 330" font-family="Arial,sans-serif">',
           f'<title>Public GitHub statistics through {end}</title>']
    pink, mint, muted = "#ff83ae", "#82e2de", "#c2bbd8"

    def text(x, y, value, size=18, color="#f3edf9", weight=400, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>')

    for x, y, w, h in [(1, 1, 426, 184), (441, 1, 518, 184), (1, 199, 958, 130)]:
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="#161426" stroke="#665477"/>')
    text(24, 35, "GitHub overview", 23, pink, 700)
    metrics = [("Public repositories", len(repos)), ("Stars received", sum(r["stargazers_count"] for r in own)),
               ("Merged pull requests", total), ("Repositories with merges", len(merged))]
    for i, (name, n) in enumerate(metrics):
        text(25, 69+i*30, name, 19)
        text(395, 69+i*30, n, 21, mint, 700, "end")
    text(465, 35, "Top languages", 23, pink, 700)
    text(933, 34, "Non-fork repos", 16, muted, 400, "end")
    colors = ["#78b6ff", "#ff906b", "#ffda69", mint, "#cf9ffa", "#ee83c9", "#9b91ff", "#9ad17c", muted]
    entries = languages.most_common()
    if len(entries) > 9:
        entries = entries[:8] + [("Other", sum(n for _, n in entries[8:]))]
    x = 465
    for i, (name, n) in enumerate(entries):
        w = n * 468 / sum(languages.values())
        svg.append(f'<rect x="{x:.1f}" y="54" width="{max(1,w-2):.1f}" height="13" fill="{colors[i]}"/>')
        x += w
        xx, yy = 466+i%3*159, 98+i//3*31
        svg.append(f'<circle cx="{xx+5}" cy="{yy-6}" r="5" fill="{colors[i]}"/>')
        text(xx+18, yy, f"{name[:12]}  {n}", 16)
    text(24, 235, "Contribution activity", 22, pink, 700)
    text(935, 234, f"{start} – {end}", 17, muted, 400, "end")
    palette = ["#30293f", "#85446a", "#c65a80", "#ff8a85", "#ffdb83"]
    for i, (_, level) in enumerate(days):
        svg.append(f'<rect x="{25+i//7*10}" y="{250+i%7*10}" width="8" height="8" rx="1.5" fill="{palette[int(level)]}"/>')
    for x, n, label in [(650, active, "Active days"), (838, best, "Best streak (days)")]:
        text(x, 281, n, 34, mint, 700, "middle")
        text(x, 309, label, 17, muted, 400, "middle")
    return "\n".join(svg + ["</svg>", ""]), end


def main():
    repos, merged, days = load_data()
    svg, end = chart(repos, merged, days)
    total = sum(map(len, merged.values()))
    lines = ['<img src="./stats.svg" width="100%" alt="Public GitHub statistics, top languages and contribution calendar" />',
             "", f'<p align="center"><sub>Public data through {end} · <a href="https://github.com/{USER}/{USER}/actions/workflows/profile.yml">Refresh history</a></sub></p>',
             "", '<h2 align="center">Merged pull requests</h2>', "",
             f'<p align="center"><a href="{escape(LINK)}"><strong>{total} merged PRs across {len(merged)} public repositories</strong></a></p>',
             "", "| Repository | Merged | Pull requests |", "| --- | ---: | --- |"]
    for repo, numbers in sorted(merged.items(), key=lambda pair: (pair[0].startswith(USER+"/"), -len(pair[1]), pair[0].lower())):
        url = "https://github.com/" + repo
        links = " · ".join(f"[#{n}]({url}/pull/{n})" for n in sorted(numbers, reverse=True))
        lines.append(f"| [{repo}]({url}) | **{len(numbers)}** | {links} |")
    readme = Path("README.md")
    before, rest = readme.read_text(encoding="utf-8").split("<!-- stats:start -->")
    _, after = rest.split("<!-- stats:end -->")
    before = re.sub(r"Public_repos-\d+-", f"Public_repos-{len(repos)}-", before)
    before = re.sub(r'alt="\d+ public repositories"', f'alt="{len(repos)} public repositories"', before)
    readme.write_text(before + "<!-- stats:start -->\n" + "\n".join(lines) + "\n<!-- stats:end -->" + after, encoding="utf-8")
    Path("stats.svg").write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
