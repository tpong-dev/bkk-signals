"""Record chosen cameras at 1 frame/s, reconnecting if a stream stalls.

Meant for unattended runs (Windows Task Scheduler, cron). No analysis: frames and start times
are saved for later, so a daytime run is kept even if the lamp is hard to see by day.

    python scripts/record.py --cameras data/longdo_cameras.json --only ITICM_BMAMI0188 --minutes 60
    python scripts/record.py ... --minutes 60 --until 22:00     # wait for a live feed

Some iTIC cameras publish in bursts: between bursts the HLS playlist freezes on one old
10-second clip, and ffmpeg sits on it. With --until, the playlist is checked every
--poll seconds and footage is recorded in --chunk-minute pieces only while new segments keep
appearing, until --minutes of live footage are saved or the --until time (Bangkok) passes.

Output: data/record/<camera>/<YYYYMMDD-HHMM>/segNN/f00001.png ... plus segments.json, a list of
{"dir", "start", "frames"} (start = unix time ffmpeg started; the first frame can be up to one
HLS segment, ~6 s, older). Frames are raw camera images: keep them local and delete them
within 7 days (see README, Privacy).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time
import urllib.request
from datetime import datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from ingest.cameras import load_cameras  # noqa: E402
from scripts.screen import BKK, record  # noqa: E402


def playlist_state(text: str) -> tuple[int, str] | None:
    """(media sequence, last segment name) of an HLS media playlist, or None if unreadable."""
    m = re.search(r"#EXT-X-MEDIA-SEQUENCE:(\d+)", text)
    segs = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    if not m or not segs:
        return None
    return int(m.group(1)), segs[-1]


def fetch_state(url: str) -> tuple[int, str] | None:
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            return playlist_state(r.read().decode("utf-8", "replace"))
    except Exception:  # network errors count as "not live"
        return None


def is_live(url: str, wait_s: float = 20) -> bool:
    """True if the playlist gains a new segment within wait_s (a frozen feed never does)."""
    a = fetch_state(url)
    if a is None:
        return False
    deadline = time.time() + wait_s
    while time.time() < deadline:
        time.sleep(4)
        b = fetch_state(url)
        if b is not None and b != a:
            return True
    return False


def until_ts(hhmm: str) -> float:
    now = datetime.now(BKK)
    h, m = map(int, hhmm.split(":"))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now:
        raise SystemExit(f"--until {hhmm} is already past")
    return t.timestamp()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cameras", type=pathlib.Path, required=True)
    ap.add_argument("--source", default="longdo")
    ap.add_argument("--only", required=True, help="camera id")
    ap.add_argument("--minutes", type=float, default=60, help="footage to save")
    ap.add_argument("--until", help="HH:MM Bangkok: wait for a live feed, give up at this time")
    ap.add_argument("--poll", type=float, default=120, help="seconds between checks while frozen")
    ap.add_argument("--chunk-minutes", type=float, default=10)
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("data/record"))
    a = ap.parse_args()

    cam = next((c for c in load_cameras(a.cameras, a.source) if c["source_id"] == a.only), None)
    if cam is None:
        raise SystemExit(f"camera {a.only} not in {a.cameras}")
    url = cam.get("stream_url") or cam.get("still_url")
    root = a.out / a.only.replace("/", "_") / datetime.now(BKK).strftime("%Y%m%d-%H%M")
    want = a.minutes * 60
    stop = until_ts(a.until) if a.until else time.time() + want
    got, segments = 0.0, []

    def stamp() -> str:
        return datetime.now(BKK).strftime("%H:%M:%S")

    while got < want - 30 and (left := stop - time.time()) > 30:
        if a.until and not is_live(url):
            print(f"{stamp()} feed frozen or down; next check in {a.poll:.0f} s", flush=True)
            time.sleep(min(a.poll, max(0, stop - time.time())))
            continue
        secs = int(min(want - got, left, a.chunk_minutes * 60 if a.until else left))
        seg = root / f"seg{len(segments) + 1:02d}"
        start = record([cam], secs, seg)[cam["source_id"]]
        made = seg / cam["source_id"].replace("/", "_")
        n = len(list(made.glob("f*.png")))
        got += n
        segments.append({"dir": str(made.relative_to(root)), "start": start, "frames": n})
        print(f"{stamp()} {seg.name}: {n} frames ({got / 60:.1f} of {want / 60:.0f} min)", flush=True)
        root.mkdir(parents=True, exist_ok=True)
        (root / "segments.json").write_text(json.dumps(segments, indent=1), encoding="utf-8")
        if n == 0 and not a.until:
            time.sleep(30)  # stream down: wait before reconnecting
    print(f"done -> {root} ({got / 60:.1f} min saved)")


if __name__ == "__main__":
    main()
