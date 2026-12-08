"""Held-out evaluation on a real recording.

Fit a cycle plan on the first part of a recording, then at every later frame ask
`predict()` for the colour and seconds left, and compare with what the camera went on to
show. Ground truth is the observed next change, so it is only as good as the frame rate
(about ±0.5 s at 1 fps).

A naive baseline answers "seconds left" with half the typical length of the current colour,
i.e. what you would guess knowing the light's habits but not where in the cycle it is.

Usage:
    python -m timing.evaluate data/clips/0072long.json --candidate 0 --train 0.6
"""
from __future__ import annotations

import argparse
import json
import pathlib
from dataclasses import dataclass
from statistics import median

from timing.events import Sighting, clean, to_events
from timing.plans import build_plan
from timing.predict import predict


@dataclass
class Score:
    n: int                       # held-out frames the predictor answered
    abstained: float             # share of held-out frames where it said "no prediction"
    median_err_s: float | None
    p90_err_s: float | None
    wrong_colour: float | None
    baseline_median_err_s: float | None
    confidence: dict
    plan: dict


def _phase_lengths(events, colour: str) -> list[float]:
    starts = [e.t for e in events if e.to_colour == colour]
    ends = [e.t for e in events if e.from_colour == colour]
    out = []
    for s in starts:
        nxt = next((e for e in ends if e > s), None)
        if nxt is not None:
            out.append(nxt - s)
    return out


def evaluate(sightings: list[Sighting], train: float = 0.6) -> Score:
    s = clean(sightings)
    t0, t1 = s[0].t, s[-1].t
    split = t0 + train * (t1 - t0)
    events = to_events(sightings)
    plan = build_plan([e for e in events if e.t < split])
    typical = {c: median(_phase_lengths([e for e in events if e.t < split], c) or [plan.cycle_s / 2])
               for c in ("red", "green")}

    errs, base, wrong = [], [], 0
    conf = {"high": 0, "medium": 0, "none": 0}
    for x in s:
        if x.t < split or x.colour not in ("red", "green"):
            continue
        nxt = next((e for e in events if e.t > x.t and e.from_colour == x.colour), None)
        if nxt is None:
            continue                       # recording ends before this phase does
        true_left = nxt.t - x.t
        p = predict(plan, [e for e in events if e.t <= x.t], x.t)
        conf[p.confidence] += 1
        if p.confidence == "none":
            continue
        if p.colour != x.colour:
            wrong += 1
            continue
        errs.append(abs(p.seconds_left - true_left))
        base.append(abs(typical[x.colour] / 2 - true_left))
    n = len(errs) + wrong
    total = sum(conf.values())
    if total == 0:
        raise ValueError("no scorable frames in the held-out part")
    errs.sort()
    return Score(n=n, abstained=round(conf["none"] / total, 3),
                 median_err_s=round(median(errs), 2) if errs else None,
                 p90_err_s=round(errs[int(0.9 * (len(errs) - 1))], 2) if errs else None,
                 wrong_colour=round(wrong / n, 3) if n else None,
                 baseline_median_err_s=round(median(base), 2) if base else None,
                 confidence=conf, plan={"cycle_s": plan.cycle_s, "green_s": plan.green_s,
                                        "coherence": plan.coherence, "spread_s": plan.spread_s,
                                        "green_starts": plan.sample_count})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("result", type=pathlib.Path, help="JSON written by vision.discover --out")
    ap.add_argument("--candidate", type=int, default=0)
    ap.add_argument("--train", type=float, default=0.6)
    a = ap.parse_args()
    cand = json.loads(a.result.read_text(encoding="utf-8"))["candidates"][a.candidate]
    s = [Sighting(**x) for x in cand["sightings"]]
    print(evaluate(s, a.train))


if __name__ == "__main__":
    main()
