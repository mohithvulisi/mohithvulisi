#!/usr/bin/env python3
"""Generate dark and light GitHub stats & top-languages SVGs for the profile README."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import html
import json
import os
from pathlib import Path
import urllib.request

USERNAME = os.environ.get("GITHUB_USERNAME", "mohithvulisi")
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    login
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
    repositories(
      first: 100
      ownerAffiliations: OWNER
      isFork: false
      privacy: PUBLIC
      orderBy: { field: UPDATED_AT, direction: DESC }
    ) {
      totalCount
      nodes {
        name
        stargazerCount
        languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "surface": "#161b22",
        "border": "#30363d",
        "title": "#e3b341",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "divider": "#21262d",
        "accent": "#e3b341",
        "track": "#21262d",
    },
    "light": {
        "bg": "#ffffff",
        "surface": "#f6f8fa",
        "border": "#d0d7de",
        "title": "#9a6700",
        "text": "#1f2328",
        "muted": "#656d76",
        "divider": "#d8dee4",
        "accent": "#b8860b",
        "track": "#eaeef2",
    },
}

FONT_STACK = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"


def fetch_github_data(token: str) -> dict:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-profile-stats",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if "errors" in body:
        raise RuntimeError(f"GitHub GraphQL errors: {body['errors']}")
    return body["data"]["user"]


def format_date_short(d: date) -> str:
    return d.strftime("%b %-d")


def compute_streaks(days: list[dict]) -> dict:
    if not days:
        return {
            "current": 0,
            "longest": 0,
            "current_range": "No recent activity",
            "longest_range": "No activity",
            "calendar_range": "",
        }

    parsed = [(date.fromisoformat(d["date"]), int(d["contributionCount"])) for d in days]
    parsed.sort(key=lambda x: x[0])

    non_zero = [day for day, count in parsed if count > 0]
    calendar_range = (
        f"{format_date_short(non_zero[0])} – Present"
        if non_zero
        else f"{format_date_short(parsed[0][0])} – Present"
    )

    # Longest streak
    longest = 0
    longest_start = longest_end = None
    cur = 0
    cur_start = None
    for day, count in parsed:
        if count > 0:
            if cur == 0:
                cur_start = day
            cur += 1
            if cur >= longest:
                longest = cur
                longest_start = cur_start
                longest_end = day
        else:
            cur = 0
            cur_start = None

    longest_range = (
        f"{format_date_short(longest_start)} – {format_date_short(longest_end)}"
        if longest > 0 and longest_start and longest_end
        else "No streak yet"
    )

    # Current streak: allow today (last day) to still be 0 if yesterday > 0
    current = 0
    current_start = current_end = None
    idx = len(parsed) - 1
    if idx >= 0 and parsed[idx][1] == 0:
        idx -= 1
    while idx >= 0 and parsed[idx][1] > 0:
        day, _ = parsed[idx]
        if current_end is None:
            current_end = day
        current_start = day
        current += 1
        idx -= 1

    if current > 0 and current_start and current_end:
        current_range = (
            format_date_short(current_start)
            if current_start == current_end
            else f"{format_date_short(current_start)} – {format_date_short(current_end)}"
        )
    else:
        current_range = f"As of {format_date_short(parsed[-1][0])}"

    return {
        "current": current,
        "longest": longest,
        "current_range": current_range,
        "longest_range": longest_range,
        "calendar_range": calendar_range,
    }


def compute_languages(repos: list[dict]) -> list[tuple[str, int, str]]:
    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    for repo in repos:
        for edge in (repo.get("languages") or {}).get("edges") or []:
            node = edge.get("node") or {}
            name = node.get("name")
            size = int(edge.get("size") or 0)
            if not name or size <= 0:
                continue
            totals[name] = totals.get(name, 0) + size
            if name not in colors and node.get("color"):
                colors[name] = node["color"]

    ordered = sorted(totals.items(), key=lambda item: item[1], reverse=True)
    return [(name, size, colors.get(name, "#8b949e")) for name, size in ordered]


def render_stats_svg(user: dict, theme: dict) -> str:
    contrib = user["contributionsCollection"]
    cal = contrib["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    streaks = compute_streaks(days)

    total_contribs = int(cal["totalContributions"])
    repos = user["repositories"]
    repo_count = int(repos["totalCount"])
    active_days = sum(1 for d in days if int(d["contributionCount"]) > 0)
    commits = int(contrib["totalCommitContributions"]) + int(contrib["restrictedContributionsCount"])
    prs = int(contrib["totalPullRequestContributions"])

    updated = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%b %d, %Y")

    # Ring progress for current streak (cap visual arc at 30 days)
    radius = 25
    circumference = 2 * 3.14159265 * radius
    ratio = min(streaks["current"] / 30.0, 1.0) if streaks["current"] > 0 else 0.0
    dash_offset = circumference * (1.0 - ratio)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" role="img" aria-label="GitHub Activity and Streak Stats for {html.escape(USERNAME)}">
  <rect x="0.5" y="0.5" width="494" height="194" rx="10" fill="{theme['bg']}" stroke="{theme['border']}"/>

  <text x="24" y="34" font-family="{FONT_STACK}" font-size="15" font-weight="700" fill="{theme['title']}">GitHub Activity &amp; Streak</text>
  <text x="471" y="34" text-anchor="end" font-family="{FONT_STACK}" font-size="11" fill="{theme['muted']}">Updated {html.escape(updated)}</text>
  <line x1="24" y1="48" x2="471" y2="48" stroke="{theme['divider']}" stroke-width="1"/>

  <!-- Left column: Total Contributions -->
  <g transform="translate(24, 62)">
    <text x="64" y="28" text-anchor="middle" font-family="{FONT_STACK}" font-size="26" font-weight="700" fill="{theme['text']}">{total_contribs}</text>
    <text x="64" y="48" text-anchor="middle" font-family="{FONT_STACK}" font-size="11.5" font-weight="600" fill="{theme['muted']}">Contributions (1Y)</text>
    <text x="64" y="65" text-anchor="middle" font-family="{FONT_STACK}" font-size="10.5" fill="{theme['muted']}">{html.escape(streaks['calendar_range'])}</text>
  </g>

  <line x1="168" y1="62" x2="168" y2="132" stroke="{theme['divider']}" stroke-width="1"/>

  <!-- Center column: Current Streak -->
  <g transform="translate(168, 56)">
    <circle cx="80" cy="33" r="{radius}" fill="none" stroke="{theme['track']}" stroke-width="4.5"/>
    <circle cx="80" cy="33" r="{radius}" fill="none" stroke="{theme['accent']}" stroke-width="4.5" stroke-linecap="round"
      stroke-dasharray="{circumference:.2f}" stroke-dashoffset="{dash_offset:.2f}" transform="rotate(-90 80 33)"/>
    <text x="80" y="40" text-anchor="middle" font-family="{FONT_STACK}" font-size="20" font-weight="700" fill="{theme['text']}">{streaks['current']}</text>
    <text x="80" y="73" text-anchor="middle" font-family="{FONT_STACK}" font-size="11.5" font-weight="700" fill="{theme['accent']}">Current Streak</text>
    <text x="80" y="88" text-anchor="middle" font-family="{FONT_STACK}" font-size="10.5" fill="{theme['muted']}">{html.escape(streaks['current_range'])}</text>
  </g>

  <line x1="327" y1="62" x2="327" y2="132" stroke="{theme['divider']}" stroke-width="1"/>

  <!-- Right column: Longest Streak -->
  <g transform="translate(327, 62)">
    <text x="72" y="28" text-anchor="middle" font-family="{FONT_STACK}" font-size="26" font-weight="700" fill="{theme['text']}">{streaks['longest']}</text>
    <text x="72" y="48" text-anchor="middle" font-family="{FONT_STACK}" font-size="11.5" font-weight="600" fill="{theme['muted']}">Longest Streak</text>
    <text x="72" y="65" text-anchor="middle" font-family="{FONT_STACK}" font-size="10.5" fill="{theme['muted']}">{html.escape(streaks['longest_range'])}</text>
  </g>

  <!-- Bottom summary strip -->
  <rect x="24" y="150" width="447" height="28" rx="6" fill="{theme['surface']}" stroke="{theme['divider']}"/>
  <text x="80" y="168" text-anchor="middle" font-family="{FONT_STACK}" font-size="11" fill="{theme['muted']}">Repos <tspan font-weight="700" fill="{theme['text']}">{repo_count}</tspan></text>
  <text x="192" y="168" text-anchor="middle" font-family="{FONT_STACK}" font-size="11" fill="{theme['muted']}">Commits <tspan font-weight="700" fill="{theme['text']}">{commits}</tspan></text>
  <text x="304" y="168" text-anchor="middle" font-family="{FONT_STACK}" font-size="11" fill="{theme['muted']}">PRs <tspan font-weight="700" fill="{theme['text']}">{prs}</tspan></text>
  <text x="415" y="168" text-anchor="middle" font-family="{FONT_STACK}" font-size="11" fill="{theme['muted']}">Active Days <tspan font-weight="700" fill="{theme['text']}">{active_days}</tspan></text>
</svg>
"""


