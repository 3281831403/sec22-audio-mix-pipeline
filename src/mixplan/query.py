"""Request validation and result assembly.

A request is valid only when it is a plain dict carrying exactly the three
documented fields with usable types: a known bus name, an integer score floor
in the score range, and an integer limit between one and the documented cap.
Anything else is refused before it can touch the cache, the meter or the
stored counters, so bad requests leave no trace.

On a miss the request walks the bus posting list, which the index keeps in
answer order.  Each examined posting costs one unit; the walk stops at the
first entry whose score is under the floor, because every later entry scores
no higher.  A cache replay costs nothing and returns the same list the store
would have built cold, so repeated questions stay byte and counter identical.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MIN = 1
LIMIT_MAX = 50

_FIELDS = frozenset(("bus", "min_score", "limit"))


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != _FIELDS:
        return False, "bad_keys"
    name = spec["bus"]
    if not isinstance(name, str) or name not in index_mod.BUS_BY_NAME:
        return False, "bad_target"
    floor = spec["min_score"]
    if not isinstance(floor, int) or isinstance(floor, bool) or not (0 <= floor <= SCORE_MAX):
        return False, "bad_floor"
    limit = spec["limit"]
    if not isinstance(limit, int) or isinstance(limit, bool) or not (LIMIT_MIN <= limit <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["stem"],
        "bus": name,
        "quality": score,
        "gain": record["gain"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for one request; an empty list means no usable answer."""
    ok, _reason = validate(spec)
    if not ok:
        return []
    meter = meter if meter is not None else Meter()
    name = spec["bus"]
    limit = spec["limit"]
    floor = spec["min_score"]
    tgt = index_mod.BUS_BY_NAME[name]

    cached = cache.get(spec)
    if cached is not None:
        return [dict(hit) for hit in cached]

    records = index["records"]
    by_id = {record["id"]: record for record in records}
    hits = []
    for rid in index["postings"][name]:
        meter.charge(1)
        record = by_id[rid]
        score = index_mod.score_of(record, tgt)
        if score < floor:
            break
        hits.append(_hit(record, name, score))
        if len(hits) >= limit:
            break
    cache.put(spec, [dict(hit) for hit in hits])
    return hits
