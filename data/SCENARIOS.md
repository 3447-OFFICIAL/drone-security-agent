# Scenario ground truth

Property: one site near 18.52 N, 73.85 E. Surveillance day: **2026-12-24 06:00 to 2026-12-25 06:00**, local time (+05:30).
Times from 00:00 to 05:59 are on 25 December.

Definitions: night is 22:00 to 05:00; long parking is 30 minutes or more by an unknown vehicle;
high wind is over 40 km/h; low battery is under 20 %. The blue Ford F-150 is a known (owner's) vehicle.
In telemetry, `zone` is the zone being watched, not the drone's position; altitude 0 means docked.

Alerts are kept **separate** per rule by default. The **merged** view joins one entity's alerts that are
within 10 minutes of each other into one, keeping the highest score.

| # | Scenario | Time, zone | Expected logs | Expected alerts (separate) | Merged | Must NOT alert |
|---|----------|-----------|---------------|----------------------------|--------|----------------|
| 1 | Blue Ford F-150 visits, returns | 08:15-08:50 and 17:40-18:05; main_gate, driveway, garage | One vehicle entity; arrival, parked at garage, departure; 17:40 logged as visit 2 | Low: repeat visitor (17:40) | same | No long-parking alert (known vehicle); nothing at 08:15 |
| 2 | White delivery van, package dropped | 11:00-11:04; main_gate | Van arrives, person leaves a package, van departs | Low: package delivery | same | No loitering or long-parking alert |
| 3 | Unknown grey sedan parked | 13:10-13:55; driveway | One entity, dwell about 45 min | Medium: long parking (13:50) | same | No new entity per frame; no person detected ("nobody getting out") |
| 4 | Strong wind | 15:00-15:20; telemetry | Wind 45 km/h, drone holding in dock | High (safety): hold in dock, one incident | same | No security alert from wind-blown objects |
| 5 | Low battery | about 19:00; telemetry | Under 20 % from about 18:57, 18 % at 19:00 | High (safety): return to dock, one incident | same | No second incident while it recharges |
| 6 | Person in dark hoodie loitering | 23:58-00:06; main_gate (4 frames) | One person entity across midnight, dwell about 8 min | High: night person. High: loitering | One high | No second entity after midnight |
| 7 | Fence climb, then warehouse door | 02:30 perimeter_fence, 02:33 warehouse_door | Same person seen in two zones | Critical: night person (the fence factor lifts it). Critical: perimeter breach. Critical: intrusion path | One critical | No alert below critical for this person |
| 8 | Dog in backyard | 07:00 and 16:00; backyard | Animal logged | None | None | Any alert for any animal |
| 9 | Same F-150 at night | 03:10-03:12; main_gate | Same entity as scenario 1, visit 3 | Low: repeat visitor. Medium: vehicle at night | One medium | Not high or critical |

Totals: **12** alerts separate, **8** merged.

## Quiet frames

All other frames are normal and must raise nothing. They contain no people and no vehicles.
Some use negated wording ("no people visible", "no vehicles in the parking bays"): a detector must not
read these as a person or a vehicle.
