"""Build report.html (one A4 page for the coordinator) from flags.csv.

Usage:  python tools/make_report.py flags.csv report.html
The station verdicts and the visit plan are written by hand below; the grid and the
numbers come from flags.csv.
"""
import sys

import pandas as pd

CHANNELS = [("temp_c", "Temperature"), ("rh_pct", "Humidity"), ("pressure_hpa", "Pressure"),
            ("wind_kmh", "Wind"), ("rain_mm", "Rain"), ("ghi_wm2", "Sunlight")]
NAMES = {"S01": "Saddle Ridge Hut", "S02": "North Mesa School", "S03": "Valley Library",
         "S04": "Foothills Community Garden", "S05": "Eastside Rec Centre",
         "S06": "South Hills Fire Station", "S07": "Riverbend Farm", "S08": "Plains Grange Hall"}
VERDICT = {
    "S01": "All usable. It is colder because it sits 1,300 m higher. Snow totals are fine; the timing within storms is uncertain.",
    "S02": "Usable. Pressure has read 6.8 hPa too high since the board swap on 21 Mar; the summary uses the fixed values.",
    "S03": "Usable apart from 3&frac12; days when the thermometer froze (18&ndash;21 Mar) and four one-off glitches.",
    "S04": "Leave out temperature from 13 Mar and rain from 24 Mar to 2 Apr. The shield is heating up in the sun and getting worse.",
    "S05": "Usable apart from humidity on 7&ndash;11 Mar, when the sensor stayed wet. Its location on the install sheet is wrong.",
    "S06": "Usable. Since the battery swap on 24 Mar the clock runs on local time; the summary shifts it back 6 hours.",
    "S07": "Usable, but treat wind after 26 Mar as provisional. The new anemometer reads about 3.6 times too low.",
    "S08": "Usable. 36 hours are missing (16&ndash;18 Mar, SIM ran out) and one day arrived twice; the copy is removed.",
}
COLOURS = {"exclude": "#b5442c", "correct": "#d39a2c"}


