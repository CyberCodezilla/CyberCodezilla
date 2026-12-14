"""Tests for nested/monorepo tech detection, deduplication, dependency scope, and new tech discovery."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from config_loader import load_profile_config, load_tech_registry
from tech_detector import TechDetector


def test_nested_monorepo_detection_and_scope_and_dedup():
    reg = load_tech_registry()
    cfg = load_profile_config()
    detector = TechDetector(reg, cfg["tech_detection"])

    repos = [
        {
            "name": "mono-platform",
            "private": False,
            "fork": False,
            "archived": False,
            "is_template": False,
            "primary_language": "TypeScript",
            "languages": {"TypeScript": 45000, "Python": 18000, "Go": 12000, "Rust": 9000},
        }
    ]
    trees = {
        "mono-platform": [
            {"path": "apps/web/package.json", "size": 400},
            {"path": "apps/web/tailwind.config.ts", "size": 200},
            {"path": "apps/web/tsconfig.json", "size": 200},
            {"path": "apps/api/pyproject.toml", "size": 500},
            {"path": "services/telemetry/go.mod", "size": 400},
            {"path": "infra/docker-compose.yml", "size": 300},
            {"path": "infra/main.tf", "size": 300},
            {"path": ".github/workflows/ci.yml", "size": 400},
            {"path": "apps/cad/requirements.txt", "size": 200},
            # Generic app.json without expo must NOT trigger Expo false positive
            {"path": "apps/web/app.json", "size": 100},
            # Vendored terraform provider dir must be ignored
            {"path": ".terraform/providers/fake/package.json", "size": 100},
        ]
    }
    files = {
        "mono-platform": {
            "apps/web/package.json": json.dumps(
                {
                    "dependencies": {"react": "^19.0.0", "next": "^15.0.0", "tailwindcss": "^4.0.0"},
                    "devDependencies": {"vitest": "^2.0.0", "eslint": "^9.0.0", "@tailwindcss/vite": "^4.0.0"},
                }
            ),
            "apps/web/app.json": json.dumps({"name": "web-only", "port": 3000}),
            "apps/api/pyproject.toml": (
                '[project]\nname="api"\ndependencies=["fastapi>=0.115","asyncpg>=0.30"]\n'
                '[project.optional-dependencies]\ndev=["pytest>=8.0","ruff>=0.7"]\n'
            ),
            "services/telemetry/go.mod": (
                "module example.com/tel\n\ngo 1.25\n\nrequire (\n"
                "\tgo.opentelemetry.io/otel v1.44.0\n"
                "\tgithub.com/ClickHouse/clickhouse-go/v2 v2.47.0\n"
                "\tgithub.com/redis/go-redis v9.0.0 // indirect\n"
                ")\n"
            ),
            "infra/docker-compose.yml": "services:\n  db:\n    image: postgres:16\n  cache:\n    image: nginx:alpine\n",
            ".github/workflows/ci.yml": "jobs:\n  test:\n    steps:\n      - uses: docker/build-push-action@v6\n      - run: pytest\n",
            "apps/cad/requirements.txt": "-r base.txt\nbuild123d>=0.8.0\nezdxf\n",
        }
    }

    res = detector.detect_all(repos, trees, files, owner="CyberCodezilla")
    by_id = {t["id"]: t for t in res["technologies"]}

    # Verify nested detection
    assert "nextjs" in by_id
    assert "fastapi" in by_id
    assert "opentelemetry" in by_id
    assert "clickhouse" in by_id
    assert "build123d" in by_id
    assert "ezdxf" in by_id
    assert "terraform" in by_id
    assert "github-actions" in by_id
    assert "docker" in by_id
    assert "nginx" in by_id

    # Auto-discovered Linguist language (Rust)
    assert "rust" in by_id
    assert by_id["rust"]["category"] == "Programming Languages"

    # Deduplication: Tailwind CSS matched via tailwindcss + @tailwindcss/vite + tailwind.config.ts -> single entry!
    tailwind_entries = [t for t in res["technologies"] if t["id"] == "tailwindcss"]
    assert len(tailwind_entries) == 1
    assert len(tailwind_entries[0]["evidence"]) >= 3

    # Scope distinction: runtime vs dev
    assert by_id["fastapi"]["scopes"] == ["runtime"]
    assert by_id["vitest"]["scopes"] == ["dev"]
    assert by_id["pytest"]["scopes"] == ["dev"]

    # Zero false positives
    assert "expo" not in by_id  # generic app.json without expo key
    assert "redis" not in by_id  # indirect dependency in go.mod ignored!

    # Evidence cites exact repo & file
    assert any(e["repo"] == "mono-platform" and e["file"] == "apps/cad/requirements.txt" for e in by_id["build123d"]["evidence"])
    assert any(e["repo"] == "mono-platform" and e["file"] == "infra/docker-compose.yml" for e in by_id["postgresql"]["evidence"])


def test_new_unregistered_linguist_language_discovered_automatically():
    reg = load_tech_registry()
    cfg = load_profile_config()
    detector = TechDetector(reg, cfg["tech_detection"])
    repos = [
        {
            "name": "zig-kernel",
            "private": False,
            "fork": False,
            "archived": False,
            "is_template": False,
            "primary_language": "Zig",
            "languages": {"Zig": 18500},
        }
    ]
    res = detector.detect_all(repos, {"zig-kernel": [{"path": "src/main.zig", "size": 18500}]}, {}, owner="CyberCodezilla")
    ids = {t["id"] for t in res["technologies"]}
    assert "zig" in ids
    zig = next(t for t in res["technologies"] if t["id"] == "zig")
    assert zig["category"] == "Programming Languages"
    assert zig["name"] == "Zig"
