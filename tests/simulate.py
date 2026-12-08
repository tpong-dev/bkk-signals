"""Simulated traffic lights for tests and demos, so the timing engine can be developed
before any real camera data exists."""
from __future__ import annotations

import random

from timing.events import Sighting


def fixed_time_colour(t: float, cycle: float, green: float, amber: float, offset: float) -> str:
    pos = (t - offset) % cycle
    return "green" if pos < green else "amber" if pos < green + amber else "red"


def camera_sightings(t_start: float, duration: float, *, cycle=120.0, green=45.0, amber=3.0, offset=17.0,
                     frame_every=3.0, jitter=0.4, dropout=0.05, misread=0.02, countdown=False,
                     police_from: float | None = None, seed=1) -> list[Sighting]:
    """Frames from a camera that refreshes every `frame_every` s (± jitter), drops some frames,
    and misreads a few. If police_from is set, timing becomes erratic after that moment."""
    rnd = random.Random(seed)
    out, t = [], t_start
    police_cycle_starts = []
    if police_from is not None:
        x = police_from
        while x < t_start + duration + 300:
            police_cycle_starts.append(x)
            x += rnd.uniform(60, 240)       # an officer holding each phase as traffic demands
    while t < t_start + duration:
        t += frame_every + rnd.uniform(-jitter, jitter)
        if rnd.random() < dropout:
            continue
        if police_from is not None and t >= police_from:
            k = max(i for i, s in enumerate(police_cycle_starts) if s <= t)
            length = police_cycle_starts[k + 1] - police_cycle_starts[k]
            pos = t - police_cycle_starts[k]
            colour = "green" if pos < length * 0.45 else "amber" if pos < length * 0.45 + 3 else "red"
            cd = None
        else:
            colour = fixed_time_colour(t, cycle, green, amber, offset)
            pos = (t - offset) % cycle
            end = green if colour == "green" else green + amber if colour == "amber" else cycle
            cd = round(end - pos) if countdown and colour != "amber" else None
        if rnd.random() < misread:
            colour = rnd.choice(["red", "green", "amber"])
            cd = None
        out.append(Sighting(t=t, colour=colour, confidence=rnd.uniform(0.7, 1.0), countdown=cd))
    return out
