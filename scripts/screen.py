"""Screen many cameras for fixed-time lights, then record the best ones for longer.

Stage 1: record a few minutes from every camera (a few at a time), find red/green lamps with
vision.discover, and rank cameras by how well their green starts fit one cycle length.
Stage 2: record the top cameras for longer and run the held-out evaluation on each.

Raw frames stay under --out (git-ignored data/). Only summary.json and the printed table are
meant to be shared.

    python scripts/screen.py --cameras data/longdo_cameras.json --at 09:00 --minutes 5 --long-minutes 45
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from ingest.cameras import load_cameras  # noqa: E402
from ingest.geo import in_bbox  # noqa: E402
from timing.evaluate import evaluate  # noqa: E402
from timing.events import to_events  # noqa: E402
from timing.plans import build_plan  # noqa: E402
from vision.discover import find_candidates, load_frames, sightings  # noqa: E402

BKK = timezone(timedelta(hours=7))
FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def wait_until(hhmm: str | None) -> None:
    if not hhmm:
        return
    h, m = map(int, hhmm.split(":"))
    now = datetime.now(BKK)
    target = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if target <= now:
        return  # already past: start now
    print(f"waiting until {target:%Y-%m-%d %H:%M} Bangkok time", flush=True)
    time.sleep((target - now).total_seconds())


def record(cams: list[dict], seconds: int, root: pathlib.Path) -> dict[str, float]:
    """Record all cams in parallel at 1 fps. Returns camera id -> unix time of the first frame."""
    procs, starts = [], {}
    for c in cams:
        d = root / c["source_id"].replace("/", "_")
        d.mkdir(parents=True, exist_ok=True)
        url = c.get("stream_url") or c.get("still_url")
        starts[c["source_id"]] = time.time()
        procs.append(subprocess.Popen([FFMPEG, "-loglevel", "error", "-y", "-rw_timeout", "15000000", "-i", url,
                                       "-t", str(seconds), "-vf", "fps=1", str(d / "f%05d.png")],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    deadline = time.time() + seconds + 120
    for p in procs:
        try:
            p.wait(timeout=max(1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            p.kill()
    return starts


def analyse(folder: pathlib.Path, start: float, expected: int, top: int = 3) -> dict:
    """Find lamp candidates in a folder of frames and score each one's cycle fit."""
    frames = load_frames(folder)
    row = {"frames": len(frames), "status": "ok", "candidates": []}
    if len(frames) < max(30, expected // 2):
        row["status"] = "dead or stalled stream"
        return row
    times = [start + i for i in range(len(frames))]
    for c in find_candidates(frames, top=top):
        s = sightings(frames, times, c)
        cand = {**asdict(c), "plan": None, "sightings": [asdict(x) for x in s]}
        try:
            p = build_plan(to_events(s))
            cand["plan"] = {"cycle_s": p.cycle_s, "green_s": p.green_s, "coherence": p.coherence,
                            "spread_s": p.spread_s, "green_starts": p.sample_count}
        except ValueError as e:
            cand["plan_error"] = str(e)
        row["candidates"].append(cand)
    if not row["candidates"]:
        row["status"] = "no red/green alternation"
    return row


def best(row: dict) -> dict | None:
    with_plan = [c for c in row["candidates"] if c["plan"]]
    if with_plan:
        return max(with_plan, key=lambda c: (c["plan"]["coherence"], c["score"]))
    return max(row["candidates"], key=lambda c: c["score"]) if row["candidates"] else None


def summary_line(cid: str, name: str, row: dict) -> str:
    b = best(row)
    if not b:
        return f"{cid:22s} {row['frames']:5d} fr  {row['status']:28s} {name[:40]}"
    p = b["plan"] or {}
    return (f"{cid:22s} {row['frames']:5d} fr  score {b['score']:.4f}  red {b['red_share']:.2f} green {b['green_share']:.2f}"
            f"  cycle {p.get('cycle_s', '-')}  coh {p.get('coherence', '-')}  n {p.get('green_starts', '-')}  {name[:40]}")


def slim(row: dict) -> dict:
    """Summary without per-second readings."""
    return {**row, "candidates": [{k: v for k, v in c.items() if k != "sightings"} for c in row["candidates"]]}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cameras", type=pathlib.Path, required=True)
    ap.add_argument("--source", default="longdo")
    ap.add_argument("--at", help="HH:MM Bangkok time to start (waits if in the future)")
    ap.add_argument("--minutes", type=float, default=5)
    ap.add_argument("--batch", type=int, default=5, help="cameras recorded at once")
    ap.add_argument("--long-minutes", type=float, default=45)
    ap.add_argument("--long-top", type=int, default=4)
    ap.add_argument("--only", help="comma-separated camera ids")
    ap.add_argument("--out", type=pathlib.Path)
    a = ap.parse_args()

    cams = [c for c in load_cameras(a.cameras, a.source) if in_bbox(c["lat"], c["lon"])]
    if a.only:
        want = set(a.only.split(","))
        cams = [c for c in cams if c["source_id"] in want]
    names = {c["source_id"]: c["name"] for c in cams}
    wait_until(a.at)
    out = a.out or pathlib.Path("data/screen") / datetime.now(BKK).strftime("%Y%m%d-%H%M")
    out.mkdir(parents=True, exist_ok=True)
    print(f"stage 1: {len(cams)} cameras, {a.minutes} min each, {a.batch} at a time -> {out}", flush=True)

    secs = int(a.minutes * 60)
    rows: dict[str, dict] = {}
    for i in range(0, len(cams), a.batch):
        group = cams[i:i + a.batch]
        starts = record(group, secs, out / "short")
        for c in group:
            cid = c["source_id"]
            rows[cid] = analyse(out / "short" / cid.replace("/", "_"), starts[cid], secs)
            rows[cid]["started"] = datetime.fromtimestamp(starts[cid], BKK).isoformat(timespec="seconds")
            print(summary_line(cid, names[cid], rows[cid]), flush=True)
    (out / "stage1.json").write_text(json.dumps({k: slim(v) for k, v in rows.items()}, ensure_ascii=False, indent=1),
                                     encoding="utf-8")

    def rank(cid: str):
        b = best(rows[cid])
        return (b["plan"]["coherence"] if b and b["plan"] else 0.0, b["score"] if b else 0.0)

    ranked = [cid for cid in sorted(rows, key=rank, reverse=True) if best(rows[cid])][:a.long_top]
    if not ranked or a.long_minutes <= 0:
        print("stage 2 skipped: no camera showed red/green alternation" if not ranked else "stage 2 skipped")
        return
    long_secs = int(a.long_minutes * 60)
    print(f"stage 2: {ranked}, {a.long_minutes} min each", flush=True)
    starts = record([c for c in cams if c["source_id"] in ranked], long_secs, out / "long")
    results = {}
    for cid in ranked:
        row = analyse(out / "long" / cid.replace("/", "_"), starts[cid], long_secs)
        (out / "long" / f"{cid.replace('/', '_')}.json").write_text(json.dumps(row), encoding="utf-8")
        evals = []
        for c in row["candidates"]:
            if not c["plan"]:
                continue
            from timing.events import Sighting
            try:
                evals.append({"box": [c["x"], c["y"], c["w"], c["h"]],
                              **asdict(evaluate([Sighting(**x) for x in c["sightings"]], train=0.6))})
            except ValueError as e:
                evals.append({"box": [c["x"], c["y"], c["w"], c["h"]], "error": str(e)})
        results[cid] = {"name": names[cid], **slim(row), "evaluation": evals}
        print(summary_line(cid, names[cid], row), flush=True)
        for e in evals:
            print("    ", e, flush=True)
    (out / "stage2.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"done -> {out}", flush=True)


if __name__ == "__main__":
    main()
