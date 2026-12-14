"""Midnight Aurora SVG renderer for CyberCodezilla's autonomous profile."""
from __future__ import annotations

from datetime import date, timedelta
from html import escape
from pathlib import Path
from typing import Any

from logo_manager import LogoManager, embed_svg_into_tile

ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"

BG = "#0d1625"
PANEL = "#111e30"
LINE = "#273951"
TEXT = "#f0f4fc"
MUTED = "#9baec6"
TEAL = "#5eead4"
VIOLET = "#b5a2ff"
BLUE = "#80aaff"
GOLD = "#f5c47c"
CORAL = "#ff9b86"
CYAN = "#66d5f1"

FONT = "Inter,Segoe UI,Arial,sans-serif"
MONO = "Consolas,Menlo,monospace"

PROJECT_ACCENTS = [TEAL, BLUE, VIOLET, GOLD, CYAN, CORAL]

LANGCOL = {
    "TypeScript": "#80aaff",
    "Python": "#5eead4",
    "JavaScript": "#f5c47c",
    "CSS": "#b5a2ff",
    "Go": "#66d5f1",
    "HTML": "#ff9b86",
    "PHP": "#f472b6",
    "PowerShell": "#8093ac",
    "Java": "#fb923c",
    "Shell": "#64d89b",
    "HCL": "#9c7ff5",
    "Rust": "#dea584",
    "C++": "#649ad2",
    "C": "#8b9dc3",
    "Dart": "#4fc3f7",
    "Kotlin": "#a78bfa",
    "Ruby": "#e57373",
    "Swift": "#ff8a65",
    "Other": "#64748b",
}


def t(
    x: float,
    y: float,
    s: Any,
    size: float = 18,
    color: str = TEXT,
    weight: int = 400,
    anchor: str = "start",
    mono: bool = False,
) -> str:
    return (
        f'<text x="{x}" y="{y}" font-family="{MONO if mono else FONT}" '
        f'font-size="{size}" font-weight="{weight}" fill="{color}" '
        f'text-anchor="{anchor}">{escape(str(s))}</text>'
    )


def rect(
    x: float,
    y: float,
    w: float,
    h: float,
    fill: str = PANEL,
    stroke: str = "none",
    r: float = 10,
) -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}"/>'


def svg(w: int, h: int, body: str, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="{w}" height="{h}" role="img"><title>{escape(title)}</title>{body}</svg>\n'
    )


def header(profile_cfg: dict[str, Any] | None = None) -> str:
    cfg = profile_cfg or {}
    eyebrow = cfg.get("hero_eyebrow", "CYBERCODEZILLA  /  DEVELOPER PROFILE")
    name = cfg.get("display_name", "Sahil S. Rane")
    role = cfg.get("role_line", "Engineering student  /  Full-stack & systems developer")
    tagline = cfg.get("tagline", "Building software that turns ideas into systems.")
    location = cfg.get("location", "MUMBAI, INDIA")
    discipline = cfg.get("discipline_badge", "CSE / DATA SCIENCE")

    b = (
        '<defs><linearGradient id="bg" x2="1" y2="1"><stop stop-color="#101a2c"/>'
        '<stop offset="1" stop-color="#101e32"/></linearGradient>'
        '<linearGradient id="accent"><stop stop-color="#5eead4"/><stop offset="1" stop-color="#b5a2ff"/></linearGradient>'
        '<pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse">'
        '<path d="M30 0H0V30" fill="none" stroke="#34455b" stroke-opacity=".35"/></pattern>'
        '<clipPath id="clip"><rect x="1" y="1" width="958" height="258" rx="17"/></clipPath></defs>'
        '<style>@keyframes orbit{to{transform:rotate(360deg)}} '
        '@keyframes pulse{0%,100%{opacity:.45}50%{opacity:1}} '
        '.orb{transform-origin:789px 132px;animation:orbit 18s linear infinite}'
        '.signal{animation:pulse 3s ease-in-out infinite}'
        '@media(prefers-reduced-motion:reduce){.orb,.signal{animation:none}}</style>'
    )
    b += rect(1, 1, 958, 258, "url(#bg)", LINE, 17)
    b += '<g clip-path="url(#clip)"><rect x="610" y="0" width="350" height="260" fill="url(#grid)"/><path d="M630 0V260" stroke="#273951"/><path d="M0 0H960" stroke="url(#accent)" stroke-width="5"/>'
    b += t(37, 38, eyebrow, 13, TEAL, 600, mono=True)
    b += t(36, 105, name, 55, TEXT, 700)
    b += t(39, 140, role, 20, MUTED, 500)
    b += t(39, 172, tagline, 19, TEXT)
    b += rect(38, 201, 145, 31, "#143538", "#285a58", 5) + t(50, 221, location, 12, TEAL, 600, mono=True)
    b += rect(194, 201, 172, 31, "#272542", "#494268", 5) + t(206, 221, discipline, 12, VIOLET, 600, mono=True)
    b += (
        '<circle cx="789" cy="132" r="97" fill="#112238" stroke="#30455e" stroke-dasharray="4 7"/>'
        '<circle cx="789" cy="132" r="73" fill="none" stroke="#3a5773"/>'
        '<circle cx="789" cy="132" r="48" fill="#142a40" stroke="#4a7790"/>'
        '<g class="orb"><circle cx="789" cy="35" r="5" fill="#5eead4"/><circle cx="789" cy="229" r="4" fill="#b5a2ff"/></g>'
        '<path d="M789 77L845 107V164L789 194L733 164V107Z M789 77V136L845 107M789 136L733 107M789 136V194" '
        'fill="none" stroke="#5eead4" stroke-width="1.6" opacity=".76"/>'
        '<circle cx="789" cy="132" r="5" fill="#f0f4fc" class="signal"/>'
    )
    b += t(789, 20, "SYSTEMS / DESIGN / DATA", 10, MUTED, 500, "middle", True)
    b += t(789, 249, "BUILD  •  LEARN  •  ITERATE", 10, MUTED, 500, "middle", True)
    b += "</g>"
    return svg(960, 260, b, f"{name} — {role}")


