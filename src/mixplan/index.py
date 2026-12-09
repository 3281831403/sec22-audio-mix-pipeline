"""Filing and scoring for stems.

An accepted item is filed once under every bus that can actually take it: the
item's channel count must fit the bus and the bus rate must be an integer
multiple of the item rate.  Each bus posting list is kept in answer order
(dropping score, then stem), so a request walks a short, already sorted list
and can stop as soon as the score floor can no longer be reached.

The score mirrors the reference model::

    clamp(100 + 6 * (gain // 10) + 40 * (bus_rate // item_rate), 0, 1000)

Serialisation is a compact, self describing binary payload with no wall clock
data, so identical indexes always produce identical bytes and a payload
round trips byte for byte.

One unit is charged per item/target placement.
"""

from __future__ import annotations

import struct

from . import Meter

BUSES = (
    {"name": "b44s", "rate": 44100, "ch": 2, "kbps": 320},
    {"name": "b48s", "rate": 48000, "ch": 2, "kbps": 320},
    {"name": "b48q", "rate": 48000, "ch": 4, "kbps": 640},
    {"name": "b96s", "rate": 96000, "ch": 2, "kbps": 900},
)

BUS_BY_NAME = {tgt["name"]: tgt for tgt in BUSES}

SCORE_MIN = 0
SCORE_MAX = 1000

_MAGIC = b"MIX1"
_VERSION = 1
_HEADER = struct.Struct(">4sBH")
_COUNT = struct.Struct(">H")

_RATE_CODES = {rate: code for code, rate in enumerate((44100, 48000, 96000))}
_RATE_BY_CODE = {code: rate for rate, code in _RATE_CODES.items()}
_LAYOUT_CODES = {name: code for code, name in enumerate(("mono", "stereo", "quad", "wide"))}
_LAYOUT_BY_CODE = {code: name for name, code in _LAYOUT_CODES.items()}


def score_of(record, tgt):
    """Predicted score for one item at one target, clamped to [0, 1000]."""
    score = 100 + 6 * (record["gain"] // 10) + 40 * (tgt["rate"] // record["rate"])
    if score < SCORE_MIN:
        return SCORE_MIN
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def feeds(record, tgt):
    """True when the item's channels and rate fit the target bus."""
    return record["ch"] <= tgt["ch"] and tgt["rate"] % record["rate"] == 0


def _structure(records, postings):
    return {
        "records": list(records),
        "buses": [dict(tgt) for tgt in BUSES],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every item under every bus that can take it; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {tgt["name"]: [] for tgt in BUSES}
    for record in records:
        for tgt in BUSES:
            if feeds(record, tgt):
                meter.charge(1)
                postings[tgt["name"]].append(record["id"])
    by_id = {record["id"]: record for record in records}
    for tgt in BUSES:
        name = tgt["name"]

        def _key(rid, tgt=tgt, by_id=by_id):
            record = by_id[rid]
            return (-score_of(record, tgt), record["stem"])

        postings[name].sort(key=_key)
    return _structure(records, postings)


def _encode_record(record):
    # Three packed bytes: rate (2 bits), layout (2 bits), channels (4 bits),
    # gain (12 bits, left aligned inside the third byte's remaining space).
    stem = record["stem"].encode("utf-8")
    packed = (
        (_RATE_CODES[record["rate"]] << 22)
        | (_LAYOUT_CODES[record["layout"]] << 20)
        | (record["ch"] << 16)
        | (record["gain"] << 4)
    )
    return (
        struct.pack(">B", len(stem))
        + stem
        + struct.pack(">I", packed)[1:]
    )


def serialize(index):
    """Write the index out as deterministic compact bytes.

    Record ids are their position in the record table, so they need no bytes
    on the wire; the layout, rate, channels and gain share three packed bytes
    and the duration is not needed to answer routing requests.
    """
    parts = [_HEADER.pack(_MAGIC, _VERSION, len(index["records"]))]
    for record in index["records"]:
        parts.append(_encode_record(record))
    for tgt in BUSES:
        ids = index["postings"][tgt["name"]]
        parts.append(_COUNT.pack(len(ids)))
        parts.append(b"".join(_COUNT.pack(rid) for rid in ids))
    return b"".join(parts)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    magic, version, n_records = _HEADER.unpack_from(data, 0)
    if magic != _MAGIC:
        raise ValueError("unknown index payload")
    if version != _VERSION:
        raise ValueError("unsupported index version")
    offset = _HEADER.size
    records = []
    for rid in range(n_records):
        stem_len = data[offset]
        offset += 1
        stem = data[offset:offset + stem_len].decode("utf-8")
        offset += stem_len
        packed = struct.unpack(">I", b"\x00" + data[offset:offset + 3])[0]
        offset += 3
        rate_code = (packed >> 22) & 0x3
        layout_code = (packed >> 20) & 0x3
        channels = (packed >> 16) & 0xF
        gain = (packed >> 4) & 0xFFF
        records.append(
            {
                "id": rid,
                "stem": stem,
                "layout": _LAYOUT_BY_CODE[layout_code],
                "rate": _RATE_BY_CODE[rate_code],
                "ch": channels,
                "gain": gain,
                "ms": 0,
            }
        )
    postings = {}
    for tgt in BUSES:
        (count,) = _COUNT.unpack_from(data, offset)
        offset += _COUNT.size
        ids = list(_COUNT.iter_unpack(data[offset:offset + count * _COUNT.size]))
        postings[tgt["name"]] = [pair[0] for pair in ids]
        offset += count * _COUNT.size
    return _structure(records, postings)
