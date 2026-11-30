"""Add a pointer to the maintenance log when a flag starts near a volunteer note.

The log is free text and won't exist in the same form in another pack, so it never
creates a flag; it only helps the reader see why something changed.
"""
import pandas as pd


def add_log_context(flags, log, days=2):
    if log is None or log.empty:
        return
    for f in flags:
        # only for flags where something changed; one-off error readings don't need a cause
        if f.action == "keep" or f.channel == "metadata" or f.start == f.end:
            continue
        d0 = pd.Timestamp(f.start).normalize()
        near = log[(log.sid == f.station_id) & ((log.date - d0).abs() <= pd.Timedelta(days=days))]
        if len(near):
            dates = " and ".join(near.date.dt.strftime("%d %b").unique())
            f.note = f.note.rstrip(".") + f"; this lines up with the volunteer note of {dates}."