def _domain_icon(domain_label: str, accent: str) -> str:
    dl = domain_label.lower()
    if "cad" in dl or "3d" in dl:
        glyph = (
            '<path d="M32 8L53 19V45L32 56L11 45V19Z M32 8V32L53 19M32 32L11 19M32 32V56"/>'
        )
    elif "observability" in dl or "telemetry" in dl:
        glyph = (
            '<rect x="9" y="13" width="46" height="38" rx="6"/>'
            '<path d="M14 35H22L27 23L34 42L40 29L44 35H50"/>'
        )
    elif "mobile" in dl:
        glyph = (
            '<rect x="19" y="8" width="26" height="48" rx="5"/>'
            '<path d="M27 14H37M30 49H34"/>'
        )
    elif "security" in dl or "privacy" in dl:
        glyph = (
            '<path d="M32 9L50 16V31C50 43 42 51 32 55C22 51 14 43 14 31V16Z"/>'
            '<path d="M25 32L30 37L40 26"/>'
        )
    elif "ai" in dl or "ml" in dl or "vision" in dl:
        glyph = (
            '<circle cx="32" cy="32" r="8"/><circle cx="15" cy="18" r="4"/><circle cx="49" cy="18" r="4"/>'
            '<circle cx="15" cy="46" r="4"/><circle cx="49" cy="46" r="4"/>'
            '<path d="M19 21L26 26M45 21L38 26M19 43L26 38M45 43L38 38"/>'
        )
    elif "cloud" in dl or "devops" in dl:
        glyph = (
            '<path d="M20 45H46A10 10 0 0 0 47 25A14 14 0 0 0 20 22A11 11 0 0 0 20 45Z"/>'
            '<path d="M26 35L32 29L38 35M32 29V41"/>'
        )
    else:
        glyph = (
            '<rect x="8" y="13" width="48" height="38" rx="5"/>'
            '<path d="M8 23H56M26 31L20 37L26 43M38 31L44 37L38 43"/>'
        )
    return f'<g fill="none" stroke="{accent}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">{glyph}</g>'


