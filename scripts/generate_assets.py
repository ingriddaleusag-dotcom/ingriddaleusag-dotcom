#!/usr/bin/env python3
"""Generate dual-theme (Dark & Light) Bento SVG assets for GitHub Profile README.

Pure Python 3 standard library — zero third-party dependencies.
Works in two modes:
  1. Live mode (GitHub Actions / CLI): queries GitHub GraphQL API with GITHUB_TOKEN
  2. Offline mode (--input-json path): renders from a saved GraphQL response JSON
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import pathlib
import sys
import urllib.error
import urllib.request
from xml.sax.saxutils import escape


GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    followers { totalCount }
    contributionsCollection {
      totalCommitContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
          }
        }
      }
    }
    repositories(first: 100, privacy: PUBLIC, ownerAffiliations: OWNER) {
      totalCount
      nodes {
        name
        description
        stargazerCount
        forkCount
        isFork
        url
        homepageUrl
        primaryLanguage { name color }
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
        latestRelease { tagName publishedAt }
      }
    }
  }
}
"""


THEMES = {
    "dark": {
        "bg_card": "#11151d",
        "bg_card_2": "#0d1117",
        "bg_inner": "#161c27",
        "bg_pill": "#1b2230",
        "bg_track": "#1e2636",
        "border": "#263042",
        "border_soft": "#1d2534",
        "text_1": "#f3f6fc",
        "text_2": "#9aa6bc",
        "text_3": "#68768f",
        "dot_grid": "#ffffff",
        "dot_opacity": "0.045",
        "cobalt": "#3b66ff",
        "cobalt_deep": "#2447ff",
        "cobalt_soft": "rgba(59,102,255,0.16)",
        "vermilion": "#ff5c3c",
        "vermilion_soft": "rgba(255,92,60,0.16)",
        "marigold": "#fbbf24",
        "marigold_text": "#fbbf24",
        "marigold_soft": "rgba(251,191,36,0.16)",
        "emerald": "#22c55e",
        "emerald_soft": "rgba(34,197,94,0.16)",
        "cyan": "#38bdf8",
        "cyan_soft": "rgba(56,189,248,0.16)",
        "logo_bg": "#1a2130",
        "logo_stroke": "#2c374c",
        "bar_muted": "#232d40",
        "snake_bg": "#0d1117",
        "snake_dots": ["#161b22", "#172554", "#1e40af", "#2447ff", "#60a5fa"],
        "snake_color": "#ff5c3c",
    },
    "light": {
        "bg_card": "#fbfbfd",
        "bg_card_2": "#f4f6fa",
        "bg_inner": "#f2f4f9",
        "bg_pill": "#eef1f7",
        "bg_track": "#e5e9f2",
        "border": "#dde3ee",
        "border_soft": "#e9edf5",
        "text_1": "#141820",
        "text_2": "#4d576a",
        "text_3": "#7b869b",
        "dot_grid": "#141820",
        "dot_opacity": "0.055",
        "cobalt": "#2447ff",
        "cobalt_deep": "#1938dc",
        "cobalt_soft": "rgba(36,71,255,0.10)",
        "vermilion": "#ea4c2d",
        "vermilion_soft": "rgba(234,76,45,0.11)",
        "marigold": "#f5b000",
        "marigold_text": "#b87400",
        "marigold_soft": "rgba(245,176,0,0.14)",
        "emerald": "#16a34a",
        "emerald_soft": "rgba(22,163,74,0.11)",
        "cyan": "#0284c7",
        "cyan_soft": "rgba(2,132,199,0.11)",
        "logo_bg": "#ece6dc",
        "logo_stroke": "#ded6c8",
        "bar_muted": "#dce2ee",
        "snake_bg": "#ffffff",
        "snake_dots": ["#ebedf0", "#dbeafe", "#93c5fd", "#3b82f6", "#2447ff"],
        "snake_color": "#fa5232",
    },
}

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'HarmonyOS Sans SC', 'Microsoft YaHei', sans-serif"
MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"

LANG_COLORS = {
    "Kotlin": "#A97BFF",
    "Java": "#B07219",
    "JavaScript": "#F1E05A",
    "TypeScript": "#3178C6",
    "Python": "#3572A5",
    "C++": "#F34B7D",
    "Rust": "#DEA584",
    "Go": "#00ADD8",
    "Swift": "#F05138",
    "Dart": "#00B4AB",
    "CSS": "#663399",
    "HTML": "#E34C26",
    "Shell": "#89E051",
}


def fetch_github_data(login: str, token: str) -> dict:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": login}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "koreplay-profile-generator/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    if "errors" in raw:
        raise RuntimeError(f"GitHub GraphQL errors: {raw['errors']}")
    return raw


