"""Intake for raw manifest lines.

A line is kept only when it matches the manifest contract exactly: six pipe
separated segments, a stem of two to sixteen lowercase characters, a known
layout, digits only for the four numeric fields, and every numeric field inside
its documented range.  Anything else is dropped with a reason code and never
takes an id or a slot away from the lines that follow it.

Each examined line costs one unit; filing work is charged later by the index.
"""

from __future__ import annotations

import re

from . import Meter

LAYOUTS = ('mono', 'stereo', 'quad', 'wide')
RATES = (44100, 48000, 96000)

GAIN_MIN, GAIN_MAX = 0, 2400
MS_MIN, MS_MAX = 1000, 3600000
CH_MIN, CH_MAX = 1, 8

_STEM = re.compile(r"[a-z][a-z0-9_]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")


def clean_layout(kind):
    """Normalise a kind spelling for display."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; ids are assigned in acceptance order
    starting at 0, so a rejected line consumes neither an id nor a slot.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != 6:
            _bump(reasons, "bad_fields")
            continue
        stem, layout, rate_text, ch_text, gain_text, ms_text = parts
        if not _STEM.match(stem):
            _bump(reasons, "bad_stem")
            continue
        layout = layout.lower()
        if layout not in LAYOUTS:
            _bump(reasons, "bad_layout")
            continue
        if not (_DIGITS.match(rate_text) and _DIGITS.match(ch_text)):
            _bump(reasons, "bad_number")
            continue
        if not (_DIGITS.match(gain_text) and _DIGITS.match(ms_text)):
            _bump(reasons, "bad_number")
            continue
        rate = int(rate_text)
        channels = int(ch_text)
        gain = int(gain_text)
        ms = int(ms_text)
        if rate not in RATES:
            _bump(reasons, "bad_rate")
            continue
        if not (CH_MIN <= channels <= CH_MAX):
            _bump(reasons, "bad_channels")
            continue
        if not (GAIN_MIN <= gain <= GAIN_MAX):
            _bump(reasons, "bad_gain")
            continue
        if not (MS_MIN <= ms <= MS_MAX):
            _bump(reasons, "bad_duration")
            continue
        records.append(
            {
                "id": len(records),
                "stem": stem,
                "layout": layout,
                "rate": rate,
                "ch": channels,
                "gain": gain,
                "ms": ms,
            }
        )
    return records, reasons
