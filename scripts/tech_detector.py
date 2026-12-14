"""Dynamic, evidence-based technology stack detection across nested repos and monorepos."""
from __future__ import annotations

import fnmatch
import json
import re
import tomllib
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import PurePosixPath
from typing import Any

from project_ranker import _is_ignored_path

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - stdlib fallback covered in tests
    yaml = None

_PEP508_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_GO_REQ_RE = re.compile(r"^\s*([^\s/]+(?:/[^\s]+)+)\s+v")
_GO_SINGLE_RE = re.compile(r"^\s*require\s+([^\s/]+(?:/[^\s]+)+)\s+v")


def _norm_pkg(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def _parse_yaml_safe(text: str) -> Any:
    if yaml is not None:
        try:
            return yaml.safe_load(text)
        except Exception:
            return None
    return None


class TechDetector:
    """Detect verified technologies from repository languages, manifests, configs, and workflows."""

    def __init__(self, registry: dict[str, Any], tech_cfg: dict[str, Any] | None = None) -> None:
        self.registry = registry
        self.tech_cfg = tech_cfg or {}
        self.categories: list[str] = list(registry["categories"])
        self.linguist_category_map: dict[str, str] = dict(registry.get("linguist_category_map", {}))
        self.exclude_linguist = {x.lower() for x in self.tech_cfg.get("exclude_linguist_languages", [])}
        self.min_linguist_bytes = int(self.tech_cfg.get("min_linguist_bytes", 3000))
        self.min_linguist_share = float(self.tech_cfg.get("min_linguist_share", 0.005))

        self.tech_by_id: dict[str, dict[str, Any]] = {}
        self.alias_to_id: dict[str, str] = {}
        self.npm_map: dict[str, list[str]] = defaultdict(list)
        self.pypi_map: dict[str, list[str]] = defaultdict(list)
        self.go_map: dict[str, list[str]] = defaultdict(list)
        self.cargo_map: dict[str, list[str]] = defaultdict(list)
        self.php_map: dict[str, list[str]] = defaultdict(list)
        self.compose_map: dict[str, list[str]] = defaultdict(list)
        self.workflow_map: dict[str, list[str]] = defaultdict(list)
        self.toml_section_map: dict[str, list[str]] = defaultdict(list)
        self.file_patterns: list[tuple[str, str]] = []

        for item in registry["technologies"]:
            tid = item["id"]
            self.tech_by_id[tid] = dict(item)
            for alias in [item["name"], tid, *item.get("aliases", [])]:
                self.alias_to_id[alias.strip().lower()] = tid
            for pkg in item.get("npm", []):
                self.npm_map[pkg.lower()].append(tid)
            for pkg in item.get("pypi", []):
                self.pypi_map[_norm_pkg(pkg)].append(tid)
            for mod in item.get("go", []):
                self.go_map[mod.lower()].append(tid)
            for crate in item.get("cargo", []):
                self.cargo_map[_norm_pkg(crate)].append(tid)
            for pkg in item.get("composer", []):
                self.php_map[pkg.lower()].append(tid)
            for img in item.get("compose_images", []):
                self.compose_map[img.lower()].append(tid)
            for wf in item.get("workflows", []):
                self.workflow_map[wf.lower()].append(tid)
            for sec in item.get("toml_sections", []):
                self.toml_section_map[sec.lower()].append(tid)
            for pat in item.get("files", []):
                self.file_patterns.append((pat.lower(), tid))

    def detect_all(
        self,
        repos: list[dict[str, Any]],
        trees: dict[str, list[dict[str, Any]]],
        file_contents: dict[str, dict[str, str]],
        owner: str,
        selection_cfg: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Scan all eligible owned repositories and aggregate categorized technology evidence."""
        sel = selection_cfg or {}
        exclude_set = {x.lower() for x in sel.get("exclude_repos", [])}
        include_forks = {x.lower() for x in sel.get("include_forks", [])}

        # Aggregate Linguist bytes first so thresholds are computed globally across eligible repos
        global_lang_bytes: dict[str, int] = defaultdict(int)
        eligible_repos: list[dict[str, Any]] = []
        for repo in repos:
            name_low = repo["name"].lower()
            if name_low == owner.lower() or name_low in exclude_set:
                continue
            if repo.get("private") or repo.get("archived") or repo.get("is_template"):
                continue
            if repo.get("fork") and name_low not in include_forks:
                continue
            eligible_repos.append(repo)
            for lang, b in (repo.get("languages") or {}).items():
                global_lang_bytes[lang] += int(b)

        total_lang_bytes = sum(global_lang_bytes.values()) or 1
        primary_langs = {
            repo.get("primary_language")
            for repo in eligible_repos
            if repo.get("primary_language")
        }

        tech_records: dict[str, dict[str, Any]] = {}
        repo_tech_map: dict[str, list[dict[str, Any]]] = defaultdict(list)

        def record_hit(
            tech_id: str,
            repo_name: str,
            file_path: str,
            source_type: str,
            scope: str,
            matched_token: str,
            meta_override: dict[str, Any] | None = None,
        ) -> None:
            meta = self.tech_by_id.get(tech_id) or meta_override
            if not meta:
                return
            entry = tech_records.setdefault(
                tech_id,
                {
                    "id": tech_id,
                    "name": meta["name"],
                    "category": meta["category"],
                    "color": meta.get("color", "#5eead4"),
                    "monogram": meta.get("monogram", meta["name"][:3].upper()),
                    "devicon": meta.get("devicon"),
                    "simpleicon": meta.get("simpleicon"),
                    "scopes": set(),
                    "repos": set(),
                    "evidence": [],
                    "_seen_ev": set(),
                },
            )
            entry["scopes"].add(scope)
            entry["repos"].add(repo_name)
            ev_key = (repo_name, file_path, source_type, scope, matched_token)
            if ev_key not in entry["_seen_ev"]:
                entry["_seen_ev"].add(ev_key)
                entry["evidence"].append(
                    {
                        "repo": repo_name,
                        "file": file_path,
                        "source_type": source_type,
                        "dependency_scope": scope,
                        "matched_token": matched_token,
                    }
                )

        for repo in eligible_repos:
            rname = repo["name"]
            blobs = [b for b in trees.get(rname, []) if not _is_ignored_path(b["path"])]
            files = file_contents.get(rname, {})

            # 1. GitHub Linguist languages (excluding noise & tiny incidental snippets)
            for lang, byte_count in (repo.get("languages") or {}).items():
                if lang.lower() in self.exclude_linguist:
                    continue
                gbytes = global_lang_bytes[lang]
                gshare = gbytes / total_lang_bytes
                if (
                    lang in primary_langs
                    or gbytes >= self.min_linguist_bytes
                    and gshare >= self.min_linguist_share
                ):
                    tid = self.alias_to_id.get(lang.lower())
                    if tid:
                        record_hit(tid, rname, "github-linguist", "linguist_api", "runtime", f"{lang} ({byte_count} B)")
                    else:
                        # Auto-discover new programming language not yet in static registry
                        slug = re.sub(r"[^a-z0-9]+", "-", lang.lower()).strip("-") or "lang"
                        cat = self.linguist_category_map.get(lang, "Programming Languages")
                        meta = {
                            "id": slug,
                            "name": lang,
                            "category": cat,
                            "color": "#5eead4",
                            "monogram": re.sub(r"[^A-Za-z0-9+#]", "", lang)[:3].upper() or "LNG",
                            "simpleicon": slug,
                        }
                        self.tech_by_id.setdefault(slug, meta)
                        record_hit(slug, rname, "github-linguist", "linguist_api", "runtime", f"{lang} ({byte_count} B)", meta)

            # 2. File path pattern detection across nested tree (avoiding lockfiles/vendored/cached dirs)
            raw_blobs = trees.get(rname, [])
            lockfile_hints = {"uv.lock": "uv", "pnpm-lock.yaml": "pnpm", "poetry.lock": "poetry"}
            for blob in raw_blobs:
                path = blob["path"]
                parts_low = [seg.lower() for seg in PurePosixPath(path).parts[:-1]]
                if any(seg in ("node_modules", ".venv", "venv", ".terraform", "vendor") for seg in parts_low):
                    continue
                name_low = PurePosixPath(path).name.lower()
                if name_low in lockfile_hints:
                    record_hit(lockfile_hints[name_low], rname, path, "lockfile_hint", "dev", name_low)

            for blob in blobs:
                path = blob["path"]
                p = PurePosixPath(path)
                name_low = p.name.lower()
                path_low = path.lower()
                for pat, tid in self.file_patterns:
                    if pat == "app.json":
                        # Verify app.json actually declares expo config rather than generic app.json
                        if path in files and '"expo"' not in files[path].lower():
                            continue
                        if path not in files:
                            continue
                    if fnmatch.fnmatch(name_low, pat) or fnmatch.fnmatch(path_low, pat):
                        scope = "dev" if self.tech_by_id[tid]["category"] in ("Testing & Quality", "Development Tools") else "config"
                        record_hit(tid, rname, path, "file_pattern", scope, pat)

            # 3. Deep manifest & configuration content parsing
            for path, content in files.items():
                p = PurePosixPath(path)
                name_low = p.name.lower()
                path_low = path.lower()

                if name_low == "package.json":
                    self._scan_package_json(rname, path, content, record_hit)
                elif name_low.startswith("requirements") and name_low.endswith(".txt"):
                    self._scan_requirements_txt(rname, path, content, record_hit)
                elif name_low == "pyproject.toml":
                    self._scan_pyproject_toml(rname, path, content, record_hit)
                elif name_low == "go.mod":
                    self._scan_go_mod(rname, path, content, record_hit)
                elif name_low == "cargo.toml":
                    self._scan_cargo_toml(rname, path, content, record_hit)
                elif name_low == "composer.json":
                    self._scan_composer_json(rname, path, content, record_hit)
                elif name_low == "pom.xml":
                    self._scan_pom_xml(rname, path, content, record_hit)
                elif name_low in ("build.gradle", "build.gradle.kts"):
                    self._scan_gradle(rname, path, content, record_hit)
                elif "compose" in name_low and name_low.endswith((".yml", ".yaml")):
                    self._scan_compose(rname, path, content, record_hit)
                elif path_low.startswith(".github/workflows/") and name_low.endswith((".yml", ".yaml")):
                    self._scan_workflow(rname, path, content, record_hit)

        # Build per-repo summary for project cards & reports
        for tid, rec in tech_records.items():
            for rname in rec["repos"]:
                repo_tech_map[rname].append(
                    {
                        "id": tid,
                        "name": rec["name"],
                        "category": rec["category"],
                        "scopes": sorted(
                            {
                                e["dependency_scope"]
                                for e in rec["evidence"]
                                if e["repo"] == rname
                            }
                        ),
                    }
                )

        for rname in repo_tech_map:
            repo_tech_map[rname].sort(
                key=lambda item: (
                    self.categories.index(item["category"]) if item["category"] in self.categories else 99,
                    item["name"].lower(),
                )
            )

        # Group detected technologies strictly in the 10 canonical categories (non-empty only)
        by_category: list[dict[str, Any]] = []
        flat_technologies: list[dict[str, Any]] = []
        for cat in self.categories:
            cat_items = []
            for tid, rec in tech_records.items():
                if rec["category"] != cat:
                    continue
                clean_rec = {
                    "id": rec["id"],
                    "name": rec["name"],
                    "category": rec["category"],
                    "color": rec["color"],
                    "monogram": rec["monogram"],
                    "devicon": rec.get("devicon"),
                    "simpleicon": rec.get("simpleicon"),
                    "scopes": sorted(rec["scopes"]),
                    "repo_count": len(rec["repos"]),
                    "repos": sorted(rec["repos"], key=str.lower),
                    "evidence": sorted(
                        rec["evidence"],
                        key=lambda e: (e["repo"].lower(), e["file"].lower(), e["matched_token"].lower()),
                    ),
                }
                cat_items.append(clean_rec)
            if cat_items:
                cat_items.sort(key=lambda x: (-x["repo_count"], x["name"].lower()))
                by_category.append({"category": cat, "items": cat_items})
                flat_technologies.extend(cat_items)

        return {
            "categories": by_category,
            "technologies": flat_technologies,
            "by_repo": dict(repo_tech_map),
        }

    def _scan_package_json(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return
        if not isinstance(data, dict):
            return

        # Any valid package.json in a JS/TS repo confirms Node.js tooling/runtime unless browser-only
        deps_runtime = {}
        for key in ("dependencies", "peerDependencies"):
            block = data.get(key)
            if isinstance(block, dict):
                deps_runtime.update(block)
        deps_dev = data.get("devDependencies") if isinstance(data.get("devDependencies"), dict) else {}

        for pkg in deps_runtime:
            for tid in self.npm_map.get(pkg.lower(), []):
                record_hit(tid, repo_name, path, "npm_dependency", "runtime", pkg)
        for pkg in deps_dev:
            for tid in self.npm_map.get(pkg.lower(), []):
                record_hit(tid, repo_name, path, "npm_dependency", "dev", pkg)

    def _scan_requirements_txt(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        name_low = PurePosixPath(path).name.lower()
        default_scope = "dev" if any(tag in name_low for tag in ("dev", "test", "lint")) else "runtime"
        for raw_line in content.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line or line.startswith(("-", "--", "git+", "http://", "https://")):
                continue
            m = _PEP508_NAME_RE.match(line)
            if not m:
                continue
            pkg = _norm_pkg(m.group(1))
            for tid in self.pypi_map.get(pkg, []):
                scope = "dev" if self.tech_by_id[tid]["category"] == "Testing & Quality" else default_scope
                record_hit(tid, repo_name, path, "pypi_dependency", scope, m.group(1))

    def _scan_pyproject_toml(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        try:
            data = tomllib.loads(content)
        except Exception:
            return
        project = data.get("project") if isinstance(data.get("project"), dict) else {}
        for dep in project.get("dependencies") or []:
            if isinstance(dep, str):
                m = _PEP508_NAME_RE.match(dep)
                if m:
                    for tid in self.pypi_map.get(_norm_pkg(m.group(1)), []):
                        record_hit(tid, repo_name, path, "pyproject_dependency", "runtime", m.group(1))

        opt = project.get("optional-dependencies") if isinstance(project.get("optional-dependencies"), dict) else {}
        for group, deps in opt.items():
            scope = "dev" if group.lower() in ("dev", "test", "tests", "lint", "docs", "typing") else "runtime"
            if isinstance(deps, list):
                for dep in deps:
                    if isinstance(dep, str):
                        m = _PEP508_NAME_RE.match(dep)
                        if m:
                            for tid in self.pypi_map.get(_norm_pkg(m.group(1)), []):
                                record_hit(tid, repo_name, path, "pyproject_optional_dep", scope, m.group(1))

        tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
        for sec, tid_list in self.toml_section_map.items():
            parts = sec.split(".")
            cur: Any = data
            found = True
            for part in parts:
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    found = False
                    break
            if found:
                for tid in tid_list:
                    record_hit(tid, repo_name, path, "pyproject_tool_section", "dev", sec)

        if "ruff" in tool:
            record_hit("ruff", repo_name, path, "pyproject_tool_section", "dev", "tool.ruff")
        if "pytest" in tool:
            record_hit("pytest", repo_name, path, "pyproject_tool_section", "dev", "tool.pytest")
        if "mypy" in tool:
            record_hit("mypy", repo_name, path, "pyproject_tool_section", "dev", "tool.mypy")

        poetry = tool.get("poetry") if isinstance(tool.get("poetry"), dict) else {}
        p_deps = poetry.get("dependencies") if isinstance(poetry.get("dependencies"), dict) else {}
        for pkg in p_deps:
            if pkg.lower() != "python":
                for tid in self.pypi_map.get(_norm_pkg(pkg), []):
                    record_hit(tid, repo_name, path, "poetry_dependency", "runtime", pkg)
        p_groups = poetry.get("group") if isinstance(poetry.get("group"), dict) else {}
        for gname, gdata in p_groups.items():
            gdeps = gdata.get("dependencies") if isinstance(gdata, dict) else {}
            scope = "dev" if gname.lower() in ("dev", "test", "lint") else "runtime"
            if isinstance(gdeps, dict):
                for pkg in gdeps:
                    for tid in self.pypi_map.get(_norm_pkg(pkg), []):
                        record_hit(tid, repo_name, path, "poetry_group_dependency", scope, pkg)

    def _scan_go_mod(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        in_require = False
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if "// indirect" in line:
                continue
            if line.startswith("require ("):
                in_require = True
                continue
            if in_require and line == ")":
                in_require = False
                continue
            mod = None
            m_single = _GO_SINGLE_RE.match(line)
            if m_single:
                mod = m_single.group(1)
            elif in_require:
                m_req = _GO_REQ_RE.match(line)
                if m_req:
                    mod = m_req.group(1)
            if mod:
                mod_low = mod.lower()
                for prefix, tid_list in self.go_map.items():
                    if mod_low == prefix or mod_low.startswith(prefix + "/"):
                        for tid in tid_list:
                            record_hit(tid, repo_name, path, "go_module", "runtime", mod)

    def _scan_cargo_toml(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        try:
            data = tomllib.loads(content)
        except Exception:
            return
        for key, scope in (("dependencies", "runtime"), ("dev-dependencies", "dev")):
            block = data.get(key)
            if isinstance(block, dict):
                for crate in block:
                    for tid in self.cargo_map.get(_norm_pkg(crate), []):
                        record_hit(tid, repo_name, path, "cargo_dependency", scope, crate)

    def _scan_composer_json(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return
        if not isinstance(data, dict):
            return
        for key, scope in (("require", "runtime"), ("require-dev", "dev")):
            block = data.get(key)
            if isinstance(block, dict):
                for pkg in block:
                    for tid in self.php_map.get(pkg.lower(), []):
                        record_hit(tid, repo_name, path, "composer_dependency", scope, pkg)

    def _scan_pom_xml(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        try:
            root = ET.fromstring(content)
        except ET.ParseError:
            return
        for elem in root.iter():
            if elem.tag.endswith("artifactId") and elem.text:
                art = elem.text.strip().lower()
                if "junit" in art:
                    record_hit("junit", repo_name, path, "maven_dependency", "dev", elem.text.strip(), {
                        "id": "junit", "name": "JUnit", "category": "Testing & Quality", "color": "#25a162", "monogram": "JU", "simpleicon": "junit5"
                    })
                elif "spring-boot" in art:
                    record_hit("spring", repo_name, path, "maven_dependency", "runtime", elem.text.strip(), {
                        "id": "spring", "name": "Spring Boot", "category": "Backend & APIs", "color": "#6db33f", "monogram": "SB", "simpleicon": "springboot"
                    })

    def _scan_gradle(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        low = content.lower()
        if "org.springframework.boot" in low:
            record_hit("spring", repo_name, path, "gradle_dependency", "runtime", "org.springframework.boot", {
                "id": "spring", "name": "Spring Boot", "category": "Backend & APIs", "color": "#6db33f", "monogram": "SB", "simpleicon": "springboot"
            })
        if "junit" in low:
            record_hit("junit", repo_name, path, "gradle_dependency", "dev", "junit", {
                "id": "junit", "name": "JUnit", "category": "Testing & Quality", "color": "#25a162", "monogram": "JU", "simpleicon": "junit5"
            })

    def _scan_compose(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        parsed = _parse_yaml_safe(content)
        images: list[str] = []
        if isinstance(parsed, dict) and isinstance(parsed.get("services"), dict):
            for svc in parsed["services"].values():
                if isinstance(svc, dict) and isinstance(svc.get("image"), str):
                    images.append(svc["image"])
        else:
            images = re.findall(r"^\s*image:\s*['\"]?([^\s'\"]+)", content, re.MULTILINE)

        for image in images:
            img_low = image.lower().split(":")[0].split("/")[-1]
            for key, tid_list in self.compose_map.items():
                if key in img_low:
                    for tid in tid_list:
                        record_hit(tid, repo_name, path, "docker_compose_service", "runtime", image)

    def _scan_workflow(self, repo_name: str, path: str, content: str, record_hit: Any) -> None:
        parsed = _parse_yaml_safe(content)
        uses_list: list[str] = []
        run_cmds: list[str] = []
        if isinstance(parsed, dict) and isinstance(parsed.get("jobs"), dict):
            for job in parsed["jobs"].values():
                if isinstance(job, dict):
                    for step in job.get("steps") or []:
                        if isinstance(step, dict):
                            if isinstance(step.get("uses"), str):
                                uses_list.append(step["uses"])
                            if isinstance(step.get("run"), str):
                                run_cmds.append(step["run"])
        else:
            uses_list = re.findall(r"uses:\s*([^\s#]+)", content)
            run_cmds = [content]

        joined = "\n".join(uses_list).lower()
        for prefix, tid_list in self.workflow_map.items():
            if prefix in joined:
                for tid in tid_list:
                    record_hit(tid, repo_name, path, "github_workflow_action", "dev", prefix)

        runs = "\n".join(run_cmds).lower()
        if "pytest" in runs:
            record_hit("pytest", repo_name, path, "github_workflow_step", "dev", "pytest")
        if "vitest" in runs:
            record_hit("vitest", repo_name, path, "github_workflow_step", "dev", "vitest")
        if "playwright" in runs:
            record_hit("playwright", repo_name, path, "github_workflow_step", "dev", "playwright")