def parse_metrics(raw: dict) -> dict:
    user = raw["data"]["user"]
    repos = user["repositories"]["nodes"]
    by_name = {r["name"]: r for r in repos}

    total_stars = sum(r["stargazerCount"] for r in repos)
    total_forks = sum(r["forkCount"] for r in repos)
    followers = user["followers"]["totalCount"]
    public_repos = user["repositories"]["totalCount"]

    cal = user["contributionsCollection"]["contributionCalendar"]
    year_contributions = cal["totalContributions"]
    weeks = cal["weeks"]
    weekly_totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks]
    last_16 = weekly_totals[-16:] if len(weekly_totals) >= 16 else weekly_totals

    # Aggregate non-fork language bytes
    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    for r in repos:
        if r.get("isFork"):
            continue
        for edge in (r.get("languages") or {}).get("edges", []):
            name = edge["node"]["name"]
            color = edge["node"].get("color") or LANG_COLORS.get(name, "#64748b")
            lang_bytes[name] = lang_bytes.get(name, 0) + edge["size"]
            lang_colors[name] = color

    total_bytes = sum(lang_bytes.values()) or 1
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: -kv[1])[:6]
    top_langs = [
        {
            "name": nm,
            "pct": (sz / total_bytes) * 100.0,
            "color": lang_colors.get(nm, "#64748b"),
        }
        for nm, sz in sorted_langs
    ]

    koreplay = by_name.get("Koreplay", {})
    site = by_name.get("Koreplay-site", {})
    sdk = by_name.get("koreplay-plugin-sdk", {})

    koreplay_stars = koreplay.get("stargazerCount", 0)
    koreplay_forks = koreplay.get("forkCount", 0)
    site_stars = site.get("stargazerCount", 0)
    site_forks = site.get("forkCount", 0)
    sdk_stars = sdk.get("stargazerCount", 0)
    sdk_forks = sdk.get("forkCount", 0)

    latest_release = (
        (koreplay.get("latestRelease") or {}).get("tagName")
        or (site.get("latestRelease") or {}).get("tagName")
        or "v1.6.0"
    )

    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    return {
        "login": user["login"],
        "total_stars": total_stars,
        "total_forks": total_forks,
        "followers": followers,
        "public_repos": public_repos,
        "year_contributions": year_contributions,
        "last_16": last_16,
        "weeks": weeks,
        "top_langs": top_langs,
        "koreplay_stars": koreplay_stars,
        "koreplay_forks": koreplay_forks,
        "site_stars": site_stars,
        "site_forks": site_forks,
        "sdk_stars": sdk_stars,
        "sdk_forks": sdk_forks,
        "latest_release": latest_release,
        "updated_utc": now_utc,
        "milestone_target": 888,
    }


def sector_path(cx: float, cy: float, r: float, deg_start: float, deg_end: float) -> str:
    a1 = math.radians(deg_start)
    a2 = math.radians(deg_end)
    x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
    x2, y2 = cx + r * math.cos(a2), cy + r * math.sin(a2)
    large = 1 if abs(deg_end - deg_start) > 180 else 0
    return f"M {cx:.2f} {cy:.2f} L {x1:.2f} {y1:.2f} A {r:.2f} {r:.2f} 0 {large} 1 {x2:.2f} {y2:.2f} Z"


def bauhaus_k_badge(x: float, y: float, size: float, t: dict) -> str:
    """Render the authentic Koreplay geometric Bauhaus K squircle emblem."""
    # Coordinates normalized inside 64x64 box, scaled to size
    s = size / 64.0
    pill_x, pill_y, pill_w, pill_h, pill_r = 16.5, 13.5, 10.5, 37.0, 5.25
    pivot_x, pivot_y, radius = 29.0, 32.0, 21.0
    upper = sector_path(pivot_x, pivot_y, radius, -73, -14)
    lower = sector_path(pivot_x, pivot_y, radius, 14, 73)
    return f"""
  <g transform="translate({x}, {y}) scale({s:.4f})">
    <rect x="0" y="0" width="64" height="64" rx="16" fill="{t['logo_bg']}" stroke="{t['logo_stroke']}" stroke-width="1.2"/>
    <rect x="{pill_x}" y="{pill_y}" width="{pill_w}" height="{pill_h}" rx="{pill_r}" fill="#2649FF"/>
    <path d="{upper}" fill="#FA5232"/>
    <path d="{lower}" fill="#F9BA15"/>
  </g>"""