def project_card(index: int, proj: dict[str, Any]) -> str:
    """Render one dynamic featured repository card in the Midnight Aurora palette."""
    accent = PROJECT_ACCENTS[(index - 1) % len(PROJECT_ACCENTS)]
    num = f"{index:02d}"
    domain = proj.get("domain_label", "SOFTWARE ENGINEERING")
    title = proj["name"]
    summary = proj.get("summary", "Public software repository on GitHub.")
    if len(summary) > 96:
        summary = summary[:95].rsplit(" ", 1)[0].rstrip(".,;:-") + "…"

    stack_str = "  •  ".join(proj.get("top_stack", [])[:4])
    highlights_str = "  •  ".join(proj.get("highlights", [])[:4])

    b = rect(1, 1, 958, 122, BG, LINE, 12) + rect(1, 1, 5, 122, accent, "none", 2)
    b += rect(20, 22, 68, 68, "#17283a", LINE, 10)
    b += f'<g transform="translate(22 24)">{_domain_icon(domain, accent)}</g>'

    b += t(105, 30, f"{num}  /  {domain}", 12, accent, 600, mono=True)
    if stack_str:
        b += t(902, 30, stack_str, 11.5, MUTED, 500, "end", True)
    b += t(928, 33, "↗", 20, accent, 600, "middle")

    title_size = 22 if len(title) <= 32 else 19
    b += t(105, 60, title, title_size, TEXT, 700)
    b += t(105, 85, summary, 15, MUTED, 400)
    if highlights_str:
        b += t(105, 108, highlights_str, 11.5, TEAL if accent != TEAL else BLUE, 500, mono=True)

    return svg(960, 124, b, f"{title} — {summary}")


def compute_streaks(days: list[tuple[str, int]]) -> tuple[int, int]:
    """Return (best_streak, current_streak) across sorted (YYYY-MM-DD, count) entries."""
    best = cur = 0
    for _, n in days:
        cur = cur + 1 if n > 0 else 0
        best = max(best, cur)

    current = 0
    if days:
        # Allow today (final day) to still be 0 without breaking yesterday's active streak
        idx = len(days) - 1
        if days[idx][1] == 0 and idx > 0:
            idx -= 1
        while idx >= 0 and days[idx][1] > 0:
            current += 1
            idx -= 1
    return best, current


def _fmt_opt_int(val: Any) -> str:
    if val is None:
        return "N/A"
    return f"{int(val):,}"


def stats(analytics: dict[str, Any], stamp: str) -> str:
    """Render 8-card engineering analytics summary without fabricating missing values."""
    days = analytics.get("calendar_days") or []
    total_contrib = analytics.get("contributions_12m_total")
    active_days = sum(1 for _, n in days if n > 0) if days else None
    best_streak, current_streak = compute_streaks(days) if days else (None, None)

    prs = analytics.get("authored_prs_total")
    issues = analytics.get("authored_issues_total")
    if prs is None and issues is None:
        pr_issue_val = "N/A"
    else:
        pr_issue_val = f"{_fmt_opt_int(prs)} / {_fmt_opt_int(issues)}"

    streak_val = f"{best_streak}d" if best_streak is not None else "N/A"
    streak_sub = (
        f"best · {current_streak}d current (12-mo)"
        if current_streak is not None
        else "unavailable in snapshot"
    )

    restricted = analytics.get("restricted_contributions_12m")
    contrib_sub = (
        "last 12 months (public + private)"
        if isinstance(restricted, int) and restricted > 0
        else "last 12 months (GitHub calendar)"
    )

    cards = [
        ("PUBLIC REPOS", _fmt_opt_int(analytics.get("public_repos")), "owned public repositories", TEAL),
        ("FOLLOWERS", _fmt_opt_int(analytics.get("followers")), "GitHub account followers", VIOLET),
        ("REPO STARS", _fmt_opt_int(analytics.get("public_stars_total")), "across public owned repos", GOLD),
        ("REPO FORKS", _fmt_opt_int(analytics.get("public_forks_total")), "across public owned repos", BLUE),
        ("CONTRIBUTIONS", _fmt_opt_int(total_contrib), contrib_sub, TEAL),
        ("ACTIVE DAYS", _fmt_opt_int(active_days), "days active (12-mo window)", BLUE),
        ("BEST STREAK", streak_val, streak_sub, GOLD),
        ("PRs / ISSUES", pr_issue_val, "authored public PRs · issues", VIOLET),
    ]

    b = (
        rect(1, 1, 958, 286, BG, LINE, 12)
        + t(24, 29, "01  /  ENGINEERING IN NUMBERS", 13, MUTED, 600, mono=True)
        + t(936, 29, stamp, 12, MUTED, 400, "end", True)
    )
    for idx, (label, val, sub, accent) in enumerate(cards):
        row, col = divmod(idx, 4)
        x = 20 + col * 235
        y = 44 + row * 112
        b += rect(x, y, 215, 100, PANEL, LINE, 8)
        b += rect(x + 12, y + 13, 4, 14, accent, "none", 2)
        b += t(x + 23, y + 24, label, 11.5, accent, 600, mono=True)
        val_size = 28 if len(val) <= 7 else (23 if len(val) <= 11 else 19)
        b += t(x + 13, y + 65, val, val_size, TEXT, 700)
        b += t(x + 13, y + 87, sub, 11, MUTED)

    b += t(
        24,
        274,
        "Public repo metrics aggregate owned public repositories; contribution metrics reflect the 12-month API window.",
        11,
        MUTED,
    )
    summary = ", ".join(f"{a}: {v}" for a, v, _, _ in cards)
    return svg(960, 288, b, f"GitHub engineering metrics: {summary}")


