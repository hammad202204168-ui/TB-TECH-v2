# Simulation of 1000 users

Server: http://127.0.0.1:8124. Seed 7. 12 parallel workers. Run time 129.4 s. X-ray model available: True.

| User type | Count |
|---|---|
| adult | 549 |
| child | 83 |
| invalid | 108 |
| pdf | 35 |
| report | 27 |
| saved | 118 |
| share | 44 |
| xray | 36 |

Screen request latency (ms): median 627, 95th percentile 3466, slowest 8661.
Reports saved: 162; unique report numbers: 162; monitor status: stable.

## Failures: 0

None.

## What this run does and does not show
- Run with a stand-in X-ray model installed, so the upload, heat-map and quality-check path ran for the X-ray users (their pictures were random noise, so this tests behaviour, not accuracy).
- Checks: no server errors, invalid input refused, medical rules (supporting findings never lower a level, hemoptysis never Lower, positive Xpert is Higher, adding a symptom never lowers the score, same input gives the same result), unique report numbers, verify pages and PDFs open, phone numbers never in the CSV export, visit count matches.
- Not shown: accuracy of your real model, and speed on a production server (one process on a shared CPU).
