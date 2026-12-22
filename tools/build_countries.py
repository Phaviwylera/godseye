#!/usr/bin/env python3
"""Build data/countries.json: admin-0 (country) boundaries + ISO-2 codes.

Source: the widely mirrored `world.geo.json` static file (180 countries,
properties.name, and a feature-level id that is ISO 3166-1 alpha-3). The
alpha-3 ids are mapped to alpha-2 with mledoze/countries, the same table
tools/build_country_centroids.py uses, because the country card's World Bank
lookup takes alpha-2. One small static
file instead of a heavy Overpass geometry pull: the layer only needs clickable
boundaries, and a 200 KB file keeps the offline shell fast.

The tool validates (feature count, ring sanity) before writing, so a partial
or restructured file fails loudly rather than shipping a half-world.

Run from the repo root:  python3 tools/build_countries.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "countries.json")
UA = {"User-Agent": "godseye-infra/1.0 (public data refresh; contact: repo owner)"}

SOURCES = [
    "https://raw.githubusercontent.com/johan/world.geo.json/master/countries.geo.json",
]

ISO_TABLE = "https://raw.githubusercontent.com/mledoze/countries/master/countries.json"

FLOOR = 170      # world.geo.json ships 180 countries; a partial file falls well short
CAP = 1200
MAX_MB = 5


def http_get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def iso3_to_iso2(rows) -> dict:
    """{"AFG": "AF", ...} from mledoze/countries rows (cca3 -> cca2)."""
    out = {}
    for row in rows if isinstance(rows, list) else []:
        a3 = str(row.get("cca3") or "").strip().upper()
        a2 = str(row.get("cca2") or "").strip().upper()
        if len(a3) == 3 and len(a2) == 2:
            out[a3] = a2
    return out


def iso2_for(code: str, table: dict) -> str | None:
    code = (code or "").strip().upper()
    if len(code) == 2 and code.isalpha():
        return code
    return table.get(code) or None


def validate(doc: dict, iso_table: dict | None = None) -> list:
    feats = doc.get("features")
    if not isinstance(feats, list):
        raise ValueError("not a FeatureCollection")
    out = []
    for f in feats:
        g = f.get("geometry") or {}
        if g.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        p = f.get("properties") or {}
        name = str(p.get("name") or "").strip()
        if not name:
            continue
        # sanity: at least one ring with >= 4 coordinates
        rings = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        ok = any(len(ring) >= 4 for poly in rings for ring in poly)
        if not ok:
            continue
        out.append({
            "name": name,
            # world.geo.json keeps the code on the feature, not in properties
            "iso2": iso2_for(str(f.get("id") or p.get("id") or ""), iso_table or {}),
            "geometry": g,
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", dest="out_path", default=OUT, help="output path (tests)")
    ap.add_argument("--url", dest="url", default=None, help="override source url (tests)")
    ap.add_argument("--iso-url", dest="iso_url", default=ISO_TABLE, help="override ISO table url (tests)")
    args = ap.parse_args()

    url = args.url or SOURCES[0]
    try:
        data = http_get(url)
    except Exception as e:
        print(f"ERROR: download failed: {e}", file=sys.stderr)
        return 2
    if len(data) > MAX_MB * 1024 * 1024:
        print(f"ERROR: source is {len(data) // 1024} KB — not the expected small static file", file=sys.stderr)
        return 3
    try:
        iso_table = iso3_to_iso2(json.loads(http_get(args.iso_url)))
    except Exception as e:  # noqa: BLE001 — boundaries still ship, cards say "no ISO code"
        print(f"WARNING: ISO code table unavailable ({e}); shipping without ISO codes", file=sys.stderr)
        iso_table = {}
    try:
        doc = json.loads(data)
        feats = validate(doc, iso_table)
    except (ValueError, KeyError, TypeError) as e:
        print(f"ERROR: malformed source: {e}", file=sys.stderr)
        return 4
    if len(feats) < FLOOR:
        print(f"ERROR: only {len(feats)} countries parsed (< {FLOOR}) — refusing to ship", file=sys.stderr)
        return 5

    doc_out = {
        "source": "world.geo.json (OpenStreetMap-derived admin-0 boundaries, widely mirrored)",
        "generated": date.today().isoformat(),
        "count": len(feats),
        "countries": feats,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out_path)), exist_ok=True)
    tmp = args.out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc_out, f, separators=(",", ":"))
    os.replace(tmp, args.out_path)
    print(f"wrote {args.out_path}: {len(feats)} countries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