def render_hero(m: dict, theme_name: str) -> str:
    t = THEMES[theme_name]
    W, H = 960, 248
    pct = min(100.0, (m["koreplay_stars"] / m["milestone_target"]) * 100.0)

    pills = [
        ("Qt 6 · C++20", t["cobalt"]),
        ("Rust", t["vermilion"]),
        ("Kotlin Compose", "#A97BFF"),
        ("libmpv · HDR", t["marigold_text"]),
        ("GLSL 440", t["emerald"]),
    ]
    pill_svg = []
    px = 28
    for label, dot_c in pills:
        pw = int(len(label) * 6.5 + 29)
        pill_svg.append(
            f'<g transform="translate({px}, 200)">'
            f'<rect width="{pw}" height="24" rx="7" fill="{t["bg_pill"]}" stroke="{t["border_soft"]}" stroke-width="1"/>'
            f'<circle cx="11" cy="12" r="3.2" fill="{dot_c}"/>'
            f'<text x="20" y="15.8" fill="{t["text_2"]}" font-family="{MONO}" font-size="10.6" font-weight="600">{escape(label)}</text>'
            f"</g>"
        )
        px += pw + 8

    rel_short = escape(m["latest_release"])
    ship_text = f"SHIPPING · {rel_short}"
    ship_w = max(172, int(len(ship_text) * 6.7 + 34))
    ship_x = W - 24 - ship_w
    login = escape(m["login"])

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none">
  <defs>
    <linearGradient id="hero-bg" x1="0" y1="0" x2="960" y2="248" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{t['bg_card']}"/>
      <stop offset="100%" stop-color="{t['bg_card_2']}"/>
    </linearGradient>
    <pattern id="hero-dots" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="1.5" cy="1.5" r="1" fill="{t['dot_grid']}" opacity="{t['dot_opacity']}"/>
    </pattern>
    <clipPath id="hero-clip">
      <rect x="0.75" y="0.75" width="{W - 1.5}" height="{H - 1.5}" rx="16"/>
    </clipPath>
    <style>
      @keyframes pulse {{
        0%, 100% {{ opacity: 1; }}
        50% {{ opacity: 0.35; }}
      }}
      .live-dot {{ animation: pulse 2.4s ease-in-out infinite; }}
    </style>
  </defs>

  <g clip-path="url(#hero-clip)">
    <rect width="{W}" height="{H}" fill="url(#hero-bg)"/>
    <rect width="{W}" height="{H}" fill="url(#hero-dots)"/>

    <!-- Bauhaus Tri-Color Top Architectural Bar -->
    <rect x="0" y="0" width="480" height="3.5" fill="{t['cobalt_deep']}"/>
    <rect x="480" y="0" width="260" height="3.5" fill="#FA5232"/>
    <rect x="740" y="0" width="220" height="3.5" fill="#F9BA15"/>

    <!-- Top Terminal Micro-Bar -->
    <circle cx="28" cy="23" r="4.5" fill="#FA5232"/>
    <circle cx="43" cy="23" r="4.5" fill="#F9BA15"/>
    <circle cx="58" cy="23" r="4.5" fill="#2649FF"/>
    <text x="76" y="26.5" fill="{t['text_3']}" font-family="{MONO}" font-size="11.5" font-weight="500">@{login}  /  native-media-systems</text>

    <g transform="translate({ship_x}, 13)">
      <rect width="{ship_w}" height="20" rx="10" fill="{t['emerald_soft']}"/>
      <circle cx="13" cy="10" r="3.2" fill="{t['emerald']}" class="live-dot"/>
      <text x="23" y="13.5" fill="{t['emerald']}" font-family="{MONO}" font-size="10.2" font-weight="700">{ship_text}</text>
    </g>

    <line x1="0" y1="42" x2="{W}" y2="42" stroke="{t['border_soft']}" stroke-width="1"/>

    <!-- Left Identity Column -->
    {bauhaus_k_badge(28, 60, 62, t)}

    <text x="108" y="75" fill="{t['cobalt']}" font-family="{MONO}" font-size="10.8" font-weight="700" letter-spacing="1.2">KOREPLAY CREATOR · SYSTEMS &amp; MEDIA ENGINEER</text>
    <text x="108" y="108" fill="{t['text_1']}" font-family="{SANS}" font-size="25.5" font-weight="800" letter-spacing="-0.4">Native Cinema &amp; Systems Lab</text>

    <text x="28" y="151" fill="{t['text_1']}" font-family="{SANS}" font-size="13.5" font-weight="600">拒绝浏览器套壳 · 专注跨平台原生客户端、10-bit HDR 渲染管线与模块化插件生态</text>
    <text x="28" y="176" fill="{t['text_2']}" font-family="{SANS}" font-size="12.5">Crafting zero-wrapper native media engines across Windows, macOS, Linux &amp; Android.</text>

    <!-- Bottom Tech Pills -->
    {"".join(pill_svg)}

    <!-- Right Inset Live Spec Terminal -->
    <g transform="translate(590, 58)">
      <rect width="342" height="168" rx="12" fill="{t['bg_inner']}" stroke="{t['border']}" stroke-width="1"/>
      <text x="16" y="23" fill="{t['text_3']}" font-family="{MONO}" font-size="10.8" font-weight="600">$ sysfetch --koreplay</text>
      <rect x="278" y="10" width="48" height="18" rx="6" fill="{t['cobalt_soft']}"/>
      <text x="302" y="22.5" text-anchor="middle" fill="{t['cobalt']}" font-family="{MONO}" font-size="9.5" font-weight="700">LIVE</text>
      <line x1="14" y1="35" x2="328" y2="35" stroke="{t['border_soft']}" stroke-width="1"/>

      <text x="16" y="57" fill="{t['text_3']}" font-family="{MONO}" font-size="11" font-weight="600">PIPELINE</text>
      <text x="92" y="57" fill="{t['text_1']}" font-family="{MONO}" font-size="11">10-bit HDR · DV · libplacebo</text>

      <text x="16" y="80" fill="{t['text_3']}" font-family="{MONO}" font-size="11" font-weight="600">TARGETS</text>
      <text x="92" y="80" fill="{t['text_1']}" font-family="{MONO}" font-size="11">Win · macOS · Linux · Android</text>

      <text x="16" y="103" fill="{t['text_3']}" font-family="{MONO}" font-size="11" font-weight="600">STACK</text>
      <text x="92" y="103" fill="{t['text_1']}" font-family="{MONO}" font-size="11">Qt 6 / Rust · Kotlin Compose</text>

      <text x="16" y="126" fill="{t['text_3']}" font-family="{MONO}" font-size="11" font-weight="600">UNLOCK</text>
      <text x="92" y="126" fill="{t['cobalt']}" font-family="{MONO}" font-size="11" font-weight="700">{m['koreplay_stars']}/{m['milestone_target']} ★ ({pct:.1f}%) → PC OSS</text>

      <line x1="14" y1="140" x2="328" y2="140" stroke="{t['border_soft']}" stroke-width="1"/>
      <text x="16" y="157" fill="{t['text_2']}" font-family="{MONO}" font-size="10.5">★ {m['total_stars']:,} stars  ·  {m['total_forks']:,} forks  ·  {m['followers']:,} followers</text>
    </g>
  </g>

  <rect x="0.75" y="0.75" width="{W - 1.5}" height="{H - 1.5}" rx="16" stroke="{t['border']}" stroke-width="1.2"/>
