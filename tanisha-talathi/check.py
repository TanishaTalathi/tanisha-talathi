"""Ridgeline weather network checker.

Usage:  python check.py <path/to/data_pack>
Writes flags.csv into the current folder.
"""
import sys
from pathlib import Path

from qc.flags import Flag, write_flags
from qc.load import load_pack
from qc import timing, point, network
from qc.context import add_log_context


def run(pack):
    stations, log = load_pack(pack)
    flags = []

    # 1. timeline: clock first, then duplicates, then a common grid with gaps
    for st in stations.values():
        flags += timing.fix_clock(st)
        flags += timing.dedupe(st)
    start = min(st.raw["true_t"].min() for st in stations.values()).floor("D")
    end = max(st.raw["true_t"].max() for st in stations.values())
    for st in stations.values():
        flags += timing.regrid(st, start, end)
    for sid in log.attrs.get("missing_files", []):
        flags.append(Flag(sid, "metadata", start, end, "no data file", "exclude",
                          f"{sid} is listed in stations.csv but data/{sid}.csv is missing, so it has no usable data."))

    # 2. single-station checks: limits, error codes, spikes, stuck sensors, sun at night
    flags += point.run(stations)

    # 3. network checks: steps, scale changes, sun heating, rain gauge, metadata, real-but-odd
    flags += network.run(stations)

    # 4. point to the volunteer notes where they line up (context only, never a reason to flag)
    add_log_context(flags, log)

    return flags, stations, log


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python check.py <data_pack_folder>")
    pack = Path(sys.argv[1])
    if not (pack / "stations.csv").exists():
        sys.exit(f"{pack} does not look like a data pack (no stations.csv)")
    flags, _, _ = run(pack)
    df = write_flags(flags, Path.cwd() / "flags.csv")
    print(f"wrote flags.csv with {len(df)} rows")
    print(df.groupby(["station_id", "action"]).size().unstack(fill_value=0).to_string())


if __name__ == "__main__":
    main()
