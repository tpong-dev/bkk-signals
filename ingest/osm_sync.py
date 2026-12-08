"""Download Bangkok traffic signals from OpenStreetMap and group them into junctions.

Usage:
    python -m ingest.osm_sync --out data/junctions.geojson
    python -m ingest.osm_sync --from-file data/overpass_raw.json --out data/junctions.geojson

If your network blocks the Overpass API, run the query at https://overpass-turbo.eu,
export the raw JSON, and pass it with --from-file.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import urllib.parse
import urllib.request

from ingest.geo import BANGKOK_BBOX, cluster_points

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

QUERY = """
[out:json][timeout:120];
area["name:en"="Bangkok"]["admin_level"="4"]->.bkk;
(
  node["highway"="traffic_signals"](area.bkk);
  node["crossing"="traffic_signals"](area.bkk);
);
out body;
"""


def fetch_overpass(query: str = QUERY) -> dict:
    data = urllib.parse.urlencode({"data": query}).encode()
    req = urllib.request.Request(OVERPASS_URL, data=data,
                                 headers={"User-Agent": "bkk-signals/0.1 (open-source)"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def from_pbf(path: pathlib.Path, bbox=BANGKOK_BBOX) -> dict:
    """Read signal nodes from a local .osm.pbf extract (e.g. Geofabrik's Thailand file).

    Needs `pip install osmium`. Returns the same shape as an Overpass reply, so the rest of
    the pipeline does not care where the data came from. Use this when Overpass is down or
    rate-limits you: the extract is a reproducible snapshot with a known date.
    """
    import osmium  # optional dependency

    s, w, n, e = bbox
    elements = []
    fp = osmium.FileProcessor(str(path), osmium.osm.NODE).with_filter(osmium.filter.KeyFilter("highway", "crossing"))
    for node in fp:
        tags = dict(node.tags)
        if tags.get("highway") != "traffic_signals" and tags.get("crossing") != "traffic_signals":
            continue
        lat, lon = node.location.lat, node.location.lon
        if s <= lat <= n and w <= lon <= e:
            elements.append({"type": "node", "id": node.id, "lat": lat, "lon": lon, "tags": tags})
    return {"elements": elements}


def check_reply(raw: dict) -> dict:
    """Overpass sends errors (bans, timeouts) as a JSON body with an 'error' or 'remark' key.
    Fail loudly instead of writing an empty junction file."""
    if "elements" not in raw or (not raw["elements"] and raw.get("remark")):
        raise SystemExit(f"Overpass returned no data: {raw.get('error') or raw.get('remark') or raw}")
    return raw


def to_junctions(raw: dict, radius_m: float = 40.0) -> dict:
    """Overpass JSON -> GeoJSON FeatureCollection of junctions.

    Pedestrian-only crossings (crossing=traffic_signals without highway=traffic_signals)
    are kept but flagged, since they are simpler, often fixed-time, and a good start.
    """
    nodes = []
    for el in raw.get("elements", []):
        if el.get("type") != "node":
            continue
        tags = el.get("tags", {})
        nodes.append({
            "id": el["id"],
            "lat": el["lat"],
            "lon": el["lon"],
            "pedestrian_only": tags.get("highway") != "traffic_signals",
            "direction": tags.get("traffic_signals:direction"),
        })
    features = []
    for i, cl in enumerate(cluster_points(nodes, radius_m)):
        lat = sum(n["lat"] for n in cl) / len(cl)
        lon = sum(n["lon"] for n in cl) / len(cl)
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [round(lon, 7), round(lat, 7)]},
            "properties": {
                "junction_key": f"j{i:05d}",
                "osm_node_ids": [n["id"] for n in cl],
                "node_count": len(cl),
                "pedestrian_only": all(n["pedestrian_only"] for n in cl),
            },
        })
    return {"type": "FeatureCollection", "features": features}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-file", type=pathlib.Path, help="raw Overpass JSON saved earlier")
    ap.add_argument("--from-pbf", type=pathlib.Path, help="local .osm.pbf extract (needs: pip install osmium)")
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("data/junctions.geojson"))
    ap.add_argument("--radius", type=float, default=40.0, help="metres for grouping nodes into a junction")
    args = ap.parse_args()

    if args.from_pbf:
        raw = from_pbf(args.from_pbf)
    elif args.from_file:
        raw = check_reply(json.loads(args.from_file.read_text(encoding="utf-8")))
    else:
        raw = check_reply(fetch_overpass())
    fc = to_junctions(raw, args.radius)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(fc, ensure_ascii=False), encoding="utf-8")
    nodes = sum(f["properties"]["node_count"] for f in fc["features"])
    ped = sum(f["properties"]["pedestrian_only"] for f in fc["features"])
    print(f"{nodes} signal nodes -> {len(fc['features'])} junctions ({ped} pedestrian-only) -> {args.out}")


if __name__ == "__main__":
    main()
