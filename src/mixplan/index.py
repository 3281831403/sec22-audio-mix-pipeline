"""Filing and scoring for stems.

Every accepted item is filed under each target bus, so a request can
walk a short list instead of the whole table.  The score is a plain estimate of
how well the item survives the target.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the table is still
moving.

One unit is charged per item and target placement.
"""

from __future__ import annotations

import json
import time

from . import Meter

BUSES = (
    {"name": "b44s", "rate": 44100, "ch": 2, "kbps": 320},
    {"name": "b48s", "rate": 48000, "ch": 2, "kbps": 320},
    {"name": "b48q", "rate": 48000, "ch": 4, "kbps": 640},
    {"name": "b96s", "rate": 96000, "ch": 2, "kbps": 900},
)

BUS_BY_NAME = {tgt["name"]: tgt for tgt in BUSES}


SCORE_MAX = 1000

_MAGIC = "MIX1"


def score_of(record, tgt):
    """Predicted score for one item at one target."""
    return round((100 + 6 * (record["gain"] / 10.0)), 3)


def feeds(record, tgt):
    """True when the item can be handled at all."""
    return True


def _structure(records, postings):
    return {
        "records": list(records),
        "buses": [dict(tgt) for tgt in BUSES],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every item under every target; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {tgt["name"]: [] for tgt in BUSES}
    for record in records:
        for tgt in BUSES:
            meter.charge(1)
            postings[tgt["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": round(time.time(), 6),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
