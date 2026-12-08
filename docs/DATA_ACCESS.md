# Getting the data (run on your own computer)

The cloud workspace that built this repo could not reach OpenStreetMap's Overpass API,
Longdo, BMA Traffic or Hugging Face. These steps take about 30 minutes on a normal home
connection and cost nothing.

## 1. Bangkok traffic signals (OpenStreetMap)

```bash
mkdir -p data
curl -s -X POST https://overpass-api.de/api/interpreter \
  --data-urlencode 'data=[out:json][timeout:120];area["name:en"="Bangkok"]["admin_level"="4"]->.bkk;(node["highway"="traffic_signals"](area.bkk);node["crossing"="traffic_signals"](area.bkk););out body;' \
  -o data/overpass_raw.json
python -m ingest.osm_sync --from-file data/overpass_raw.json --out data/junctions.geojson
```

If the area lookup returns nothing, swap `(area.bkk)` for the bounding box
`(13.49,100.32,13.96,100.94)` and drop the `area[...]` line.

## 2. Longdo camera list

Longdo's documentation names the camera fields but not the URL that serves the list.
Fields per camera: `camid, title, latitude, longitude, imgurl, imgurl_specific, vdourl,
hls_url, link, lastupdate, incity, organization, sponsertext, motion, type`.

To find the URL:
1. Open https://map.longdo.com in Chrome and switch on the CCTV / camera layer.
2. Open DevTools (F12) > Network, filter by `Fetch/XHR`, and reload.
3. Find the request whose response is a list of cameras with `camid`. Right-click > Copy > Copy response.
4. Save it as `data/longdo_cameras.json`, then:

```bash
python -m ingest.cameras --junctions data/junctions.geojson --cameras data/longdo_cameras.json --source longdo
```

Before polling at scale, email Longdo to ask permission and offer the open dataset back.

## 3. BMA Traffic cameras

Images come from `http://www.bmatraffic.com/show.aspx?image=<camId>&&time=<unix>`, which
needs the `ASP.NET_SessionId` cookie from a browser visit to bmatraffic.com. No public list of
camera IDs and coordinates exists; capture it from the site's map page the same way as Longdo.
Treat this as a second source after Longdo.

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
