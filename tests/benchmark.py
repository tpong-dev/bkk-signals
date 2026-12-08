"""Accuracy benchmark on simulated cameras: python -m tests.benchmark"""
from tests.simulate import camera_sightings
from tests.test_timing import T0, TRUE, true_change
from timing.events import to_events
from timing.plans import build_plan
from timing.predict import predict

def run(label, frame_every, countdown, seeds=range(1, 11)):
    errs, wrong, conf = [], 0, {"high": 0, "medium": 0, "none": 0}
    for seed in seeds:
        s = camera_sightings(T0, 3 * 3600, frame_every=frame_every, countdown=countdown, seed=seed, **TRUE)
        ev = to_events(s); plan = build_plan(ev)
        for k in range(200):
            now = T0 + 3 * 3600 - 600 + k * 2.9
            p = predict(plan, [e for e in ev if e.t <= now], now); conf[p.confidence] += 1
            c, left = true_change(now, **TRUE)
            if p.colour != c: wrong += 1
            else: errs.append(abs(p.seconds_left - left))
    errs.sort(); n = len(errs) + wrong
    print(f"{label:38s} median {errs[len(errs)//2]:4.1f}s  p90 {errs[int(len(errs)*.9)]:4.1f}s  "
          f"wrong colour {100*wrong/n:4.1f}%  confidence {conf}")

run("camera every 3 s, no countdown", 3, False)
run("camera every 3 s, countdown read", 3, True)
run("camera every 6 s, no countdown", 6, False)
run("camera every 10 s, no countdown", 10, False)
run("camera every 10 s, countdown read", 10, True)
