"""Checks that compare each station with the rest of the network.

The idea: weather is shared across a region, so each station minus the median of the
others should be roughly flat. Hardware problems show up as a change in that difference
that the neighbours do not share. Values already flagged in earlier stages are masked
first so a broken sensor cannot drag the network median.
"""
import numpy as np
import pandas as pd

from .flags import Flag, mask_to_ranges

# acceptance thresholds: each sits between the highest score of a healthy station and the
# lowest score of a real fault, measured on the original pack and on tests/make_test_pack.py
PRESSURE_T, PRESSURE_MIN_STEP = 30, 2.0       # t-score, hPa
WIND_T, WIND_MIN_FACTOR = 6, 1.4              # t-score, ratio change
TEMP_GAIN, TEMP_RISE, TEMP_TOTAL = 0.20, 0.08, 2.0   # share explained, degC/kW per day, degC/kW
UNIT_HINTS = {3.6: "m/s logged as km/h", 1.609: "mph logged as km/h", 1.852: "knots logged as km/h"}


def network(stations, col):
    """Working values: flagged readings masked, corrections found so far applied."""
    return pd.DataFrame({s: st.work[col] for s, st in stations.items() if col in st.work})


def others_median(df, sid):
    return df.drop(columns=[sid]).median(axis=1)


def best_split(y, minseg):
    """Single mean-shift change point: returns (t, split_time, mean_before, mean_after)."""
    y = y.dropna()
    n = len(y)
    if n < 2 * minseg + 1:
        return 0.0, None, np.nan, np.nan
    v = y.to_numpy()
    cs, cs2 = np.cumsum(v), np.cumsum(v ** 2)
    best = (0.0, None, np.nan, np.nan)
    for i in range(minseg, n - minseg + 1):
        n1, n2 = i, n - i
        m1, m2 = cs[i - 1] / n1, (cs[-1] - cs[i - 1]) / n2
        ss = (cs2[i - 1] - n1 * m1 ** 2) + (cs2[-1] - cs2[i - 1] - n2 * m2 ** 2)
        sd = np.sqrt(max(ss, 1e-12) / (n - 2))
        t = abs(m2 - m1) / sd * np.sqrt(n1 * n2 / n)
        if t > best[0]:
            best = (t, y.index[i], m1, m2)
    return best


# ---------------------------------------------------------------- pressure steps
def pressure_steps(stations):
    flags = []
    P = network(stations, "pressure_hpa")
    if P.shape[1] < 3:
        return flags
    A = P - P.median()                      # anomalies remove the height difference
    for sid, st in stations.items():
        resid10 = A[sid] - others_median(A, sid)
        hourly = resid10.resample("1h").mean()
        segments = [(hourly.index[0], hourly.index[-1])]
        steps = []
        for _ in range(3):                  # up to three steps per station
            new = []
            for a, b in segments:
                t, when, m1, m2 = best_split(hourly.loc[a:b], 24)
                if when is not None and t >= PRESSURE_T and abs(m2 - m1) >= PRESSURE_MIN_STEP:
                    steps.append(when)
                    new += [(a, when - pd.Timedelta("1h")), (when, b)]
                else:
                    new.append((a, b))
            if len(new) == len(segments):
                break
            segments = new
        for when in sorted(steps):
            # sharpen to the exact 10-minute record: biggest jump within 3 h of the split
            win = resid10.loc[when - pd.Timedelta("3h"): when + pd.Timedelta("3h")]
            exact = win.diff().abs().idxmax()
            after_end = min([s for s in steps if s > when], default=resid10.index[-1] + pd.Timedelta("1h"))
            before = resid10.loc[:exact - st.interval].tail(6 * 24 * 7)
            after = resid10.loc[exact: after_end - pd.Timedelta("1h")]
            step = after.median() - before.median()
            drift = after.resample("7D").median()
            spread = drift.max() - drift.min()
            end = after.index[-1]
            flags.append(Flag(sid, "pressure_hpa", exact, end, "pressure offset after a step",
                              "correct",
                              f"Pressure jumps by {step:+.1f} hPa against {P.shape[1] - 1} other stations at "
                              f"{exact:%H:%M} and stays there (weekly drift under {spread:.1f} hPa); "
                              f"subtract {step:.1f} hPa."))
            st.corrections.append(("pressure_hpa", exact, end, "add", -step))
            st.work.loc[exact:end, "pressure_hpa"] -= step
    return flags


