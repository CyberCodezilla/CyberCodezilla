"""Autonomous multi-signal repository ranking and selection engine."""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any

IGNORED_DIR_SEGMENTS = frozenset(
    {
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".terraform",
        "dist",
        "build",
        "out",
        ".next",
        ".nuxt",
        ".expo",
        "target",
        "bin",
        "obj",
        "coverage",
        "vendor",
        "pods",
        ".git",
        ".idea",
    }
)

LOCKFILE_NAMES = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "pipfile.lock",
        "cargo.lock",
        "go.sum",
        "composer.lock",
        "gemfile.lock",
        ".terraform.lock.hcl",
        "uv.lock",
    }
)

GENERATED_OR_BINARY_EXTS = frozenset(
    {
        ".map",
        ".tsbuildinfo",
        ".tfstate",
        ".backup",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".tiff",
        ".mp4",
        ".mov",
        ".avi",
        ".wav",
        ".mp3",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".whl",
        ".onnx",
        ".pt",
        ".pth",
        ".safetensors",
        ".bin",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".pyc",
        ".pyo",
        ".class",
        ".jar",
    }
)

SOURCE_CODE_EXTS = frozenset(
    {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".go",
        ".rs",
        ".java",
        ".c",
        ".cpp",
        ".cc",
        ".cxx",
        ".h",
        ".hpp",
        ".php",
        ".cs",
        ".rb",
        ".swift",
        ".kt",
        ".kts",
        ".dart",
        ".sql",
        ".sh",
        ".bash",
        ".ps1",
        ".html",
        ".css",
        ".scss",
        ".sass",
        ".vue",
        ".svelte",
        ".tf",
        ".sol",
        ".r",
        ".jl",
    }
)

ARCH_DIRS = frozenset(
    {
        "src",
        "app",
        "apps",
        "packages",
        "backend",
        "frontend",
        "api",
        "services",
        "components",
        "hooks",
        "models",
        "routes",
        "controllers",
        "internal",
        "cmd",
        "control-plane",
        "connector",
        "agent",
        "ml",
        "cli",
        "extension",
        "lib",
        "utils",
        "core",
        "engine",
        "lambda",
        "workers",
    }
)

MANIFEST_NAMES = frozenset(
    {
        "package.json",
        "pyproject.toml",
        "go.mod",
        "cargo.toml",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "composer.json",
        "gemfile",
        "pubspec.yaml",
        "package.swift",
    }
)

QUALITY_CONFIG_NAMES = frozenset(
    {
        "tsconfig.json",
        ".eslintrc",
        ".eslintrc.js",
        ".eslintrc.json",
        ".eslintrc.cjs",
        "eslint.config.js",
        "eslint.config.mjs",
        "ruff.toml",
        ".ruff.toml",
        ".flake8",
        "mypy.ini",
        ".mypy.ini",
        ".prettierrc",
        ".prettierrc.json",
        "prettier.config.js",
        "pytest.ini",
        "conftest.py",
        ".golangci.yml",
        ".golangci.yaml",
    }
)

DEPLOY_CONFIG_NAMES = frozenset(
    {
        "vercel.json",
        "netlify.toml",
        "fly.toml",
        "render.yaml",
        "railway.json",
        "procfile",
        "serverless.yml",
        "serverless.yaml",
        "template.yaml",
        "eas.json",
    }
)

SECURITY_KEYWORDS = (
    "codeql",
    "trivy",
    "gitleaks",
    "bandit",
    "snyk",
    "semgrep",
    "pip-audit",
    "npm audit",
    "govulncheck",
    "security",
)

TUTORIAL_KEYWORDS = (
    "leetcode",
    "hackerrank",
    "codeforces",
    "freecodecamp",
    "data analysis with python",
    "boilerplate",
    "practical experiment",
    "college practical",
    "hello world",
    "assignment",
    "submissions",
)

TRIVIAL_COMMIT_PATTERNS = re.compile(
    r"^(initial commit|update readme(\.md)?|wip|fix|test|update|commit|auto|chore:\s*refresh|upload.*|\.+)$",
    re.IGNORECASE,
)


