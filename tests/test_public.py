"""Public checks for the sec22-audio-mix-pipeline pipeline.

The batch below is generated deterministically so a failure is reproducible.
Nothing here measures a budget; it pins the contract the counted targets are
built on: what a batch reports about itself, what a hit looks like, how the
score floor narrows a result, that the payload round-trips and that the summary
carries the documented fields.
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mixplan import cache, index, pipeline, query  # noqa: E402

CHANNELS = (1, 2, 2, 4, 6, 8)
RATES = (44100, 48000, 96000)
GAINS = (0, 120, 300, 600, 900, 1200, 1800, 2400)
DURATIONS = (2000, 5000, 12000, 30000, 90000)
KINDS = ('mono', 'stereo', 'quad', 'wide')
CODECS = KINDS
LAYOUTS = KINDS
TIERS = KINDS
LANGS = KINDS

FLOORS = (250, 400, 550, 700)
TIGHT_FLOORS = (200, 300, 400, 500, 600, 700, 800, 900, 950, 1000)
LIMITS = (3, 5, 8, 12)

BUSES = index.BUSES
BUS_BY_NAME = index.BUS_BY_NAME

_STEM = re.compile(r"[a-z][a-z0-9_]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")


def make_lines(seed, n):
    """Deterministic batch of well formed manifest lines."""
    rng = random.Random(seed)
    lines = []
    for position in range(n):
        layout = rng.choice(KINDS)
        if rng.random() < 0.12:
            layout = layout.upper()
        lines.append(
            "m%04d|%s|%d|%d|%d|%d"
            % (
                position + 1,
                layout,
                rng.choice(RATES),
                rng.choice(CHANNELS),
                rng.choice(GAINS),
                rng.choice(DURATIONS),
            )
        )
    return lines


def bad_lines():
    """Twenty malformed manifest lines covering the rejection reasons."""
    return ['not-a-manifest-line', 'm0001|stereo|48000|2|300', 'm0001|stereo|48000|2|300|9000|extra', '', 'M0001|stereo|48000|2|300|9000', '0001|stereo|48000|2|300|9000', 'm|stereo|48000|2|300|9000', 'm0001|stereoo|48000|2|300|9000', 'm0001||48000|2|300|9000', 'm0001|stereo|32000|2|300|9000', 'm0001|stereo|44100.5|2|300|9000', 'm0001|stereo|48000|0|300|9000', 'm0001|stereo|48000|9|300|9000', 'm0001|stereo|48000|x|300|9000', 'm0001|stereo|48000|2|2401|9000', 'm0001|stereo|48000|2|abc|9000', 'm0001|stereo|48000|2|300|500', 'm0001|stereo|48000|2|300|5000000', 'm0001|stereo|48000|2|300|1s', '  ']


def malformed_six():
    """One malformed line per rejection reason."""
    return ['not-a-manifest-line', 'M0002|stereo|48000|2|300|9000', 'm0002|widee|48000|2|300|9000', 'm0002|stereo|32000|2|300|9000', 'm0002|stereo|48000|0|300|9000', 'm0002|stereo|48000|2|2401|9000']


def boundary_lines():
    """Accepted lines sitting exactly on the range boundaries."""
    return ['e001|mono|44100|1|0|1000', 'e002|wide|96000|8|2400|3600000']


def edge_lines():
    """Duplicate keys and out of range values around the edges."""
    return ['dupstem|stereo|48000|2|600|9000', 'dupstem|stereo|48000|2|600|9000', 'dupstem|mono|44100|1|2400|9000', 'edgestem|wide|96000|8|0|9000', 'edgestem01|quad|48000|2|2401|9000', 'edgestem02|quad|48000|9|600|9000', 'edgestem03|quad|32000|2|600|9000', 'edgestem04|quad|48000|2|600|999']


def batch_with_rejects(seed, total, bad):
    """A batch of ``total`` lines that carries ``bad`` malformed lines."""
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = bad_lines() * (bad // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    clips = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 6:
            continue
        stem, layout, rate_text, ch_text, gain_text, ms_text = parts
        if not _STEM.match(stem):
            continue
        layout = layout.lower()
        if layout not in LAYOUTS:
            continue
        if not _DIGITS.match(rate_text) or not _DIGITS.match(ch_text):
            continue
        if not _DIGITS.match(gain_text) or not _DIGITS.match(ms_text):
            continue
        rate, channels = int(rate_text), int(ch_text)
        gain, ms = int(gain_text), int(ms_text)
        if rate not in (44100, 48000, 96000):
            continue
        if not (1 <= channels <= 8):
            continue
        if not (0 <= gain <= 2400):
            continue
        if not (1000 <= ms <= 3600000):
            continue
        clips.append(
            {
                "id": len(clips),
                "stem": stem,
                "layout": layout,
                "rate": rate,
                "ch": channels,
                "gain": gain,
                "ms": ms,
            }
        )
    return clips


def reference_score(clip, tgt):
    """Independent score model, shared with no implementation code."""
    score = (100 + 6 * (clip["gain"] // 10) + 40 * (tgt["rate"] // clip["rate"]))
    if score < 0:
        return 0
    if score > 1000:
        return 1000
    return int(score)


def reference_hits(clips, spec):
    """Independent answer for one request, used as ground truth."""
    tgt = BUS_BY_NAME[spec["bus"]]
    rows = []
    for clip in clips:
        if not (clip["ch"] <= tgt["ch"] and tgt["rate"] % clip["rate"] == 0):
            continue
        score = reference_score(clip, tgt)
        if score < spec["min_score"]:
            continue
        rows.append((score, clip))
    rows.sort(key=lambda pair: (-pair[0], pair[1]["stem"]))
    return [
        {
            "id": clip["stem"],
            "bus": tgt["name"],
            "quality": score,
            "gain": clip["gain"],
        }
        for score, clip in rows[: spec["limit"]]
    ]


def make_requests(seed, n, limit=None):
    """Deterministic requests: target, score floor and limit."""
    rng = random.Random(seed)
    floors = FLOORS if limit is None else TIGHT_FLOORS
    requests = []
    seen = set()
    attempts = 0
    while len(requests) < n:
        attempts += 1
        if attempts > 20000:
            raise ValueError("cannot build %d distinct requests" % n)
        spec = {
            "bus": rng.choice([tgt["name"] for tgt in BUSES]),
            "min_score": rng.choice(floors),
            "limit": limit if limit is not None else rng.choice(LIMITS),
        }
        key = (spec["bus"], spec["min_score"], spec["limit"])
        if key in seen:
            continue
        seen.add(key)
        requests.append(spec)
    return requests


def expected_placements(clips):
    """How many item/target placements a correct build files."""
    total = 0
    for clip in clips:
        for tgt in BUSES:
            if (clip["ch"] <= tgt["ch"] and tgt["rate"] % clip["rate"] == 0):
                total += 1
    return total


def top_kinds(clips, top=3):
    """Busiest kinds, count first and name as the tie breaker."""
    counts = {}
    for clip in clips:
        name = clip["layout"]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
    return [[name, count] for name, count in ranked]


def f1(got, want):
    """Identity level F1 between two answer lists."""
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


def test_batch_counts_clean_and_malformed():
    lines = make_lines(11, 40) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["stems"] == 40
    assert report["rejected"] == len(bad_lines())
    assert report["total"] == len(lines)
    assert sum(report["reject_reasons"].values()) == len(bad_lines())


def test_request_shape_and_order():
    lines = make_lines(12, 60)
    state = pipeline.build(lines)
    spec = {"bus": "b96s", "min_score": 0, "limit": 5}
    answer = pipeline.plan(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list) and len(hits) == 5
    for hit in hits:
        assert set(hit) == {"id", "bus", "quality", "gain"}
        assert isinstance(hit["id"], str)
        assert hit["bus"] == "b96s"
        assert isinstance(hit["quality"], int) and not isinstance(hit["quality"], bool)
        assert isinstance(hit["gain"], int) and not isinstance(hit["gain"], bool)
    order = [(-hit["quality"], hit["id"]) for hit in hits]
    assert order == sorted(order)


def test_score_floor_narrows_result():
    lines = make_lines(13, 80)
    clips = parse_reference(lines)
    state = pipeline.build(lines)
    for spec in (
        {"bus": "b44s", "min_score": 400, "limit": 4},
        {"bus": "b48s", "min_score": 550, "limit": 3},
        {"bus": "b48q", "min_score": 400, "limit": 6},
    ):
        got = ids(pipeline.plan(state, spec)["hits"])
        want = ids(reference_hits(clips, spec))
        assert got == want, spec


def test_serialized_payload_roundtrips():
    lines = make_lines(14, 60) + bad_lines()
    clips = parse_reference(lines)
    state = pipeline.build(lines)
    data = index.serialize(state["index"])
    assert isinstance(data, bytes) and data
    restored = index.deserialize(data)
    assert index.serialize(restored) == data
    for spec in (
        {"bus": "b48s", "min_score": 400, "limit": 4},
        {"bus": "b48q", "min_score": 550, "limit": 2},
    ):
        from_copy = query.run(restored, cache.Cache(8), spec)
        assert ids(from_copy) == ids(reference_hits(clips, spec)), spec


def test_summary_schema_and_rendered_text():
    lines = make_lines(15, 50)
    state = pipeline.build(lines)
    assert pipeline.plan(state, {"bus": "b44s", "min_score": 400, "limit": 3})["ok"] is True
    report = pipeline.summarize(state)
    expected = {
        "stems",
        "rejected",
        "reject_reasons",
        "total",
        "routed",
        "requests",
        "emitted",
        "cache_hits",
        "cache_misses",
        "top_layouts",
        "version",
    }
    assert set(report) == expected
    assert report["version"] == "1"
    assert report["requests"] == 1
    assert report["stems"] == 50
    rendered = pipeline.text(state)
    parsed = json.loads(rendered)
    assert parsed == report
    assert parsed["top_layouts"]
    for entry in parsed["top_layouts"]:
        assert isinstance(entry, list) and len(entry) == 2
        assert isinstance(entry[0], str) and isinstance(entry[1], int)
