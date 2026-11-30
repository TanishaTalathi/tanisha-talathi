"""Clock and timeline checks.

Order matters: the logger clock has to be fixed before duplicates, gaps or any
comparison between stations, otherwise a shifted station pollutes everything after.
"""
import numpy as np
import pandas as pd

from .flags import Flag, mask_to_ranges
from .load import CHANNELS

MIN_SEGMENT = 3  # GPS sentences in a row needed before we believe an offset


def gps_offset_segments(st):
    """Logger-minus-GPS clock offset (minutes), grouped into runs, in file order."""
    g = st.gps
    if g.empty:
        return []
    r = g[g["type"].str.endswith("RMC") & g["ok"] & g["valid"] & g["gps_t"].notna()].copy()
    if r.empty:
        return []
    off = (r["logger_t"] - r["gps_t"]).dt.total_seconds() / 60
    half = st.interval.total_seconds() / 120
    # offsets smaller than half a logging interval can't move a record to another slot
    r["off"] = np.where(off.abs() >= half, off.round(), 0)
    r["run"] = (r["off"] != r["off"].shift()).cumsum()
    segs = []
    for _, grp in r.groupby("run", sort=False):
        segs.append(dict(off=float(grp["off"].iloc[0]), n=len(grp),
                         first=grp["logger_t"].iloc[0], last=grp["logger_t"].iloc[-1]))
    # absorb tiny runs (a stray sentence) into the run before them
    clean = []
    for s in segs:
        if clean and (s["n"] < MIN_SEGMENT or s["off"] == clean[-1]["off"]):
            clean[-1]["n"] += s["n"]
            clean[-1]["last"] = s["last"]
        else:
            clean.append(s)
    return clean


def _find_jump(t, expected, near, interval):
    """Row index where the logger time jumps by about `expected`, closest to `near`."""
    d = t.diff()
    cand = np.where((d - expected).abs() <= interval)[0]
    if len(cand) == 0:
        return None
    prev_t = t.iloc[cand - 1].to_numpy()
    return int(cand[np.argmin(np.abs(prev_t - np.datetime64(near)))])


def fix_clock(st):
    """Shift logger timestamps to true UTC using the GPS offsets. Returns flags."""
    flags = []
    raw = st.raw
    t = raw["logger_t"]
    true_t = t.copy()
    segs = gps_offset_segments(st)
    if not any(s["off"] for s in segs):
        raw["true_t"] = true_t
        return flags
    # row where each segment starts in the data file
    starts = [0]
    for k in range(1, len(segs)):
        expected = st.interval + pd.Timedelta(minutes=segs[k]["off"] - segs[k - 1]["off"])
        i = _find_jump(t, expected, segs[k - 1]["last"], st.interval)
        if i is None:  # no clean jump: fall back to the first row at/after the GPS change
            later = np.where(t >= segs[k]["first"] - st.interval)[0]
            i = int(later[0]) if len(later) else len(t)
        starts.append(max(i, starts[-1]))
    starts.append(len(t))
    for k, s in enumerate(segs):
        a, b = starts[k], starts[k + 1]
        if s["off"] == 0 or a >= b:
            continue
        true_t.iloc[a:b] = t.iloc[a:b] - pd.Timedelta(minutes=s["off"])
        hours = -s["off"] / 60
        whole = abs(hours - round(hours)) < 1e-9
        sign = "add" if hours > 0 else "subtract"
        amount = f"{abs(hours):g} h" if whole else f"{abs(s['off']):g} min"
        why = (" (a whole-hour offset like this usually means the clock was set to local time)"
               if whole else "")
        st.clock_fix.append((true_t.iloc[a], true_t.iloc[b - 1], s["off"]))
        flags.append(Flag(
            st.sid, "all", true_t.iloc[a], true_t.iloc[b - 1],
            f"logger clock off by {amount}", "correct",
            f"{s['n']} GPS sentences show the logger clock {abs(s['off']):g} min "
            f"{'behind' if s['off'] < 0 else 'ahead of'} GPS time from logger time "
            f"{t.iloc[a]:%Y-%m-%d %H:%M}; {sign} {amount} to the logger timestamps{why}."))
    raw["true_t"] = true_t
    return flags


def dedupe(st):
    """Remove repeated timestamps (after the clock fix). Identical copies are dropped;
    conflicting copies are excluded because we can't tell which is right."""
    flags = []
    raw = st.raw.dropna(subset=["true_t"])
    dup = raw["true_t"].duplicated(keep=False)
    if dup.any():
        d = raw[dup]
        cols = [c for c in CHANNELS if c in raw]
        same = d.groupby("true_t")[cols].nunique(dropna=False).max(axis=1) <= 1
        times = pd.Series(True, index=same.index)
        for start, end, n in mask_to_ranges(times.asfreq(st.interval, fill_value=False)):
            ok = bool(same.loc[start:end].all())
            if ok:
                flags.append(Flag(st.sid, "all", start, end, "repeated records", "correct",
                                  f"{n} timestamps appear twice in the file with identical values "
                                  f"(a re-sent block); drop the second copy."))
            else:
                flags.append(Flag(st.sid, "all", start, end, "conflicting duplicate records", "exclude",
                                  f"{n} timestamps appear twice with different values and there is "
                                  f"no way to tell which copy is right."))
        conflict = same[~same].index
        st.conflict_times = set(conflict)
        raw = raw[~raw["true_t"].isin(conflict)]
        raw = raw.drop_duplicates("true_t", keep="first")
    st.raw = raw.sort_values("true_t")
    return flags


def regrid(st, start, end, min_gap_rows=6):
    """Put the station on a regular grid; flag gaps of at least min_gap_rows missing rows."""
    grid = pd.date_range(start, end, freq=st.interval)
    cols = [c for c in CHANNELS if c in st.raw]
    df = st.raw.set_index("true_t")[cols].reindex(grid)
    df.index.name = "t"
    st.data = df
    missing = df.isna().all(axis=1) & ~df.index.isin(list(getattr(st, "conflict_times", set())))
    flags = []
    for a, b, n in mask_to_ranges(missing, min_len=min_gap_rows):
        hrs = n * st.interval.total_seconds() / 3600
        flags.append(Flag(st.sid, "all", a, b, "no data recorded", "exclude",
                          f"{n} consecutive 10-minute records ({hrs:.1f} h) are missing from the file, "
                          f"so totals and averages for these dates are incomplete."))
    return flags
