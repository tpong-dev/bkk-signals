"""Find traffic-light lamps in a camera view from how they behave over time.

Public Bangkok cameras are low resolution (often 352x288) and look down a road, so a signal
head is only a few pixels. A detector trained on close-up dashcam images (S2TLD, YOLO) is
a poor fit, and drawing a box by hand for every camera does not scale.

The behaviour of a signal head gives it away instead: its red lamp and its green lamp sit a
few pixels apart, each one is either lit or dark for tens of seconds at a time, and they are
never lit together. So over a few minutes of frames, the brightness of red and green near a
lamp is strongly *anti-correlated*. Street lights, signs and tail lights do not do that.

Steps:
  1. per frame, mark pixels that are bright and saturated red, or bright and saturated green;
  2. blur each mask with a box about the size of a signal head, giving local red and green
     levels R(t) and G(t) for every pixel;
  3. score each pixel by -cov(R, G) over time: high where red goes on as green goes off;
  4. take the strongest separated peaks as signal-head candidates (regions of interest);
  5. read each candidate's colour in every frame -> Sightings for timing.events.

Usage:
    python -m vision.discover data/clips/0072 --start 1796755000 --fps 1 --out data/clips/0072.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
from dataclasses import asdict, dataclass

import cv2
import numpy as np

from timing.events import Sighting, to_events
from timing.plans import build_plan
from vision.colour import BANDS


@dataclass
class Candidate:
    x: int
    y: int
    w: int
    h: int
    score: float          # -cov(R, G); larger = clearer alternation
    red_share: float      # fraction of frames this region shows red
    green_share: float    # fraction of frames this region shows green


def _band_mask(hue: np.ndarray, name: str) -> np.ndarray:
    m = np.zeros(hue.shape, bool)
    for lo, hi in BANDS[name]:
        m |= (hue >= lo) & (hue <= hi)
    return m


def colour_masks(frame_bgr: np.ndarray, min_sat: int = 70, min_val: int = 120) -> dict[str, np.ndarray]:
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    lit = (sat >= min_sat) & (val >= min_val)
    return {c: _band_mask(hue, c) & lit for c in ("red", "amber", "green")}


def default_kernel(width: int) -> int:
    k = max(5, width // 40)
    return k + 1 - k % 2  # odd


def score_map(frames: list[np.ndarray], kernel: int | None = None, **mask_kw) -> tuple[np.ndarray, dict]:
    """Return the anti-correlation score per pixel and the blurred R/G stacks."""
    h, w = frames[0].shape[:2]
    k = kernel or default_kernel(w)
    R = np.empty((len(frames), h, w), np.float32)
    G = np.empty_like(R)
    for i, f in enumerate(frames):
        m = colour_masks(f, **mask_kw)
        R[i] = cv2.blur(m["red"].astype(np.float32), (k, k))
        # amber belongs to the green phase's end; count it with green so a head's "not red"
        # side is complete
        G[i] = cv2.blur((m["green"] | m["amber"]).astype(np.float32), (k, k))
    cov = ((R - R.mean(0)) * (G - G.mean(0))).mean(0)
    return np.maximum(0.0, -cov), {"R": R, "G": G, "kernel": k}


def find_candidates(frames: list[np.ndarray], top: int = 5, min_score: float = 2e-5, rel: float = 0.25,
                    min_share: float = 0.15, min_lit: float = 0.5,
                    kernel: int | None = None, **mask_kw) -> list[Candidate]:
    score, st = score_map(frames, kernel, **mask_kw)
    k = st["kernel"]
    s = score.copy()
    out: list[Candidate] = []
    best = float(s.max())
    while len(out) < top:
        y, x = np.unravel_index(int(s.argmax()), s.shape)
        v = float(s[y, x])
        if v < min_score or v < rel * best:
            break
        r = st["R"][:, y, x]
        g = st["G"][:, y, x]
        s[max(0, y - 3 * k):y + 3 * k + 1, max(0, x - 3 * k):x + 3 * k + 1] = 0  # suppress neighbours
        red_share, green_share = float((r > g).mean()), float((g > r).mean())
        # a lamp shows both colours for a fair share of the time (sunlit trees: ~93% green),
        # and something is lit most of the time (a passing train or car is lit only briefly)
        if min(red_share, green_share) < min_share or red_share + green_share < min_lit:
            continue
        out.append(Candidate(x=max(0, int(x) - k), y=max(0, int(y) - k), w=2 * k + 1, h=2 * k + 1, score=round(v, 6),
                             red_share=round(red_share, 3), green_share=round(green_share, 3)))
    return out


def read_roi(frame_bgr: np.ndarray, c: Candidate, min_pixels: int = 2, **mask_kw) -> tuple[str, float]:
    """Colour shown inside a candidate box: the colour with most lit pixels, or 'off'."""
    roi = frame_bgr[c.y:c.y + c.h, c.x:c.x + c.w]
    m = colour_masks(roi, **mask_kw)
    counts = {name: int(v.sum()) for name, v in m.items()}
    total = sum(counts.values())
    if total < min_pixels:
        return "off", 1.0
    best = max(counts, key=counts.get)
    return best, counts[best] / total


def sightings(frames: list[np.ndarray], times: list[float], c: Candidate, **mask_kw) -> list[Sighting]:
    out = []
    for f, t in zip(frames, times):
        colour, conf = read_roi(f, c, **mask_kw)
        out.append(Sighting(t=t, colour=colour, confidence=conf))
    return out


def load_frames(folder: pathlib.Path, max_width: int = 640) -> list[np.ndarray]:
    frames = []
    for p in sorted(folder.glob("*.png")) + sorted(folder.glob("*.jpg")):
        img = cv2.imread(str(p))
        if img is None:
            continue
        if img.shape[1] > max_width:
            scale = max_width / img.shape[1]
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        frames.append(img)
    return frames


def overlay(frame: np.ndarray, score: np.ndarray, cands: list[Candidate]) -> np.ndarray:
    heat = cv2.applyColorMap(cv2.normalize(score, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8), cv2.COLORMAP_INFERNO)
    out = cv2.addWeighted(frame, 0.6, heat, 0.4, 0)
    for i, c in enumerate(cands):
        cv2.rectangle(out, (c.x, c.y), (c.x + c.w, c.y + c.h), (255, 255, 255), 1)
        cv2.putText(out, str(i), (c.x, max(10, c.y - 2)), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (255, 255, 255), 1)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=pathlib.Path, help="frames in time order (png/jpg)")
    ap.add_argument("--start", type=float, default=0.0, help="unix time of the first frame")
    ap.add_argument("--fps", type=float, default=1.0)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--out", type=pathlib.Path, help="write candidates + sightings JSON here")
    args = ap.parse_args()

    frames = load_frames(args.folder)
    if len(frames) < 30:
        raise SystemExit(f"need at least 30 frames, found {len(frames)}")
    times = [args.start + i / args.fps for i in range(len(frames))]
    cands = find_candidates(frames, top=args.top)
    score, _ = score_map(frames)
    cv2.imwrite(str(args.folder.with_suffix(".overlay.png")), overlay(frames[len(frames) // 2], score, cands))
    result = {"frames": len(frames), "candidates": []}
    for i, c in enumerate(cands):
        s = sightings(frames, times, c)
        seq = "".join({"red": "R", "green": "G", "amber": "A", "off": "."}[x.colour] for x in s)
        print(f"#{i} box=({c.x},{c.y},{c.w},{c.h}) score={c.score} red={c.red_share} green={c.green_share}")
        print("   " + seq[:200])
        plan = None
        try:
            plan = build_plan(to_events(s))
            print(f"   plan: cycle {plan.cycle_s} s, green {plan.green_s} s, coherence {plan.coherence}, "
                  f"spread {plan.spread_s} s, from {plan.sample_count} green starts")
        except ValueError as e:
            print(f"   no plan yet: {e}")
        result["candidates"].append({**asdict(c), "plan": asdict(plan) if plan else None,
                                     "sightings": [asdict(x) for x in s]})
    if args.out:
        args.out.write_text(json.dumps(result), encoding="utf-8")
        print(f"-> {args.out}")


if __name__ == "__main__":
    main()