</svg>
"""


def render_bento_dashboard(m: dict, theme_name: str) -> str:
    t = THEMES[theme_name]
    W, H = 960, 342

    # Panel 1: 888 Star Milestone
    target = m["milestone_target"]
    stars = m["koreplay_stars"]
    remaining = max(0, target - stars)
    ratio = min(1.0, stars / target) if target else 0.0
    pct = ratio * 100.0
    bar_w = 526
    fill_w = max(14, int(round(bar_w * ratio)))
    milestone_status = (
        f"还差 {remaining} ★ 解锁桌面端开源" if remaining > 0 else "已达成 888 ★ · PC 端源码解锁！"
    )

    # Panel 2: 2x2 KPI tiles
    kpis = [
        ("TOTAL STARS", f"{m['total_stars']:,}", t["marigold"], 18, 40),
        ("TOTAL FORKS", f"{m['total_forks']:,}", t["cobalt"], 194, 40),
        ("FOLLOWERS", f"{m['followers']:,}", t["vermilion"], 18, 100),
        ("PUBLIC / 1Y", f"{m['year_contributions']:,}", t["emerald"], 194, 100),
    ]
    kpi_svg = []
    for label, val, accent, kx, ky in kpis:
        kpi_svg.append(
            f'<g transform="translate({kx}, {ky})">'
            f'<rect width="160" height="50" rx="10" fill="{t["bg_inner"]}" stroke="{t["border_soft"]}" stroke-width="1"/>'
            f'<rect x="0" y="10" width="3.2" height="30" rx="1.6" fill="{accent}"/>'
            f'<text x="14" y="20" fill="{t["text_3"]}" font-family="{MONO}" font-size="9.5" font-weight="700" letter-spacing="0.6">{label}</text>'
            f'<text x="14" y="41" fill="{t["text_1"]}" font-family="{SANS}" font-size="20" font-weight="800">{val}</text>'
            f"</g>"
        )

    # Panel 3: Language Distribution
    langs = m["top_langs"]
    seg_w = 425.0
    lang_bars = []
    cx = 0.0
    for idx, lg in enumerate(langs):
        sw = seg_w * (lg["pct"] / 100.0)
        if idx == len(langs) - 1:
            sw = max(2.0, seg_w - cx)
        lang_bars.append(
            f'<rect x="{24 + cx:.2f}" y="44" width="{max(2.0, sw):.2f}" height="10" fill="{lg["color"]}"/>'
        )
        cx += sw

    lang_legend = []
    for idx, lg in enumerate(langs[:6]):
        col = idx % 2
        row = idx // 2
        lx = 24 + col * 220
        ly = 76 + row * 23
        lang_legend.append(
            f'<circle cx="{lx + 5}" cy="{ly - 3.5}" r="4" fill="{lg["color"]}"/>'
            f'<text x="{lx + 16}" y="{ly}" fill="{t["text_1"]}" font-family="{SANS}" font-size="12" font-weight="600">{escape(lg["name"])}</text>'
            f'<text x="{lx + 204}" y="{ly}" text-anchor="end" fill="{t["text_2"]}" font-family="{MONO}" font-size="11.2" font-weight="600">{lg["pct"]:.1f}%</text>'
        )

    # Panel 4: 16-Week Activity Pulse Histogram
    last_16 = m["last_16"] or [0] * 16
    peak = max(last_16) if last_16 else 1
    peak_safe = max(peak, 1)
    active_wks = sum(1 for v in last_16 if v > 0)
    sum_16 = sum(last_16)
    bars_svg = []
    chart_x, chart_y, chart_h = 24, 54, 66
    bw, gap = 19, 8
    peak_idx = last_16.index(peak) if last_16 else 0

    for i, val in enumerate(last_16):
        bx = chart_x + i * (bw + gap)
        bh = int(round((val / peak_safe) * (chart_h - 4))) if val > 0 else 4
        bh = max(4, bh)
        by = chart_y + chart_h - bh
        if i == peak_idx and val > 0:
            fill = "url(#pulse-peak)"
        elif val >= peak_safe * 0.45:
            fill = t["cobalt"]
        elif val > 0:
            fill = t["cobalt_deep"]
        else:
            fill = t["bar_muted"]
        bars_svg.append(
            f'<rect x="{bx}" y="{chart_y}" width="{bw}" height="{chart_h}" rx="4" fill="{t["bg_inner"]}"/>'
            f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="4" fill="{fill}"/>'
        )
        if i == peak_idx and val > 0:
            bars_svg.append(
                f'<text x="{bx + bw/2:.1f}" y="{by - 6}" text-anchor="middle" '
                f'fill="{t["vermilion"]}" font-family="{MONO}" font-size="9.5" font-weight="700">{val}</text>'
            )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none">
  <defs>
    <linearGradient id="bar-grad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#2447FF"/>
      <stop offset="68%" stop-color="#FA5232"/>
      <stop offset="100%" stop-color="#F9BA15"/>
    </linearGradient>
    <linearGradient id="pulse-peak" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FA5232"/>
      <stop offset="100%" stop-color="#2447FF"/>
    </linearGradient>
    <clipPath id="lang-bar-clip">
      <rect x="24" y="44" width="425" height="10" rx="5"/>
    </clipPath>
    <clipPath id="prog-clip">
      <rect x="24" y="96" width="{bar_w}" height="14" rx="7"/>
    </clipPath>
    <style>
      @keyframes sweep {{
        0% {{ transform: translateX(-80px); opacity: 0; }}
        30% {{ opacity: 0.45; }}
        70% {{ opacity: 0.45; }}
        100% {{ transform: translateX({fill_w + 40}px); opacity: 0; }}
      }}
      .shimmer {{ animation: sweep 3.2s ease-in-out infinite; }}
    </style>
  </defs>

  <!-- PANEL 1: 888 Star PC Open-Source Unlock Milestone -->
  <g transform="translate(0, 0)">
    <rect x="0.6" y="0.6" width="572.8" height="162.8" rx="14" fill="{t['bg_card']}" stroke="{t['border']}" stroke-width="1.2"/>
    <text x="24" y="27" fill="{t['cobalt']}" font-family="{MONO}" font-size="10.5" font-weight="700" letter-spacing="0.8">OPEN-SOURCE MILESTONE · AUTO-SYNCED</text>
    <rect x="382" y="13" width="168" height="20" rx="6" fill="{t['cobalt_soft']}"/>
    <text x="466" y="26.5" text-anchor="middle" fill="{t['cobalt']}" font-family="{MONO}" font-size="9.8" font-weight="700">Koreplay → PC OSS</text>

    <text x="24" y="75" fill="{t['text_1']}" font-family="{SANS}" font-size="36" font-weight="800" letter-spacing="-1">{stars:,}<tspan dx="10" fill="{t['text_3']}" font-family="{MONO}" font-size="16" font-weight="600" letter-spacing="0">/ {target} ★</tspan></text>

    <text x="550" y="64" text-anchor="end" fill="{t['cobalt']}" font-family="{MONO}" font-size="22" font-weight="800">{pct:.1f}%</text>
    <text x="550" y="82" text-anchor="end" fill="{t['text_2']}" font-family="{SANS}" font-size="11.5" font-weight="500">{escape(milestone_status)}</text>

    <!-- Progress Track -->
    <rect x="24" y="96" width="{bar_w}" height="14" rx="7" fill="{t['bg_track']}"/>
    <g clip-path="url(#prog-clip)">
      <rect x="24" y="96" width="{fill_w}" height="14" rx="7" fill="url(#bar-grad)"/>
      <rect x="24" y="96" width="44" height="14" fill="#ffffff" class="shimmer"/>
      <line x1="{24 + bar_w*0.25:.1f}" y1="96" x2="{24 + bar_w*0.25:.1f}" y2="110" stroke="{t['bg_card']}" stroke-width="1.5" opacity="0.6"/>
      <line x1="{24 + bar_w*0.50:.1f}" y1="96" x2="{24 + bar_w*0.50:.1f}" y2="110" stroke="{t['bg_card']}" stroke-width="1.5" opacity="0.6"/>
      <line x1="{24 + bar_w*0.75:.1f}" y1="96" x2="{24 + bar_w*0.75:.1f}" y2="110" stroke="{t['bg_card']}" stroke-width="1.5" opacity="0.6"/>
    </g>

    <text x="24" y="126" fill="{t['text_3']}" font-family="{MONO}" font-size="9.5">0</text>
    <text x="{24 + bar_w*0.25:.1f}" y="126" text-anchor="middle" fill="{t['text_3']}" font-family="{MONO}" font-size="9.5">222</text>
    <text x="{24 + bar_w*0.50:.1f}" y="126" text-anchor="middle" fill="{t['text_3']}" font-family="{MONO}" font-size="9.5">444</text>
    <text x="{24 + bar_w*0.75:.1f}" y="126" text-anchor="middle" fill="{t['text_3']}" font-family="{MONO}" font-size="9.5">666</text>
    <text x="550" y="126" text-anchor="end" fill="{t['marigold_text']}" font-family="{MONO}" font-size="9.5" font-weight="700">888 ★ UNLOCK</text>

    <text x="24" y="148" fill="{t['text_2']}" font-family="{SANS}" font-size="11.5">▸ 点击前往 Koreplay 点亮 Star — Android 端已 AGPL-3.0 开源，满 888 ★ 解锁桌面端全量源码</text>
  </g>

  <!-- PANEL 2: GitHub Telemetry 2x2 KPIs -->
  <g transform="translate(588, 0)">
    <rect x="0.6" y="0.6" width="370.8" height="162.8" rx="14" fill="{t['bg_card']}" stroke="{t['border']}" stroke-width="1.2"/>
    <text x="18" y="26" fill="{t['text_3']}" font-family="{MONO}" font-size="10.5" font-weight="700" letter-spacing="0.8">GITHUB TELEMETRY</text>
    <text x="354" y="26" text-anchor="end" fill="{t['text_3']}" font-family="{MONO}" font-size="10.2">{m['public_repos']} PUBLIC REPOS</text>
    {"".join(kpi_svg)}
  </g>

  <!-- PANEL 3: Codebase DNA -->
  <g transform="translate(0, 178)">
    <rect x="0.6" y="0.6" width="471.8" height="162.8" rx="14" fill="{t['bg_card']}" stroke="{t['border']}" stroke-width="1.2"/>
    <text x="24" y="27" fill="{t['text_3']}" font-family="{MONO}" font-size="10.5" font-weight="700" letter-spacing="0.8">CODEBASE DNA · PUBLIC REPOS</text>
    <text x="449" y="27" text-anchor="end" fill="{t['text_3']}" font-family="{MONO}" font-size="10">NON-FORK</text>

    <rect x="24" y="44" width="425" height="10" rx="5" fill="{t['bg_track']}"/>
    <g clip-path="url(#lang-bar-clip)">
      {"".join(lang_bars)}
    </g>

    {"".join(lang_legend)}

    <line x1="24" y1="131" x2="449" y2="131" stroke="{t['border_soft']}" stroke-width="1"/>
    <text x="24" y="149" fill="{t['text_3']}" font-family="{MONO}" font-size="10.2">Desktop Core (Unlock @ 888★): Qt 6 · C++20 · QML · Rust · GLSL</text>
  </g>

  <!-- PANEL 4: 16-Week Shipping Velocity -->
  <g transform="translate(487, 178)">
    <rect x="0.6" y="0.6" width="471.8" height="162.8" rx="14" fill="{t['bg_card']}" stroke="{t['border']}" stroke-width="1.2"/>
    <text x="24" y="27" fill="{t['text_3']}" font-family="{MONO}" font-size="10.5" font-weight="700" letter-spacing="0.8">SHIPPING VELOCITY · 16-WEEK PULSE</text>
    <text x="449" y="27" text-anchor="end" fill="{t['cobalt']}" font-family="{MONO}" font-size="10.5" font-weight="700">PEAK {peak}/WK</text>

    <line x1="24" y1="84" x2="449" y2="84" stroke="{t['border_soft']}" stroke-width="1" stroke-dasharray="3 4"/>
    {"".join(bars_svg)}

    <line x1="24" y1="131" x2="449" y2="131" stroke="{t['border_soft']}" stroke-width="1"/>
    <text x="24" y="149" fill="{t['text_2']}" font-family="{MONO}" font-size="10.2">{active_wks}/16 active weeks · {sum_16:,} commits</text>
    <text x="449" y="149" text-anchor="end" fill="{t['text_3']}" font-family="{MONO}" font-size="10.2">Synced {escape(m['updated_utc'])} UTC</text>
  </g>
</svg>
"""


