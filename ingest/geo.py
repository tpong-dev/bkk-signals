"""Small geo helpers (no heavy dependencies)."""
from __future__ import annotations

import math

EARTH_R_M = 6_371_000.0

# Bangkok Metropolitan Administration area, generous bounding box (south, west, north, east)
BANGKOK_BBOX = (13.49, 100.32, 13.96, 100.94)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R_M * math.asin(math.sqrt(a))


def in_bbox(lat: float, lon: float, bbox=BANGKOK_BBOX) -> bool:
    s, w, n, e = bbox
    return s <= lat <= n and w <= lon <= e


def cluster_points(points: list[dict], radius_m: float = 40.0) -> list[list[dict]]:
    """Greedy clustering: OSM often tags each approach of one junction as its own
    traffic_signals node. Group nodes within radius_m into one junction.

    points: dicts with 'lat' and 'lon'. Returns list of clusters.
    """
    clusters: list[list[dict]] = []
    centres: list[tuple[float, float]] = []
    for p in sorted(points, key=lambda q: (q["lat"], q["lon"])):
        best, best_d = None, radius_m
        for i, (clat, clon) in enumerate(centres):
            d = haversine_m(p["lat"], p["lon"], clat, clon)
            if d <= best_d:
                best, best_d = i, d
        if best is None:
            clusters.append([p])
            centres.append((p["lat"], p["lon"]))
        else:
            clusters[best].append(p)
            n = len(clusters[best])
            clat, clon = centres[best]
            centres[best] = (clat + (p["lat"] - clat) / n, clon + (p["lon"] - clon) / n)
    return clusters
