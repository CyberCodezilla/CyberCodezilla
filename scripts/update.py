"""Autonomous GitHub profile refresh orchestrator.

Discovers public repositories, ranks projects deterministically, detects verified
technologies across nested/monorepo files, refreshes GitHub analytics, renders
Midnight Aurora SVG assets, validates XML/paths, and updates files atomically.
All network/API and validation steps must pass before any existing artifact is replaced.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure scripts/ is importable regardless of current working directory
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from config_loader import load_profile_config, load_tech_registry
from github_client import GitHubClient
from logo_manager import LogoManager, validate_svg_text
from project_ranker import collect_interesting_file_paths, evaluate_repositories
from readme_updater import (
    build_project_selection_markdown,
    build_tech_evidence_json,
    build_tech_evidence_markdown,
    update_readme_text,
)
from render import ASSETS_DIR, ROOT, calendar, header, languages, project_card, stats, tools
from tech_detector import TechDetector

RENDERER_VERSION = "2.0.0"
REPORTS_DIR = ROOT / "reports"
DATA_DIR = ROOT / "data"


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        delete=False,
    ) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)


def _compute_semantic_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _load_previous_snapshot(snapshot_path: Path) -> dict[str, Any] | None:
    if not snapshot_path.exists():
        return None
    try:
        data = json.loads(snapshot_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _all_expected_outputs_valid(
    root_dir: Path,
    selected_count: int,
) -> bool:
    assets_dir = root_dir / "assets"
    reports_dir = root_dir / "reports"
    readme_path = root_dir / "README.md"
    if not readme_path.exists():
        return False
    readme_txt = readme_path.read_text(encoding="utf-8")
    if "will populate this section on refresh" in readme_txt:
        return False
    expected_cards = {f"project-{i}.svg" for i in range(1, selected_count + 1)}
    actual_cards = {p.name for p in assets_dir.glob("project-*.svg")}
    if actual_cards != expected_cards:
        return False
    required_svgs = ["hero.svg", "metrics.svg", "activity.svg", "languages.svg", "tools.svg", *expected_cards]
    for name in required_svgs:
        p = assets_dir / name
        if not p.exists() or not validate_svg_text(p.read_text(encoding="utf-8")):
            return False
    for rname in ("project-selection.md", "project-selection.json", "tech-evidence.md", "tech-evidence.json"):
        if not (reports_dir / rname).exists():
            return False
    return True


def collect_live_snapshot(
    client: GitHubClient,
    profile_cfg: dict[str, Any],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Fetch profile analytics, public repositories, recursive file trees, and manifest blobs."""
    now_dt = now or datetime.now(timezone.utc)
    user = profile_cfg["username"]
    if not re.fullmatch(r"[A-Za-z0-9-]+", user):
        raise ValueError(f"Invalid GitHub username: {user!r}")

    sel_cfg = profile_cfg.get("selection", {})
    exclude_set = {x.lower() for x in sel_cfg.get("exclude_repos", [])}
    include_forks = {x.lower() for x in sel_cfg.get("include_forks", [])}

    profile_stats = client.fetch_user_profile_and_contributions(user, now=now_dt)
    repos = client.fetch_owned_repositories(user)

    trees: dict[str, list[dict[str, Any]]] = {}
    file_contents: dict[str, dict[str, str]] = {}

    for repo in repos:
        rname = repo["name"]
        rlow = rname.lower()
        if rlow == user.lower() or rlow in exclude_set:
            continue
        if repo.get("private") or repo.get("archived") or repo.get("is_template"):
            continue
        if repo.get("fork") and rlow not in include_forks:
            continue
        if int(repo.get("size_kb", 0) or 0) == 0:
            trees[rname] = []
            continue

        # Ensure languages map is populated even if REST-only fallback was used
        if not repo.get("languages"):
            try:
                repo["languages"] = client.fetch_repo_languages(user, rname)
            except Exception:
                repo["languages"] = repo.get("languages") or {}

        ref = repo.get("default_branch") or "HEAD"
        blobs, _truncated = client.fetch_repo_tree(user, rname, ref=ref)
        trees[rname] = blobs
        paths_to_fetch = collect_interesting_file_paths(blobs)
        if paths_to_fetch:
            file_contents[rname] = client.fetch_repo_files(user, rname, paths_to_fetch, ref=ref)

    return {
        "fetched_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "profile_stats": profile_stats,
        "repos": repos,
        "trees": trees,
        "file_contents": file_contents,
    }