def render_project_card(
    theme_name: str,
    title: str,
    badge: str,
    desc: str,
    spec: str,
    lang_label: str,
    lang_color: str,
    right_metric: str,
    accent_color: str,
    badge_bg: str,
) -> str:
    t = THEMES[theme_name]
    W, H = 472, 154
    badge_w = max(88, int(len(badge) * 6.8 + 22))
    badge_x = W - 20 - badge_w
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none">
  <defs>
    <clipPath id="card-clip">
      <rect x="0.6" y="0.6" width="{W - 1.2}" height="{H - 1.2}" rx="14"/>
    </clipPath>
  </defs>
  <g clip-path="url(#card-clip)">
    <rect width="{W}" height="{H}" fill="{t['bg_card']}"/>
    <rect x="0" y="0" width="{W}" height="3" fill="{accent_color}"/>

    <!-- Title & Badge -->
    <circle cx="24" cy="31" r="4.5" fill="{accent_color}"/>
    <text x="36" y="36" fill="{t['text_1']}" font-family="{SANS}" font-size="17" font-weight="800" letter-spacing="-0.2">{escape(title)}</text>

    <rect x="{badge_x}" y="20" width="{badge_w}" height="21" rx="6" fill="{badge_bg}"/>
    <text x="{badge_x + badge_w / 2:.1f}" y="33.8" text-anchor="middle" fill="{accent_color}" font-family="{MONO}" font-size="9.5" font-weight="700">{escape(badge)}</text>

    <!-- Description & Tech Spec -->
    <text x="22" y="67" fill="{t['text_1']}" font-family="{SANS}" font-size="12.8" font-weight="500">{escape(desc)}</text>
    <text x="22" y="90" fill="{t['text_3']}" font-family="{MONO}" font-size="11">{escape(spec)}</text>

    <line x1="20" y1="110" x2="{W - 20}" y2="110" stroke="{t['border_soft']}" stroke-width="1"/>

    <!-- Footer Metadata -->
    <circle cx="26" cy="131" r="4" fill="{lang_color}"/>
    <text x="36" y="135" fill="{t['text_2']}" font-family="{MONO}" font-size="11.2" font-weight="600">{escape(lang_label)}</text>
    <text x="{W - 22}" y="135" text-anchor="end" fill="{t['text_1']}" font-family="{MONO}" font-size="11.5" font-weight="700">{escape(right_metric)}</text>
  </g>
  <rect x="0.6" y="0.6" width="{W - 1.2}" height="{H - 1.2}" rx="14" stroke="{t['border']}" stroke-width="1.2"/>
