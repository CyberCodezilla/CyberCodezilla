"""SVG technology logo cache, validation, sanitization, and labelled fallback generator."""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SVG_NS = "http://www.w3.org/2000/svg"
ALLOWED_ELEMENTS = frozenset(
    {
        "svg",
        "g",
        "path",
        "circle",
        "rect",
        "polygon",
        "polyline",
        "line",
        "ellipse",
        "defs",
        "lineargradient",
        "radialgradient",
        "stop",
        "clippath",
        "mask",
        "pattern",
        "symbol",
        "style",
        "title",
        "text",
        "tspan",
        "use",
    }
)
BLOCKED_ELEMENTS = frozenset({"script", "foreignobject", "iframe", "object", "embed", "audio", "video", "image"})
DARK_MONOCHROME_HEX = frozenset(
    {"#000", "#000000", "#010101", "black", "#111", "#111111", "#130754", "#181717", "#231f20", "#252f3e", "currentcolor"}
)


def _is_very_dark_color(val: str) -> bool:
    v = val.strip().lower()
    if v in DARK_MONOCHROME_HEX:
        return True
    if re.fullmatch(r"#[0-9a-f]{6}", v):
        r, g, b = int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16)
        return (0.2126 * r + 0.7152 * g + 0.0722 * b) < 80
    if re.fullmatch(r"#[0-9a-f]{3}", v):
        r, g, b = int(v[1] * 2, 16), int(v[2] * 2, 16), int(v[3] * 2, 16)
        return (0.2126 * r + 0.7152 * g + 0.0722 * b) < 80
    return False


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def validate_svg_text(svg_text: str) -> bool:
    """Return True if svg_text is valid XML <svg> safe for GitHub README rendering."""
    if not svg_text or "<svg" not in svg_text.lower():
        return False
    low = svg_text.lower()
    if any(bad in low for bad in ("<script", "<foreignobject", "javascript:", "url(http://", "url(https://", "@import")):
        return False
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return False
    if _local_tag(root.tag) != "svg":
        return False

    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag in BLOCKED_ELEMENTS:
            return False
        if tag not in ALLOWED_ELEMENTS and tag != "metadata":
            return False
        if tag == "style" and elem.text:
            st = elem.text.lower()
            if any(b in st for b in ("http://", "https://", "javascript:", "@import", "expression(")):
                return False
        for attr, val in elem.attrib.items():
            alow = attr.lower()
            vlow = (val or "").strip().lower()
            if alow.startswith("on"):
                return False
            if alow == "xmlns" or alow.startswith("xmlns:"):
                continue
            if "javascript:" in vlow or "http://" in vlow or "https://" in vlow:
                return False
    return True


