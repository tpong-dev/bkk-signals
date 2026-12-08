"""Draw a colour timeline (one pixel column per second) from vision.discover output,
with the fitted plan's predicted colours underneath. Uses only readings, never frames, so
the figure is safe to publish.

    python scripts/plot_timeline.py data/clips/0072long.json docs/img/0072_timeline.png --train 0.6
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import cv2
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from timing.events import Sighting, to_events  # noqa: E402
from timing.plans import build_plan  # noqa: E402
from timing.predict import predict  # noqa: E402

BGR = {"red": (60, 60, 220), "amber": (40, 170, 245), "green": (120, 200, 60), "off": (235, 235, 235),
       "unknown": (200, 200, 200)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("result", type=pathlib.Path)
    ap.add_argument("out", type=pathlib.Path)
    ap.add_argument("--candidate", type=int, default=0)
    ap.add_argument("--train", type=float, default=0.6)
    ap.add_argument("--row", type=int, default=600, help="seconds per row")
    a = ap.parse_args()

    cand = json.loads(a.result.read_text(encoding="utf-8"))["candidates"][a.candidate]
    s = [Sighting(**x) for x in cand["sightings"]]
    t0 = s[0].t
    split = t0 + a.train * (s[-1].t - t0)
    events = to_events(s)
    plan = build_plan([e for e in events if e.t < split])

    n = len(s)
    rows = (n + a.row - 1) // a.row
    band, gap = 18, 10
    img = np.full((rows * (2 * band + gap) + gap, a.row + 20, 3), 255, np.uint8)
    for i, x in enumerate(s):
        r, c = divmod(i, a.row)
        y = gap + r * (2 * band + gap)
        img[y:y + band, 10 + c] = BGR.get(x.colour, BGR["off"])
        if x.t >= split:
            p = predict(plan, [e for e in events if e.t <= x.t], x.t)
            img[y + band + 2:y + 2 * band, 10 + c] = BGR.get(p.colour, BGR["unknown"])
        if abs(x.t - split) < 0.5:
            img[y - 4:y + 2 * band + 4, 10 + c] = (0, 0, 0)
    img = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(a.out), img)
    print(f"{n} s, plan cycle {plan.cycle_s} s -> {a.out}")


if __name__ == "__main__":
    main()