</svg>
"""


def render_tech_stack(theme_name: str) -> str:
    t = THEMES[theme_name]
    W, H = 960, 232

    columns = [
        (
            "01 · NATIVE & SYSTEMS",
            t["cobalt"],
            [
                ("C++20 / Qt 6", "Core"),
                ("Rust", "IPC / Engine"),
                ("Kotlin", "Android"),
                ("Go", "Tooling"),
                ("Swift / Python", "Cross-Plat"),
            ],
        ),
        (
            "02 · UI & GRAPHICS",
            t["vermilion"],
            [
                ("QML / SceneGraph", "Desktop"),
                ("Jetpack Compose", "Mobile"),
                ("GLSL 440 Shaders", "GPU"),
                ("DirectComposition", "Win HDR"),
                ("Optical Liquid Glass", "Custom"),
            ],
        ),
        (
            "03 · VIDEO & HDR",
            t["marigold_text"],
            [
                ("libmpv / libplacebo", "gpu-next"),
                ("10-bit HDR / DV RPU", "Cinema"),
                ("D3D11VA / VA-API", "HW Dec"),
                ("Anime4K / FSR EASU", "Upscale"),
                ("HDMI Passthrough", "Audio"),
            ],
        ),
        (
            "04 · ECOSYSTEM",
            t["emerald"],
            [
                ("Android Plugin SDK", "Modular"),
                ("libudfread / ISO", "Blu-ray"),
                ("TVBox / IPTV", "Sources"),
                ("Trakt / TMDB Sync", "Metadata"),
                ("GitHub Actions", "CI / CD"),
            ],
        ),
    ]

    col_w = 229
    gap = 14.66
    col_svg = []
    for idx, (heading, accent, items) in enumerate(columns):
        cx = idx * (col_w + gap)
        rows = []
        for r_idx, (name, tag) in enumerate(items):
            ry = 48 + r_idx * 34
            rows.append(
                f'<rect x="12" y="{ry}" width="{col_w - 24}" height="27" rx="7" fill="{t["bg_inner"]}" stroke="{t["border_soft"]}" stroke-width="1"/>'
                f'<circle cx="23" cy="{ry + 13.5}" r="2.6" fill="{accent}"/>'
                f'<text x="32" y="{ry + 17.2}" fill="{t["text_1"]}" font-family="{SANS}" font-size="11.5" font-weight="600">{escape(name)}</text>'
                f'<text x="{col_w - 20}" y="{ry + 17.0}" text-anchor="end" fill="{t["text_3"]}" font-family="{MONO}" font-size="9.5">{escape(tag)}</text>'
            )
        col_svg.append(
            f'<g transform="translate({cx:.2f}, 0)">'
            f'<clipPath id="col-clip-{idx}"><rect x="0.6" y="0.6" width="{col_w - 1.2}" height="{H - 1.2}" rx="14"/></clipPath>'
            f'<g clip-path="url(#col-clip-{idx})">'
            f'<rect width="{col_w}" height="{H}" fill="{t["bg_card"]}"/>'
            f'<rect x="0" y="0" width="{col_w}" height="3" fill="{accent}"/>'
            f'<text x="14" y="28" fill="{accent}" font-family="{MONO}" font-size="10.5" font-weight="700" letter-spacing="0.5">{escape(heading)}</text>'
            f'<line x1="12" y1="38" x2="{col_w - 12}" y2="38" stroke="{t["border_soft"]}" stroke-width="1"/>'
            f'{"".join(rows)}'
            f"</g>"
            f'<rect x="0.6" y="0.6" width="{col_w - 1.2}" height="{H - 1.2}" rx="14" stroke="{t["border"]}" stroke-width="1.2"/>'
            f"</g>"
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none">
  {"".join(col_svg)}
</svg>
"""


