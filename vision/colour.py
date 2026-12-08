"""Baseline light-colour reader: no training needed.

Given a frame and a region of interest (ROI) drawn once per camera around the signal head,
find which lamp is lit by counting bright, saturated pixels in red / amber / green hue bands.
It is the Phase 1 tool: enough to log phase changes from cameras where the light is
clearly visible, before the YOLO model exists. Later the YOLO detector finds the ROI
automatically and this function still classifies the colour.

Usage:
    python -m vision.colour frame.jpg --roi 412,88,30,70
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass

import cv2
import numpy as np

# OpenCV hue runs 0..179. Red wraps around 0.
BANDS = {
    "red": [(0, 10), (165, 179)],
    "amber": [(11, 32)],
    "green": [(40, 100)],
}


@dataclass
class ColourReading:
    colour: str          # 'red' | 'amber' | 'green' | 'off'
    confidence: float    # 0..1
    lit_fraction: float  # share of ROI pixels that are lit


def read_colour(frame_bgr: np.ndarray, roi: tuple[int, int, int, int] | None = None,
                min_sat: int = 90, min_val: int = 150, min_lit: float = 0.01) -> ColourReading:
    if roi:
        x, y, w, h = roi
        frame_bgr = frame_bgr[y:y + h, x:x + w]
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    lit = (sat >= min_sat) & (val >= min_val)
    total = hue.size
    counts = {}
    for name, ranges in BANDS.items():
        m = np.zeros_like(lit)
        for lo, hi in ranges:
            m |= (hue >= lo) & (hue <= hi)
        counts[name] = int((m & lit).sum())
    lit_n = sum(counts.values())
    if lit_n / total < min_lit:
        return ColourReading("off", 1.0 - lit_n / (total * min_lit), lit_n / total)
    best = max(counts, key=counts.get)
    return ColourReading(best, counts[best] / lit_n, lit_n / total)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--roi", help="x,y,w,h around the signal head")
    a = ap.parse_args()
    img = cv2.imread(a.image)
    if img is None:
        raise SystemExit(f"cannot read {a.image}")
    roi = tuple(int(v) for v in a.roi.split(",")) if a.roi else None
    print(read_colour(img, roi))


if __name__ == "__main__":
    main()
