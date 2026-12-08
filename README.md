# bkk-signals

Free, open-source prediction of Bangkok traffic light phases (red / amber / green and seconds
left), built from public camera streams and, later, crowdsourced GPS. No official data feed,
no paid services.

> Status: **Phase 1 (desk check)**. The timing engine works on simulated cameras; real camera
> data is the next step. See `docs/DATA_ACCESS.md`.

## How it works

1. `ingest/osm_sync.py` downloads every traffic signal in Bangkok from OpenStreetMap and groups
   nodes into junctions.
2. `ingest/cameras.py` matches public cameras (Longdo, BMA Traffic) to junctions within 50 m.
3. `ingest/poller.py --sample` grabs one frame per camera and builds a review page where you
   tick which cameras show a light or a readable countdown.
4. `vision/colour.py` reads the lit lamp's colour inside a box drawn around the signal head.
   (A YOLO detector and countdown-digit reader come in Phase 2.)
5. `timing/events.py` turns frame-by-frame colours into phase changes, `timing/plans.py`
   works out each junction's cycle, and `timing/predict.py` gives the current phase, seconds
   left and a confidence level, or says "no prediction" when police are controlling the lights.

## Accuracy on simulated cameras

`python -m tests.benchmark` (fixed-time light, 120 s cycle, 5% dropped frames, 2% misreads):

| Camera | Median error | 90th percentile | Wrong colour |
| --- | --- | --- | --- |
| frame every 3 s | 0.8 s | 1.6 s | 2.0% |
| frame every 3 s + countdown read | 0.1 s | 0.2 s | 0.6% |
| frame every 6 s | 2.1 s | 4.3 s | 6.7% |
| frame every 10 s | 2.7 s | 6.9 s | 11.2% (often says "no prediction") |
| frame every 10 s + countdown read | 0.1 s | 0.3 s | 3.5% |

Readable countdowns are the big win: they make slow snapshot cameras as good as video.

## Quick start

```bash
pip install -r requirements.txt
python -m pytest            # 16 tests
python -m tests.benchmark   # accuracy on simulated cameras

# Phase 1, on a machine that can reach Overpass and the camera sites:
python -m ingest.osm_sync --out data/junctions.geojson
python -m ingest.cameras --junctions data/junctions.geojson --cameras data/longdo_cameras.json
python -m ingest.poller --cameras data/matched_cameras.geojson --sample
```

## Layout

```
ingest/   OSM signals, camera matching, frame poller
vision/   colour reader (baseline); YOLO + countdown reader next
timing/   events -> cycle plans -> predictions
db/       Postgres / Supabase schema
tests/    simulator, unit tests, benchmark
docs/     data access steps, plan
```

## Privacy (PDPA)

Only light colours, countdown values and timestamps are stored. Raw frames are kept at most
7 days for model training and are never published. Faces and number plates must be blurred
before any frame is shared.

## Credits

The adaptive-junction method planned for Phase 4 follows the open-source
[PrioBike predictor](https://github.com/priobike/priobike-predictor) (MIT, TU Dresden).
The countdown reader planned for Phase 2 follows
[Zhang et al.](https://github.com/ShuyangUni/countdown-timer-traffic-light-estimation) (MIT).

## License

Code: AGPL-3.0 (see `LICENSE`). Published datasets: ODbL, matching OpenStreetMap.
