"""Read a known signal box in runs made by scripts/record.py and fit a cycle plan per run,
to see whether a junction changes its timing by time of day.

    python scripts/analyse_record.py data/record/ITICM_BMAMI0188/* --box 51,87,35,35

Frames are read one at a time (an hour is 3,600 frames), scaled like vision.discover.load_frames.
Prints one line per run and writes summary.json next to the runs. Readings only, no frames.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import statistics as st
import sys
from dataclasses import asdict
from datetime import datetime

import cv2

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from scripts.screen import BKK  # noqa: E402
from timing.evaluate import evaluate  # noqa: E402
from timing.events import Sighting, to_events  # noqa: E402
from timing.plans import build_plan  # noqa: E402
from vision.discover import Candidate, read_roi  # noqa: E402


def read_run(run: pathlib.Path, box: Candidate, max_width: int = 640) -> list[Sighting]:
    out = []
    for seg in json.loads((run / "segments.json").read_text(encoding="utf-8")):
        for i, p in enumerate(sorted((run / seg["dir"]).glob("f*.png"))):
            img = cv2.imread(str(p))
            if img is None:
                continue
            if img.shape[1] > max_width:
                s = max_width / img.shape[1]
                img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            colour, conf = read_roi(img, box)
            out.append(Sighting(t=seg["start"] + i, colour=colour, confidence=conf))
    return out


def phase_lengths(events, colour: str) -> list[float]:
    return [b.t - a.t for a, b in zip(events, events[1:]) if a.to_colour == colour and b.from_colour == colour]


def summarise(s: list[Sighting]) -> dict:
    counts = {c: sum(x.colour == c for x in s) for c in ("red", "amber", "green", "off")}
    row = {"frames": len(s), "colours": counts}
    if not s:
        return row
    row["start"] = datetime.fromtimestamp(s[0].t, BKK).isoformat(timespec="minutes")
    ev = to_events(s)
    row["phases_s"] = {c: (st.median(L), min(L), max(L), len(L)) if (L := phase_lengths(ev, c)) else None
                       for c in ("green", "amber", "red")}
    try:
        p = build_plan(ev)
        row["plan"] = {"cycle_s": p.cycle_s, "green_s": p.green_s, "coherence": p.coherence,
                       "spread_s": p.spread_s, "green_starts": p.sample_count}
        row["held_out_60"] = asdict(evaluate(s, train=0.6))
    except ValueError as e:
        row["plan_error"] = str(e)
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=pathlib.Path)
    ap.add_argument("--box", default="51,87,35,35", help="x,y,w,h in 640-wide frame pixels")
    a = ap.parse_args()
    x, y, w, h = map(int, a.box.split(","))
    box = Candidate(x, y, w, h, 0.0, 0.0, 0.0)
    results = {}
    for run in sorted(r for r in a.runs if (r / "segments.json").exists()):
        row = summarise(read_run(run, box))
        results[run.name] = row
        plan = row.get("plan") or {}
        print(f"{run.name}  {row['frames']:5d} fr  {row['colours']}  cycle {plan.get('cycle_s', '-')}  "
              f"coh {plan.get('coherence', '-')}  phases {row.get('phases_s')}", flush=True)
        if "held_out_60" in row:
            ho = row["held_out_60"]
            print(f"    held-out 60%: abstained {ho['abstained']}  median err {ho['median_err_s']}  "
                  f"p90 {ho['p90_err_s']}  wrong colour {ho['wrong_colour']}  baseline {ho['baseline_median_err_s']}")
    if results:
        out = sorted(a.runs)[0].parent / "summary.json"
        out.write_text(json.dumps(results, indent=1), encoding="utf-8")
        print(f"-> {out}")


if __name__ == "__main__":
    main()