def render_preview_snake(m: dict, theme_name: str) -> str:
    """Local real-data snake preview matching Platane/snk's Cobalt+Vermilion palette.
    In production, GitHub Actions replaces this via Platane/snk/svg-only@v3.
    """
    t = THEMES[theme_name]
    W, H = 960, 174
    weeks = m["weeks"][-52:]
    cell = 13.5
    gap = 3.5
    step = cell + gap
    grid_w = len(weeks) * step - gap
    ox = (W - grid_w) / 2.0
    oy = 42.0

    level_map = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    dots = t["snake_dots"]
    cells = []
    for wi, w in enumerate(weeks):
        for di, day in enumerate(w["contributionDays"]):
            lvl = level_map.get(day["contributionLevel"], 0)
            cx = ox + wi * step
            cy = oy + di * step
            cells.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell}" height="{cell}" rx="3" fill="{dots[lvl]}"/>'
            )

    # Stylized Bauhaus Vermilion snake segments gliding over the grid
    snake_coords = [
        (45, 2), (44, 2), (43, 2), (42, 2), (42, 3), (42, 4), (41, 4), (40, 4), (39, 4)
    ]
    snake_svg = []
    for idx, (wi, di) in enumerate(snake_coords):
        if wi >= len(weeks):
            continue
        cx = ox + wi * step
        cy = oy + di * step
        op = max(0.32, 1.0 - idx * 0.08)
        shrink = idx * 0.45
        sz = max(6.0, cell - shrink)
        off = (cell - sz) / 2.0
        snake_svg.append(
            f'<rect x="{cx + off:.1f}" y="{cy + off:.1f}" width="{sz:.1f}" height="{sz:.1f}" rx="{sz*0.32:.1f}" fill="{t["snake_color"]}" opacity="{op:.2f}"/>'
        )
    # Tiny glowing head eye highlight
    hx = ox + snake_coords[0][0] * step + 8.5
    hy = oy + snake_coords[0][1] * step + 4.5
    snake_svg.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="1.7" fill="#ffffff"/>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none">
  <rect x="0.6" y="0.6" width="{W - 1.2}" height="{H - 1.2}" rx="14" fill="{t['bg_card']}" stroke="{t['border']}" stroke-width="1.2"/>
  <text x="24" y="25" fill="{t['text_3']}" font-family="{MONO}" font-size="10.5" font-weight="700" letter-spacing="0.8">CONTRIBUTION SNAKE · LIVE GITHUB GRAPH</text>
  <text x="{W - 24}" y="25" text-anchor="end" fill="{t['cobalt']}" font-family="{MONO}" font-size="10.2" font-weight="600">Platane/snk · Auto-Updated Every 6h</text>
  {"".join(cells)}
  {"".join(snake_svg)}
