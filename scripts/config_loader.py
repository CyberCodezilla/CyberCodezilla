"""Configuration loader and schema validator for profile and tech registry."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT_DIR / "config"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Missing required config file: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Config file must contain a JSON object: {path}")
    return data


def load_profile_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load and validate profile configuration."""
    path = config_path or (CONFIG_DIR / "profile_config.json")
    cfg = _load_json(path)
    if not cfg.get("username"):
        raise ValueError("profile_config.json must specify 'username'")
    cfg.setdefault("selection", {})
    cfg.setdefault("tech_detection", {})
    cfg.setdefault("analytics", {})
    cfg.setdefault("contact_links", [])
    return cfg


def load_tech_registry(registry_path: Path | None = None) -> dict[str, Any]:
    """Load and validate extensible technology registry."""
    path = registry_path or (CONFIG_DIR / "tech_registry.json")
    reg = _load_json(path)
    categories = reg.get("categories")
    technologies = reg.get("technologies")
    if not isinstance(categories, list) or not categories:
        raise ValueError("tech_registry.json must define non-empty 'categories'")
    if not isinstance(technologies, list) or not technologies:
        raise ValueError("tech_registry.json must define non-empty 'technologies'")

    seen_ids: set[str] = set()
    category_set = set(categories)
    for tech in technologies:
        tid = tech.get("id")
        if not tid or tid in seen_ids:
            raise ValueError(f"Duplicate or empty technology id in registry: {tid!r}")
        seen_ids.add(tid)
        if tech.get("category") not in category_set:
            raise ValueError(
                f"Technology {tid!r} references unknown category {tech.get('category')!r}"
            )
    return reg