def _is_ignored_path(path: str) -> bool:
    parts = [p.lower() for p in PurePosixPath(path).parts]
    if any(seg in IGNORED_DIR_SEGMENTS for seg in parts[:-1]):
        return True
    name = parts[-1] if parts else ""
    if name in LOCKFILE_NAMES:
        return True
    if name.endswith(".min.js") or name.endswith(".min.css") or ".tfstate" in name:
        return True
    ext = PurePosixPath(name).suffix.lower()
    return ext in GENERATED_OR_BINARY_EXTS


def _is_test_path(path: str) -> bool:
    low = path.lower()
    p = PurePosixPath(low)
    parts = set(p.parts[:-1])
    name = p.name
    if parts & {"test", "tests", "__tests__", "spec", "e2e"}:
        if p.suffix in SOURCE_CODE_EXTS or name.endswith((".test.ts", ".test.tsx", ".test.js", ".spec.ts")):
            return True
    return bool(
        name.startswith(("test_", "test-"))
        or name.endswith(("_test.py", "_test.go", ".test.ts", ".test.tsx", ".test.js", ".test.jsx", ".spec.ts", ".spec.js"))
    )


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def collect_interesting_file_paths(blobs: list[dict[str, Any]], max_files: int = 35) -> list[str]:
    """Choose manifest, workflow, config, and README paths to fetch for a repository."""
    prioritized: list[tuple[int, str]] = []
    for blob in blobs:
        path = blob["path"]
        size = int(blob.get("size", 0) or 0)
        if size <= 0 or size > 262144 or _is_ignored_path(path):
            continue
        p = PurePosixPath(path)
        name_low = p.name.lower()
        path_low = path.lower()

        if path_low in ("readme.md", "readme"):
            prioritized.append((0, path))
        elif name_low in MANIFEST_NAMES or (name_low.startswith("requirements") and name_low.endswith(".txt")):
            prioritized.append((1, path))
        elif path_low.startswith(".github/workflows/") and name_low.endswith((".yml", ".yaml")):
            prioritized.append((2, path))
        elif name_low.startswith("dockerfile") or "compose" in name_low and name_low.endswith((".yml", ".yaml")):
            prioritized.append((3, path))
        elif name_low in DEPLOY_CONFIG_NAMES or name_low.endswith(".tf") or name_low in ("app.json", "tsconfig.json", "schema.prisma"):
            prioritized.append((4, path))
        elif name_low.startswith(("next.config.", "vite.config.", "vitest.config.", "jest.config.", "playwright.config.", "tailwind.config.", "drizzle.config.")) or name_low in QUALITY_CONFIG_NAMES:
            prioritized.append((5, path))
        elif path_low.startswith(".vscode/") and name_low.endswith(".json"):
            prioritized.append((6, path))
        elif name_low in ("readme.md",) and len(p.parts) == 2:
            prioritized.append((7, path))

    prioritized.sort(key=lambda item: (item[0], len(item[1]), item[1]))
    seen: set[str] = set()
    out: list[str] = []
    for _, path in prioritized:
        if path not in seen:
            seen.add(path)
            out.append(path)
        if len(out) >= max_files:
            break
    return out


_EMOJI_RE = re.compile(r"[\U0001F100-\U0001FAFF\u2600-\u27BF\uFE0F]+")


