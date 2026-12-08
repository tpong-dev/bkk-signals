"""Parse the BMA Traffic camera list out of the bmatraffic.com map page.

bmatraffic.com has no camera API. Its map page (index.aspx) embeds every camera as a
JavaScript array row:

    ['603','BR-05-01 แยกสีลม-นราธิวาส','Silom-Naradhiwas Intersection','แยกสีลม-นราธิวาส',
     'From Surasak Intersection',13.7262,100.52797,'10.104.101.29','pin-right.png']

i.e. id, code + Thai name, English name, Thai place, direction, lat, lon, internal IP, icon.
We keep id, names, direction and coordinates (not the internal IP).

Save the page once from a browser (File > Save page as > HTML only), then:
    python -m ingest.bma data/bma_index.html --out data/bma_cameras.json

Frames from BMA need a browser session and the operator's permission; this module only reads
locations, so camera coverage can be measured before asking.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re

ROW = re.compile(
    r"\['(?P<id>\d+)','(?P<name>[^']*)','(?P<name_en>[^']*)','(?P<place>[^']*)','(?P<direction>[^']*)',"
    r"(?P<lat>-?\d+\.\d+),(?P<lon>-?\d+\.\d+),'[^']*','[^']*'\]")


def parse(html: str) -> list[dict]:
    seen, out = set(), []
    for m in ROW.finditer(html):
        if m["id"] in seen:
            continue
        seen.add(m["id"])
        name_en = m["name_en"] if m["name_en"] not in ("", "-") else ""
        out.append({
            "id": m["id"],
            "name": m["name"],
            "name_en": name_en,
            "direction": m["direction"] if m["direction"] not in ("", "-") else "",
            "lat": float(m["lat"]),
            "lon": float(m["lon"]),
            # still image endpoint; needs an ASP.NET session cookie and operator permission
            "url": f"http://www.bmatraffic.com/show.aspx?image={m['id']}",
            "is_junction": "แยก" in m["name"] or "intersection" in name_en.lower(),
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("page", type=pathlib.Path, help="saved bmatraffic.com index.aspx HTML")
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("data/bma_cameras.json"))
    args = ap.parse_args()
    cams = parse(args.page.read_text(encoding="utf-8", errors="replace"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(cams, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(cams)} BMA cameras ({sum(c['is_junction'] for c in cams)} named as junctions) -> {args.out}")


if __name__ == "__main__":
    main()
