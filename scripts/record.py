"""Record chosen cameras for a fixed time at 1 frame/s, reconnecting if a stream stalls.

Meant for unattended runs (Windows Task Scheduler, cron). No analysis: frames and start times
are saved for later, so a daytime run is kept even if the lamp is hard to see by day.

    python scripts/record.py --cameras data/longdo_cameras.json --only ITICM_BMAMI0188 --minutes 60

Output: data/record/<camera>/<YYYYMMDD-HHMM>/segNN/f00001.png ... plus segments.json, a list of
{"dir", "start"} (unix time of each segment's first frame). Frames are raw camera images:
keep them local and delete them within 7 days (see README, Privacy).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
from datetime import datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from ingest.cameras import load_cameras  # noqa: E402
from scripts.screen import BKK, record  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cameras", type=pathlib.Path, required=True)
    ap.add_argument("--source", default="longdo")
    ap.add_argument("--only", required=True, help="camera id")
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("data/record"))
    a = ap.parse_args()

    cam = next((c for c in load_cameras(a.cameras, a.source) if c["source_id"] == a.only), None)
    if cam is None:
        raise SystemExit(f"camera {a.only} not in {a.cameras}")
    root = a.out / a.only.replace("/", "_") / datetime.now(BKK).strftime("%Y%m%d-%H%M")
    end = time.time() + a.minutes * 60
    segments = []
    while (left := int(end - time.time())) > 30:
        seg = root / f"seg{len(segments) + 1:02d}"
        start = record([cam], left, seg)[cam["source_id"]]
        made = seg / cam["source_id"].replace("/", "_")
        n = len(list(made.glob("f*.png")))
        segments.append({"dir": str(made.relative_to(root)), "start": start, "frames": n})
        print(f"{seg.name}: {n} frames", flush=True)
        (root / "segments.json").write_text(json.dumps(segments, indent=1), encoding="utf-8")
        if n == 0:
            time.sleep(30)  # stream down: wait before reconnecting
    print(f"done -> {root}")


if __name__ == "__main__":
    main()
