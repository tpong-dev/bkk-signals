import json

import cv2
import numpy as np
import pytest

from ingest.cameras import match, normalise_camera
from ingest.geo import cluster_points, haversine_m
from ingest.osm_sync import to_junctions
from vision.colour import read_colour


def test_haversine_known_distance():
    # Victory Monument to Siam, roughly 2.3 km
    d = haversine_m(13.7650, 100.5382, 13.7456, 100.5341)
    assert 2000 < d < 2600


def test_nodes_of_one_junction_are_grouped():
    pts = [{"lat": 13.7563, "lon": 100.5018}, {"lat": 13.75645, "lon": 100.50195},  # ~20 m apart
           {"lat": 13.7600, "lon": 100.5100}]                                      # ~1 km away
    assert sorted(len(c) for c in cluster_points(pts, 40)) == [1, 2]


def test_overpass_to_junctions():
    raw = {"elements": [
        {"type": "node", "id": 1, "lat": 13.7563, "lon": 100.5018, "tags": {"highway": "traffic_signals"}},
        {"type": "node", "id": 2, "lat": 13.75632, "lon": 100.50192, "tags": {"highway": "traffic_signals"}},
        {"type": "node", "id": 3, "lat": 13.7700, "lon": 100.5200, "tags": {"crossing": "traffic_signals"}},
    ]}
    fc = to_junctions(raw)
    assert len(fc["features"]) == 2
    ped = [f for f in fc["features"] if f["properties"]["pedestrian_only"]]
    assert len(ped) == 1 and ped[0]["properties"]["osm_node_ids"] == [3]


def test_longdo_style_camera_is_normalised_and_matched():
    cam = normalise_camera({"camid": "77", "title": "Test", "latitude": "13.75635", "longitude": "100.50185",
                            "imgurl": "http://x/img.jpg", "hls_url": "http://x/live.m3u8"}, "longdo")
    assert cam["stream_type"] == "hls" and cam["source_id"] == "77"
    junctions = {"features": [{"geometry": {"coordinates": [100.5018, 13.7563]},
                               "properties": {"junction_key": "j00000"}}]}
    far = {**cam, "source_id": "78", "lat": 13.80, "lon": 100.55}
    out = match(junctions, [cam, far], radius_m=50)
    assert [m["source_id"] for m in out] == ["77"]


def _lamp(bgr):
    img = np.zeros((90, 40, 3), np.uint8)
    cv2.circle(img, (20, 45), 12, bgr, -1)
    return img


@pytest.mark.parametrize("bgr,expected", [((0, 0, 255), "red"), ((0, 170, 255), "amber"),
                                         ((80, 255, 0), "green"), ((30, 30, 30), "off")])
def test_colour_reader(bgr, expected):
    assert read_colour(_lamp(bgr)).colour == expected


def test_bma_page_rows_are_parsed():
    from ingest.bma import parse
    page = ("var x=[['603','BR-05-01 แยกสีลม-นราธิวาส','Silom-Naradhiwas Intersection','แยกสีลม-นราธิวาส',"
            "'From Surasak Intersection',13.7262,100.52797,'10.104.101.29','pin-right.png'],"
            "['1283','TF1-HK-03 บริเวณหน้ากรม','-','บริเวณหน้ากรม','-',13.75523,100.57352,'10.156.101.58','pin-right.png'],"
            "['603','dup','-','-','-',13.7,100.5,'x','y']];")
    cams = parse(page)
    assert [c["id"] for c in cams] == ["603", "1283"]
    assert cams[0]["is_junction"] and not cams[1]["is_junction"]
    assert cams[1]["name_en"] == "" and "10.104" not in json.dumps(cams)   # internal IPs are dropped


def test_overpass_error_reply_fails_loudly():
    from ingest.osm_sync import check_reply
    with pytest.raises(SystemExit, match="banned"):
        check_reply({"error": "You are permanently banned"})
    assert check_reply({"elements": [{"type": "node"}]})