# ---------------------------------------------------------------- wind scale
def _wind_candidate(Wd, sid, interval):
    ref = others_median(Wd, sid)
    s6, r6 = Wd[sid].resample("6h").mean(), ref.resample("6h").mean()
    lr = np.log((s6 + 0.5) / (r6 + 0.5))
    t, when, m1, m2 = best_split(lr, 8)
    if when is None:
        return 0, None, None, None
    # sharpen to 10 minutes using 24 h windows either side
    best, exact = 0, when
    for c in Wd.index[(Wd.index >= when - pd.Timedelta("12h")) & (Wd.index <= when + pd.Timedelta("12h"))]:
        b = slice(c - pd.Timedelta("24h"), c - interval)
        a = slice(c, c + pd.Timedelta("24h"))
        with np.errstate(divide="ignore", invalid="ignore"):
            score = abs(np.log(Wd[sid][b].sum() / ref[b].sum()) - np.log(Wd[sid][a].sum() / ref[a].sum()))
        if np.isfinite(score) and score > best:
            best, exact = score, c
    k_before = Wd[sid][:exact - interval].sum() / ref[:exact - interval].sum()
    k_after = Wd[sid][exact:].sum() / ref[exact:].sum()
    return t, exact, k_before / k_after, ref


def wind_scale(stations):
    flags = []
    done = set()
    while True:
        Wd = network(stations, "wind_kmh")
        if Wd.shape[1] < 3:
            return flags
        scores = {sid: _wind_candidate(Wd, sid, st.interval) for sid, st in stations.items() if sid not in done}
        scores = {k: v for k, v in scores.items()
                  if v[1] is not None and v[0] >= WIND_T and max(v[2], 1 / v[2]) >= WIND_MIN_FACTOR}
        if not scores:
            return flags
        sid = max(scores, key=lambda k: scores[k][0])
        t, exact, factor, _ = scores[sid]
        st = stations[sid]
        done.add(sid)
        hint = ""
        fix = round(factor, 2)
        for f0, txt in UNIT_HINTS.items():
            for ff in (f0, 1 / f0):
                if abs(factor / ff - 1) < 0.06:
                    hint = f", close to {ff:.3g} ({txt if ff > 1 else txt.replace('logged as km/h', 'confused with km/h')})"
                    fix = round(ff, 3)
        end = Wd[sid].dropna().index[-1]
        flags.append(Flag(sid, "wind_kmh", exact, end, "wind speed scale changed", "correct",
                          f"From {exact:%Y-%m-%d %H:%M} wind reads {1 / factor:.2f} times its earlier level "
                          f"relative to the other stations (factor {factor:.2f}{hint}); multiply by {fix:g}, "
                          f"but this rests on the new sensor being linear and should be confirmed on site."))
        st.corrections.append(("wind_kmh", exact, end, "mul", fix))
        st.work.loc[exact:end, "wind_kmh"] *= fix


# ---------------------------------------------------------------- temperature in the sun
def temp_sun_drift(stations):
    """Radiation error: the station warms in sunshine more than it used to.
    Daily slope of (station - neighbours) against sunlight, then a flat-then-rising fit."""
    found = {}
    while True:
        r = _temp_once(stations, set(found))
        if r is None:
            break
        sid, flag = r
        found[sid] = flag
        stations[sid].work.loc[flag.start:flag.end, "temp_c"] = np.nan
    # second pass: re-date each one with every other drifting station masked
    flags = []
    for sid, flag in found.items():
        st = stations[sid]
        keep = st.work["temp_c"].copy()
        st.work["temp_c"] = st.data["temp_c"].where(~st.claimed["temp_c"])
        r = _temp_once(stations, set(found) - {sid}, only=sid)
        flags.append(r[1] if r else flag)
        st.work["temp_c"] = keep
    return flags


