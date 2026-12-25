#!/usr/bin/env python3
"""Generate ultra-minimal Swiss hairline live stats strip SVGs (Dark & Light).

Pure Python 3 standard library — zero external dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import urllib.request

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    contributionsCollection {
      contributionCalendar {
        totalContributions
      }
    }
    repositories(first: 100, privacy: PUBLIC, ownerAffiliations: OWNER) {
      nodes {
        name
        isFork
        stargazerCount
        forkCount
      }
    }
  }
}
"""

THEMES = {
    "light": {
        "bg": "#fbfbfd",
        "border": "#e4e7ee",
        "divider": "#e6e9f0",
        "num": "#111318",
        "accent": "#2447ff",
        "label": "#6b7385",
        "sub": "#8b93a6",
    },
    "dark": {
        "bg": "#11151d",
        "border": "#252c3b",
        "divider": "#232a38",
        "num": "#f5f7fa",
        "accent": "#5c82ff",
        "label": "#8b95a9",
        "sub": "#5e687c",
    },
}

SANS = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif"
MONO = "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"


def fetch_stats(login: str, token: str) -> dict:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": login}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "profile-stats-strip/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    if "errors" in raw:
        raise RuntimeError(f"GraphQL errors: {raw['errors']}")
    return raw


def parse_stats(raw: dict) -> dict:
    u = raw["data"]["user"]
    repos = u["repositories"]["nodes"]
    orig_repos = [r for r in repos if not r.get("isFork")]
    total_stars = sum(r["stargazerCount"] for r in repos)
    orig_stars = sum(r["stargazerCount"] for r in orig_repos)
    total_forks = sum(r["forkCount"] for r in orig_repos)
    followers = u["followers"]["totalCount"]
    yearly = u["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    return {
        "total_stars": total_stars,
        "orig_stars": orig_stars,
        "total_forks": total_forks,
        "followers": followers,
        "yearly": yearly,
    }


def render_strip(s: dict, mode: str) -> str:
    t = THEMES[mode]
    W, H = 960, 84
    items = [
        (f"{s['total_stars']:,}", "TOTAL STARS", True),
        (f"{s['total_forks']:,}", "ORIGINAL FORKS", False),
        (f"{s['followers']:,}", "FOLLOWERS", False),
        (f"{s['yearly']:,}", "CONTRIBUTIONS / 1Y", False),
    ]
    col_w = W / len(items)
    parts = []
    for idx, (val, label, is_primary) in enumerate(items):
        cx = col_w * idx + col_w / 2.0
        if idx > 0:
            dx = col_w * idx
            parts.append(
                f'<line x1="{dx:.1f}" y1="20" x2="{dx:.1f}" y2="{H - 20}" stroke="{t["divider"]}" stroke-width="1"/>'
            )
        num_fill = t["accent"] if is_primary else t["num"]
        star_prefix = "★ " if is_primary else ""
        parts.append(
            f'<text x="{cx:.1f}" y="42" text-anchor="middle" fill="{num_fill}" '
            f'font-family="{SANS}" font-size="23" font-weight="800" letter-spacing="-0.4">{star_prefix}{val}</text>'
            f'<text x="{cx:.1f}" y="62" text-anchor="middle" fill="{t["label"]}" '
            f'font-family="{MONO}" font-size="10" font-weight="600" letter-spacing="1.1">{label}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none">
  <rect x="0.6" y="0.6" width="{W - 1.2}" height="{H - 1.2}" rx="12" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>
  {"".join(parts)}
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", default=os.environ.get("GITHUB_REPOSITORY_OWNER", "ingriddaleusag-dotcom"))
    parser.add_argument("--input-json", type=pathlib.Path, default=None)
    parser.add_argument("--output-dir", type=pathlib.Path, default=pathlib.Path("dist"))
    args = parser.parse_args()

    if args.input_json:
        raw = json.loads(args.input_json.read_text(encoding="utf-8-sig"))
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            print("Error: GITHUB_TOKEN is required.", file=sys.stderr)
            return 1
        raw = fetch_stats(args.login, token)

    stats = parse_stats(raw)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for mode in ("light", "dark"):
        (args.output_dir / f"stats-{mode}.svg").write_text(render_strip(stats, mode), encoding="utf-8")
    print(f"Generated stats SVGs: total_stars={stats['total_stars']} orig_stars={stats['orig_stars']} forks={stats['total_forks']} followers={stats['followers']} yearly={stats['yearly']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