def _clean_summary_text(text: str) -> str:
    text = re.sub(
        r"(?<=[A-Za-z0-9)])\s*[\U0001F100-\U0001FAFF\u2600-\u27BF\uFE0F]+\s*(?=[A-Z])",
        ". ",
        text,
    )
    text = _EMOJI_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def extract_readme_summary(readme_text: str, repo_desc: str | None) -> str:
    """Build a concise, clean project summary without markdown noise or badge clutter."""
    clean_desc = _clean_summary_text(repo_desc or "").rstrip(":").strip()
    desc_is_strong = (
        len(clean_desc) >= 35
        and not clean_desc.isupper()
        and not (repo_desc or "").strip().endswith(":")
    )
    if desc_is_strong:
        return _truncate_words(clean_desc, 96)

    if readme_text:
        lines = readme_text.splitlines()
        paras: list[str] = []
        buf: list[str] = []
        in_code = False
        for raw in lines:
            line = raw.strip()
            if line.startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue
            if not line:
                if buf:
                    paras.append(" ".join(buf))
                    buf = []
                continue
            if line.startswith(">"):
                quote_body = line.lstrip("> ").strip()
                if quote_body.startswith("[!"):
                    continue
                line = quote_body
            if line.startswith(("#", "<", "![", "[![", "---", "===", "|")):
                continue
            if line.startswith(("- ", "* ")) and not buf:
                continue
            cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", line)
            cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
            cleaned = re.sub(r"[`*_~]", "", cleaned)
            cleaned = _clean_summary_text(cleaned)
            if len(cleaned) >= 18:
                buf.append(cleaned)
        if buf:
            paras.append(" ".join(buf))
        for p in paras:
            if not any(noise in p.lower() for noise in ("badge", "license", "table of contents", "clone the repository")):
                if len(p) >= 28:
                    return _truncate_words(p, 96)

    if clean_desc:
        return _truncate_words(clean_desc, 96)
    return "Public software repository on GitHub."


