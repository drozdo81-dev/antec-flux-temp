"""Render README badges from GitHub release metadata, without fetching assets."""
import json
import re
import sys
from pathlib import Path


def badge(label, value, left):
    right = 12 + 7 * len(value)
    width = left + right
    title = f"{label}: {value}"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="20" role="img" aria-label="{title}">
  <title>{title}</title>
  <linearGradient id="g" x2="0" y2="100%">
    <stop stop-color="#fff" stop-opacity=".12"/>
    <stop offset="1" stop-opacity=".12"/>
  </linearGradient>
  <clipPath id="c"><rect width="{width}" height="20" rx="3"/></clipPath>
  <g clip-path="url(#c)">
    <rect width="{width}" height="20" fill="#555"/>
    <rect x="{left}" width="{right}" height="20" fill="#007ec6"/>
    <rect width="{width}" height="20" fill="url(#g)"/>
  </g>
  <g fill="white" text-anchor="middle" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11">
    <text x="{left/2}" y="14">{label}</text>
    <text x="{left+right/2}" y="14">{value}</text>
  </g>
</svg>
'''


def render(directory, version, total):
    if not re.fullmatch(r'[A-Za-z0-9._+-]{1,64}', version) or not re.fullmatch(r'[0-9]+', total):
        raise ValueError("Invalid release tag or download count")
    for name, label, value, width in (
        ("release", "release", version, 56),
        ("downloads", ".deb downloads", total, 103),
        ("license", "license", "MIT", 54),
    ):
        (directory / (name + ".svg")).write_text(badge(label, value, width), encoding="utf-8")
    data = dict(schemaVersion=1, label=".deb downloads", message=total, color="007ec6")
    (directory / "count.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    render(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