def render_langs_svg(repos: list[dict], theme: dict) -> str:
    langs = [
        (name, size, color)
        for name, size, color in compute_languages(repos)
        if name not in {"Procfile", "Dockerfile", "Makefile"}
    ]
    total_bytes = sum(size for _, size, _ in langs) or 1
    langs = [(name, size, color) for name, size, color in langs if (size / total_bytes) >= 0.001]
    total_bytes = sum(size for _, size, _ in langs) or 1

    top = langs[:6]
    other_bytes = sum(size for _, size, _ in langs[6:])
    if other_bytes > 0 and len(top) == 6:
        top = langs[:5] + [("Other", other_bytes + langs[5][1], "#8b949e")]

    bar_width = 447
    bar_x = 24
    bar_y = 66
    bar_height = 10

    segments = []
    cursor = float(bar_x)
    for idx, (name, size, color) in enumerate(top):
        seg_w = (size / total_bytes) * bar_width
        if idx == len(top) - 1:
            seg_w = (bar_x + bar_width) - cursor
        segments.append(
            f'<rect x="{cursor:.2f}" y="{bar_y}" width="{max(seg_w, 1.0):.2f}" height="{bar_height}" fill="{html.escape(color)}"/>'
        )
        cursor += seg_w

    legend_items = []
    for idx, (name, size, color) in enumerate(top):
        col = idx % 2
        row = idx // 2
        x = 24 + col * 228
        y = 104 + row * 28
        pct = (size / total_bytes) * 100
        legend_items.append(
            f'<g transform="translate({x}, {y})">'
            f'<circle cx="5" cy="-4" r="5" fill="{html.escape(color)}"/>'
            f'<text x="16" y="0" font-family="{FONT_STACK}" font-size="12" font-weight="600" fill="{theme["text"]}">{html.escape(name)}</text>'
            f'<text x="206" y="0" text-anchor="end" font-family="{FONT_STACK}" font-size="11.5" fill="{theme["muted"]}">{pct:.1f}%</text>'
            f"</g>"
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" role="img" aria-label="Top Languages across {html.escape(USERNAME)} repositories">
  <defs>
    <clipPath id="lang-bar-clip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_width}" height="{bar_height}" rx="5"/>
    </clipPath>
  </defs>

  <rect x="0.5" y="0.5" width="494" height="194" rx="10" fill="{theme['bg']}" stroke="{theme['border']}"/>

  <text x="24" y="34" font-family="{FONT_STACK}" font-size="15" font-weight="700" fill="{theme['title']}">Most Used Languages</text>
  <text x="471" y="34" text-anchor="end" font-family="{FONT_STACK}" font-size="11" fill="{theme['muted']}">Public original repos</text>
  <line x1="24" y1="48" x2="471" y2="48" stroke="{theme['divider']}" stroke-width="1"/>

  <rect x="{bar_x}" y="{bar_y}" width="{bar_width}" height="{bar_height}" rx="5" fill="{theme['track']}"/>
  <g clip-path="url(#lang-bar-clip)">
    {''.join(segments)}
  </g>

  {''.join(legend_items)}
</svg>
"""


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN or GH_TOKEN environment variable is required")

    user = fetch_github_data(token)
    repos = user["repositories"]["nodes"]
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    for mode, theme in THEMES.items():
        (ASSETS_DIR / f"stats-{mode}.svg").write_text(render_stats_svg(user, theme), encoding="utf-8")
        (ASSETS_DIR / f"langs-{mode}.svg").write_text(render_langs_svg(repos, theme), encoding="utf-8")

    print(f"Generated dark/light SVGs in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
