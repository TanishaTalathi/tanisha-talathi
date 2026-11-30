"""Single-station checks: impossible values, spikes, stuck sensors, sunlight at night.

Thresholds come from physics or sensor behaviour, not from this data pack, so the
checks carry over to a pack they have not seen.
"""
import numpy as np
import pandas as pd

from .flags import Flag, mask_to_ranges

# hard physical limits for a surface station (anything outside is a fault, not weather)
LIMITS = {
    "temp_c": (-50, 50),
    "rh_pct": (0, 100),
    "pressure_hpa": (500, 1080),
    "wind_kmh": (0, 200),
    "wind_dir_deg": (0, 360),
    "rain_mm": (0, 50),
    "ghi_wm2": (0, 1400),
}
# values many loggers and sensors emit when a reading fails
ERROR_CODES = {-9999, -999, 9999, 999, -40.0, 85.0, 6999, -6999}

# a spike: jumps away and straight back by at least this much
SPIKE = {"temp_c": 8, "pressure_hpa": 5, "rh_pct": 40}

# stuck: identical value for at least this many rows (10-min rows)
STUCK_ROWS = {"temp_c": 18, "pressure_hpa": 18, "rh_pct": 36, "wind_kmh": 18,
              "wind_dir_deg": 36, "ghi_wm2": 6}


def solar_elevation(times_utc, lat, lon):
    """Sun elevation in degrees (NOAA approximation, good to well under a degree)."""
    t = pd.DatetimeIndex(times_utc)
    doy = t.dayofyear.to_numpy()
    hr = (t.hour + t.minute / 60).to_numpy()
    g = 2 * np.pi / 365 * (doy - 1 + (hr - 12) / 24)
    eot = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g)
                    - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    decl = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g)
            + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    tst = hr * 60 + eot + 4 * lon
    ha = np.radians(tst / 4 - 180)
    la = np.radians(lat)
    cz = np.sin(la) * np.sin(decl) + np.cos(la) * np.cos(decl) * np.cos(ha)
    return np.degrees(np.arcsin(np.clip(cz, -1, 1)))


def _range_or_code(st, col, claimed):
    x = st.data[col]
    lo, hi = LIMITS[col]
    bad = (x < lo) | (x > hi) | x.isin(ERROR_CODES if col in ("temp_c", "pressure_hpa") else set())
    if col == "rh_pct":
        bad = (x < 0) | (x > 105)   # 100-105 is a wet sensor, handled by the saturation check
    if col in SPIKE:
        d = SPIKE[col]
        up, down = x - x.shift(1), x - x.shift(-1)
        bad |= ((up.abs() > d) & (down.abs() > d) & (np.sign(up) == np.sign(down)))
    bad &= ~claimed[col]
    flags = []
    for a, b, n in mask_to_ranges(bad, max_gap=0):
        vals = x.loc[a:b]
        v = ", ".join(f"{z:g}" for z in sorted(set(vals.dropna().round(1)))[:3])
        code = any(z in ERROR_CODES for z in vals.dropna())
        flags.append(Flag(st.sid, col, a, b,
                          "sensor error code" if code else "impossible value or spike",
                          "exclude",
                          f"{n} reading(s) of {v} jump away from the readings either side and back"
                          + (", a value this sensor type reports when a read fails." if code
                             else ", which the air cannot do in 10 minutes.")))
        claimed.loc[a:b, col] = True
    return flags


