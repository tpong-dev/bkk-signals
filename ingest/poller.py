"""Grab frames from matched cameras.

Two modes:
  --sample : one frame per camera + an HTML contact sheet for the Phase 1 review
             (tick which cameras show a signal head / readable countdown).
  --run    : poll chosen cameras every --interval seconds, keep frames --keep-days days,
             and measure each stream's real refresh rate.

Video streams (HLS / MJPEG) need ffmpeg on PATH. Still images need nothing extra.

Usage:
    python -m ingest.poller --cameras data/matched_cameras.geojson --sample
    python -m ingest.poller --cameras data/matched_cameras.geojson --run --only cam1,cam2
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import pathlib
import shutil
import subprocess
import time
import urllib.request
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "bkk-signals/0.1 (open-source research; contact via GitHub)"}
BKK = timezone(timedelta(hours=7))


def grab_frame(cam: dict, dest: pathlib.Path, timeout: int = 45) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = cam.get("stream_url") or cam.get("still_url")
    if not url:
        return False
    if cam.get("stream_type") in ("hls", "mjpeg"):
        if not shutil.which("ffmpeg"):
            url = cam.get("still_url")  # fall back to the still image if there is one
            if not url:
                return False
        else:
            try:
                r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-rw_timeout", str(timeout * 1_000_000),
                                    "-i", url, "-frames:v", "1", str(dest)],
                                   timeout=timeout + 5, capture_output=True)
            except subprocess.TimeoutExpired:   # dead or stalled stream: skip it, keep the run alive
                return False
            return r.returncode == 0 and dest.exists()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            dest.write_bytes(r.read())
        return dest.stat().st_size > 1000
    except Exception:
        return False


def contact_sheet(rows: list[tuple[dict, pathlib.Path | None]], out: pathlib.Path) -> None:
    cells = []
    for cam, img in rows:
        pic = f'<img src="{html.escape(img.name)}" loading="lazy">' if img else "<div class=miss>no frame</div>"
        cells.append(
            f'<figure>{pic}<figcaption><b>{html.escape(cam["source_id"])}</b> '
            f'{html.escape(cam.get("name") or "")}<br>{cam["junction_key"]} · {cam["distance_m"]} m · '
            f'{cam["stream_type"]}<br>'
            f'<label><input type=checkbox data-k="{html.escape(cam["source_id"])}" data-f=light_visible> light</label> '
            f'<label><input type=checkbox data-k="{html.escape(cam["source_id"])}" data-f=countdown_readable> countdown</label>'
            f'</figcaption></figure>')
    out.write_text(encoding="utf-8", data=f"""<!doctype html><meta charset=utf-8><title>Camera review</title>
<style>body{{font:14px system-ui;margin:16px}}main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}}
figure{{margin:0;border:1px solid #ccc;border-radius:8px;padding:6px}}img{{width:100%}}.miss{{height:160px;background:#eee}}</style>
<h1>Camera review — tick what you can see, then press Export</h1>
<button onclick="exp()">Export review.json</button><main>{''.join(cells)}</main>
<script>function exp(){{const r={{}};document.querySelectorAll('input').forEach(i=>{{(r[i.dataset.k]??={{}})[i.dataset.f]=i.checked}});
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(r,null,1)]));a.download='review.json';a.click()}}</script>""")


def sample(cams: list[dict], outdir: pathlib.Path) -> None:
    stamp = datetime.now(BKK).strftime("%Y%m%d-%H%M")
    rows = []
    for i, cam in enumerate(cams, 1):
        dest = outdir / f"{cam['source']}-{cam['source_id']}-{stamp}.jpg"
        ok = grab_frame(cam, dest)
        rows.append((cam, dest if ok else None))
        print(f"[{i}/{len(cams)}] {cam['source_id']}: {'ok' if ok else 'failed'}")
    contact_sheet(rows, outdir / f"review-{stamp}.html")
    print(f"Open {outdir / f'review-{stamp}.html'} in a browser. Take one set by day and one at night.")


def run(cams: list[dict], outdir: pathlib.Path, interval: float, keep_days: float) -> None:
    last_hash: dict[str, tuple[str, float]] = {}
    refresh: dict[str, list[float]] = {}
    while True:
        t0 = time.time()
        for cam in cams:
            now = datetime.now(BKK)
            dest = outdir / cam["source_id"] / now.strftime("%Y%m%d") / f"{now.strftime('%H%M%S_%f')[:-3]}.jpg"
            if not grab_frame(cam, dest):
                continue
            h = hashlib.md5(dest.read_bytes()).hexdigest()
            prev = last_hash.get(cam["source_id"])
            if prev and prev[0] == h:          # unchanged frame: the source has not refreshed yet
                dest.unlink()
                continue
            if prev:
                refresh.setdefault(cam["source_id"], []).append(time.time() - prev[1])
            last_hash[cam["source_id"]] = (h, time.time())
        for sid, gaps in refresh.items():
            if len(gaps) % 50 == 0 and gaps:
                print(f"{sid}: median refresh {sorted(gaps)[len(gaps) // 2]:.1f} s over {len(gaps)} frames")
        prune(outdir, keep_days)
        time.sleep(max(0.0, interval - (time.time() - t0)))


def prune(outdir: pathlib.Path, keep_days: float) -> None:
    cutoff = datetime.now(BKK) - timedelta(days=keep_days)
    for day_dir in outdir.glob("*/*"):
        try:
            if datetime.strptime(day_dir.name, "%Y%m%d").replace(tzinfo=BKK) < cutoff - timedelta(days=1):
                shutil.rmtree(day_dir)
        except ValueError:
            pass


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cameras", type=pathlib.Path, required=True)
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("data/frames"))
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sample", action="store_true")
    mode.add_argument("--run", action="store_true")
    ap.add_argument("--only", help="comma-separated camera source_ids")
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--keep-days", type=float, default=7.0)
    args = ap.parse_args()

    cams = [f["properties"] for f in json.loads(args.cameras.read_text(encoding="utf-8"))["features"]]
    if args.only:
        want = set(args.only.split(","))
        cams = [c for c in cams if c["source_id"] in want]
    if args.sample:
        sample(cams, args.out / "samples")
    else:
        run(cams, args.out / "live", args.interval, args.keep_days)


if __name__ == "__main__":
    main()
