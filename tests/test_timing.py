import pytest

from tests.simulate import camera_sightings, fixed_time_colour
from timing.events import Sighting, clean, to_events
from timing.plans import build_plan, estimate_cycle, period_key
from timing.predict import predict

T0 = 1_765_000_000.0  # a fixed unix time for repeatable tests
TRUE = dict(cycle=120.0, green=45.0, amber=3.0, offset=17.0)


def true_change(t, cycle, green, amber, offset):
    """Seconds until the true colour changes, by brute force."""
    c = fixed_time_colour(t, cycle, green, amber, offset)
    dt = 0.0
    while fixed_time_colour(t + dt, cycle, green, amber, offset) == c:
        dt += 0.05
    return c, dt


def test_clean_drops_single_frame_flicker():
    s = [Sighting(0, "red"), Sighting(3, "red"), Sighting(6, "green"), Sighting(9, "red"), Sighting(12, "red")]
    assert [x.colour for x in clean(s)] == ["red"] * 4


def test_cycle_found_despite_missed_cycles():
    starts = [T0 + 17 + k * 120 for k in range(40) if k % 3 != 1]  # a third of cycles missed
    cycle, r = estimate_cycle(starts)
    assert cycle == pytest.approx(120, abs=0.2) and r > 0.99


def test_shortest_cycle_preferred_over_multiples():
    starts = [T0 + k * 90 for k in range(30)]
    assert estimate_cycle(starts)[0] == pytest.approx(90, abs=0.2)


def test_plan_from_sparse_noisy_camera():
    s = camera_sightings(T0, 3 * 3600, **TRUE)  # 3 hours, frame every ~3 s, drops and misreads
    plan = build_plan(to_events(s))
    assert plan.cycle_s == pytest.approx(120, abs=0.5)
    assert plan.green_s == pytest.approx(45, abs=2.5)
    assert plan.sample_count > 60


@pytest.mark.parametrize("countdown,tolerance", [(False, 3.0), (True, 1.5)])
def test_prediction_error_within_target(countdown, tolerance):
    s = camera_sightings(T0, 3 * 3600, countdown=countdown, **TRUE)
    events = to_events(s)
    plan = build_plan(events)
    errors = []
    for k in range(200):
        now = T0 + 3 * 3600 - 600 + k * 2.9
        p = predict(plan, [e for e in events if e.t <= now], now)
        colour, left = true_change(now, **TRUE)
        if p.colour == colour:
            errors.append(abs(p.seconds_left - left))
        else:
            errors.append(99)  # wrong colour counts as a large error
    errors.sort()
    assert errors[len(errors) // 2] <= tolerance        # median
    assert errors[int(len(errors) * 0.9)] <= 2 * tolerance + 2


def test_police_control_gives_no_prediction():
    s = camera_sightings(T0, 3 * 3600, police_from=T0 + 2.5 * 3600, **TRUE)
    events = to_events(s)
    plan = build_plan([e for e in events if e.t < T0 + 2.5 * 3600])
    p = predict(plan, events, T0 + 3 * 3600)
    assert p.confidence == "none" and p.colour == "unknown"


def test_period_key_bangkok_time():
    # 2026-12-08 07:30 Bangkok is a Tuesday
    assert period_key(1_796_603_400.0) == "weekday-07"


def test_heldout_evaluation_beats_naive_baseline():
    from timing.evaluate import evaluate
    s = camera_sightings(T0, 3 * 3600, frame_every=1.0, **TRUE)
    sc = evaluate(s, train=0.6)
    assert sc.plan["cycle_s"] == pytest.approx(120, abs=0.5)
    assert sc.median_err_s < 2.0 < sc.baseline_median_err_s
    assert sc.wrong_colour < 0.05


def test_plan_from_few_cycles_gives_no_prediction():
    # 10 minutes of a clean light is only 5 cycles: not enough to claim the timing is fixed
    s = camera_sightings(T0, 600, frame_every=1.0, dropout=0.0, misread=0.0, **TRUE)
    events = to_events(s)
    plan = build_plan(events)
    p = predict(plan, events, T0 + 600)
    assert plan.sample_count < 10 and p.confidence == "none" and "cycles seen" in p.reason