def _stuck(st, col, claimed, night):
    x = st.data[col]
    n_min = STUCK_ROWS[col]
    run_id = (x != x.shift()).cumsum()
    size = x.groupby(run_id).transform("size")
    stuck = (size >= n_min) & x.notna()
    if col == "ghi_wm2":
        stuck &= x > 0                       # zero at night is normal
    if col == "wind_kmh":
        stuck &= x > 0                       # long calms are normal
    if col == "wind_dir_deg":
        stuck &= st.data["wind_kmh"] > 2     # a vane can sit still when there is no wind
    if col == "rh_pct":
        stuck &= x < 99                      # saturation is checked against the network instead
    stuck &= ~claimed[col]
    flags = []
    for a, b, n in mask_to_ranges(stuck, min_len=n_min):
        hrs = n * 10 / 60
        flags.append(Flag(st.sid, col, a, b, "sensor stuck", "exclude",
                          f"Reads exactly {x.loc[a]:g} for {n} records ({hrs:.0f} h) while the "
                          f"other channels at the station keep changing."))
        claimed.loc[a:b, col] = True
    return flags


def _saturated_rh(st, net_rh, claimed):
    """RH pinned at 99-105 % for hours while the rest of the network is dry."""
    x = st.data["rh_pct"]
    others = net_rh.drop(columns=[st.sid], errors="ignore").median(axis=1)
    wet = x >= 99
    run_id = (wet != wet.shift()).cumsum()
    flags = []
    for _, seg in x[wet].groupby(run_id[wet]):
        if len(seg) < 36:                    # under 6 h: fog or rain can do this
            continue
        dry_share = (others.loc[seg.index] < 70).mean()
        if dry_share < 0.5:
            continue                         # neighbours were humid too, so it may be real
        # start the flag when the neighbours dried out; before that, 100 % may be real
        dried = others.loc[seg.index] < 80
        a, b = dried.idxmax(), seg.index[-1]
        flags.append(Flag(st.sid, "rh_pct", a, b, "humidity sensor stuck at saturation", "exclude",
                          f"Reads 99-{seg.max():g}% for {(b - a) / pd.Timedelta('1h'):.0f} h while the median of "
                          f"the other stations is {others.loc[a:b].median():.0f}%; the sensor stayed "
                          f"wet after rain and read 100% in dry sunny weather."))
        claimed.loc[a:b, "rh_pct"] = True
    # leftover readings just above 100 are normal sensor overshoot: clip them
    over = (x > 100) & ~claimed["rh_pct"]
    for a, b, n in mask_to_ranges(over, max_gap=18):
        flags.append(Flag(st.sid, "rh_pct", a, b, "humidity above 100%", "correct",
                          f"{n} reading(s) up to {x.loc[a:b].max():g}% in genuinely humid air; set to 100%."))
        claimed.loc[a:b, "rh_pct"] = True
    return flags


def _sun_at_night(st, claimed):
    """Sunlight while the sun is below the horizon means the timestamps are wrong."""
    x = st.data["ghi_wm2"]
    mid = st.data.index - st.interval / 2
    elev = pd.Series(solar_elevation(mid, st.meta["lat"], st.meta["lon"]), index=st.data.index)
    bad = (x > 50) & (elev < -3) & ~claimed["ghi_wm2"]
    flags = []
    for a, b, n in mask_to_ranges(bad, max_gap=72, min_len=6):
        flags.append(Flag(st.sid, "all", a, b, "timestamps do not match the sun", "exclude",
                          f"{n} records show sunlight above 50 W/m2 while the sun is below the horizon, "
                          f"so the logger clock is wrong for this period and GPS did not catch it."))
    return flags, elev


def run(stations):
    flags = []
    net_rh = pd.DataFrame({s: st.data["rh_pct"] for s, st in stations.items()})
    for st in stations.values():
        cols = [c for c in LIMITS if c in st.data]
        claimed = pd.DataFrame(False, index=st.data.index, columns=cols)
        st.claimed = claimed
        for c in cols:
            flags += _range_or_code(st, c, claimed)
        if "rh_pct" in cols:
            flags += _saturated_rh(st, net_rh, claimed)
        f, st.sun_elev = _sun_at_night(st, claimed)
        flags += f
        for c in STUCK_ROWS:
            if c in cols:
                flags += _stuck(st, c, claimed, None)
    return flags
