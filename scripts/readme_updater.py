"""Marker-based README updater and transparent reporting writer."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PROJECTS_START = "<!-- AUTONOMOUS-PROJECTS:START -->"
PROJECTS_END = "<!-- AUTONOMOUS-PROJECTS:END -->"
TOOLS_START = "<!-- AUTONOMOUS-TOOLS:START -->"
TOOLS_END = "<!-- AUTONOMOUS-TOOLS:END -->"
ANALYTICS_START = "<!-- AUTONOMOUS-ANALYTICS:START -->"
ANALYTICS_END = "<!-- AUTONOMOUS-ANALYTICS:END -->"


def _replace_marker_block(text: str, start: str, end: str, new_body: str) -> str:
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    replacement = f"{start}\n{new_body.rstrip()}\n{end}"
    if not pattern.search(text):
        raise ValueError(f"Missing README marker block: {start} ... {end}")
    return pattern.sub(lambda _: replacement, text, count=1)


def render_projects_markdown(selected_projects: list[dict[str, Any]]) -> str:
    """Build clean Markdown linking each selected project SVG card to its repository."""
    if not selected_projects:
        return "_No qualifying public repositories met the selection threshold in this refresh._"
    lines: list[str] = []
    for idx, proj in enumerate(selected_projects, start=1):
        name = proj["name"]
        url = proj.get("html_url") or f"https://github.com/CyberCodezilla/{name}"
        summary = proj.get("summary", "").replace('"', "&quot;")
        img_file = f"./assets/project-{idx}.svg"
        lines.append(
            f'<a href="{url}"><img src="{img_file}" width="100%" alt="{name} — {summary}" /></a>'
        )
    lines.append("")
    lines.append(
        f"<sub>Autonomously ranked from public repositories ({len(selected_projects)} selected). "
        "See the <a href=\"./reports/project-selection.md\">transparent scoring methodology &amp; report</a>.</sub>"
    )
    return "\n".join(lines)


def render_tools_markdown(categorized_techs: list[dict[str, Any]]) -> str:
    """Build accessible alt-text and clean image block for tools.svg."""
    alt_segments = []
    for cat in categorized_techs:
        names = ", ".join(item["name"] for item in cat["items"])
        alt_segments.append(f"{cat['category']}: {names}")
    alt_text = "; ".join(alt_segments).replace('"', "&quot;") or "Verified technology stack"
    return (
        f'<img src="./assets/tools.svg" width="100%" alt="{alt_text}" />\n\n'
        '<sub>Verified directly from repository manifests, configs, workflows, and GitHub Linguist data. '
        'See <a href="./reports/tech-evidence.md">detection evidence</a>.</sub>'
    )


def render_analytics_markdown() -> str:
    """Build analytics visual section pointing strictly to repository-hosted SVGs."""
    return "\n".join(
        [
            '<img src="./assets/metrics.svg" width="100%" alt="GitHub engineering metrics across public repositories and 12-month contributions." />',
            '<img src="./assets/activity.svg" width="100%" alt="Animated GitHub contribution heatmap with daily counts." />',
            '<img src="./assets/languages.svg" width="100%" alt="Repository language distribution across owned public, non-fork repositories." />',
        ]
    )


def update_readme_text(
    existing_readme: str,
    selected_projects: list[dict[str, Any]],
    categorized_techs: list[dict[str, Any]],
) -> str:
    """Replace only autonomous marker sections inside README.md."""
    updated = _replace_marker_block(
        existing_readme,
        PROJECTS_START,
        PROJECTS_END,
        render_projects_markdown(selected_projects),
    )
    updated = _replace_marker_block(
        updated,
        TOOLS_START,
        TOOLS_END,
        render_tools_markdown(categorized_techs),
    )
    updated = _replace_marker_block(
        updated,
        ANALYTICS_START,
        ANALYTICS_END,
        render_analytics_markdown(),
    )
    return updated


def build_project_selection_markdown(report: dict[str, Any]) -> str:
    """Render transparent, auditable Markdown scoring report for all evaluated repos."""
    lines = [
        "# Autonomous Project Selection Report",
        "",
        f"**Generated:** `{report['generated_at']}`",
        "",
        f"> **Scope & Disclaimer:** {report['disclaimer']}",
        "",
        f"## Featured Repositories Selected ({len(report['selected'])})",
        "",
        "| Rank | Repository | Score | Arch | Depth | Tests | CI/CD | Docs | Sec | Community | Recency | Multiplier |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for rank, r in enumerate(report["selected"], start=1):
        b = r["breakdown"]
        lines.append(
            f"| {rank} | [{r['name']}]({r['html_url']}) | **{r['final_score']:.2f}** | "
            f"{b['architecture_modularity']:.1f} | {b['implementation_depth']:.1f} | "
            f"{b['testing_infrastructure']:.1f} | {b['cicd_deployment']:.1f} | "
            f"{b['documentation_quality']:.1f} | {b['security_quality']:.1f} | "
            f"{b['community_ecosystem']:.1f} | {b['recency_maintenance']:.1f} | "
            f"{r['penalty_multiplier']:.2f}x |"
        )

    other_qual = [r for r in report["qualifying"] if not r["selected"]]
    if other_qual:
        lines.extend(
            [
                "",
                "## Other Qualifying Repositories",
                "",
                "| Repository | Score | Source Files | Tests | CI Files | Notes |",
                "| --- | ---: | ---: | ---: | ---: | --- |",
            ]
        )
        for r in other_qual:
            notes = ", ".join(r["penalty_notes"]) if r["penalty_notes"] else "qualified"
            lines.append(
                f"| [{r['name']}]({r['html_url']}) | {r['final_score']:.2f} | "
                f"{r['effective_source_files']} | {r['test_files_count']} | "
                f"{r['workflow_files_count']} | {notes} |"
            )

    if report["excluded"]:
        lines.extend(
            [
                "",
                "## Excluded / Non-Qualifying Repositories",
                "",
                "| Repository | Reason | Details |",
                "| --- | --- | --- |",
            ]
        )
        for ex in sorted(report["excluded"], key=lambda x: x["name"].lower()):
            score_info = f"score {ex['score']:.2f}" if "score" in ex else "filtered before scoring"
            lines.append(f"| {ex['name']} | `{ex['reason']}` | {score_info} |")

    lines.append("")
    return "\n".join(lines)


def build_tech_evidence_markdown(
    tech_result: dict[str, Any],
    icon_sources: dict[str, str],
    generated_at: str,
) -> str:
    """Render auditable Markdown listing exact repository and file evidence for each detected technology."""
    lines = [
        "# Verified Technology Stack Evidence",
        "",
        f"**Generated:** `{generated_at}`",
        "",
        "Every technology shown on the profile is derived strictly from repository Linguist statistics, "
        "dependency manifests, configuration files, container/IaC definitions, or CI/CD workflows.",
        "",
    ]
    for cat in tech_result["categories"]:
        lines.append(f"## {cat['category']}")
        lines.append("")
        lines.append("| Technology | Scopes | Repos | Icon Source | Sample Evidence |")
        lines.append("| --- | --- | ---: | --- | --- |")
        for item in cat["items"]:
            scopes = ", ".join(item["scopes"])
            icon_src = icon_sources.get(item["id"], "unknown")
            samples = "; ".join(
                f"`{ev['repo']}/{ev['file']}` ({ev['matched_token']})"
                for ev in item["evidence"][:4]
            )
            if len(item["evidence"]) > 4:
                samples += f"; +{len(item['evidence']) - 4} more"
            lines.append(
                f"| **{item['name']}** | {scopes} | {item['repo_count']} | `{icon_src}` | {samples} |"
            )
        lines.append("")
    return "\n".join(lines)


def build_tech_evidence_json(
    tech_result: dict[str, Any],
    icon_sources: dict[str, str],
    generated_at: str,
) -> str:
    payload = {
        "generated_at": generated_at,
        "categories": [
            {
                "category": c["category"],
                "items": [
                    {
                        "id": item["id"],
                        "name": item["name"],
                        "scopes": item["scopes"],
                        "repo_count": item["repo_count"],
                        "repos": item["repos"],
                        "icon_source": icon_sources.get(item["id"], "unknown"),
                        "evidence": item["evidence"],
                    }
                    for item in c["items"]
                ],
            }
            for c in tech_result["categories"]
        ],
    }
    return json.dumps(payload, indent=2) + "\n"
