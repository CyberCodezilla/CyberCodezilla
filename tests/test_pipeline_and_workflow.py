"""Tests for SVG rendering, analytics accuracy, README generation, workflow YAML, and pipeline safety."""
from __future__ import annotations

import json
import shutil
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from logo_manager import LogoManager, validate_svg_text
from render import compute_streaks, header, stats, tools
from seed import days as seed_days
from update import run_pipeline


def _build_fixture_snapshot():
    return {
        "fetched_at": "2026-12-14T12:00:00Z",
        "profile_stats": {
            "login": "CyberCodezilla",
            "name": "SAHIL SURESH RANE",
            "public_repos": 12,
            "followers": 9,
            "following": 2,
            "calendar_days": seed_days,
            "contributions_12m_total": 1655,
            "restricted_contributions_12m": 0,
            "authored_prs_total": 14,
            "authored_issues_total": 6,
        },
        "repos": [
            {
                "name": "CyberCodezilla",
                "html_url": "https://github.com/CyberCodezilla/CyberCodezilla",
                "private": False,
                "fork": False,
                "archived": False,
                "is_template": False,
                "size_kb": 100,
                "stars": 0,
                "forks": 0,
                "languages": {},
            },
            {
                "name": "CAD-Recon",
                "html_url": "https://github.com/CyberCodezilla/CAD-Recon",
                "description": "Orthographic 2D-to-3D B-Rep CAD reconstruction engine.",
                "private": False,
                "fork": False,
                "archived": False,
                "is_template": False,
                "size_kb": 1200,
                "stars": 4,
                "forks": 1,
                "releases_count": 1,
                "issues_total": 2,
                "pull_requests_total": 3,
                "created_at": "2026-06-01T00:00:00Z",
                "pushed_at": "2026-12-10T00:00:00Z",
                "primary_language": "Python",
                "languages": {"Python": 55000},
                "topics": ["cad", "3d"],
                "license": "MIT",
                "commit_total": 24,
                "recent_commits": [{"date": "2026-12-10T00:00:00Z", "message": "feat: B-Rep solver"}],
            },
            {
                "name": "Obs-Control",
                "html_url": "https://github.com/CyberCodezilla/Obs-Control",
                "description": "OpenTelemetry and ClickHouse observability platform.",
                "private": False,
                "fork": False,
                "archived": False,
                "is_template": False,
                "size_kb": 2400,
                "stars": 3,
                "forks": 0,
                "releases_count": 0,
                "issues_total": 1,
                "pull_requests_total": 2,
                "created_at": "2026-07-01T00:00:00Z",
                "pushed_at": "2026-12-01T00:00:00Z",
                "primary_language": "Go",
                "languages": {"Go": 42000, "TypeScript": 15000},
                "topics": ["observability", "opentelemetry"],
                "license": "Apache-2.0",
                "commit_total": 19,
                "recent_commits": [{"date": "2026-12-01T00:00:00Z", "message": "feat: add prom exporter"}],
            },
        ],
        "trees": {
            "CAD-Recon": [
                {"path": "README.md", "size": 2400},
                {"path": "requirements.txt", "size": 250},
                {"path": ".github/workflows/ci.yml", "size": 400},
                {"path": "src/recon/solver.py", "size": 4500},
                {"path": "src/export/step.py", "size": 3100},
                {"path": "src/ui/viewer.py", "size": 2900},
                {"path": "tests/test_solver.py", "size": 1400},
                {"path": "tests/test_step.py", "size": 1200},
            ],
            "Obs-Control": [
                {"path": "README.md", "size": 2200},
                {"path": "control-plane/go.mod", "size": 350},
                {"path": "control-plane/Dockerfile", "size": 400},
                {"path": "control-plane/cmd/main.go", "size": 3200},
                {"path": "control-plane/internal/api.go", "size": 3400},
                {"path": "control-plane/internal/api_test.go", "size": 1900},
                {"path": ".github/workflows/ci.yml", "size": 450},
            ],
        },
        "file_contents": {
            "CAD-Recon": {
                "README.md": "# CAD Recon\n\n## Architecture\n\nReconstructs 3D CAD solids.\n```python\nrun()\n```",
                "requirements.txt": "build123d>=0.8.0\nezdxf\npytest\n",
                ".github/workflows/ci.yml": "runs-on: ubuntu-latest\nsteps:\n  - run: pytest\n",
            },
            "Obs-Control": {
                "README.md": "# Obs Control\n\n## Stack\n\nTelemetry pipeline.",
                "control-plane/go.mod": "module example.com/obs\n\ngo 1.25\n\nrequire (\n\tgo.opentelemetry.io/otel v1.44.0\n\tgithub.com/ClickHouse/clickhouse-go/v2 v2.47.0\n)\n",
                ".github/workflows/ci.yml": "runs-on: ubuntu-latest\nsteps:\n  - uses: docker/build-push-action@v6\n",
            },
        },
    }