def calendar(days: list[tuple[str, int]], stamp: str) -> str:
    """Render animated 365-day contribution heatmap."""
    first = date.fromisoformat(days[0][0])
    origin = first - timedelta(days=(first.weekday() + 1) % 7)
    palette = ["#1a293b", "#244d56", "#287f80", "#40b7aa", "#77f0ce"]
    active = sorted(n for _, n in days if n)
    cuts = [active[min(len(active) - 1, int(len(active) * p))] if active else 1 for p in (0.25, 0.5, 0.75)]

    def level(n: int) -> int:
        return 0 if n == 0 else 1 + sum(n > v for v in cuts)

    b = (
        rect(1, 1, 958, 238, BG, LINE, 12)
        + t(24, 30, "02  /  CONTRIBUTION TELEMETRY", 13, TEAL, 600, mono=True)
        + t(24, 56, "A year of building, one day at a time.", 20, TEXT, 600)
        + t(936, 30, stamp, 12, MUTED, 400, "end", True)
    )
    x0, y0, step = 63, 91, 16
    seen: set[tuple[int, int]] = set()
    maxcol = 0
    for ds, n in days:
        d = date.fromisoformat(ds)
        col, row = divmod((d - origin).days, 7)
        maxcol = max(maxcol, col)
        x = x0 + col * step
        y = y0 + row * step
        month = (d.year, d.month)
        if month not in seen:
            seen.add(month)
            if col < 52:
                b += t(x, 82, d.strftime("%b"), 11, MUTED, 500)
        b += (
            f'<rect x="{x}" y="{y}" width="12" height="12" rx="2.5" '
            f'fill="{palette[level(n)]}"><title>{ds}: {n} contributions</title></rect>'
        )

    for row, label in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
        b += t(23, y0 + row * step + 10, label, 11, MUTED)

    sweep_dx = max(1, maxcol) * step
    b += (
        f"<style>@keyframes sweep{{0%,10%{{transform:translateX(0);opacity:0}}"
        f"16%{{opacity:.8}}85%{{opacity:.8}}95%,100%{{transform:translateX({sweep_dx}px);opacity:0}}}}"
        f".scan{{animation:sweep 12s linear infinite}}"
        f"@media(prefers-reduced-motion:reduce){{.scan{{display:none}}}}</style>"
    )
    b += f'<rect class="scan" x="{x0}" y="{y0 - 3}" width="12" height="112" rx="3" fill="none" stroke="{TEAL}" stroke-width="1.5" opacity="0"/>'
    b += t(24, 221, "Each tile = one day  /  visible GitHub contributions", 12, MUTED) + t(790, 221, "Less", 11, MUTED)
    for i, c in enumerate(palette):
        b += rect(818 + i * 15, 211, 11, 11, c, "none", 2)
    b += t(914, 221, "More", 11, MUTED)
    return svg(960, 240, b, f"Contribution heatmap, {days[0][0]} to {days[-1][0]}")


