"""Run summary.

The summary is flat and deterministic: counters plus the busiest layouts.
Layouts are ranked by count first and name as the tie breaker, and every
mapping is emitted in a fixed order, so two runs over the same batch render
byte identical text.  No wall clock reading is kept, because time based
fields would make identical work look different.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]

    per_kind = {}
    for record in state["records"]:
        name = record["layout"]
        per_kind[name] = per_kind.get(name, 0) + 1
    busiest = sorted(per_kind.items(), key=lambda pair: (-pair[1], pair[0]))[:3]
    top_layouts = [[name, count] for name, count in busiest]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    reasons = stats.get("reject_reasons", {})
    routed = sum(len(ids) for ids in state["index"]["postings"].values())
    return {
        "stems": accepted,
        "rejected": rejected,
        "reject_reasons": {code: reasons[code] for code in sorted(reasons)},
        "total": accepted + rejected,
        "routed": routed,
        "requests": int(stats.get("requests", 0)),
        "emitted": int(stats.get("emitted", 0)),
        "cache_hits": int(state["cache"].hits),
        "cache_misses": int(state["cache"].misses),
        "top_layouts": top_layouts,
        "version": "1",
    }


def render(report):
    """Render a summary as deterministic text."""
    return json.dumps(report, indent=1, sort_keys=True)