def run_pipeline(
    root_dir: Path = ROOT,
    client: GitHubClient | None = None,
    snapshot_override: dict[str, Any] | None = None,
    force: bool = False,
    allow_remote_logos: bool | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Execute full autonomous analysis, rendering, validation, and atomic commit staging."""
    now_dt = now or datetime.now(timezone.utc)
    config_dir = root_dir / "config"
    assets_dir = root_dir / "assets"
    reports_dir = root_dir / "reports"
    data_dir = root_dir / "data"
    readme_path = root_dir / "README.md"
    snapshot_path = data_dir / "snapshot.json"

    profile_cfg = load_profile_config(config_dir / "profile_config.json")
    tech_registry = load_tech_registry(config_dir / "tech_registry.json")
    env_user = os.environ.get("PROFILE_USER", "").strip()
    if env_user:
        if not re.fullmatch(r"[A-Za-z0-9-]+", env_user):
            raise ValueError(f"Invalid PROFILE_USER: {env_user!r}")
        profile_cfg["username"] = env_user
    user = profile_cfg["username"]
    sel_cfg = profile_cfg.get("selection", {})
    tech_cfg = profile_cfg.get("tech_detection", {})
    analytics_cfg = profile_cfg.get("analytics", {})

    if snapshot_override is not None:
        raw_snapshot = snapshot_override
    else:
        api_client = client or GitHubClient()
        if not api_client.token:
            raise SystemExit("GITHUB_TOKEN is required for live GitHub GraphQL/REST collection.")
        raw_snapshot = collect_live_snapshot(api_client, profile_cfg, now=now_dt)

    repos = raw_snapshot["repos"]
    trees = raw_snapshot["trees"]
    file_contents = raw_snapshot["file_contents"]
    profile_stats = raw_snapshot["profile_stats"]

    # 1. Technology detection across eligible repositories & monorepos
    detector = TechDetector(tech_registry, tech_cfg)
    tech_result = detector.detect_all(repos, trees, file_contents, owner=user, selection_cfg=sel_cfg)

    # 2. Autonomous multi-signal repository ranking
    ranking_report = evaluate_repositories(
        repos=repos,
        trees=trees,
        file_contents=file_contents,
        repo_tech_map=tech_result["by_repo"],
        owner=user,
        selection_cfg=sel_cfg,
        now=now_dt,
    )
    selected_projects = ranking_report["selected"]

    # 3. Public-only vs account-wide GitHub analytics aggregation
    exclude_set = {x.lower() for x in sel_cfg.get("exclude_repos", [])}
    public_owned = [
        r for r in repos
        if not r.get("private") and r["name"].lower() not in exclude_set
    ]
    public_nonfork_nonarchived = [
        r for r in public_owned
        if not r.get("fork")
        and not r.get("archived")
        and not r.get("is_template")
        and r["name"].lower() != user.lower()
    ]

    lang_totals: Counter[str] = Counter()
    for r in public_nonfork_nonarchived:
        lang_totals.update(r.get("languages") or {})
    max_langs = int(analytics_cfg.get("max_languages", 8))
    ranked_langs = lang_totals.most_common()
    top_langs = ranked_langs[: max_langs - 1]
    if len(ranked_langs) >= max_langs:
        other_sum = sum(v for _, v in ranked_langs[max_langs - 1 :])
        if other_sum > 0:
            top_langs.append(("Other", other_sum))

    analytics_summary = {
        **profile_stats,
        "public_stars_total": sum(int(r.get("stars", 0)) for r in public_owned),
        "public_forks_total": sum(int(r.get("forks", 0)) for r in public_owned),
        "active_repos_count": len(public_nonfork_nonarchived),
        "language_totals": dict(ranked_langs),
    }

    semantic_payload = {
        "renderer_version": RENDERER_VERSION,
        "profile_cfg": profile_cfg,
        "analytics": {
            "public_repos": analytics_summary.get("public_repos"),
            "followers": analytics_summary.get("followers"),
            "public_stars_total": analytics_summary.get("public_stars_total"),
            "public_forks_total": analytics_summary.get("public_forks_total"),
            "contributions_12m_total": analytics_summary.get("contributions_12m_total"),
            "authored_prs_total": analytics_summary.get("authored_prs_total"),
            "authored_issues_total": analytics_summary.get("authored_issues_total"),
            "calendar_days": analytics_summary.get("calendar_days"),
            "top_langs": top_langs,
        },
        "selected_projects": [
            {
                "name": p["name"],
                "final_score": p["final_score"],
                "domain_label": p["domain_label"],
                "summary": p["summary"],
                "top_stack": p["top_stack"],
                "highlights": p["highlights"],
            }
            for p in selected_projects
        ],
        "tech_categories": [
            {
                "category": c["category"],
                "items": [(it["id"], it["repo_count"], it["scopes"]) for it in c["items"]],
            }
            for c in tech_result["categories"]
        ],
    }
    semantic_hash = _compute_semantic_hash(semantic_payload)
    prev_snapshot = _load_previous_snapshot(snapshot_path)

    if (
        not force
        and prev_snapshot
        and prev_snapshot.get("semantic_hash") == semantic_hash
        and _all_expected_outputs_valid(root_dir, len(selected_projects))
    ):
        return {
            "changed": False,
            "semantic_hash": semantic_hash,
            "selected_count": len(selected_projects),
            "tech_count": len(tech_result["technologies"]),
        }

    stamp = now_dt.strftime("%Y-%m-%d UTC")
    remote_logos = (
        bool(tech_cfg.get("cache_remote_logos", True))
        if allow_remote_logos is None
        else allow_remote_logos
    )
    logo_mgr = LogoManager(
        cache_dir=assets_dir / "logos",
        allow_remote=remote_logos,
        timeout=int(tech_cfg.get("logo_fetch_timeout_seconds", 8)),
    )

    # 4. Render all visual SVG assets in memory
    staged_svgs: dict[str, str] = {
        "hero.svg": header(profile_cfg),
        "metrics.svg": stats(analytics_summary, stamp),
        "activity.svg": calendar(analytics_summary["calendar_days"], stamp),
        "languages.svg": languages(
            top_langs,
            stamp,
            "Share of language bytes in owned public, non-fork, non-archived repos (profile repo excluded).",
        ),
    }
    tools_svg, icon_sources = tools(tech_result["categories"], logo_mgr, stamp)
    staged_svgs["tools.svg"] = tools_svg

    for idx, proj in enumerate(selected_projects, start=1):
        staged_svgs[f"project-{idx}.svg"] = project_card(idx, proj)

    # 5. Validate all rendered SVGs before touching disk
    for filename, svg_content in staged_svgs.items():
        if not validate_svg_text(svg_content):
            raise ValueError(f"Generated SVG failed validation: {filename}")

    # 6. Render README.md and reports, verifying all relative asset references exist
    if not readme_path.exists():
        raise FileNotFoundError(f"Missing README.md at {readme_path}")
    existing_readme = readme_path.read_text(encoding="utf-8")
    new_readme = update_readme_text(existing_readme, selected_projects, tech_result["categories"])

    referenced_assets = re.findall(r'src="\./assets/([^"]+)"', new_readme)
    for asset_name in referenced_assets:
        if asset_name not in staged_svgs and not (assets_dir / asset_name).exists():
            raise ValueError(f"README references missing asset: ./assets/{asset_name}")

    gen_ts = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    selection_md = build_project_selection_markdown(ranking_report)
    selection_json = json.dumps(ranking_report, indent=2) + "\n"
    tech_md = build_tech_evidence_markdown(tech_result, icon_sources, gen_ts)
    tech_json = build_tech_evidence_json(tech_result, icon_sources, gen_ts)
    snapshot_json = (
        json.dumps(
            {
                "semantic_hash": semantic_hash,
                "updated_at": gen_ts,
                "renderer_version": RENDERER_VERSION,
                "analytics": analytics_summary,
                "selected_projects": [p["name"] for p in selected_projects],
                "detected_tech_count": len(tech_result["technologies"]),
            },
            indent=2,
        )
        + "\n"
    )

    # 7. Atomically commit staged files to disk
    assets_dir.mkdir(parents=True, exist_ok=True)
    for filename, svg_content in staged_svgs.items():
        _atomic_write_text(assets_dir / filename, svg_content)

    # Remove stale numbered project SVGs beyond selected count and old starter hardcoded cards
    for existing_card in assets_dir.glob("project-*.svg"):
        if existing_card.name not in staged_svgs:
            existing_card.unlink()

    _atomic_write_text(readme_path, new_readme)
    _atomic_write_text(reports_dir / "project-selection.md", selection_md)
    _atomic_write_text(reports_dir / "project-selection.json", selection_json)
    _atomic_write_text(reports_dir / "tech-evidence.md", tech_md)
    _atomic_write_text(reports_dir / "tech-evidence.json", tech_json)
    _atomic_write_text(snapshot_path, snapshot_json)

    return {
        "changed": True,
        "semantic_hash": semantic_hash,
        "selected_count": len(selected_projects),
        "tech_count": len(tech_result["technologies"]),
        "selected_projects": [p["name"] for p in selected_projects],
        "icon_sources": icon_sources,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh autonomous GitHub profile assets and README.")
    parser.add_argument("--force", action="store_true", help="Force regeneration even if semantic hash matches.")
    parser.add_argument("--no-remote-logos", action="store_true", help="Disable fetching missing SVG logos online.")
    args = parser.parse_args(argv)

    try:
        result = run_pipeline(
            root_dir=ROOT,
            force=args.force,
            allow_remote_logos=False if args.no_remote_logos else None,
        )
    except Exception as exc:
        print(f"ERROR: Autonomous profile refresh aborted cleanly; previous snapshot preserved. Reason: {exc}", file=sys.stderr)
        return 1

    if result["changed"]:
        print(
            f"Refreshed autonomous profile: {result['selected_count']} projects, "
            f"{result['tech_count']} technologies."
        )
    else:
        print("No semantic profile changes detected; existing assets preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