def _prepare_temp_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    shutil.copytree(ROOT / "config", ws / "config")
    shutil.copy(ROOT / "README.md", ws / "README.md")
    (ws / "assets" / "logos").mkdir(parents=True)
    return ws


def test_end_to_end_pipeline_idempotency_and_failure_preservation(tmp_path):
    ws = _prepare_temp_workspace(tmp_path)
    snap = _build_fixture_snapshot()
    now = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)

    res1 = run_pipeline(root_dir=ws, snapshot_override=snap, allow_remote_logos=False, now=now)
    assert res1["changed"] is True
    assert res1["selected_count"] == 2
    assert (ws / "assets" / "project-1.svg").exists()
    assert (ws / "assets" / "project-2.svg").exists()
    assert not (ws / "assets" / "project-3.svg").exists()
    assert (ws / "reports" / "project-selection.md").exists()
    assert (ws / "reports" / "tech-evidence.md").exists()

    # Validate every generated SVG and README asset link
    readme_txt = (ws / "README.md").read_text(encoding="utf-8")
    for svg_path in (ws / "assets").glob("*.svg"):
        txt = svg_path.read_text(encoding="utf-8")
        assert validate_svg_text(txt), f"Invalid SVG: {svg_path.name}"
        ET.fromstring(txt)
    assert "./assets/project-1.svg" in readme_txt
    assert "./assets/project-2.svg" in readme_txt
    assert "./assets/tools.svg" in readme_txt

    # Snapshot bytes before 2nd run
    metrics_before = (ws / "assets" / "metrics.svg").read_bytes()
    readme_before = (ws / "README.md").read_bytes()

    # Repeated run without data changes must NOT modify files
    res2 = run_pipeline(root_dir=ws, snapshot_override=snap, allow_remote_logos=False, now=now)
    assert res2["changed"] is False
    assert (ws / "assets" / "metrics.svg").read_bytes() == metrics_before
    assert (ws / "README.md").read_bytes() == readme_before

    # Simulated failure (missing token / API crash) must preserve previous snapshot completely
    class _FailingClient:
        token = "dummy"
        def fetch_user_profile_and_contributions(self, *a, **k):
            raise RuntimeError("Simulated API outage")

    try:
        run_pipeline(root_dir=ws, client=_FailingClient(), allow_remote_logos=False, now=now)
        assert False, "Expected pipeline to raise on API failure"
    except RuntimeError:
        pass

    assert (ws / "assets" / "metrics.svg").read_bytes() == metrics_before
    assert (ws / "README.md").read_bytes() == readme_before


def test_unavailable_metrics_render_na_instead_of_zero():
    svg_txt = stats(
        {
            "public_repos": 5,
            "followers": None,
            "public_stars_total": 2,
            "public_forks_total": 1,
            "contributions_12m_total": None,
            "authored_prs_total": None,
            "authored_issues_total": None,
            "calendar_days": [],
        },
        "2026-12-14 UTC",
    )
    assert validate_svg_text(svg_txt)
    assert "N/A" in svg_txt


def test_compute_streaks_handles_active_and_zero_today():
    days = [("2026-12-11", 3), ("2026-12-12", 2), ("2026-12-13", 1), ("2026-12-14", 0)]
    best, cur = compute_streaks(days)
    assert best == 3
    assert cur == 3  # yesterday active, today still 0


def test_github_actions_workflow_yaml_validity():
    wf_path = ROOT / ".github" / "workflows" / "profile-refresh.yml"
    parsed = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    # PyYAML parses `on:` as boolean True unless quoted
    on_block = parsed.get("on") or parsed.get(True)
    assert "workflow_dispatch" in on_block
    assert on_block["schedule"] == [{"cron": "23 */6 * * *"}]
    assert parsed["permissions"]["contents"] == "write"
    job = parsed["jobs"]["refresh"]
    assert "github-actions[bot]" in job["if"]
    for step in job["steps"]:
        uses = step.get("uses")
        if uses:
            assert "@" in uses
            ref = uses.split("@", 1)[1]
            assert len(ref) == 40, f"Action should be pinned to full 40-char SHA: {uses}"


def test_theme_compatibility_and_no_forced_readme_inline_colors():
    readme_txt = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "style=" not in readme_txt.lower()
    hero_txt = header()
    assert validate_svg_text(hero_txt)
    assert "#0d1625" in hero_txt or "#101a2c" in hero_txt