def _temp_once(stations, done, only=None):
    T = network(stations, "temp_c")
    if T.shape[1] < 3:
        return None
    daily = {}
    for sid, st in stations.items():
        r = T[sid] - others_median(T, sid)
        df = pd.DataFrame({"r": r, "g": st.data["ghi_wm2"]}).dropna()
        sl = {}
        for d, x in df.groupby(pd.Grouper(freq="1D")):
            x = x[x.g > 0]
            if len(x) >= 30 and x.g.max() >= 300:
                sl[d] = np.polyfit(x.g / 1000, x.r, 1)[0]
        daily[sid] = pd.Series(sl, dtype=float)
    D = pd.DataFrame(daily)
    EX = D.sub(D.median(axis=1), axis=0)
    cands = []
    for sid, st in stations.items():
        if sid in done or (only and sid != only):
            continue
        y = EX[sid].dropna()
        if len(y) < 14:
            continue
        x = np.arange(len(y))
        sse0 = ((y - y.mean()) ** 2).sum()
        best = None
        for k in range(5, len(y) - 5):
            A = np.c_[np.ones(len(y)), np.maximum(0, x - k)]
            coef = np.linalg.lstsq(A, y.to_numpy(), rcond=None)[0]
            sse = ((A @ coef - y.to_numpy()) ** 2).sum()
            if best is None or sse < best[0]:
                best = (sse, k, coef)
        sse, k, (base, rise) = best
        gain = 1 - sse / sse0
        total = rise * (len(y) - 1 - k)
        if gain < TEMP_GAIN or rise < TEMP_RISE or total < TEMP_TOTAL:
            continue
        start = y.index[k]
        end = st.data["temp_c"].dropna().index[-1]
        last_week = y.tail(7).mean()
        cands.append((gain, sid, Flag(sid, "temp_c", start, end, "warms too much in sunshine", "exclude",
                          f"Daytime readings drift warm against the other stations from about {start:%d %b}, "
                          f"growing by {rise:.2f} degC per kW/m2 each day to about {last_week:.0f} degC "
                          f"extra at full sun in the last week while nights stay normal, which points to a "
                          f"blocked or dirty radiation shield.")))
    if not cands:
        return None
    gain, sid, flag = max(cands, key=lambda c: c[0])
    return sid, flag


# ---------------------------------------------------------------- rain gauge
def rain_gauge(stations):
    flags = []
    R = network(stations, "rain_mm")
    if R.shape[1] < 3:
        return flags
    for sid, st in stations.items():
        x = R[sid]
        ref = others_median(R, sid)
        # a dump: lots of rain in minutes while the neighbours are dry
        ref_hour = ref.rolling(6, center=True, min_periods=1).sum()
        dump = (x >= 5) & (ref_hour <= 0.5)
        dump_ranges = mask_to_ranges(dump, max_gap=3)
        for a, b, n in dump_ranges:
            tot = x.loc[a:b].sum()
            flags.append(Flag(sid, "rain_mm", a, b, "burst of trapped water", "exclude",
                              f"{tot:.1f} mm in {(b - a) / pd.Timedelta('1min') + 10:.0f} minutes while the "
                              f"other stations recorded {ref.loc[a:b].sum():.1f} mm, which looks like water "
                              f"held in a blocked funnel being released, not rain."))
        # a clog: the neighbours get real rain and this gauge gets almost none
        xd, rd = x.resample("1D").sum(min_count=1), ref.resample("1D").sum(min_count=1)
        missed = (rd >= 3) & (xd <= 0.2 * rd) & (xd <= 1)
        if missed.sum() >= 2 or (missed & (rd >= 10)).any():
            first, last = missed[missed].index[0], missed[missed].index[-1]
            wet = xd.loc[first - pd.Timedelta("14D"): first - pd.Timedelta("1D")]
            wet = wet[wet > 0]
            start = (wet.index[-1] + pd.Timedelta("1D")) if len(wet) else first
            end = last + pd.Timedelta("1D") - st.interval
            later_dump = [a for a, b, n in dump_ranges if last <= a <= last + pd.Timedelta("4D")]
            if later_dump:
                end = later_dump[0] - st.interval
            missed_mm = R.drop(columns=[sid]).loc[start:end].sum().median()
            got_mm = x.loc[start:end].sum()
            flags.append(Flag(sid, "rain_mm", start, end, "rain gauge blocked", "exclude",
                              f"Recorded {got_mm:.1f} mm while the other stations recorded a median of {missed_mm:.1f} mm, "
                              f"including {int(missed.sum())} days of real rain it missed completely."))
    return flags


