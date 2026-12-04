# Independent review of the nine release recordings

**Outcome.** All nine recorded walkthroughs pass their visual checks on build `3b12dcea28c120029e9ad0ee5f41ad9aa8d7ec9d`. The final arrival is on the Central Market frontage, the comparison distinguishes empty and occupied taxis and the interrupted feed visibly retains its selected bus. All 497 sampled follow positions remain inside their safe frames.

The baseline is `KV-AF1FEC4FC0A3`. The doubled Kajang feeder case is `KV-31E7CB70121B`. Each movie starts at 08:00 on 15 October 2025, seed 2025, Asia/Kuala_Lumpur. Timetable scenes explicitly use the Wednesday 9 December 2026 GTFS proxy. Shot 08 switches to the source timestamp of its archived 4 December 2026 GPS observation.

On 4 December 2026 the reviewer decoded each whole movie at one-second intervals through its last frame, then four consecutive 25 fps frames around each event. Full-resolution crops were compared with phase, coordinate, camera and timing logs. Times below are movie seconds. The clocks in the observations are local simulation or source times.

| Clip | Seconds | Expected action and observed result |
| --- | --- | --- |
| 01, region to street | 0–9.68 | The map orbits, settles on the recognisable KLCC towers at 4.86 and reaches the Port Klang river/port at 8.27. Labels, terrain and the full 08:00–08:01 clock remain readable. |
| 02, multimodal journey | 1.77–17.97 | Traveller `J-F3D24326EC` walks, waits, boards the feeder at 7.57 (08:23), transfers at 8.18, boards the rail vehicle at 9.82 (08:32) and walks from 14.06. At 15.20 (08:53) the glyph and orange trace stop on dry frontage at 101.6954105° E, 3.1451617° N. Adjacent frames hold the “arrived” state. The later wheelchair replay has its distinct profile. |
| 03, bicycle and motorcycle | 1.74–11.92 | Cyclist `J-B76A5F3BFA` follows street geometry through the 5.29 crossing. Motorcycle `J-CD8DF58E51` appears at 7.02 and travels along its road through 08:06. Both labels and their selected profiles remain in frame. |
| 04, taxi and freight | 1.80–14.25 | `TAXI-petaling-jaya-kuala-lumpur-am` remains visible with zero aboard on approach, one at pickup (3.63, 08:07), then zero during repositioning (10.41, 08:34). Van `J-2A5A356EDB` switches from delivery to loading at the kerb, visible from 12.95 and held through 14.24. |
| 05, car and queue | 1.75–23.09 | Car `J-F3F811BEE2` turns along its road without losing the marker on the overhead change at 9.36. At 14.70 the separate native SUMO junction shows the stopped, orange-ringed car `v131`. It advances through an actual right turn from Jalan Kajang Raya to Jalan Wan Siew at 21.20. Its local morning clock and signal states are visible. |
| 06, stop and track | 1.70–21.43 | The PJ133 bus approaches, dwells at 3.50 and departs. Its ID is `bus:P0010:P001002:0:e979f67023@27600`; the label identifies the nine-second modelled dwell. KJ trip `rkl:KJ:shp_KJ_1:1:c87e06cb50@25920` stops on Taman Jaya’s viaduct at 9.43 (08:01). The `@27600` trip is visible in the labelled KLCC tunnel cutaway at 15.49 (08:03). The KL Sentral station inspector opens at 19.68. |
| 07, compared scenario | 2.41–6.52 | Both maps render and lock, including terrain height of 38.41295 m at the selected corridor. The signed difference and clock change for 17:00 at 4.13 and return to 08:00 at 5.05. The inspector identifies 78 entries × 2,000 vehicles, representative corridor flow and distinct empty/occupied taxi rows. The new comparison pane briefly shows its background while its tiles load around 1.0 s. |
| 08, resize and feed interruption | 1.82–11.48 | Downtown and Kuala Langat both render, the 420×800 inset shows the complete responsive layout at 3.86–5.65 and the desktop is restored at 6.74. At 9.89 and 11.40, the same orange bus `bus:bus-71be745231aafe4c` on route U7520 is plainly visible at 101.560685° E, 3.022501° N. The banner changes from archived to interrupted while the symbol, coordinates, source card and 19:51 clock remain stable. The card gives the fix time as 19:50:37 MYT. |
| 09, portrait | 0–6.04 | The separate 420×800 recording shows a complete clock and map. The inspector opens, search returns Kuala Langat, and the zone panel is readable at 4.59. Both the downtown and outer camera leave controls reachable. |

## Timing and interpretation

Every film is H.264 at 25 fps with source screenshot times recorded separately. The table gives milliseconds between captured screenshots and between browser animation callbacks for the same active clip. No capture reports a page error.

| Clip | Source screenshots | Screenshot median / p95 / max, ms | Browser rAF p95 / max, ms |
| --- | ---: | ---: | ---: |
| 01 | 201 | 48 / 55 / 105 | 16.7 / 16.8 |
| 02 | 349 | 50 / 61 / 103 | 16.7 / 33.4 |
| 03 | 226 | 50 / 64 / 144 | 16.8 / 33.4 |
| 04 | 281 | 50 / 58 / 101 | 16.7 / 16.8 |
| 05 | 453 | 50 / 58 / 94 | 16.8 / 33.4 |
| 06 | 436 | 50 / 57 / 108 | 16.7 / 16.8 |
| 07 | 136 | 46 / 62 / 138 | 16.8 / 66.7 |
| 08 | 241 | 46 / 59 / 360 | 16.8 / 16.8 |
| 09 | 138 | 45 / 51 / 71 | 16.8 / 16.8 |

The longest screenshot gap was 360 ms in the resize sequence. The independent 1920×1080 recorder-free benchmark on the same revision reports MapLibre-rendered means of 57.6 fps regionally, 59.7 at KLCC and 58.9 at Port Klang, with cold model/map readiness in 792 ms on the recorded Apple M5 Pro. These are checks of the filmed windows and target hardware. The movies also show the practical limits of close views: rider bodies are small next to their labels, and foreground geometry can briefly occlude the body of a selected actor while the tracking ring remains clear.
