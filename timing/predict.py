"""Predict the current phase and seconds until it changes.

Inputs: a CyclePlan, the recent phase events for that approach, and the time now.
The latest observed green start re-anchors the plan (clocks and plans drift), and the last
few green starts are checked against the plan to catch police manual control or adaptive
behaviour, in which case we say "no prediction" instead of guessing.
"""
from __future__ import annotations

from dataclasses import dataclass

from timing.events import PhaseEvent
from timing.plans import CyclePlan


@dataclass
class Prediction:
    colour: str                 # 'green' | 'amber' | 'red' | 'unknown'
    seconds_left: float | None  # until this colour ends
    next_colour: str | None
    confidence: str             # 'high' | 'medium' | 'none'
    reason: str


def _wrap(x: float, cycle: float) -> float:
    return ((x + cycle / 2) % cycle) - cycle / 2


def plan_health(plan: CyclePlan, events: list[PhaseEvent], now: float, window_s: float = 900) -> tuple[str, float]:
    """Compare recent green starts with the plan. Returns (status, worst deviation in s)."""
    recent = [e.t for e in events if e.from_colour == "red" and e.to_colour == "green" and now - window_s <= e.t <= now]
    if len(recent) < 2:
        return "unverified", 0.0
    # deviation of each recent green start from the plan's schedule
    devs = [abs(_wrap(t - plan.offset_s, plan.cycle_s)) for t in recent]
    bad = [d for d in devs if d > 10]
    worst = max(devs)
    # one odd event is usually a misread; several mean the schedule really changed
    if len(bad) >= 2 and len(bad) / len(devs) >= 0.34:
        return "broken", worst          # police manual / adaptive / plan change
    return "ok", worst


def _consistent(plan: CyclePlan, t: float, tol: float = 10.0) -> bool:
    return abs(_wrap(t - plan.offset_s, plan.cycle_s)) <= tol


def predict(plan: CyclePlan, events: list[PhaseEvent], now: float) -> Prediction:
    status, worst = plan_health(plan, events, now)
    if status == "broken":
        return Prediction("unknown", None, None, "none",
                          f"recent cycles deviate {worst:.0f} s from plan (police control or adaptive?)")

    # anchor on the latest green start that agrees with the plan (skips misread events)
    starts = [e for e in events if e.from_colour == "red" and e.to_colour == "green" and e.t <= now
              and _consistent(plan, e.t)]
    anchor = max(starts, key=lambda e: e.t) if starts else None
    if anchor is not None:
        pos = (now - anchor.t) % plan.cycle_s
        age = now - anchor.t
        anchor_unc = anchor.uncertainty_s
    else:
        pos = plan.phase_at(now)
        age = float("inf")
        anchor_unc = plan.spread_s

    g, a = plan.green_s, plan.amber_s
    if pos < g:
        colour, left, nxt = "green", g - pos, "amber"
    elif pos < g + a:
        colour, left, nxt = "amber", g + a - pos, "red"
    else:
        colour, left, nxt = "red", plan.cycle_s - pos, "green"

    # expected error: anchor uncertainty + plan spread + drift that grows with anchor age
    drift = 0.0 if age == float("inf") else age / plan.cycle_s * max(plan.spread_s, 0.2)
    expected_err = anchor_unc + plan.spread_s + drift
    if plan.sample_count >= 50 and plan.coherence >= 0.9 and age < 300 and expected_err <= 3:
        conf = "high"
    elif plan.sample_count >= 10 and plan.coherence >= 0.7 and expected_err <= 8:
        conf = "medium"
    else:
        conf = "none"
    if plan.sample_count < 10:
        reason_prefix = f"only {plan.sample_count} cycles seen; "
    else:
        reason_prefix = ""
    reason = reason_prefix + f"anchor {age:.0f}s old, expected error ±{expected_err:.1f}s, plan from {plan.sample_count} cycles"
    return Prediction(colour, round(left, 1), nxt, conf, reason)