def _sanitize_external_svg(raw_svg: str, tech: dict[str, Any]) -> str | None:
    """Normalize and sanitize a downloaded SVG into a standalone self-contained icon."""
    try:
        root = ET.fromstring(raw_svg)
    except ET.ParseError:
        return None
    if _local_tag(root.tag) != "svg":
        return None

    # Remove disallowed/metadata/title tags recursively
    def _clean_elem(parent: ET.Element) -> None:
        to_remove = []
        for child in list(parent):
            tag = _local_tag(child.tag)
            if tag in BLOCKED_ELEMENTS or tag not in ALLOWED_ELEMENTS or tag == "title":
                to_remove.append(child)
                continue
            for attr in list(child.attrib):
                alow = attr.lower()
                val = (child.attrib[attr] or "").strip()
                if alow.startswith("on"):
                    del child.attrib[attr]
                elif ("href" in alow or alow == "src") and not val.startswith("#"):
                    del child.attrib[attr]
            _clean_elem(child)
        for rem in to_remove:
            parent.remove(rem)

    _clean_elem(root)

    view_box = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    if not view_box:
        w = re.sub(r"[^0-9.]", "", root.attrib.get("width", "64")) or "64"
        h = re.sub(r"[^0-9.]", "", root.attrib.get("height", "64")) or "64"
        view_box = f"0 0 {w} {h}"

    # Strip XML namespace prefixes while preserving exact SVG camelCase tag & attribute names
    for elem in root.iter():
        elem.tag = elem.tag.split("}", 1)[1] if "}" in elem.tag else elem.tag
        cleaned_attribs: dict[str, str] = {}
        for k, v in elem.attrib.items():
            if k.lower().startswith("{http://www.w3.org/2000/xmlns/}"):
                continue
            attr_name = k.split("}", 1)[1] if "}" in k else k
            if attr_name.lower() == "xmlns" or attr_name.lower() == "filter":
                continue
            cleaned_attribs[attr_name] = v
        elem.attrib = cleaned_attribs

    root.attrib.clear()
    root.attrib["xmlns"] = SVG_NS
    root.attrib["viewBox"] = view_box
    root.attrib["width"] = "64"
    root.attrib["height"] = "64"

    serialized = ET.tostring(root, encoding="unicode")
    serialized = re.sub(r"<\?xml[^?]*\?>", "", serialized).strip()
    # Brighten ultra-dark fills for dark Midnight Aurora tiles unless icon is a dark backdrop with white inner glyphs
    has_white_cutout = bool(re.search(r'(?:fill|stop-color)="(?:#fff|#ffffff|white)"', serialized, re.I))
    has_dark_backdrop = bool(re.search(r'<(?:circle|rect|linearGradient)\b', serialized, re.I))
    if not (has_white_cutout and has_dark_backdrop):
        serialized = re.sub(
            r'fill="([^"]+)"',
            lambda m: 'fill="#f0f4fc"' if _is_very_dark_color(m.group(1)) else m.group(0),
            serialized,
            flags=re.I,
        )
        serialized = re.sub(
            r'fill:\s*([^;"\']+)',
            lambda m: 'fill:#f0f4fc' if _is_very_dark_color(m.group(1)) else m.group(0),
            serialized,
            flags=re.I,
        )
    serialized = re.sub(r'fill="#0074bd"', 'fill="#4ea8de"', serialized, flags=re.I)
    if 'fill="' not in serialized and "fill:" not in serialized:
        serialized = serialized.replace("<path ", '<path fill="#f0f4fc" ')

    if not validate_svg_text(serialized):
        return None
    return serialized + "\n"


def generate_fallback_logo_svg(tech: dict[str, Any]) -> str:
    """Create an attractive, legible labelled fallback SVG icon for unsupported technologies."""
    name = tech.get("name", "Tool")
    monogram = (tech.get("monogram") or re.sub(r"[^A-Za-z0-9+#]", "", name)[:3].upper() or "DEV")[:4]
    accent = tech.get("color", "#5eead4")
    if accent.lower() in ("#000", "#000000", "#1c3c3c", "#02303a", "#244c5a"):
        accent = "#5eead4"

    # Deterministic subtle secondary tone
    h = int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:2], 16)
    font_size = 22 if len(monogram) <= 2 else (19 if len(monogram) == 3 else 14)
    return (
        f'<svg xmlns="{SVG_NS}" viewBox="0 0 64 64" width="64" height="64" role="img">'
        f'<title>{escape(name)}</title>'
        f'<polygon points="32,4 56,18 56,46 32,60 8,46 8,18" fill="#152538" stroke="{escape(accent)}" stroke-width="2.4"/>'
        f'<polygon points="32,9 51,20 51,44 32,55 13,44 13,20" fill="none" stroke="{escape(accent)}" stroke-opacity="0.35" stroke-width="1"/>'
        f'<text x="32" y="39" font-family="Consolas,Menlo,monospace" font-size="{font_size}" font-weight="700" '
        f'fill="{escape(accent)}" text-anchor="middle">{escape(monogram)}</text>'
        f'</svg>\n'
    )