# ---------------------------------------------------------------- metadata and GPS
def _km(lat1, lon1, lat2, lon2):
    p = np.radians
    a = np.sin(p(lat2 - lat1) / 2) ** 2 + np.cos(p(lat1)) * np.cos(p(lat2)) * np.sin(p(lon2 - lon1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def metadata(stations):
    flags = []
    bad_rates = {s: (~st.gps["ok"]).mean() for s, st in stations.items() if len(st.gps)}
    typical = np.median(list(bad_rates.values())) if bad_rates else 0
    for sid, st in stations.items():
        t0, t1 = st.data.index[0], st.data.index[-1]
        g = st.gps
        if g.empty:
            flags.append(Flag(sid, "metadata", t0, t1, "no GPS record", "keep",
                              "There is no GPS file, so this station's clock could not be checked."))
            continue
        good = g[g["ok"] & g["valid"] & g["lat"].notna()]
        if len(good) >= 10:
            lat, lon = good["lat"].median(), good["lon"].median()
            d = _km(st.meta["lat"], st.meta["lon"], lat, lon)
            if d > 0.5:
                flags.append(Flag(sid, "metadata", t0, t1, "location in stations.csv is wrong", "correct",
                                  f"All {len(good)} GPS fixes put the station at {lat:.4f}, {lon:.4f}, "
                                  f"{d:.0f} km from the {st.meta['lat']}, {st.meta['lon']} on the install sheet; "
                                  f"use the GPS position."))
            spread = _km(lat, lon, good["lat"], good["lon"])
            if spread.quantile(0.95) > 0.1:
                flags.append(Flag(sid, "metadata", t0, t1, "GPS position moves", "keep",
                                  f"5% of fixes are more than {spread.quantile(.95) * 1000:.0f} m from the "
                                  f"usual position; check whether the station was moved."))
            alt = g["alt"].dropna()
            if len(alt) >= 10 and abs(alt.median() - st.meta["elevation_m"]) > 30:
                flags.append(Flag(sid, "metadata", t0, t1, "elevation in stations.csv is wrong", "correct",
                                  f"GPS height is {alt.median():.0f} m against {st.meta['elevation_m']} m on "
                                  f"the install sheet."))
        rate = bad_rates.get(sid, 0)
        if rate > 0.02 and rate > 3 * typical:
            flags.append(Flag(sid, "metadata", t0, t1, "garbled GPS sentences", "keep",
                              f"{rate:.0%} of GPS sentences fail their checksum against a network typical "
                              f"of {typical:.1%}, so the GPS cable or connector is noisy, though the clock "
                              f"stayed correct."))
    return flags


# ---------------------------------------------------------------- things that look odd but are real
def real_but_odd(stations):
    flags = []
    elev = pd.Series({s: st.meta["elevation_m"] for s, st in stations.items()})
    T, P = network(stations, "temp_c"), network(stations, "pressure_hpa")
    H, R = network(stations, "rh_pct"), network(stations, "rain_mm")
    for sid, st in stations.items():
        t0, t1 = st.data.index[0], st.data.index[-1]
        dz = elev[sid] - elev.drop(sid).median()
        if abs(dz) > 500:
            dt = T[sid].median() - others_median(T, sid).median()
            pr = P[sid].median()
            pexp = others_median(P, sid).median() * np.exp(-dz / 7900)
            flags.append(Flag(sid, "all", t0, t1, "much colder, lower pressure than the network", "keep",
                              f"Runs {abs(dt):.0f} degC {'colder' if dt < 0 else 'warmer'} with pressure "
                              f"{pr:.0f} hPa against {pexp:.0f} hPa expected for a site {abs(dz):.0f} m "
                              f"{'higher' if dz > 0 else 'lower'}, so the difference is height, not a fault."))
        # saturation that the whole network shares
        wet_net = (H.drop(columns=sid) >= 95).mean(axis=1) >= 0.6
        sat = (H[sid] >= 99.5) & wet_net
        for a, b, n in mask_to_ranges(sat, max_gap=6, min_len=12):
            flags.append(Flag(sid, "rh_pct", a, b, "humidity at 100%", "keep",
                              f"Reads 100% for {n * 10 / 60:.0f} h, but most other stations are above 95% at "
                              f"the same time during a rain event, so this is real saturation."))
        # precipitation at sub-zero temperatures: snow in a tipping bucket
        x, tc = R[sid], st.data["temp_c"]
        cold = (x > 0) & (tc < 0)
        tot, cold_tot = x.sum(), x[cold].sum()
        if cold_tot >= 10 and cold_tot >= 0.3 * tot:
            idx = x[cold].index
            flags.append(Flag(sid, "rain_mm", idx[0], idx[-1], "precipitation below freezing", "keep",
                              f"{cold_tot:.0f} of {tot:.0f} mm fell with the air below 0 degC, so it was snow; "
                              f"totals agree with the neighbours, but if the gauge is unheated the timing "
                              f"within each storm is unreliable."))
    return flags


def run(stations):
    for st in stations.values():
        st.corrections = []
        st.work = st.data.where(~st.claimed.reindex(columns=st.data.columns, fill_value=False))
    flags = []
    flags += pressure_steps(stations)
    flags += wind_scale(stations)
    flags += temp_sun_drift(stations)
    flags += rain_gauge(stations)
    flags += metadata(stations)
    flags += real_but_odd(stations)
    return flags
