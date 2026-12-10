"""Frozen-feed detection in the unattended recorder."""
import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location("record", pathlib.Path(__file__).parents[1] / "scripts" / "record.py")
record = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record)

FROZEN = "#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXT-X-MEDIA-SEQUENCE:378\n#EXTINF:4.0,\ncam378.ts\n#EXTINF:6.0,\ncam379.ts\n"


def test_playlist_state_reads_sequence_and_last_segment():
    assert record.playlist_state(FROZEN) == (378, "cam379.ts")


def test_playlist_state_changes_when_a_segment_is_added():
    nxt = FROZEN.replace("SEQUENCE:378", "SEQUENCE:379").replace("cam378.ts\n", "") + "#EXTINF:6.0,\ncam380.ts\n"
    assert record.playlist_state(nxt) != record.playlist_state(FROZEN)


def test_playlist_state_rejects_junk():
    assert record.playlist_state("<html>error</html>") is None
