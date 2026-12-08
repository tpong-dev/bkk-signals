"""Turn raw sightings into phase-change events.

A sighting is what the vision model saw in one frame:
    Sighting(t=unix seconds, colour='red'|'amber'|'green'|'off'|'unknown',
             confidence=0..1, countdown=seconds shown or None)

Public cameras often refresh only every few seconds, so a colour change happened somewhere
between the last frame of the old colour and the first frame of the new one. We place the
event at the midpoint and record the half-gap as its uncertainty. A readable countdown beats
that: a frame showing "12" at time t means the phase ends at t + 12 (to within ~1 s).
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

COLOURS = ("red", "amber", "green")


@dataclass(frozen=True)
class Sighting:
    t: float
    colour: str
    confidence: float = 1.0
    countdown: float | None = None


@dataclass(frozen=True)
class PhaseEvent:
    t: float               # best estimate of the change moment (unix seconds)
    from_colour: str
    to_colour: str
    uncertainty_s: float   # half-width of the window the change happened in
    source: str = "camera"


def clean(sightings: list[Sighting], min_conf: float = 0.5, min_run: int = 2) -> list[Sighting]:
    """Drop low-confidence frames and single-frame flips (flicker, misreads).

    A colour must appear in at least `min_run` consecutive frames to count, unless it is
    backed by a countdown reading.
    """
    s = sorted((x for x in sightings if x.colour in COLOURS and x.confidence >= min_conf), key=lambda x: x.t)
    out: list[Sighting] = []
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1].colour == s[i].colour:
            j += 1
        run = s[i:j + 1]
        # Amber is short (~3 s) and often caught in one frame only. Keep a lone amber frame
        # when it sits in the legal place: after green, before red.
        legal_amber = (run[0].colour == "amber" and i > 0 and j + 1 < len(s)
                       and s[i - 1].colour == "green" and s[j + 1].colour == "red")
        if len(run) >= min_run or legal_amber or any(x.countdown is not None for x in run):
            out.extend(run)
        i = j + 1
    return out


def to_events(sightings: list[Sighting], max_gap_s: float = 15.0, **clean_kw) -> list[PhaseEvent]:
    """Detect colour changes. Gaps longer than max_gap_s (camera outage) break the chain,
    because we cannot tell how many changes were missed in between."""
    s = clean(sightings, **clean_kw)
    events: list[PhaseEvent] = []
    for a, b in zip(s, s[1:]):
        if a.colour == b.colour:
            continue
        gap = b.t - a.t
        if gap > max_gap_s:
            continue
        events.append(PhaseEvent(t=(a.t + b.t) / 2, from_colour=a.colour, to_colour=b.colour,
                                 uncertainty_s=gap / 2))
    return _refine_with_countdowns(s, events)


def _refine_with_countdowns(s: list[Sighting], events: list[PhaseEvent]) -> list[PhaseEvent]:
    """If countdown readings exist for the phase that ended at an event, use them:
    each reading predicts end = t + countdown; the median is a far tighter estimate."""
    refined = []
    for ev in events:
        ends = [x.t + x.countdown for x in s
                if x.countdown is not None and x.colour == ev.from_colour
                and ev.t - 200 < x.t <= ev.t + ev.uncertainty_s
                and abs(x.t + x.countdown - ev.t) <= ev.uncertainty_s + 2]
        if len(ends) >= 2:
            refined.append(PhaseEvent(t=median(ends), from_colour=ev.from_colour, to_colour=ev.to_colour,
                                      uncertainty_s=min(ev.uncertainty_s, 1.0), source=ev.source))
        else:
            refined.append(ev)
    return refined