def languages(items: list[tuple[str, float]], stamp: str, source: str) -> str:
    """Render language byte distribution bar and legend."""
    clean_items = [(k, float(v)) for k, v in items if v > 0]
    total = sum(v for _, v in clean_items)
    rows_needed = max(1, (min(len(clean_items), 10) + 1) // 2)
    height = 175 + rows_needed * 24

    b = (
        '<defs><clipPath id="bar-clip"><rect x="24" y="83" width="912" height="20" rx="6"/></clipPath></defs>'
        + rect(1, 1, 958, height - 2, BG, LINE, 12)
        + t(24, 30, "03  /  LANGUAGE FOOTPRINT", 13, VIOLET, 600, mono=True)
        + t(24, 59, "The languages behind the repositories", 21, TEXT, 600)
        + t(936, 30, stamp, 12, MUTED, 400, "end", True)
    )
    if not total:
        b += t(24, 120, "No language bytes reported for the selected repositories.", 17, MUTED)
        return svg(960, height, b, "Language footprint: no language bytes reported")

    x = 24.0
    width = 912.0
    b += '<g clip-path="url(#bar-clip)">'
    for k, v in clean_items:
        w = width * v / total
        b += f'<rect x="{x:.2f}" y="83" width="{w:.2f}" height="20" fill="{LANGCOL.get(k, "#8093ac")}"/>'
        x += w
    b += "</g>"

    for i, (k, v) in enumerate(clean_items[:10]):
        col = i % 2
        row = i // 2
        lx = 24 + col * 465
        ly = 132 + row * 24
        b += (
            rect(lx, ly - 11, 10, 10, LANGCOL.get(k, "#8093ac"), "none", 2)
            + t(lx + 19, ly, k, 15, TEXT, 500)
            + t(lx + 430, ly, f"{100 * v / total:.1f}%", 15, MUTED, 500, "end", True)
        )
    b += t(24, height - 14, source, 11, MUTED)
    return svg(960, height, b, "Language breakdown: " + ", ".join(f"{k} {100 * v / total:.1f}%" for k, v in clean_items))


def tools(
    categorized: list[dict[str, Any]],
    logo_manager: LogoManager,
    stamp: str,
) -> tuple[str, dict[str, str]]:
    """Render dynamic categorized technology stack SVG with cached official/fallback icons."""
    icon_sources: dict[str, str] = {}
    if not categorized:
        b = (
            rect(1, 1, 958, 130, BG, LINE, 12)
            + t(24, 30, "VERIFIED TECHNOLOGY STACK", 13, TEAL, 600, mono=True)
            + t(24, 74, "No verified technologies detected in eligible repositories.", 16, MUTED)
        )
        return svg(960, 132, b, "Tools: none detected"), icon_sources

    # Layout categories cleanly: 7 tiles per full row (130px pitch), or pair two compact categories (<=3 each)
    y = 70
    blocks: list[tuple[str, list[dict[str, Any]], int, int]] = []  # (cat, items, x, y)
    row_breaks: list[int] = []

    i = 0
    while i < len(categorized):
        cur = categorized[i]
        nxt = categorized[i + 1] if i + 1 < len(categorized) else None
        if len(cur["items"]) <= 3 and nxt and len(nxt["items"]) <= 3:
            blocks.append((cur["category"], cur["items"], 24, y))
            blocks.append((nxt["category"], nxt["items"], 496, y))
            y += 126
            i += 2
        else:
            blocks.append((cur["category"], cur["items"], 24, y))
            rows = (len(cur["items"]) + 6) // 7
            y += 30 + rows * 98 + 12
            i += 1
        if i < len(categorized):
            row_breaks.append(y - 14)

    height = max(200, y + 18)
    parts = [
        t(24, 29, "VERIFIED TECHNOLOGY STACK", 13, TEAL, 600, mono=True),
        t(24, 49, "Detected from repository manifests, configs, workflows, and Linguist data", 12, MUTED),
        t(936, 29, stamp, 12, MUTED, 400, "end", True),
    ]

    for ry in row_breaks:
        parts.append(f'<path d="M24 {ry}H936" stroke="{LINE}"/>')

    for cat_name, items, x_start, y_start in blocks:
        parts.append(t(x_start, y_start + 16, cat_name.upper(), 12.5, TEAL, 600, mono=True))
        for idx, tech in enumerate(items):
            if x_start > 100:
                col, row = idx, 0
                pitch = 148
            else:
                col = idx % 7
                row = idx // 7
                pitch = 132
            tx = x_start + col * pitch
            ty = y_start + 30 + row * 98

            logo_svg, src_kind = logo_manager.get_logo(tech)
            icon_sources[tech["id"]] = src_kind

            parts.append(rect(tx, ty, 64, 64, PANEL, LINE, 10))
            parts.append(embed_svg_into_tile(logo_svg, tx + 11, ty + 11, 42, f"ic_{tech['id']}"))
            label = tech["name"]
            lsize = 11.5 if len(label) <= 13 else 10.2
            parts.append(t(tx + 32, ty + 81, label, lsize, MUTED, 500, "middle"))

    parts.append(t(24, height - 10, "Every icon is backed by observed file or API evidence (see reports/tech-evidence.md).", 11, MUTED))
    body = rect(1, 1, 958, height - 2, BG, LINE, 12) + "".join(parts)
    all_names = ", ".join(item["name"] for c in categorized for item in c["items"])
    return svg(960, height, body, f"Verified tools: {all_names}"), icon_sources
