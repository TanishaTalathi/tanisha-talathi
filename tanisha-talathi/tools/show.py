"""Plot one station's raw readings against the median of the other stations.

Usage:  python tools/show.py <pack> <station> <channel> <from> <to>
e.g.    python tools/show.py ../pack S07 wind_kmh 2025-03-20 2025-04-02

Reads the files exactly as written (logger timestamps, no corrections), so you see
the problem the way the checker first sees it.
"""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


def main():
    pack, sid, col, t0, t1 = sys.argv[1:6]
    pack = Path(pack)
    series = {}
    for f in sorted((pack / "data").glob("*.csv")):
        d = pd.read_csv(f)
        d["t"] = pd.to_datetime(d["timestamp_utc"])
        d = d.drop_duplicates("t").set_index("t").sort_index()
        series[f.stem] = d[col]
    df = pd.DataFrame(series).loc[t0:t1]
    others = df.drop(columns=[sid]).median(axis=1)

    hourly = col in ("wind_kmh", "rain_mm")
    if hourly:  # 10-minute wind and rain are noisy; hourly means read more easily
        df, others = df.resample("1h").mean(), others.resample("1h").mean()

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(others.index, others, color="#9aa0a6", lw=1.5, label="median of the other stations")
    ax.plot(df.index, df[sid], color="#d1495b", lw=1.5, label=sid)
    log = pack / "maintenance_log.md"
    if log.exists():
        for line in log.read_text().splitlines():
            parts = line.split(None, 2)
            if len(parts) == 3 and parts[1] == sid:
                day = pd.Timestamp(parts[0])
                if pd.Timestamp(t0) <= day <= pd.Timestamp(t1):
                    ax.axvline(day, color="#333", ls=":", lw=1)
                    ax.text(day, ax.get_ylim()[1], " volunteer note", va="top", fontsize=9)
    ax.set_title(f"{sid} {col}{' (hourly mean)' if hourly else ''}, logger timestamps as written")
    ax.set_ylabel(col)
    ax.legend(loc="upper left", frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    if len(sys.argv) > 6:
        fig.savefig(sys.argv[6], dpi=110)
    else:
        plt.show()


if __name__ == "__main__":
    main()
