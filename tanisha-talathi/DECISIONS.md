# Decisions

All times are UTC.

## 01 The visit

I'd send the technician to S04, the Foothills Community Garden. It's the only station where we're losing data every day that I can't get back in software. Since about 13 March its temperature has been running warm in sunshine, up to around 5 °C at full sun by the last week, while the nights look fine. That points to the radiation shield. It's still getting worse, so the longer we wait the more we lose. The rain gauge there also blocked for about 10 days (leaves and a bird nest), and the trees are still there, so it'll probably happen again.

The first thing I'd want checked is the shield, before anyone cleans it. A photo first: the garden committee repainted the post on 15 March, so look for paint on or between the louvres. Then hold a reference thermometer in the shade next to it and note both readings, so we know how big the error actually is. After that, clear or swap the shield and repeat the comparison. With the time left, clean the rain funnel, put a leaf guard on it, and pour in a measured amount of water to check the tipping bucket still counts properly.

S07 was my second choice. Its new anemometer reads far too low. But I can correct that in software for now, and a volunteer can send a photo of the label on the new sensor. That's enough to confirm the factor, so it doesn't need a technician's hour.

## 02 Least certain call

The one I'm least sure about is multiplying S07's wind by 3.6 after 26 March.

What makes me think it's right: the step happens at 15:40 that day, which is when the volunteer fitted the new anemometer. The before/after ratio comes out at 3.67, very close to 3.6, the m/s to km/h conversion. A sensor sending m/s into a port that expects km/h is an easy mistake to make.

What makes me doubt it: the new sensor is a different brand plugged into the old port, so it could just have a different calibration constant that happens to land near 3.6. When I split the data by wind speed, the factor isn't constant either. It's about 4.6 in light wind and about 2.7 in strong wind, although there isn't much strong-wind data after the swap.

What would settle it: the model number of the new anemometer. With the datasheet I'd know what it actually outputs.

## 03 Where the AI was wrong

When I used Claude to check my solar noon calculation against the data, it first took the sunlight-weighted middle of each day and got 18:36 UTC. All eight stations agreed, so it looked believable, but my hand calculation said 19:08. The difference was too big to ignore. The problem turned out to be afternoon cloud: less sun in the afternoon pulls the "middle" earlier. Using the midpoint between sunrise and sunset instead gave 19:07:30, which matches.

Its next attempt gave a sunrise/sunset midpoint of 11:55 UTC. That's before sunrise here, so it had to be wrong. Sunset in Colorado falls after midnight UTC, so grouping readings by UTC date split each day in two.

## 04 Next year

With 500 stations I'd compare each one with its nearest neighbours at a similar height instead of the median of the whole network. I'd set thresholds by planting fake faults in real data and counting how many get caught and how many false alarms there are. I'd run the checker daily, not once at the end. And since nobody will read every flag, the output should be a short ranked list of problems, with the rest stored for reference. The volunteer log should become a simple form (date, time zone, what was changed, model number) rather than free text.

I'd drop the "keep" rows, the one-row-per-glitch flags (a weekly count is more useful), and matching flags to log notes by date.

What I wouldn't automate: applying corrections like ×3.6 or −6.8 hPa without someone confirming them, throwing out extreme weather that might be real, deleting raw data, changing station locations in the register, and deciding where a technician goes. The checker can suggest these, but a person should decide.

## 05 By hand

S04 is at 105.146° W. The sun moves 1° every 4 minutes, so 105.146 × 4 ≈ 421 minutes, or about 7 hours 1 minute after noon at Greenwich. That puts mean solar noon at about 19:01 UTC. Around the March equinox the sun runs about 7–8 minutes behind the clock (the equation of time), so on 20 March the sun is highest at roughly **19:08 UTC**, which is 13:08 local time. Its height then is about 90° − 39.75° ≈ 50°.

This is useful because it checks a station's clock without needing GPS. Sunlight at every station should peak around 19:08 UTC; a logger set to local time, like S06 after 24 March, peaks about 6 hours earlier in the file. It also helps with S04: heating from the sun should peak near solar noon, while warm air peaks later in the afternoon.
