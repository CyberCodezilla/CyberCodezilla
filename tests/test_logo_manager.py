"""Tests for SVG logo validation, sanitization, ID scoping, caching, and fallback generation."""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from logo_manager import LogoManager, embed_svg_into_tile, generate_fallback_logo_svg, validate_svg_text


def test_validate_svg_rejects_scripts_and_external_refs_but_accepts_xmlns():
    safe_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M0 0h24v24H0z" fill="#5eead4"/></svg>'
    assert validate_svg_text(safe_svg)

    assert not validate_svg_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    assert not validate_svg_text('<svg xmlns="http://www.w3.org/2000/svg"><foreignObject/></svg>')
    assert not validate_svg_text('<svg xmlns="http://www.w3.org/2000/svg"><path onload="x()" d="M0 0"/></svg>')
    assert not validate_svg_text('<svg xmlns="http://www.w3.org/2000/svg"><image href="https://evil.example/a.png"/></svg>')


def test_fallback_logo_generation_and_offline_cache(tmp_path):
    tech = {"id": "customcad", "name": "CustomCAD", "color": "#5eead4", "monogram": "CAD"}
    mgr = LogoManager(cache_dir=tmp_path, allow_remote=False)
    svg_text, src = mgr.get_logo(tech)
    assert src == "generated_fallback"
    assert validate_svg_text(svg_text)
    assert "CAD" in svg_text
    assert (tmp_path / "customcad.svg").exists()

    # Second call loads from local cache
    svg_text2, src2 = mgr.get_logo(tech)
    assert src2 == "cached_fallback"
    assert svg_text2.strip() == svg_text.strip()


def test_embed_svg_scopes_duplicate_gradient_ids():
    svg_with_grad = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
        '<defs><linearGradient id="a"><stop stop-color="#5eead4"/></linearGradient></defs>'
        '<rect width="32" height="32" fill="url(#a)"/></svg>'
    )
    e1 = embed_svg_into_tile(svg_with_grad, 10, 10, 42, "ic_first")
    e2 = embed_svg_into_tile(svg_with_grad, 80, 10, 42, "ic_second")
    combined = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">{e1}{e2}</svg>'
    root = ET.fromstring(combined)
    ids = [el.attrib["id"] for el in root.iter() if "id" in el.attrib]
    assert sorted(ids) == ["ic_first_a", "ic_second_a"]
    assert "url(#ic_first_a)" in combined
    assert "url(#ic_second_a)" in combined


def test_remote_fetch_sanitizes_and_caches_official_svg(tmp_path):
    def fake_open(req, timeout=8):
        class _R:
            def read(self):
                return (
                    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
                    b'<defs><linearGradient id="g" gradientUnits="userSpaceOnUse"><stop stop-color="#3776ab"/></linearGradient></defs>'
                    b'<script>bad()</script><path fill="url(#g)" d="M10 10h100v100H10z"/></svg>'
                )
            def __enter__(self): return self
            def __exit__(self, *a): return False
        return _R()

    mgr = LogoManager(cache_dir=tmp_path, allow_remote=True, opener=fake_open)
    svg_text, src = mgr.get_logo({"id": "nextjs", "name": "Next.js", "devicon": "nextjs/nextjs-original.svg"})
    assert src == "fetched_official"
    assert "<script" not in svg_text.lower()
    assert "<linearGradient" in svg_text
    assert "gradientUnits=" in svg_text
    assert validate_svg_text(svg_text)

    # Monochrome black icon is brightened for Midnight Aurora
    def fake_mono(req, timeout=8):
        class _R:
            def read(self):
                return b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="#000000" d="M0 0h24v24H0z"/></svg>'
            def __enter__(self): return self
            def __exit__(self, *a): return False
        return _R()

    mgr2 = LogoManager(cache_dir=tmp_path / "mono", allow_remote=True, opener=fake_mono)
    mono_svg, _ = mgr2.get_logo({"id": "vercel", "name": "Vercel", "simpleicon": "vercel"})
    assert "#f0f4fc" in mono_svg
