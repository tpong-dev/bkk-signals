# bkk-signals

Free, open-source prediction of Bangkok traffic light phases (red / amber / green and seconds
left), built from public camera streams and, later, crowdsourced GPS. No official data feed,
no paid services.

> Status: **Phase 1 done on real data (2026-12-09).** The timing engine works on simulated
> cameras, Bangkok's signals and public cameras are mapped, and a first live camera has been
> tested. See [Real data](#real-data-phase-1-results) for what worked and what did not.

## How it works

1. `ingest/osm_sync.py` reads every traffic signal in Bangkok from OpenStreetMap (a Geofabrik
   extract or Overpass) and groups nodes into junctions.
2. `ingest/cameras.py` matches public cameras to junctions. `ingest/bma.py` reads BMA Traffic's
   camera locations; Longdo's list comes from `traffic.longdo.com/camera.json`.
3. `ingest/poller.py --sample` grabs one frame per camera and builds a review page.
4. `vision/discover.py` finds signal heads **from behaviour over time**: red and green near a
   signal head are never lit together, so their brightness is strongly anti-correlated over a
   few minutes of frames. No labelled data and no hand-drawn boxes. `vision/colour.py` then
   reads the lit colour inside each box.
5. `timing/events.py` turns frame-by-frame colours into phase changes, `timing/plans.py`
   works out each junction's cycle, and `timing/predict.py` gives the current phase, seconds
   left and a confidence level, or says "no prediction" when police are controlling the lights.

## Real data: Phase 1 results

Night run on 2026-12-09 (01:40–02:35 Bangkok time) from a home connection; daytime screening
the same day, 13:15–14:00. Commands are in
`docs/DATA_ACCESS.md`; raw frames stay local.

**Signals and cameras**

| Source | What we got | Near a signal |
| --- | --- | --- |
| OpenStreetMap (Geofabrik extract, 2026-12-07) | 1,493 signal nodes → **568 junctions** (187 pedestrian-only) | – |
| BMA Traffic camera list | 512 cameras with coordinates | **214 within 50 m, covering 109 junctions** |
| Longdo Traffic camera list | 286 cameras, 38 inside Bangkok | 2 within 50 m, 7 within 100 m (4 junctions) |

The original plan assumed Longdo would be the main camera source. In practice BMA Traffic
has a camera within 50 m of 109 signalised junctions against Longdo's 2, so getting
permission or a feed from BMA is now step one. Frames are not fetched from BMA (see Next steps).

**Camera review (7 Longdo cameras within 100 m of a signal, at night)**

- 2 showed "No signal"; 1 was a fog-bound highway view with no signal in frame.
- The rest are 352x288 overhead views. A signal head is a few pixels at most, often blooming
  into a glow at night, so a per-frame detector trained on close-up images (the original Phase 2
  plan) would struggle here.

**Finding the light without labels.** `vision/discover.py` scans 10–40 minutes of frames for
places where red and green take turns. On camera ITICM_BMAMI0072 (Rama 4 expressway junction)
it found, unaided, one blurred light that shows red, cyan-green and amber in turn, which fits
a signal head seen through night glare. On camera ITICM_BMAMI0080 the strongest spots were
orange street-light glare and showed no red/green alternation.

**Timing at that junction.** A 40-minute recording at 1 frame per second gave 47 green starts.
The gaps between them ranged from 10 to 118 s, and no cycle length lines them up (coherence
0.23–0.37 for every box size and colour threshold tried; a simulated fixed-time light scores
above 0.99).
Either this junction does not run a fixed plan at 2 a.m. (adaptive or manual control), or
headlights crossing the glow corrupt the readings. Probably both.

![Observed colour each second (top band of each row) and, after the black line, what a plan fitted on the first 60% would say (bottom band). Grey: plan flagged as broken.](docs/img/0072_timeline.png)

*Each row is 10 minutes: top band = colour read from the camera each second, bottom band =
the fitted plan's prediction for the held-out last 40%.*

**What the engine did.** With all 40 minutes, `predict()` refused to predict on every held-out
frame ("no prediction"), which is the right answer for a light with no stable cycle. On a
10-minute clip it was not so careful: with a plan from only 7 cycles it gave "medium"
confidence and got the colour wrong 28% of the time, no better than a naive guess. Predictions
now need at least 10 observed cycles before claiming any confidence (`tests/test_timing.py`).
The simulated benchmark below is unchanged by this rule.

**Daytime screening (2026-12-09, 13:15–14:00).** `scripts/screen.py` recorded 5 minutes from
each of the 38 Longdo cameras inside Bangkok and ranked them by how cycle-like their lights were.

| Result | Cameras |
| --- | --- |
| Dead or stalled stream (incl. 6 MBK-area cameras whose URLs are masked in Longdo's list) | 23 |
| Live, no red/green alternation | 9 |
| Live, some red/green alternation | 6 |
| Alternation that fits a cycle | **0** |

Looking at the boxes behind the "alternation" cameras: they sat on elevated-rail trains passing
through the view, and on green areas crossed by red cars. No signal head was found in daylight.
At 352x288 a lit lamp does not stand out from a sunlit scene; at night it is the brightest thing
in its patch, which is why the night run found one. Camera ITICM_BMAMI0072, the night success,
had stopped publishing by midday (its playlist was frozen).

**Fixed-time crossings.** None of the 187 pedestrian-only signals in OSM lies within 190 m of
a working public camera, too far to resolve at this resolution. Finding fixed-time crossings
needs either BMA's junction cameras or night-time screening that turns up crossings OSM does not
list.

**Next steps**

1. Screen at night, when lamps stand out: `python scripts/screen.py --cameras data/longdo_cameras.json --at 20:00`.
2. Reject moving objects (trains, vehicles): a lamp's box must stay put, and its colours must come
   in the legal order (green → amber → red).
3. BMA's 214 junction cameras remain the largest untapped source (frames need the operator's
   permission).
4. Countdown reading only where a camera faces a signal head closely enough to resolve digits.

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
python -m pytest            # 25 tests, all offline
python -m tests.benchmark   # accuracy on simulated cameras

# Real data (see docs/DATA_ACCESS.md):
pip install osmium
curl -L -o data/thailand-latest.osm.pbf https://download.geofabrik.de/asia/thailand-latest.osm.pbf
python -m ingest.osm_sync --from-pbf data/thailand-latest.osm.pbf --out data/junctions.geojson
curl -o data/longdo_cameras.json https://traffic.longdo.com/camera.json
python -m ingest.cameras --junctions data/junctions.geojson --cameras data/longdo_cameras.json --radius 100
python -m ingest.poller --cameras data/matched_cameras.geojson --sample     # needs ffmpeg
python -m vision.discover data/clips/<camera> --start <unix time of first frame> --out data/clips/<camera>.json
python -m timing.evaluate data/clips/<camera>.json      # held-out check: fit on 60%, predict the rest
```

## Layout

```
ingest/    OSM signals, camera lists (Longdo, BMA), camera matching, frame poller
vision/    lamp discovery over time, colour reader
timing/    events -> cycle plans -> predictions, held-out evaluation
scripts/   figures from readings (never from frames)
datasets/  published data: Bangkok signalised junctions (ODbL)
db/        Postgres / Supabase schema
tests/     simulator, unit tests, benchmark
docs/      data access steps
```

## Privacy (PDPA)

Only light colours, countdown values and timestamps are stored. Raw frames stay on the machine
that recorded them (`data/` is git-ignored), are kept at most 7 days, and are never published.
Faces and number plates must be blurred before any frame is shared.

## Credits

Junction data © OpenStreetMap contributors, ODbL. Camera locations from Longdo Traffic and BMA
Traffic (not redistributed here).
The adaptive-junction method planned for later follows the open-source
[PrioBike predictor](https://github.com/priobike/priobike-predictor) (MIT, TU Dresden).
The countdown reader follows
[Zhang et al.](https://github.com/ShuyangUni/countdown-timer-traffic-light-estimation) (MIT).

## License

Code: AGPL-3.0 (see `LICENSE`). Published datasets: ODbL, matching OpenStreetMap.
