"""Match public traffic cameras to signalised junctions.

Input: junctions GeoJSON (from osm_sync) and a camera list (JSON). The camera list can be:
  * Longdo camera JSON (list of objects with lat/lon and imgurl / vdourl / hls_url), or
  * any list of {"id", "name", "lat", "lon", "url"} objects.

Output: GeoJSON of cameras within --radius metres of a junction, ready for human review
(set light_visible / countdown_readable after looking at a sample frame).

Usage:
    python -m ingest.cameras --junctions data/junctions.geojson --cameras data/longdo_cameras.json
"""
from __future__ import annotations

import argparse
import json
import pathlib

from ingest.geo import haversine_m, in_bbox


def _first(d: dict, *keys, default=None):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return default


def normalise_camera(c: dict, source: str) -> dict | None:
    """Accept Longdo-style or generic camera records."""
    try:
        lat = float(_first(c, "lat", "latitude"))
        lon = float(_first(c, "lon", "lng", "longitude"))
    except (TypeError, ValueError):
        return None
    hls = _first(c, "hls_url", "hls")
    mjpeg = _first(c, "vdourl", "mjpeg_url", "video")
    still = _first(c, "imgurl", "image", "url")
    stream_type, url = ("hls", hls) if hls else ("mjpeg", mjpeg) if mjpeg else ("still", still)
    return {
        "source": source,
        "source_id": str(_first(c, "camid", "id", "cam_id", default=f"{lat:.6f},{lon:.6f}")),
        "name": _first(c, "title", "name", "camname", default=""),
        "lat": lat,
        "lon": lon,
        "stream_type": stream_type,
        "stream_url": url,
        "still_url": still,
    }


def match(junctions: dict, cameras: list[dict], radius_m: float = 50.0) -> list[dict]:
    js = [(f["properties"]["junction_key"], f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0])
          for f in junctions["features"]]
    out = []
    for cam in cameras:
        if not in_bbox(cam["lat"], cam["lon"]):
            continue
        best = min(((haversine_m(cam["lat"], cam["lon"], la, lo), key) for key, la, lo in js), default=None)
        if best and best[0] <= radius_m:
            out.append({**cam, "junction_key": best[1], "distance_m": round(best[0], 1),
                        "light_visible": None, "countdown_readable": None})
    return out


def load_cameras(path: pathlib.Path, source: str) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):  # some APIs wrap the list
        raw = _first(raw, "item", "items", "data", "cameras", "result", default=[])
    cams = [normalise_camera(c, source) for c in raw]
    return [c for c in cams if c]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--junctions", type=pathlib.Path, required=True)
    ap.add_argument("--cameras", type=pathlib.Path, required=True)
    ap.add_argument("--source", default="longdo", choices=["longdo", "bma", "other"])
    ap.add_argument("--radius", type=float, default=50.0)
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("data/matched_cameras.geojson"))
    args = ap.parse_args()

    junctions = json.loads(args.junctions.read_text(encoding="utf-8"))
    cams = load_cameras(args.cameras, args.source)
    matched = match(junctions, cams, args.radius)
    fc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [m["lon"], m["lat"]]}, "properties": m}
        for m in matched]}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(fc, ensure_ascii=False, indent=1), encoding="utf-8")
    by_type = {}
    for m in matched:
        by_type[m["stream_type"]] = by_type.get(m["stream_type"], 0) + 1
    print(f"{len(cams)} cameras loaded, {len(matched)} within {args.radius:.0f} m of a signal: {by_type}")
    print(f"-> {args.out}. Next: python -m ingest.poller --sample to grab one frame per camera.")


if __name__ == "__main__":
    main()