def main(flags_path, out_path):
    f = pd.read_csv(flags_path, parse_dates=["start_utc", "end_utc"])
    t0 = pd.Timestamp("2025-03-01")
    t1 = pd.Timestamp("2025-04-12")
    span = (t1 - t0).total_seconds()

    def x(t):
        return max(0, min(100, (pd.Timestamp(t) - t0).total_seconds() / span * 100))

    # share of station-channel time that is usable as it is or after a fix
    total, lost = 0.0, 0.0
    rows = []
    for sid in sorted(NAMES):
        cells = []
        for ch, label in CHANNELS:
            sub = f[(f.station_id == sid) & ((f.channel == ch) | (f.channel == "all"))
                    & f.action.isin(["exclude", "correct"])]
            bars = ""
            bad = 0.0
            for _, r in sub.iterrows():
                a, b = x(r.start_utc), x(r.end_utc + pd.Timedelta("10min"))
                w = max(b - a, 1.2)
                bars += (f'<span class="seg" style="left:{a:.1f}%;width:{w:.1f}%;'
                         f'background:{COLOURS[r.action]}"></span>')
                if r.action == "exclude":
                    bad += (b - a)
            total += 100
            lost += min(bad, 100)
            cells.append(f'<td><div class="track">{bars}</div></td>')
        rows.append(f'<tr><th><b>{sid}</b> {NAMES[sid]}</th>{"".join(cells)}'
                    f'<td class="verdict">{VERDICT[sid]}</td></tr>')
    usable = 100 - lost / total * 100

    head = "".join(f"<td>{label}</td>" for _, label in CHANNELS)
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Ridgeline network health, spring 2025</title>
<style>
@page {{ size: A4; margin: 13mm 14mm; }}
* {{ box-sizing: border-box; }}
body {{ font: 9.6pt/1.42 Georgia, 'Times New Roman', serif; color: #1d1d1b; margin: 0; }}
.page {{ max-width: 182mm; margin: 0 auto; }}
header {{ border-bottom: 2px solid #1d1d1b; padding-bottom: 5px; margin-bottom: 10px;
          display: flex; justify-content: space-between; align-items: baseline; }}
h1 {{ font-size: 17pt; margin: 0; letter-spacing: -.2px; }}
.meta {{ font: 8.4pt Arial, sans-serif; color: #555; text-align: right; }}
h2 {{ font: bold 8.6pt Arial, sans-serif; letter-spacing: .8px; text-transform: uppercase;
      margin: 0 0 4px; color: #1d1d1b; }}
.answers {{ display: grid; grid-template-columns: 1.15fr 1fr; gap: 14px; margin-bottom: 10px; }}
.answer {{ border-top: 1px solid #1d1d1b; padding-top: 6px; }}
.big {{ font-size: 12.5pt; line-height: 1.3; margin: 0 0 5px; }}
.answer p {{ margin: 0 0 5px; }}
ol {{ margin: 3px 0 4px 16px; padding: 0; }} li {{ margin-bottom: 2px; }}
table {{ width: 100%; border-collapse: collapse; font: 8pt Arial, sans-serif; }}
thead td {{ font-weight: bold; color: #555; padding: 0 3px 3px; font-size: 7.6pt; }}
tbody th {{ text-align: left; font-weight: normal; white-space: nowrap; padding: 4px 6px 4px 0;
           border-top: 1px solid #ddd; width: 1%; }}
tbody td {{ border-top: 1px solid #ddd; padding: 4px 3px; vertical-align: middle; }}
.track {{ position: relative; height: 8px; background: #e9e6df; border-radius: 1px; min-width: 46px; }}
.seg {{ position: absolute; top: 0; height: 8px; border-radius: 1px; }}
.verdict {{ font: 8.4pt/1.3 Georgia, serif; width: 46%; padding-left: 8px; }}
.legend {{ font: 7.8pt Arial, sans-serif; color: #555; margin: 4px 0 10px; }}
.key {{ display: inline-block; width: 16px; height: 7px; vertical-align: middle; margin: 0 3px 0 10px; }}
.scale {{ display: flex; justify-content: space-between; font: 7pt Arial, sans-serif; color: #888; }}
.foot {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; border-top: 1px solid #1d1d1b;
         padding-top: 6px; }}
.foot p {{ margin: 0 0 4px; }}
.small {{ font: 7.8pt Arial, sans-serif; color: #555; margin-top: 8px; }}
</style></head>
<body><div class="page">
<header>
  <h1>Ridgeline network: is the data fit to use?</h1>
  <div class="meta">Six weeks, 1 March to 11 April 2025<br>Prepared for the network coordinator</div>
</header>

<div class="answers">
  <div class="answer">
    <h2>1. Data for the spring climate summary</h2>
    <p class="big">About {usable:.0f}% of the readings can go into the summary, most as they are
    and some after a simple fix that is already worked out.</p>
    <p>Leave out the red stretches in the chart below. The amber ones are usable once corrected:
    S02's pressure, S06's clock and S07's wind. Only S07 rests on a guess about the new anemometer,
    so mark its wind as provisional in the summary.</p>
    <p>The biggest loss is S04's temperature for the last four weeks. Use the neighbours
    (S02, S03 and S05) for that part of the network.</p>
  </div>
  <div class="answer">
    <h2>2. Where to send the technician</h2>
    <p class="big">Foothills Community Garden (S04).</p>
    <p>It has a fault that is still getting worse and that only a visit can fix. In one hour:</p>
    <ol>
      <li>First, look at the white louvred shield around the thermometer: is fresh paint blocking the
      slots, or have plants grown up round the post? Compare a hand thermometer held in shade.</li>
      <li>Clear the slots or the plants, so air can flow through again.</li>
      <li>Check the rain funnel is clear and pour in a measured cup of water to test it.</li>
    </ol>
    <p>S07 is the runner-up, but its readings can be corrected for now and a photo of the anemometer's
    label may be enough to settle it.</p>
  </div>
</div>

<h2>Station by station</h2>
<table>
  <thead><tr><td></td>{head}<td style="padding-left:8px">What it means</td></tr></thead>
  <tbody>{''.join(rows)}</tbody>
</table>
<div class="legend">Each bar is the six weeks from 1 March (left) to 11 April (right).
  <span class="key" style="background:{COLOURS['exclude']}"></span>leave out
  <span class="key" style="background:{COLOURS['correct']}"></span>usable after a fix
  <span class="key" style="background:#e9e6df"></span>fine</div>

<div class="foot">
  <div>
    <h2>Small jobs a volunteer can do</h2>
    <p><b>S06:</b> set the logger clock to UTC, not local time (now 6 hours behind).</p>
    <p><b>S07:</b> photograph the label on the new anemometer, so the 3.6 correction can be confirmed.</p>
    <p><b>S08:</b> put the SIM on automatic top-up, so data stops going missing.</p>
  </div>
  <div>
    <h2>Looks odd but is real</h2>
    <p><b>S01</b> is about 9&deg;C colder with much lower pressure. That is its height, not a fault.</p>
    <p>On <b>29&ndash;30 March</b> most stations read 100% humidity. That was a real storm.</p>
    <p><b>S02</b> needs a pressure calibration when a kit is available, but the fix holds until then.</p>
  </div>
</div>
<p class="small">Every problem, with dates and evidence, is listed in flags.csv ({len(f)} rows).
Times in this report are in UTC. Checked by Tanisha Talathi.</p>
</div></body></html>
"""
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"wrote {out_path} ({usable:.1f}% usable)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