</svg>
"""


def generate_all(m: dict, out_dir: pathlib.Path, include_preview_snake: bool = False) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    pct = min(100.0, (m["koreplay_stars"] / m["milestone_target"]) * 100.0)

    for theme in ("dark", "light"):
        t = THEMES[theme]
        (out_dir / f"hero-{theme}.svg").write_text(render_hero(m, theme), encoding="utf-8")
        (out_dir / f"bento-dashboard-{theme}.svg").write_text(
            render_bento_dashboard(m, theme), encoding="utf-8"
        )
        (out_dir / f"tech-stack-{theme}.svg").write_text(
            render_tech_stack(theme), encoding="utf-8"
        )

        # 4 clickable flagship project cards
        cards = [
            (
                f"card-koreplay-{theme}.svg",
                "Koreplay",
                "AGPL-3.0 · OSS",
                "原生 Android 媒体客户端 · 按需插件 · 兼容 TVBox 与多端追剧同步",
                "Kotlin · Jetpack Compose · ARM Universal · Android 8.0+",
                "Kotlin",
                LANG_COLORS["Kotlin"],
                f"★ {m['koreplay_stars']:,}  ·  Forks {m['koreplay_forks']:,}  ↗",
                t["cobalt"],
                t["cobalt_soft"],
            ),
            (
                f"card-koreplay-pc-{theme}.svg",
                "Koreplay PC",
                f"888★ UNLOCK · {pct:.0f}%",
                "零套壳原生桌面影院 · 10-bit HDR / 杜比视界 · GLSL 光学液态玻璃",
                "Qt 6 (C++20 / QML) · Rust · libmpv · libplacebo · Win/Mac/Linux",
                "Qt 6 · Rust · libmpv",
                t["vermilion"],
                f"{m['koreplay_stars']}/888 ★  ·  Releases ↗",
                t["vermilion"],
                t["vermilion_soft"],
            ),
            (
                f"card-plugin-sdk-{theme}.svg",
                "koreplay-plugin-sdk",
                "PLUGIN SDK",
                "官方 Android 插件开发套件、可运行调试宿主与未签名审核包工具",
                "Kotlin · Jetpack Compose · Dev Host · JDK 21 · Platform 37",
                "Kotlin",
                LANG_COLORS["Kotlin"],
                f"★ {m['sdk_stars']:,}  ·  Forks {m['sdk_forks']:,}  ↗",
                t["marigold_text"],
                t["marigold_soft"],
            ),
            (
                f"card-koreplay-site-{theme}.svg",
                "Koreplay-site",
                "OFFICIAL PORTAL",
                "Koreplay 官方网站、双端发行版下载中心、插件市场索引与接入文档",
                "Editorial Daylight & Cinema · Market Index · Trakt · Releases",
                "Web · Releases",
                t["emerald"],
                f"★ {m['site_stars']:,}  ·  Forks {m['site_forks']:,}  ↗",
                t["emerald"],
                t["emerald_soft"],
            ),
        ]
        for fname, *args in cards:
            (out_dir / fname).write_text(render_project_card(theme, *args), encoding="utf-8")

        if include_preview_snake:
            (out_dir / f"snake-{theme}.svg").write_text(
                render_preview_snake(m, theme), encoding="utf-8"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate GitHub Profile Bento SVG assets.")
    parser.add_argument("--login", default=os.environ.get("GITHUB_REPOSITORY_OWNER", "ingriddaleusag-dotcom"))
    parser.add_argument("--input-json", type=pathlib.Path, default=None)
    parser.add_argument("--output-dir", type=pathlib.Path, default=pathlib.Path("dist"))
    parser.add_argument("--preview-snake", action="store_true")
    args = parser.parse_args()

    if args.input_json:
        raw = json.loads(args.input_json.read_text(encoding="utf-8-sig"))
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            print("Error: GITHUB_TOKEN is required when --input-json is not set.", file=sys.stderr)
            return 1
        raw = fetch_github_data(args.login, token)

    metrics = parse_metrics(raw)
    generate_all(metrics, args.output_dir, include_preview_snake=args.preview_snake)
    print(
        f"Generated Bento SVG assets in {args.output_dir} "
        f"(total_stars={metrics['total_stars']}, koreplay={metrics['koreplay_stars']}/888)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
