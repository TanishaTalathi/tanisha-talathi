Tanisha Talathi
tanisha.talathi@mitwpu.edu.in
Video: https://youtu.be/B2lUHbe-u08
Run: python check.py <path-to-data-pack>

# Ridgeline weather network checker

Reads a data pack (stations.csv, data/, gps/, maintenance_log.md) and writes `flags.csv` into the folder you run it from, with one row per problem I think is real. The report for the coordinator is `report.html` and my reasoning is in `DECISIONS.md`.

## How to run

Python 3.10 or newer.

```
pip install -r requirements.txt
python check.py path/to/ridgeline_data_pack
```

It takes about 5 seconds and prints a count of flags per station. The data pack is not in this repository.

Optional extras:

- `python tests/make_test_pack.py <pack> <output_folder>` builds a copy of a pack with 11 planted faults, runs the checker on it and reports what it found, missed, or flagged by mistake.
- `python tools/make_report.py flags.csv report.html` rebuilds the coordinator report from the flags (the station verdicts and visit plan in it are written by hand).
- `python tools/show.py <pack> <station> <channel> <from> <to>` plots one station against the median of the others (needs `pip install matplotlib`).

## How it works

The checks run in a fixed order, because a station with a wrong clock or a broken sensor would otherwise distort every comparison made after it.

1. Timeline (`qc/timing.py`)
   - Logger clock against GPS time. Each GPS line carries the logger's timestamp and the true GPS time; a lasting difference of at least half a logging interval means the clock is wrong, and the data timestamps are shifted back to UTC from the row where the clock jumped.
   - Repeated timestamps. Identical copies are dropped (`correct`); copies with different values are excluded because there is no way to tell which is right.
   - Gaps of an hour or more are flagged so the summary knows those days are incomplete.
2. Single station (`qc/point.py`)
   - Physical limits and known sensor error codes (for example -40 and 85 for temperature, -9999).
   - Spikes: a reading that jumps away and straight back in one step.
   - Stuck sensors: the same exact value for hours while the other channels keep changing. Zero wind and zero night sunlight are allowed.
   - Humidity stuck at 99 to 105 % for over 6 hours while most other stations are dry. Readings just over 100 % in genuinely humid air are set to 100.
   - Sunlight above 50 W/m2 while the sun is below the horizon, which would mean a clock error that GPS missed.
3. Against the network (`qc/network.py`). Each station is compared with the median of the others, using anomalies so that height differences cancel out. Flagged readings are masked first.
   - Pressure steps: a lasting jump in the station-minus-network difference, found with a change-point test and sharpened to the exact 10-minute record.
   - Wind scale changes: a lasting change in the station's wind as a ratio of the network. The fix is the before/after ratio, and the note says if it matches a unit mix-up (m/s, mph, knots).
   - Radiation shield heating: each day, how much warmer the station gets per unit of sunlight than its neighbours; a flat-then-rising fit finds a station that starts warming more than it used to.
   - Rain gauge blocked (neighbours get real rain, this gauge gets almost none) and bursts of trapped water (several mm in minutes while neighbours are dry).
   - Metadata: GPS position and height against stations.csv, and the GPS checksum failure rate.
   - Odd but real (`keep`): a station whose difference is explained by its height, humidity at 100 % that most of the network shares, and precipitation at sub-zero temperatures.
   - Wind and temperature checks are iterative: the worst station is corrected or masked before the rest are tested again, so two faulty stations don't hide each other.
4. Context (`qc/context.py`). Where a change lines up with a volunteer note within two days, the note says so. The log never creates a flag on its own, because another pack will have different notes.

## Choices and assumptions

- Timestamps mark the end of each 10-minute interval. `start_utc` and `end_utc` are the first and last affected records, in true UTC after any clock fix.
- `channel` is `all` for problems with the whole record (clock, gaps, duplicates) and `metadata` for stations.csv, GPS and missing files.
- A gap is marked `exclude` to tell the summary there is no data for that period, not that existing data is bad.
- The checker lists corrections but does not write a corrected dataset. Each `correct` row says exactly what to apply.
- Neighbour checks need at least three stations with data.
- Thresholds (`qc/network.py`) were set between the highest score of a healthy station and the lowest score of a real fault, measured on both the original pack and the altered test pack. The margin is widest for pressure steps and narrowest for wind scale changes.

## What I did not get to

- Writing out a corrected copy of the data.
- Excluding only daytime temperature at a station whose shield heats up. The whole period is excluded instead, because the cause is not confirmed.
- Checking whether a rain gauge is heated. Snow in an unheated tipping bucket may be recorded hours late, so S01's storm timing is uncertain even though its totals agree with the neighbours.
- A full neighbour check on wind direction. I checked S07 by hand after its anemometer swap and found no change, but the checker does not test direction.
- Small clock drift (under 5 minutes), which cannot move a reading into the wrong 10-minute slot.
- Unit tests for each function. The altered-pack test checks the whole pipeline end to end.