def embed_svg_into_tile(svg_text: str, x: float, y: float, size: float, prefix: str) -> str:
    """Scope IDs/classes and embed an icon SVG cleanly inside a parent SVG via nested <svg>."""
    if not validate_svg_text(svg_text):
        raise ValueError("Refusing to embed invalid SVG icon")

    root = ET.fromstring(svg_text)
    ET.register_namespace("", SVG_NS)
    view_box = root.attrib.get("viewBox") or root.attrib.get("viewbox") or "0 0 64 64"
    inner_parts: list[str] = []
    for child in list(root):
        if _local_tag(child.tag) in ("title", "metadata"):
            continue
        inner_parts.append(ET.tostring(child, encoding="unicode"))
    inner = "".join(inner_parts)
    # Strip default namespace prefixes if ElementTree serialized ns0:
    inner = re.sub(r"</?ns\d+:", lambda m: "</" if m.group(0).startswith("</") else "<", inner)
    inner = re.sub(r'\s+xmlns(?::ns\d+)?="[^"]*"', "", inner)

    # Scope id="..." and url(#...) / href="#..." to avoid collisions across multiple icons
    ids = set(re.findall(r'\bid="([^"]+)"', inner))
    for old_id in sorted(ids, key=len, reverse=True):
        new_id = f"{prefix}_{old_id}"
        inner = inner.replace(f'id="{old_id}"', f'id="{new_id}"')
        inner = inner.replace(f"url(#{old_id})", f"url(#{new_id})")
        inner = inner.replace(f'href="#{old_id}"', f'href="#{new_id}"')

    # Scope simple CSS class definitions inside <style> blocks
    classes = set(re.findall(r"<style[^>]*>.*?</style>", inner, flags=re.S))
    if classes:
        cls_names = set(re.findall(r"\.([A-Za-z0-9_-]+)\s*[{,]", "".join(classes)))
        for cls in sorted(cls_names, key=len, reverse=True):
            new_cls = f"{prefix}_{cls}"
            inner = re.sub(rf"\.{re.escape(cls)}(?=[\s{{,:])", f".{new_cls}", inner)
            inner = re.sub(
                rf'class="([^"]*)"',
                lambda m: 'class="' + " ".join(new_cls if tok == cls else tok for tok in m.group(1).split()) + '"',
                inner,
            )

    return f'<svg x="{x}" y="{y}" width="{size}" height="{size}" viewBox="{escape(view_box)}">{inner}</svg>'


class LogoManager:
    """Manages local SVG logo cache, remote official icon fetching, and fallback generation."""

    DEVICON_CDN = "https://cdn.jsdelivr.net/gh/devicons/devicon@latest/icons/"
    SIMPLEICONS_CDN = "https://cdn.simpleicons.org/"

    def __init__(
        self,
        cache_dir: Path,
        allow_remote: bool = True,
        timeout: int = 8,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        self.allow_remote = allow_remote
        self.timeout = timeout
        self._opener = opener or urlopen

    def get_logo(self, tech: dict[str, Any]) -> tuple[str, str]:
        """Return (svg_text, source_kind) for a technology, caching validated SVG locally."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9-]+", "-", tech["id"].lower()).strip("-") or "tool"
        cache_path = self.cache_dir / f"{slug}.svg"

        if cache_path.exists():
            cached = cache_path.read_text(encoding="utf-8")
            is_fallback = "<!-- source:fallback -->" in cached
            cleaned = cached.replace("<!-- source:fallback -->", "").replace("<!-- source:official -->", "").strip()
            if validate_svg_text(cleaned):
                if not is_fallback:
                    return cleaned, "cached_official"
                if not self.allow_remote:
                    return cleaned, "cached_fallback"

        if self.allow_remote:
            fetched = self._fetch_official_svg(tech)
            if fetched:
                cache_path.write_text(f"<!-- source:official -->\n{fetched}", encoding="utf-8")
                return fetched, "fetched_official"

        if cache_path.exists():
            cached = cache_path.read_text(encoding="utf-8").replace("<!-- source:fallback -->", "").strip()
            if validate_svg_text(cached):
                return cached, "cached_fallback"

        fallback = generate_fallback_logo_svg(tech)
        cache_path.write_text(f"<!-- source:fallback -->\n{fallback}", encoding="utf-8")
        return fallback, "generated_fallback"

    def _fetch_official_svg(self, tech: dict[str, Any]) -> str | None:
        candidates: list[str] = []
        if tech.get("devicon"):
            candidates.append(f"{self.DEVICON_CDN}{tech['devicon']}")
        if tech.get("simpleicon"):
            color = (tech.get("color") or "#f0f4fc").lstrip("#")
            if color.lower() in ("000", "000000", "1c3c3c", "02303a", "244c5a"):
                color = "f0f4fc"
            candidates.append(f"{self.SIMPLEICONS_CDN}{tech['simpleicon']}/{color}")

        for url in candidates:
            req = Request(url, headers={"User-Agent": "CyberCodezilla-logo-cache/1.0"})
            try:
                with self._opener(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                sanitized = _sanitize_external_svg(raw, tech)
                if sanitized:
                    return sanitized
            except (HTTPError, URLError, TimeoutError, OSError, ValueError):
                continue
        return None
