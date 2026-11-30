"""Build an altered copy of a data pack with known, planted faults, run the checker on
it, and report which planted faults were found, which were missed, and any new flags
that were not planted (false alarms).

Usage:  python tests/make_test_pack.py <original_pack> <output_folder>

The planted faults use different stations, dates, sizes and channels from the problems
already in the original pack, so a check that only works because it was tuned to the
original will fail here.
"""
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from check import run  # noqa: E402

FMT = "%Y-%m-%d %H:%M"

# (station, channel, expected start, words that should appear in the issue, description)
PLANTED = [
    ("S03", "all", "2025-03-28 12:00", "clock", "logger clock 90 min fast (not a whole hour)"),
    ("S07", "pressure_hpa", "2025-04-01 08:00", "pressure", "pressure step of -4 hPa"),
    ("S01", "temp_c", "2025-03-10 06:00", "stuck", "temperature stuck for 8 h"),
    ("S08", "wind_kmh", "2025-03-20 12:00", "wind", "wind logged in mph (x0.621)"),
    ("S06", "rain_mm", "2025-03-29 00:00", "blocked", "rain gauge blocked, no dump afterwards"),
    ("S05", "temp_c", "2025-03-25 00:00", "sunshine", "shield heating that grows from 25 Mar"),
    ("S08", "metadata", "2025-03-01 00:00", "elevation", "elevation in stations.csv 200 m too high"),
    ("S04", "metadata", "2025-03-01 00:00", "GPS", "GPS file missing"),
    ("S02", "all", "2025-03-15 06:00", "conflicting", "duplicate block with different values"),
    ("S02", "all", "2025-03-12 10:00", "no data", "5 h gap (a 50 min gap elsewhere must not be flagged)"),
    ("S01", "pressure_hpa", "2025-03-20 12:00", "error code", "single -9999 pressure reading"),
]


def edit_rows(df, start, end, fn):
    t = pd.to_datetime(df["timestamp_utc"])
    m = (t >= start) & (t < end)
    fn(df, m)
    return df


def build(src: Path, out: Path):
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out)
    d = lambda s: pd.read_csv(out / "data" / f"{s}.csv")
    save = lambda s, df: df.to_csv(out / "data" / f"{s}.csv", index=False)

    # S03 clock 90 min fast from 28 Mar 12:00: shift logger time in data and GPS
    t0 = pd.Timestamp("2025-03-28 12:00")
    df = d("S03")
    t = pd.to_datetime(df.timestamp_utc)
    df.loc[t >= t0, "timestamp_utc"] = (t[t >= t0] + pd.Timedelta("90min")).dt.strftime(FMT)
    save("S03", df)
    lines = []
    for line in (out / "gps" / "S03.nmea").read_text().splitlines():
        lt, _, rest = line.partition(",")
        ts = pd.Timestamp(lt)
        if ts >= t0:
            lt = (ts + pd.Timedelta("90min")).strftime("%Y-%m-%d %H:%M:%S")
        lines.append(f"{lt},{rest}")
    (out / "gps" / "S03.nmea").write_text("\n".join(lines) + "\n")

    # S07 pressure step -4 hPa
    df = d("S07")
    save("S07", edit_rows(df, "2025-04-01 08:00", "2099", lambda x, m: x.__setitem__(
        "pressure_hpa", np.where(m, (x.pressure_hpa - 4).round(1), x.pressure_hpa))))

    # S01 temperature stuck 8 h, single -9999 pressure
    df = d("S01")
    t = pd.to_datetime(df.timestamp_utc)
    m = (t >= "2025-03-10 06:00") & (t < "2025-03-10 14:00")
    df.loc[m, "temp_c"] = df.loc[m, "temp_c"].iloc[0]
    df.loc[t == "2025-03-20 12:00", "pressure_hpa"] = -9999
    save("S01", df)

    # S08 wind in mph from 20 Mar 12:00
    df = d("S08")
    t = pd.to_datetime(df.timestamp_utc)
    m = t >= "2025-03-20 12:00"
    df.loc[m, "wind_kmh"] = (df.loc[m, "wind_kmh"] / 1.609).round(1)
    save("S08", df)

    # S06 rain gauge blocked 29-31 Mar (S06 logger runs 6 h behind from 24 Mar)
    df = d("S06")
    edit_rows(df, "2025-03-28 18:00", "2025-03-31 18:00", lambda x, m: x.__setitem__(
        "rain_mm", np.where(m, 0.0, x.rain_mm)))
    save("S06", df)

    # S05 shield heating growing from 25 Mar: +0.25 degC per kW/m2 per day
    df = d("S05")
    t = pd.to_datetime(df.timestamp_utc)
    days = ((t - pd.Timestamp("2025-03-25")).dt.total_seconds() / 86400).clip(lower=0)
    df["temp_c"] = (df.temp_c + 0.25 * days * df.ghi_wm2 / 1000).round(1)
    save("S05", df)

    # S02 conflicting duplicates and gaps
    df = d("S02")
    t = pd.to_datetime(df.timestamp_utc)
    dup = df[(t >= "2025-03-15 06:00") & (t < "2025-03-15 08:00")].copy()
    dup["temp_c"] = dup["temp_c"] + 1.5
    gap5h = (t >= "2025-03-12 10:00") & (t < "2025-03-12 15:00")
    gap50 = (t >= "2025-04-06 03:00") & (t < "2025-04-06 03:50")
    df = pd.concat([df[~(gap5h | gap50)], dup]).reset_index(drop=True)
    save("S02", df)

    # S08 elevation wrong, S04 GPS missing
    st = pd.read_csv(out / "stations.csv")
    st.loc[st.station_id == "S08", "elevation_m"] += 200
    st.to_csv(out / "stations.csv", index=False)
    (out / "gps" / "S04.nmea").unlink()


def key(f):
    return (f.station_id, f.channel, f.issue)


def overlaps(f, g):
    return (f.station_id == g.station_id and f.channel == g.channel and f.issue == g.issue
            and abs(pd.Timestamp(f.start) - pd.Timestamp(g.start)) <= pd.Timedelta("1D"))


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    build(src, out)
    base, _, _ = run(src)
    test, _, _ = run(out)

    print("PLANTED FAULTS")
    found_flags = set()
    for sid, ch, start, word, desc in PLANTED:
        hits = [f for f in test if f.station_id == sid and f.channel == ch
                and word.lower() in f.issue.lower()
                and abs(pd.Timestamp(f.start) - pd.Timestamp(start)) <= pd.Timedelta("5D" if word == "blocked" else "2D")]
        found_flags |= {id(h) for h in hits}
        if hits:
            h = hits[0]
            print(f"  FOUND   {sid} {desc}: {h.start:%Y-%m-%d %H:%M} {h.action}, {h.issue}")
        else:
            print(f"  MISSED  {sid} {desc}")

    print("\nFLAGS FROM THE ORIGINAL PACK THAT DISAPPEARED")
    for g in base:
        if not any(overlaps(f, g) for f in test):
            print(f"  {g.station_id} {g.channel} {g.start:%Y-%m-%d %H:%M} {g.issue}")

    print("\nNEW FLAGS THAT WERE NOT PLANTED (possible false alarms)")
    for f in test:
        if id(f) in found_flags or any(overlaps(f, g) for g in base):
            continue
        print(f"  {f.station_id} {f.channel} {f.start:%Y-%m-%d %H:%M} {f.action} {f.issue}: {f.note[:110]}")


if __name__ == "__main__":
    main()
