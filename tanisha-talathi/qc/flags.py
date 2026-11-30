"""Flag record and helpers for turning row-level masks into time ranges."""
from dataclasses import dataclass, asdict

import pandas as pd

COLUMNS = ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]
TIME_FMT = "%Y-%m-%d %H:%M"


@dataclass
class Flag:
    station_id: str
    channel: str
    start: pd.Timestamp
    end: pd.Timestamp
    issue: str
    action: str  # exclude | correct | keep
    note: str

    def row(self):
        d = asdict(self)
        d["start_utc"] = pd.Timestamp(d.pop("start")).strftime(TIME_FMT)
        d["end_utc"] = pd.Timestamp(d.pop("end")).strftime(TIME_FMT)
        return {c: d[c] for c in COLUMNS}


def mask_to_ranges(mask: pd.Series, max_gap: int = 0, min_len: int = 1):
    """Turn a boolean Series (time index) into a list of (start, end, n_rows).

    max_gap: join two runs separated by up to this many unflagged rows.
    min_len: drop runs shorter than this many rows.
    """
    mask = mask.fillna(False).astype(bool)
    if not mask.any():
        return []
    vals = mask.to_numpy()
    idx = mask.index
    runs, start, last = [], None, None
    for i, v in enumerate(vals):
        if v:
            if start is None:
                start = i
            elif i - last - 1 > max_gap:
                runs.append((start, last))
                start = i
            last = i
    runs.append((start, last))
    out = []
    for a, b in runs:
        n = int(vals[a:b + 1].sum())
        if n >= min_len:
            out.append((idx[a], idx[b], n))
    return out


def write_flags(flags, path):
    rows = [f.row() for f in flags]
    df = pd.DataFrame(rows, columns=COLUMNS)
    if len(df):
        df = df.sort_values(["station_id", "start_utc", "channel"]).reset_index(drop=True)
    df.to_csv(path, index=False)
    return df
