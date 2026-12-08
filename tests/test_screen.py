"""The screening script's analysis step on synthetic frames."""
import importlib.util
import pathlib

import cv2

from tests.test_discover import CYCLE, scene

spec = importlib.util.spec_from_file_location("screen", pathlib.Path(__file__).parents[1] / "scripts" / "screen.py")
screen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen)


def test_analyse_finds_cycle_in_folder(tmp_path):
    for i, f in enumerate(scene(800)):
        cv2.imwrite(str(tmp_path / f"f{i:05d}.png"), f)
    row = screen.analyse(tmp_path, start=0.0, expected=800)
    b = screen.best(row)
    assert row["status"] == "ok" and abs(b["plan"]["cycle_s"] - CYCLE) < 0.5 and b["plan"]["coherence"] > 0.9


def test_analyse_flags_dead_stream(tmp_path):
    assert screen.analyse(tmp_path, start=0.0, expected=300)["status"] == "dead or stalled stream"
