#!/usr/bin/env python3
"""Verify the README's Mermaid architecture diagram actually renders on GitHub.

GitHub enriches ```mermaid blocks client-side and renders them inside a sandboxed
viewscreen <iframe>, lazily (only once scrolled into view). So a plain HTTP fetch
of the README HTML never shows the diagram — you have to drive a real browser,
scroll the block into view, then look *inside the iframe* for the rendered SVG.

This script does exactly that and asserts:
  - the block enriched into an <svg aria-roledescription="flowchart-v2">
  - every expected node label is present
  - no Mermaid syntax error is shown

Usage:
    pip install playwright && playwright install chromium
    python scripts/verify_mermaid.py [repo_url]
"""
import sys
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "https://github.com/hfasah/guestbook-monitoring"
EXPECTED = ["frontend", "redis-leader", "redis-follower", "redis-exporter",
            "ServiceMonitor", "Prometheus", "Grafana", "kube-state-metrics"]


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 1400}, device_scale_factor=2)
        page.goto(URL, wait_until="networkidle")
        page.wait_for_timeout(2000)

        rc = page.query_selector(".render-container")
        if not rc:
            print("FAIL: no .render-container (mermaid block not found)")
            return 1
        rc.scroll_into_view_if_needed()      # trigger lazy enrichment
        page.wait_for_timeout(6000)

        iframe = page.query_selector(".render-container iframe")
        frame = iframe.content_frame()
        frame.wait_for_selector("svg", timeout=15000)
        svg = frame.query_selector("svg")
        text = frame.inner_text("body")

        ok = svg.get_attribute("aria-roledescription") == "flowchart-v2"
        print(f"rendered svg (flowchart-v2): {'OK' if ok else 'FAIL'}")
        for label in EXPECTED:
            present = label in text
            ok = ok and present
            print(f"  label {label!r}: {'OK' if present else 'MISSING'}")
        if "syntax error" in text.lower():
            ok = False
            print("FAIL: Mermaid syntax error rendered")

        iframe.scroll_into_view_if_needed()
        page.wait_for_timeout(1000)
        box = iframe.bounding_box()
        page.screenshot(path="docs/architecture-rendered.png", clip={
            "x": max(0, box["x"] - 10), "y": max(0, box["y"] - 10),
            "width": min(1260, box["width"] + 20), "height": min(1000, box["height"] + 20)})
        print("saved docs/architecture-rendered.png")
        browser.close()
        print("RESULT:", "PASS" if ok else "FAIL")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
