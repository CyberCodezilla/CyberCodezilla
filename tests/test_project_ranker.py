"""Tests for autonomous project discovery, anti-inflation, filtering, and deterministic ranking."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from config_loader import load_profile_config
from project_ranker import evaluate_repositories

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def _repo(name: str, **overrides):
    base = {
        "name": name,
        "html_url": f"https://github.com/CyberCodezilla/{name}",
        "homepage": None,
        "description": f"{name} engineering project",
        "private": False,
        "fork": False,
        "archived": False,
        "is_template": False,
        "size_kb": 400,
        "stars": 0,
        "forks": 0,
        "issues_total": 1,
        "pull_requests_total": 1,
        "releases_count": 0,
        "created_at": "2026-08-01T00:00:00Z",
        "updated_at": "2026-12-01T00:00:00Z",
        "pushed_at": "2026-12-01T00:00:00Z",
        "primary_language": "Python",
        "languages": {"Python": 25000},
        "topics": ["python", "architecture"],
        "license": "MIT",
        "commit_total": 15,
        "recent_commits": [
            {"date": f"2026-11-{10 + i:02d}T10:00:00Z", "message": f"feat: implement module {i}"}
            for i in range(8)
        ],
    }
    base.update(overrides)
    return base


def _strong_tree(prefix: str = "src"):
    blobs = [
        {"path": "README.md", "size": 3200},
        {"path": "requirements.txt", "size": 300},
        {"path": ".github/workflows/ci.yml", "size": 700},
        {"path": "Dockerfile", "size": 450},
        {"path": ".gitignore", "size": 120},
        {"path": "pytest.ini", "size": 80},
    ]
    for i in range(8):
        blobs.append({"path": f"{prefix}/module_{i}/engine.py", "size": 2400 + i * 200})
    for i in range(5):
        blobs.append({"path": f"tests/test_module_{i}.py", "size": 1500})
    return blobs


def test_exclusions_and_missing_readme_and_empty_repos():
    cfg = load_profile_config()["selection"]
    repos = [
        _repo("CyberCodezilla"),  # profile repo
        _repo("archived-proj", archived=True),
        _repo("template-proj", is_template=True),
        _repo("private-proj", private=True),
        _repo("forked-proj", fork=True),
        _repo("empty-proj", size_kb=0),
        _repo("missing-readme-proj", description="Valid project lacking a README file"),
    ]
    trees = {
        "CyberCodezilla": _strong_tree(),
        "archived-proj": _strong_tree(),
        "template-proj": _strong_tree(),
        "private-proj": _strong_tree(),
        "forked-proj": _strong_tree(),
        "empty-proj": [],
        "missing-readme-proj": [b for b in _strong_tree() if b["path"] != "README.md"],
    }
    files = {"missing-readme-proj": {".github/workflows/ci.yml": "name: ci\non: push"}}
    tech_map = {r["name"]: [{"id": "python", "name": "Python", "category": "Programming Languages"}] for r in repos}

    report = evaluate_repositories(repos, trees, files, tech_map, "CyberCodezilla", cfg, now=NOW)
    excluded_reasons = {e["name"]: e["reason"] for e in report["excluded"]}
    assert excluded_reasons["CyberCodezilla"] == "profile_repository"
    assert excluded_reasons["archived-proj"] == "archived_repository"
    assert excluded_reasons["template-proj"] == "template_repository"
    assert excluded_reasons["private-proj"] == "private_repository"
    assert excluded_reasons["forked-proj"] == "ordinary_fork"
    assert excluded_reasons["empty-proj"] == "empty_repository"
    assert [p["name"] for p in report["selected"]] == ["missing-readme-proj"]
    assert report["selected"][0]["summary"] == "Valid project lacking a README file"


def test_low_quality_tutorial_and_vendor_bloat_do_not_beat_real_projects():
    cfg = load_profile_config()["selection"]
    strong = _repo("real-cad-engine", stars=1, releases_count=1)
    # High raw size due to vendored node_modules + duplicate files + tutorial readme
    bloated_tutorial = _repo(
        "freecodecamp-tutorial-dump",
        size_kb=90000,
        stars=5,
        commit_total=1,
        recent_commits=[{"date": "2026-12-10T00:00:00Z", "message": "initial commit"}],
    )
    bloat_tree = [
        {"path": "README.md", "size": 400},
        {"path": "main.py", "size": 900},
        {"path": "package-lock.json", "size": 500000},
    ]
    # Add 50 vendored files & 20 duplicated identical files
    bloat_tree.extend({"path": f"node_modules/pkg_{i}/index.js", "size": 4000} for i in range(50))
    bloat_tree.extend({"path": f"copies/copy_{i}/util.py", "size": 1200} for i in range(20))

    tiny_low_quality = _repo("tiny-one-liner", size_kb=5, commit_total=1)
    tiny_tree = [{"path": "hello.py", "size": 120}]

    repos = [bloated_tutorial, strong, tiny_low_quality]
    trees = {
        "real-cad-engine": _strong_tree(),
        "freecodecamp-tutorial-dump": bloat_tree,
        "tiny-one-liner": tiny_tree,
    }
    files = {
        "real-cad-engine": {
            "README.md": "# Real CAD Engine\n\n## Architecture\n\nModular B-Rep reconstruction.\n```python\nbuild()\n```",
            ".github/workflows/ci.yml": "runs-on: ubuntu-latest\nsteps:\n - run: pytest",
        },
        "freecodecamp-tutorial-dump": {
            "README.md": "# FreeCodeCamp Data Analysis with Python Assignment",
        },
    }
    tech_map = {
        "real-cad-engine": [
            {"id": "python", "name": "Python", "category": "Programming Languages"},
            {"id": "pytest", "name": "Pytest", "category": "Testing & Quality"},
            {"id": "docker", "name": "Docker", "category": "DevOps & Infrastructure"},
        ],
        "freecodecamp-tutorial-dump": [{"id": "python", "name": "Python", "category": "Programming Languages"}],
    }

    report = evaluate_repositories(repos, trees, files, tech_map, "CyberCodezilla", cfg, now=NOW)
    selected_names = [r["name"] for r in report["selected"]]
    assert selected_names[0] == "real-cad-engine"
    assert "tiny-one-liner" not in selected_names
    scores = {r["name"]: r["final_score"] for r in report["all_evaluated"]}
    assert scores["real-cad-engine"] > scores["freecodecamp-tutorial-dump"]


def test_new_high_quality_repo_replaces_lower_ranked_featured_project():
    cfg = load_profile_config()["selection"]
    existing_6 = [_repo(f"proj-{i}", pushed_at=f"2026-0{min(i,9)}-15T00:00:00Z") for i in range(1, 7)]
    trees = {r["name"]: _strong_tree() for r in existing_6}
    # Give proj-6 weaker tests/CI than proj-1..5 so it qualifies cleanly as 6th
    trees["proj-6"] = [
        {"path": "README.md", "size": 1200},
        {"path": "requirements.txt", "size": 120},
        {"path": ".gitignore", "size": 80},
        {"path": "src/a.py", "size": 1800},
        {"path": "src/b.py", "size": 1800},
        {"path": "src/c.py", "size": 1800},
        {"path": "src/d.py", "size": 1800},
        {"path": "src/e.py", "size": 1800},
        {"path": "tests/test_basic.py", "size": 900},
    ]
    files = {r["name"]: {"README.md": f"# {r['name']}\n\n## Overview\n\nProject details."} for r in existing_6}
    tech_map = {r["name"]: [{"id": "python", "name": "Python", "category": "Programming Languages"}] for r in existing_6}

    first_report = evaluate_repositories(existing_6, trees, files, tech_map, "CyberCodezilla", cfg, now=NOW)
    assert len(first_report["selected"]) == 6
    assert "proj-6" in [r["name"] for r in first_report["selected"]]

    # Introduce a brand-new high-quality repo
    new_flagship = _repo("brand-new-flagship", stars=3, releases_count=2, pushed_at="2026-12-14T10:00:00Z")
    trees["brand-new-flagship"] = _strong_tree(prefix="services") + [
        {"path": "infra/main.tf", "size": 1800},
        {"path": ".github/workflows/security-scan.yml", "size": 900},
    ]
    files["brand-new-flagship"] = {
        "README.md": "# Flagship\n\n## Architecture\n\nDistributed control plane.\n```bash\ndocker compose up\n```",
        ".github/workflows/security-scan.yml": "uses: aquasecurity/trivy-action@0.20.0",
    }
    tech_map["brand-new-flagship"] = [
        {"id": "go", "name": "Go", "category": "Programming Languages"},
        {"id": "terraform", "name": "Terraform", "category": "DevOps & Infrastructure"},
        {"id": "docker", "name": "Docker", "category": "DevOps & Infrastructure"},
    ]

    second_report = evaluate_repositories(
        [*existing_6, new_flagship], trees, files, tech_map, "CyberCodezilla", cfg, now=NOW
    )
    selected2 = [r["name"] for r in second_report["selected"]]
    assert len(selected2) == 6
    assert "brand-new-flagship" in selected2
    assert "proj-6" not in selected2
    # Deterministic re-run produces identical ranking
    third_report = evaluate_repositories(
        list(reversed([*existing_6, new_flagship])), trees, files, tech_map, "CyberCodezilla", cfg, now=NOW
    )
    assert [r["name"] for r in third_report["selected"]] == selected2


def test_exclude_from_featured_promotes_next_qualifying_repo():
    cfg = dict(load_profile_config()["selection"])
    repos = [_repo(f"proj-{i}", stars=10 - i) for i in range(1, 8)]
    trees = {r["name"]: _strong_tree() for r in repos}
    files = {r["name"]: {"README.md": f"# {r['name']}\n\n## Overview\n\nModular engineering repo."} for r in repos}
    tech_map = {r["name"]: [{"id": "python", "name": "Python", "category": "Programming Languages"}] for r in repos}

    cfg["exclude_from_featured"] = ["proj-2"]
    report = evaluate_repositories(repos, trees, files, tech_map, "CyberCodezilla", cfg, now=NOW)
    selected_names = [r["name"] for r in report["selected"]]
    assert len(selected_names) == 6
    assert "proj-2" not in selected_names
    assert "proj-7" in selected_names
    proj2_entry = next(r for r in report["qualifying"] if r["name"] == "proj-2")
    assert proj2_entry["featured_excluded"] is True
    assert "excluded_from_featured_by_config" in proj2_entry["penalty_notes"]
