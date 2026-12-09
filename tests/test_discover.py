"""Lamp discovery on a synthetic low-resolution night scene."""
import random

import cv2
import numpy as np
import pytest

from tests.simulate import fixed_time_colour
from timing.events import to_events
from timing.plans import build_plan
from vision.discover import find_candidates, sightings

W, H = 352, 288
HEAD = (230, 60)            # signal head position (x, y of the red lamp)
CYCLE, GREEN, AMBER, OFFSET = 90.0, 35.0, 3.0, 11.0
BGR = {"red": (0, 0, 255), "amber": (0, 170, 255), "green": (80, 255, 0)}


def scene(n_frames: int, seed: int = 0) -> list[np.ndarray]:
    rnd = random.Random(seed)
    nprnd = np.random.default_rng(seed)
    base = nprnd.integers(10, 40, (H, W, 3), dtype=np.uint8)
    frames = []
    for t in range(n_frames):
        f = cv2.add(base, nprnd.integers(0, 15, (H, W, 3), dtype=np.uint8))
        cv2.circle(f, (60, 40), 6, (120, 220, 255), -1)          # steady sodium street light
        colour = fixed_time_colour(float(t), CYCLE, GREEN, AMBER, OFFSET)
        x, y = HEAD
        dy = {"red": 0, "amber": 3, "green": 6}[colour]
        cv2.circle(f, (x, y + dy), 1, BGR[colour], -1)             # a lamp only ~3 px across
        for _ in range(rnd.randint(0, 4)):                         # passing tail lights
            cv2.circle(f, (rnd.randint(0, W - 1), rnd.randint(150, H - 1)), 2, (0, 0, 230), -1)
        frames.append(f)
    return frames


@pytest.fixture(scope="module")
def frames():
    return scene(1200)


def test_signal_head_is_the_top_candidate(frames):
    c = find_candidates(frames, top=3)[0]
    assert c.x <= HEAD[0] <= c.x + c.w and c.y <= HEAD[1] <= c.y + c.h
    assert 0.3 < c.red_share < 0.8 and 0.2 < c.green_share < 0.6


def test_discovered_lamp_recovers_the_cycle(frames):
    c = find_candidates(frames, top=1)[0]
    s = sightings(frames, [float(t) for t in range(len(frames))], c)
    plan = build_plan(to_events(s))
    assert plan.cycle_s == pytest.approx(CYCLE, abs=0.5)
    assert plan.green_s == pytest.approx(GREEN, abs=2.0)


def test_no_candidates_without_a_signal():
    rng = np.random.default_rng(1)
    still = [rng.integers(10, 40, (H, W, 3), dtype=np.uint8) for _ in range(60)]
    assert find_candidates(still) == []


def test_passing_train_is_not_a_lamp():
    # a green carriage with red tail lights crosses the view every 60 s: it alternates
    # colours at each pixel, but each pixel is lit only briefly
    rng = np.random.default_rng(2)
    frames = []
    for t in range(600):
        f = rng.integers(10, 40, (H, W, 3), dtype=np.uint8)
        x = (t % 60) * 8 - 60
        cv2.rectangle(f, (x, 100), (x + 50, 110), BGR["green"], -1)
        cv2.rectangle(f, (x + 50, 100), (x + 56, 110), BGR["red"], -1)
        frames.append(f)
    assert find_candidates(frames) == []
