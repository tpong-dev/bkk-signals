"""Estimate a fixed-time cycle plan from phase-change events.

The key event is red -> green ("green start"). For a fixed-time signal these happen at
offset + k * cycle. Cameras miss some changes, so gaps between consecutive events can be
1, 2, 3... cycles long. Instead of averaging gaps we search for the cycle length that makes
all green starts line up (a circular-coherence periodogram), which is robust to misses.

Bangkok periods: plans differ by day type (weekday / saturday / sunday-holiday) and by hour.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median

from timing.events import PhaseEvent

BKK = timezone(timedelta(hours=7))


@dataclass
class CyclePlan:
    cycle_s: float
    green_s: float
    amber_s: float
    offset_s: float        # a real green-start timestamp (unix s) near the data; others = offset_s + k*cycle_s
    sample_count: int
    spread_s: float        # robust spread of green-start residuals (s)
    coherence: float       # 0..1, how well all green starts line up

    def phase_at(self, t: float) -> float:
        """Seconds since the last green start, per the plan."""
        return (t - self.offset_s) % self.cycle_s


def period_key(t: float, holidays: set[str] = frozenset()) -> str:
    d = datetime.fromtimestamp(t, BKK)
    day = "sunday" if d.strftime("%Y-%m-%d") in holidays or d.weekday() == 6 else \
          "saturday" if d.weekday() == 5 else "weekday"
    return f"{day}-{d.hour:02d}"


def coherence(times: list[float], cycle: float) -> tuple[float, float]:
    """Mean resultant length R (0..1) of event phases for a candidate cycle, and the mean phase."""
    c = sum(math.cos(2 * math.pi * t / cycle) for t in times)
    s = sum(math.sin(2 * math.pi * t / cycle) for t in times)
    n = len(times)
    r = math.hypot(c, s) / n
    mean_phase = (math.atan2(s, c) / (2 * math.pi) * cycle) % cycle
    return r, mean_phase


def rough_cycle(times: list[float], lo: float = 30.0, hi: float = 300.0, tol: float = 0.08) -> float:
    """Shortest gap that repeats. Green starts can never be closer than one cycle, so the
    shortest *repeated* gap is the cycle (longer gaps are missed cycles). Requiring repeats
    ignores the odd spurious gap from a misread."""
    ts = sorted(times)
    gaps = sorted(b - a for a, b in zip(ts, ts[1:]) if lo * (1 - tol) <= b - a <= hi * 3)
    need = max(3, int(0.1 * len(gaps)))
    for g in gaps:
        near = [x for x in gaps if abs(x - g) <= tol * g]
        if len(near) >= need:
            return median(near)
    raise ValueError("no repeating gap: not enough consecutive green starts observed")


def estimate_cycle(times: list[float], lo: float = 30.0, hi: float = 300.0) -> tuple[float, float]:
    """Return (cycle_s, coherence).

    Events line up for the true cycle but also for its divisors and multiples, so coherence
    alone is ambiguous. We take the rough cycle from repeated gaps, then refine it with the
    coherence search in a narrow window, which uses every event including those after misses.
    """
    if len(times) < 4:
        raise ValueError("need at least 4 green starts")
    t0 = min(times)
    rel = [t - t0 for t in times]  # keeps floating point sane
    c0 = rough_cycle(times, lo, hi)
    cands = [c0 * (1 + d / 2000) for d in range(-100, 101)]  # ±5% in 0.05% steps
    cycle, r = max(((c, coherence(rel, c)[0]) for c in cands), key=lambda x: x[1])
    fine = [cycle + d / 200 for d in range(-20, 21)]
    return max(((c, coherence(rel, c)[0]) for c in fine), key=lambda x: x[1])


def build_plan(events: list[PhaseEvent], amber_default: float = 3.0, **cycle_kw) -> CyclePlan:
    starts = sorted(e.t for e in events if e.from_colour == "red" and e.to_colour == "green")
    cycle, r = estimate_cycle(starts, **cycle_kw)
    t0 = starts[0]
    _, mean_phase = coherence([t - t0 for t in starts], cycle)
    # anchor on a real timestamp near the newest data: a tiny cycle-length error then only
    # matters per cycle elapsed since the anchor, not since 1970
    k = round((starts[-1] - (t0 + mean_phase)) / cycle)
    offset = t0 + mean_phase + k * cycle

    # residuals of each green start against the plan, wrapped to [-cycle/2, cycle/2)
    res = [((t - offset + cycle / 2) % cycle) - cycle / 2 for t in starts]
    med = median(res)
    spread = median(abs(x - med) for x in res) * 1.4826  # MAD -> ~std
    offset += med

    # green length: green start to the next green->amber (or green->red) change
    ends = sorted(e.t for e in events if e.from_colour == "green")
    greens = []
    for s in starts:
        nxt = next((e for e in ends if e > s), None)
        if nxt is not None and nxt - s < cycle:
            greens.append(nxt - s)
    green = median(greens) if greens else cycle / 2

    ambers = []
    amber_starts = sorted(e.t for e in events if e.to_colour == "amber")
    amber_ends = sorted(e.t for e in events if e.from_colour == "amber")
    for a in amber_starts:
        nxt = next((e for e in amber_ends if e > a), None)
        if nxt is not None and nxt - a < 10:
            ambers.append(nxt - a)
    amber = median(ambers) if ambers else amber_default

    return CyclePlan(cycle_s=round(cycle, 2), green_s=round(green, 1), amber_s=round(amber, 1),
                     offset_s=offset, sample_count=len(starts), spread_s=round(spread, 2), coherence=round(r, 3))
