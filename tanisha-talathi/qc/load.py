"""Read a data pack: stations.csv, data/Sxx.csv, gps/Sxx.nmea, maintenance_log.md."""
from dataclasses import dataclass, field
from functools import reduce
from pathlib import Path
import re

import numpy as np
import pandas as pd

CHANNELS = ["temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"]


@dataclass
class Station:
    sid: str
    meta: dict
    raw: pd.DataFrame            # logger rows exactly as written, in file order
    gps: pd.DataFrame            # parsed NMEA sentences
    data: pd.DataFrame = None    # cleaned: true UTC index on a regular grid
    interval: pd.Timedelta = pd.Timedelta("10min")
    clock_fix: list = field(default_factory=list)


def nmea_checksum_ok(sentence: str) -> bool:
    if not sentence.startswith("$") or "*" not in sentence:
        return False
    body, _, given = sentence[1:].partition("*")
    calc = reduce(lambda a, ch: a ^ ord(ch), body, 0)
    return given.strip().upper()[:2] == f"{calc:02X}"


def _deg(value, hemi):
    if not value:
        return np.nan
    v = float(value)
    d = int(v // 100)
    r = d + (v - d * 100) / 60
    return -r if hemi in ("S", "W") else r


def read_nmea(path: Path) -> pd.DataFrame:
    rows = []
    if not path.exists():
        return pd.DataFrame(columns=["logger_t", "type", "ok", "valid", "gps_t", "lat", "lon", "alt"])
    for line in path.read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        lt, _, sent = line.strip().partition(",")
        f = sent.split("*")[0].split(",")
        r = dict(logger_t=pd.to_datetime(lt, errors="coerce"), type=f[0].lstrip("$"),
                 ok=nmea_checksum_ok(sent), valid=False, gps_t=pd.NaT,
                 lat=np.nan, lon=np.nan, alt=np.nan)
        try:
            if r["type"].endswith("RMC") and len(f) >= 10:
                r["valid"] = f[2] == "A"
                if f[1] and f[9]:
                    r["gps_t"] = pd.to_datetime(f[9] + f[1][:6], format="%d%m%y%H%M%S", errors="coerce")
                r["lat"], r["lon"] = _deg(f[3], f[4]), _deg(f[5], f[6])
            elif r["type"].endswith("GGA") and len(f) >= 10:
                r["valid"] = f[6] not in ("", "0")
                r["lat"], r["lon"] = _deg(f[2], f[3]), _deg(f[4], f[5])
                r["alt"] = float(f[9]) if f[9] else np.nan
        except ValueError:
            r["ok"] = False
        rows.append(r)
    return pd.DataFrame(rows)


def read_maintenance_log(path: Path) -> pd.DataFrame:
    """Lines like '2025-03-21  S02  note text'. Used only to add context to notes."""
    rows = []
    if path.exists():
        for line in path.read_text(errors="replace").splitlines():
            m = re.match(r"\s*(\d{4}-\d{2}-\d{2})\s+(S\d+)\s+(.*)", line)
            if m:
                rows.append(dict(date=pd.Timestamp(m.group(1)), sid=m.group(2), text=m.group(3).strip()))
    return pd.DataFrame(rows, columns=["date", "sid", "text"])


def load_pack(folder) -> tuple[dict, pd.DataFrame]:
    folder = Path(folder)
    meta = pd.read_csv(folder / "stations.csv")
    stations, missing = {}, []
    for _, m in meta.iterrows():
        sid = m["station_id"]
        f = folder / "data" / f"{sid}.csv"
        if not f.exists():
            missing.append(sid)
            continue
        raw = pd.read_csv(f)
        raw["logger_t"] = pd.to_datetime(raw["timestamp_utc"], errors="coerce")
        for c in CHANNELS:
            if c in raw:
                raw[c] = pd.to_numeric(raw[c], errors="coerce")
        st = Station(sid=sid, meta=m.to_dict(), raw=raw, gps=read_nmea(folder / "gps" / f"{sid}.nmea"))
        if "logger_interval_min" in m and pd.notna(m["logger_interval_min"]):
            st.interval = pd.Timedelta(minutes=float(m["logger_interval_min"]))
        stations[sid] = st
    log = read_maintenance_log(folder / "maintenance_log.md")
    log.attrs["missing_files"] = missing
    return stations, log
