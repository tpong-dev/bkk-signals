# Getting the data (run on your own computer)

These steps were run for real on 2026-12-09 from a home connection in Bangkok. Results are
in the README under "Real data". Everything is free.

## 1. Bangkok traffic signals (OpenStreetMap)

**Recommended: a local extract.** Overpass is often overloaded, and overpass-api.de bans some
IP addresses outright (it did for ours). A Geofabrik extract is a dated, reproducible snapshot:

```bash
mkdir -p data
curl -L -o data/thailand-latest.osm.pbf https://download.geofabrik.de/asia/thailand-latest.osm.pbf   # ~330 MB
pip install osmium
python -m ingest.osm_sync --from-pbf data/thailand-latest.osm.pbf --out data/junctions.geojson
```

This filters signal nodes inside the Bangkok bounding box `(13.49,100.32,13.96,100.94)`, which
also catches the edges of Nonthaburi and Samut Prakan. It takes a few seconds.

**Alternative: Overpass.** `python -m ingest.osm_sync --out data/junctions.geojson` queries
overpass-api.de directly and now stops with the server's message if Overpass returns an error,
instead of writing an empty file.

A copy of the result is committed as `datasets/bangkok_junctions.geojson` (ODbL).

## 2. Longdo camera list

The list behind https://traffic.longdo.com/cameralist is served as JSON at
`https://traffic.longdo.com/camera.json` (found with the browser's network panel). It wraps
the cameras in an `item` list; fields are `camid, title, latitude, longitude, imgurl,
imgurl_specific, vdourl, hls_url, link, lastupdate, incity, organization, sponsertext, motion`.

```bash
curl -o data/longdo_cameras.json https://traffic.longdo.com/camera.json
python -m ingest.cameras --junctions data/junctions.geojson --cameras data/longdo_cameras.json --source longdo --radius 100
```

Most Longdo cameras are Department of Highways cameras outside Bangkok; the Bangkok ones are
iTIC streams (HLS, 352x288, some show "No signal"). Grabbing frames needs `ffmpeg` on PATH.
Before polling at scale, email Longdo / iTIC to ask permission and offer the open dataset back.

## 3. BMA Traffic cameras (the main source)

bmatraffic.com has no camera API, but its map page embeds every camera as a JavaScript row
with id, Thai/English name, direction and coordinates. Save the page once from a browser
(File > Save page as, HTML only) and parse it:

```bash
python -m ingest.bma data/bma_index.html --out data/bma_cameras.json
python -m ingest.cameras --junctions data/junctions.geojson --cameras data/bma_cameras.json --source bma
```

Still frames come from `http://www.bmatraffic.com/show.aspx?image=<camId>&&time=<unix>` and
need the `ASP.NET_SessionId` cookie from a browser visit. Plain scripted requests were reset by
the server. **Ask BMA (Traffic and Transportation Department) for permission or a feed before
polling these cameras;** this repo does not fetch BMA frames.

## 4. Training data (Phase 2)

- **S2TLD** (5,786 images, red/yellow/green/off/wait-on, MIT license):
  repository github.com/Thinklab-SJTU/S2TLD; images on Hugging Face `yangxue/S2TLD`.
  `pip install huggingface_hub && huggingface-cli download yangxue/S2TLD --repo-type dataset --local-dir data/s2tld`
- **Countdown digits:** Roboflow "traffic-light-counter-detection" (CC BY 4.0, digits 0–9 in
  red and green). Export in YOLO format from universe.roboflow.com.
- **Zhang et al. digit classifier:** github.com/ShuyangUni/countdown-timer-traffic-light-estimation
  (MIT) ships pretrained weights as a pickled whole model. Load it once in a throwaway
  environment and re-save as a `state_dict` before using it; pickles can run code.

## 5. Phase 1 review

```bash
python -m ingest.poller --cameras data/matched_cameras.geojson --sample
```

Open the generated `review-*.html`, tick "light" and "countdown" for each camera, press
Export. Do one pass by day and one at night. Gate to Phase 2: 10+ junctions with a visible light.