def _truncate_words(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(".,;:-")
    return (cut or text[: limit - 1]) + "…"


def infer_domain_label(repo: dict[str, Any], repo_techs: list[dict[str, Any]], blobs: list[dict[str, Any]]) -> str:
    """Infer an accurate, restrained engineering category label from verified signals."""
    tech_ids = {t["id"] for t in repo_techs}
    categories = {t["category"] for t in repo_techs}
    text = f"{repo.get('name', '')} {repo.get('description') or ''} {' '.join(repo.get('topics') or [])}".lower()

    if "CAD & Engineering Tools" in categories or any(k in text for k in ("cad", "2d-to-3d", "orthographic", "b-rep", "step")):
        return "CAD & 3D ENGINEERING"
    if "opentelemetry" in tech_ids or "prometheus" in tech_ids or "clickhouse" in tech_ids or "observability" in text:
        return "OBSERVABILITY & SYSTEMS"
    if "react-native" in tech_ids or "expo" in tech_ids or "flutter" in tech_ids:
        return "MOBILE & SYSTEMS APP"
    if "AI, ML & Data Science" in categories and ("Backend & APIs" in categories or "Frontend Development" in categories):
        return "AI & FULL-STACK SYSTEM"
    if "AI, ML & Data Science" in categories:
        return "AI, ML & COMPUTER VISION"
    if "terraform" in tech_ids or ("docker" in tech_ids and "github-actions" in tech_ids and "aws" in tech_ids):
        return "CLOUD & DEVOPS PLATFORM"
    if "nextjs" in tech_ids or ("react" in tech_ids and "Backend & APIs" in categories):
        return "FULL-STACK WEB PLATFORM"
    if "Backend & APIs" in categories:
        return "BACKEND & API SERVICE"
    if "Frontend Development" in categories:
        return "WEB APPLICATION"
    lang = (repo.get("primary_language") or "SOFTWARE").upper()
    return f"{lang} ENGINEERING"


def evaluate_repositories(
    repos: list[dict[str, Any]],
    trees: dict[str, list[dict[str, Any]]],
    file_contents: dict[str, dict[str, str]],
    repo_tech_map: dict[str, list[dict[str, Any]]],
    owner: str,
    selection_cfg: dict[str, Any],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate, score, filter, and rank all discovered repositories deterministically."""
    now_dt = now or datetime.now(timezone.utc)
    max_featured = int(selection_cfg.get("max_featured", 6))
    min_score = float(selection_cfg.get("min_qualification_score", 25.0))
    min_src_files = int(selection_cfg.get("min_source_files", 3))
    min_src_bytes = int(selection_cfg.get("min_source_bytes", 500))
    exclude_set = {x.lower() for x in selection_cfg.get("exclude_repos", [])}
    exclude_featured = {x.lower() for x in selection_cfg.get("exclude_from_featured", [])}
    include_forks = {x.lower() for x in selection_cfg.get("include_forks", [])}
    include_archived = bool(selection_cfg.get("include_archived", False))
    include_templates = bool(selection_cfg.get("include_templates", False))
    include_private = bool(selection_cfg.get("include_private", False))
    half_life = float(selection_cfg.get("recency_half_life_days", 180.0))

    evaluated: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    for repo in repos:
        name = repo["name"]
        name_low = name.lower()

        exclusion_reason: str | None = None
        if name_low == owner.lower():
            exclusion_reason = "profile_repository"
        elif name_low in exclude_set:
            exclusion_reason = "explicitly_excluded"
        elif repo.get("private") and not include_private:
            exclusion_reason = "private_repository"
        elif repo.get("archived") and not include_archived:
            exclusion_reason = "archived_repository"
        elif repo.get("is_template") and not include_templates:
            exclusion_reason = "template_repository"
        elif repo.get("fork") and name_low not in include_forks:
            exclusion_reason = "ordinary_fork"

        blobs = trees.get(name, [])
        if not exclusion_reason and (int(repo.get("size_kb", 0) or 0) == 0 or not blobs):
            exclusion_reason = "empty_repository"

        if exclusion_reason:
            excluded.append(
                {
                    "name": name,
                    "html_url": repo.get("html_url"),
                    "reason": exclusion_reason,
                    "stars": int(repo.get("stars", 0)),
                    "forks": int(repo.get("forks", 0)),
                }
            )
            continue

        files = file_contents.get(name, {})
        report_entry = _score_single_repository(
            repo=repo,
            blobs=blobs,
            files=files,
            repo_techs=repo_tech_map.get(name, []),
            now_dt=now_dt,
            half_life=half_life,
            min_src_files=min_src_files,
            min_src_bytes=min_src_bytes,
            min_score=min_score,
        )
        if not report_entry["qualified"]:
            excluded.append(
                {
                    "name": name,
                    "html_url": repo.get("html_url"),
                    "reason": report_entry["disqualification_reason"],
                    "score": report_entry["final_score"],
                    "stars": report_entry["stars"],
                    "forks": report_entry["forks"],
                }
            )
        evaluated.append(report_entry)

    qualifying = [r for r in evaluated if r["qualified"]]
    qualifying.sort(
        key=lambda r: (
            -round(r["final_score"], 4),
            -r["stars"],
            -r["forks"],
            -(_parse_iso(r.get("pushed_at")).timestamp() if _parse_iso(r.get("pushed_at")) else 0.0),
            r["name"].lower(),
        )
    )
    selected = [r for r in qualifying if r["name"].lower() not in exclude_featured][:max_featured]
    selected_names = {r["name"] for r in selected}
    for r in evaluated:
        r["selected"] = r["name"] in selected_names
        if r["qualified"] and r["name"].lower() in exclude_featured:
            r["featured_excluded"] = True
            r["penalty_notes"].append("excluded_from_featured_by_config")
        else:
            r["featured_excluded"] = False

    evaluated.sort(key=lambda r: (-r["final_score"], r["name"].lower()))

    return {
        "generated_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "disclaimer": (
            "Heuristic scores measure observable repository structure, modularity, testing, CI/CD, "
            "documentation, security hygiene, community signals, and maintenance activity. They are "
            "not a complete assessment of runtime correctness or true engineering quality."
        ),
        "selected": selected,
        "qualifying": qualifying,
        "all_evaluated": evaluated,
        "excluded": excluded,
    }


def _score_single_repository(
    repo: dict[str, Any],
    blobs: list[dict[str, Any]],
    files: dict[str, str],
    repo_techs: list[dict[str, Any]],
    now_dt: datetime,
    half_life: float,
    min_src_files: int,
    min_src_bytes: int,
    min_score: float,
) -> dict[str, Any]:
    filtered_blobs = [b for b in blobs if not _is_ignored_path(b["path"])]

    source_blobs: list[dict[str, Any]] = []
    test_blobs: list[dict[str, Any]] = []
    arch_dirs: set[str] = set()
    manifest_paths: list[str] = []
    workflow_paths: list[str] = []
    container_paths: list[str] = []
    iac_paths: list[str] = []
    deploy_paths: list[str] = []
    quality_paths: list[str] = []
    security_paths: list[str] = []
    readme_text = ""

    for path, content in files.items():
        if path.lower() in ("readme.md", "readme"):
            readme_text = content
            break

    for blob in filtered_blobs:
        path = blob["path"]
        p = PurePosixPath(path)
        low = path.lower()
        name_low = p.name.lower()
        ext = p.suffix.lower()

        for part in p.parts[:-1]:
            if part.lower() in ARCH_DIRS:
                arch_dirs.add(part.lower())

        if _is_test_path(path):
            test_blobs.append(blob)
        elif ext in SOURCE_CODE_EXTS:
            source_blobs.append(blob)

        if name_low in MANIFEST_NAMES or (name_low.startswith("requirements") and name_low.endswith(".txt")):
            manifest_paths.append(path)
        if low.startswith(".github/workflows/") and name_low.endswith((".yml", ".yaml")):
            workflow_paths.append(path)
        if name_low.startswith("dockerfile") or ("compose" in name_low and name_low.endswith((".yml", ".yaml"))):
            container_paths.append(path)
        if name_low.endswith(".tf") or name_low in ("chart.yaml", "kustomization.yaml"):
            iac_paths.append(path)
        if name_low in DEPLOY_CONFIG_NAMES:
            deploy_paths.append(path)
        if name_low in QUALITY_CONFIG_NAMES or name_low.startswith(("vitest.config.", "jest.config.", "playwright.config.")):
            quality_paths.append(path)
        if name_low in (".env.example", ".gitignore", ".dockerignore", "dependabot.yml") or low == ".github/dependabot.yml":
            security_paths.append(path)

    # Anti-inflation: deduplicate identical (basename, size) copies across source files
    sig_counts = Counter((PurePosixPath(b["path"]).name.lower(), b["size"]) for b in source_blobs if b["size"] > 200)
    duplicate_excess = sum(cnt - 1 for cnt in sig_counts.values() if cnt > 2)
    effective_source_files = max(0, len(source_blobs) - duplicate_excess)
    # Cap per-file byte contribution at 40 KB to avoid generated/embedded data skew
    effective_source_bytes = sum(min(int(b["size"]), 40960) for b in source_blobs)

    # 1. Architecture & Modularity (0-20)
    file_pts = min(7.0, 2.3 * math.log1p(effective_source_files))
    dir_pts = min(6.0, len(arch_dirs) * 1.5)
    manifest_dirs = {str(PurePosixPath(m).parent) for m in manifest_paths}
    monorepo_pts = min(4.0, (len(manifest_dirs) - 1) * 2.0) if len(manifest_dirs) > 1 else 0.0
    byte_pts = min(3.0, 0.45 * math.log1p(effective_source_bytes / 1024.0))
    architecture_score = round(file_pts + dir_pts + monorepo_pts + byte_pts, 2)

    # 2. Engineering & Implementation Depth (0-18)
    substantive_langs = {
        k for k, v in (repo.get("languages") or {}).items()
        if v >= 1000 and k not in ("HTML", "CSS", "Makefile", "Batchfile")
    }
    lang_pts = min(4.5, len(substantive_langs) * 1.5)
    tech_cat_pts = min(5.5, len({t["category"] for t in repo_techs}) * 1.1)
    recent_commits = repo.get("recent_commits") or []
    substantive_commits = [
        c for c in recent_commits if c.get("message") and not TRIVIAL_COMMIT_PATTERNS.match(c["message"].strip())
    ]
    commit_total = int(repo.get("commit_total", len(recent_commits)) or len(recent_commits))
    distinct_commit_days = len({(c.get("date") or "")[:10] for c in recent_commits if c.get("date")})
    commit_pts = min(5.0, 1.5 * math.log1p(max(len(substantive_commits), min(commit_total, 20))))
    cadence_pts = min(3.0, distinct_commit_days * 0.4)
    depth_score = round(lang_pts + tech_cat_pts + commit_pts + cadence_pts, 2)

    # 3. Testing Infrastructure (0-14)
    test_file_pts = min(10.0, 3.8 * math.log1p(len(test_blobs)))
    has_go_tests = any(b["path"].lower().endswith("_test.go") for b in test_blobs)
    has_test_runner = (
        has_go_tests
        or any(t["category"] == "Testing & Quality" for t in repo_techs)
        or any(
            "pytest" in p.lower() or "vitest" in p.lower() or "jest" in p.lower() or "playwright" in p.lower()
            for p in quality_paths
        )
    )
    test_cfg_pts = 4.0 if (has_test_runner and len(test_blobs) > 0) else (2.0 if has_test_runner else 0.0)
    testing_score = round(test_file_pts + test_cfg_pts, 2)

    # 4. CI/CD, Deployment & Infrastructure (0-13)
    ci_pts = min(5.0, len(workflow_paths) * 2.5)
    docker_pts = min(3.0, len(container_paths) * 1.5)
    iac_pts = min(3.0, 3.0 if iac_paths else 0.0)
    deploy_pts = 2.0 if (deploy_paths or repo.get("homepage")) else 0.0
    cicd_score = round(min(13.0, ci_pts + docker_pts + iac_pts + deploy_pts), 2)

    # 5. Documentation Quality (0-12)
    readme_len = len(readme_text.strip())
    headings = len(re.findall(r"^#{1,3}\s+\S+", readme_text, re.MULTILINE))
    code_blocks = readme_text.count("```") // 2
    readme_pts = min(6.0, (1.1 * math.log1p(readme_len / 200.0)) + min(2.0, headings * 0.4) + min(1.0, code_blocks * 0.5))
    desc_pts = 2.5 if (repo.get("description") and len(repo["description"].strip()) >= 15) else 0.0
    meta_pts = (1.5 if repo.get("topics") else 0.0) + (2.0 if repo.get("license") else 0.0)
    docs_score = round(min(12.0, readme_pts + desc_pts + meta_pts), 2)

    # 6. Security & Code Quality Practices (0-9)
    workflow_text = "\n".join(
        content.lower() for path, content in files.items() if path in workflow_paths
    )
    has_sec_scan = any(kw in workflow_text for kw in SECURITY_KEYWORDS)
    sec_pts = (3.0 if has_sec_scan else 0.0) + min(3.0, len(set(security_paths)) * 1.0)
    lint_pts = min(3.0, len(set(quality_paths)) * 1.0)
    committed_secrets = [b["path"] for b in filtered_blobs if b["path"].lower().endswith((".pem", ".key"))]
    hygiene_penalty = 1.5 if committed_secrets else 0.0
    security_score = round(max(0.0, min(9.0, sec_pts + lint_pts) - hygiene_penalty), 2)

    # 7. Community & Ecosystem Signals (0-7)
    stars = int(repo.get("stars", 0) or 0)
    forks = int(repo.get("forks", 0) or 0)
    releases = int(repo.get("releases_count", 0) or 0)
    prs = int(repo.get("pull_requests_total", 0) or 0)
    issues = int(repo.get("issues_total", 0) or 0)
    community_score = round(
        min(
            7.0,
            2.2 * math.log1p(stars)
            + 1.6 * math.log1p(forks)
            + (1.5 if releases > 0 else 0.0)
            + min(1.5, 0.5 * math.log1p(prs + issues)),
        ),
        2,
    )

    # 8. Recency & Maintenance Decay (0-7)
    pushed_dt = _parse_iso(repo.get("pushed_at"))
    created_dt = _parse_iso(repo.get("created_at"))
    if pushed_dt:
        days_since_push = max(0.0, (now_dt - pushed_dt).total_seconds() / 86400.0)
        recency_pts = 5.0 * math.exp(-days_since_push / max(30.0, half_life))
    else:
        days_since_push = 9999.0
        recency_pts = 0.0
    span_days = max(0.0, (pushed_dt - created_dt).total_seconds() / 86400.0) if (pushed_dt and created_dt) else 0.0
    span_pts = min(2.0, 0.6 * math.log1p(span_days))
    recency_score = round(recency_pts + span_pts, 2)

    raw_score = (
        architecture_score
        + depth_score
        + testing_score
        + cicd_score
        + docs_score
        + security_score
        + community_score
        + recency_score
    )

    # Penalty multipliers for tutorial/exercise repos or low-effort single-dump stubs
    penalty_multiplier = 1.0
    penalty_notes: list[str] = []
    combined_text = f"{repo.get('name', '')} {repo.get('description') or ''} {readme_text[:1200]}".lower()
    if any(kw in combined_text for kw in TUTORIAL_KEYWORDS) and len(test_blobs) <= 2 and len(workflow_paths) == 0 and len(arch_dirs) <= 1:
        penalty_multiplier *= 0.45
        penalty_notes.append("tutorial_or_exercise_signals")
    elif effective_source_files <= 4 and len(arch_dirs) == 0 and len(test_blobs) <= 1:
        penalty_multiplier *= 0.65
        penalty_notes.append("minimal_flat_structure")
    if commit_total <= 2 and len(test_blobs) == 0 and len(workflow_paths) == 0:
        penalty_multiplier *= 0.85
        penalty_notes.append("single_snapshot_history")

    final_score = round(min(100.0, raw_score * penalty_multiplier), 2)

    disqualification_reason: str | None = None
    total_code_files = effective_source_files + len(test_blobs)
    if effective_source_files == 0 or total_code_files < min_src_files or effective_source_bytes < min_src_bytes:
        disqualification_reason = "insufficient_source_code"
    elif final_score < min_score:
        disqualification_reason = "below_qualification_threshold"

    qualified = disqualification_reason is None

    highlights: list[str] = []
    if test_blobs:
        highlights.append(f"{len(test_blobs)} test file{'s' if len(test_blobs) != 1 else ''}")
    if workflow_paths:
        highlights.append("CI/CD")
    if container_paths or iac_paths:
        highlights.append("Docker/IaC" if (container_paths and iac_paths) else ("IaC" if iac_paths else "Docker"))
    if stars > 0:
        highlights.append(f"{stars} star{'s' if stars != 1 else ''}")
    if pushed_dt:
        highlights.append(f"Updated {pushed_dt.strftime('%b %Y')}")

    stack_priority = {
        "Programming Languages": 0,
        "CAD & Engineering Tools": 1,
        "Backend & APIs": 2,
        "Frontend Development": 3,
        "AI, ML & Data Science": 4,
        "Databases & Storage": 5,
        "DevOps & Infrastructure": 6,
        "Cloud & Deployment": 7,
        "Testing & Quality": 8,
        "Development Tools": 9,
    }
    ordered_techs = sorted(
        repo_techs,
        key=lambda t: (stack_priority.get(t.get("category", ""), 99), t["name"].lower()),
    )
    top_stack = [t["name"] for t in ordered_techs[:4]]

    return {
        "name": repo["name"],
        "html_url": repo.get("html_url"),
        "homepage": repo.get("homepage"),
        "primary_language": repo.get("primary_language"),
        "domain_label": infer_domain_label(repo, repo_techs, filtered_blobs),
        "summary": extract_readme_summary(readme_text, repo.get("description")),
        "top_stack": top_stack,
        "highlights": highlights[:4],
        "stars": stars,
        "forks": forks,
        "pushed_at": repo.get("pushed_at"),
        "effective_source_files": effective_source_files,
        "effective_source_bytes": effective_source_bytes,
        "test_files_count": len(test_blobs),
        "workflow_files_count": len(workflow_paths),
        "architecture_dirs": sorted(arch_dirs),
        "breakdown": {
            "architecture_modularity": architecture_score,
            "implementation_depth": depth_score,
            "testing_infrastructure": testing_score,
            "cicd_deployment": cicd_score,
            "documentation_quality": docs_score,
            "security_quality": security_score,
            "community_ecosystem": community_score,
            "recency_maintenance": recency_score,
        },
        "raw_score": round(raw_score, 2),
        "penalty_multiplier": round(penalty_multiplier, 3),
        "penalty_notes": penalty_notes,
        "final_score": final_score,
        "qualified": qualified,
        "disqualification_reason": disqualification_reason,
        "selected": False,
    }
