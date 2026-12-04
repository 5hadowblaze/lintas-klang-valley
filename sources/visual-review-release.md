# Release footage review

## Candidate 60f7df2

Reviewed 4 December 2026. The nine captures cover 15 October 2025, MYT, seed 2025. Baseline `KV-E7D3D3B101A1` and doubled feeder `KV-CBF9F2383FFD` use the same representative day. GTFS supply uses the 9 December 2026 weekday proxy. Desktop captures are 1440×900, portrait 420×800. Eight full desktop movies and the separate native portrait were decoded in chronological one-second increments with the final frame. Four consecutive encoded frames were inspected at each event. Full-resolution crops, event states, screenshot wall times and camera projections were checked against the movies.

| Clip | Seconds | Observed result and acceptance |
| --- | --- | --- |
| 01 region | 0–9.68 | Regional network and coast, KLCC buildings at 4.84, then Port Klang at 8.25. The clock is visible throughout. Pass. |
| 02 transfer | 1.79–18.48 | Stable track through access, wait, feeder at 7.64, schematic transfer at 8.24, train at 9.15 and egress at 13.42. The distinct wheelchair appears by 18.27. At 15.69–16.50 the arrival is held onscreen, exposing a defect. The orange walk crosses the bank and the pedestrian stops in the depicted river at 101.6953° E, 3.1478° N. The representative destination coordinate was used directly. Requires correction. |
| 03 riders | 1.82–12.12 | Continuous junction travel and distinguishable labels for the cyclist and motorcycle. The riders stay centred. Pass. |
| 04 kerb | 1.85–14.52 | Empty approach, occupied taxi, empty reposition and van loading are visible. The former offscreen switch at 1.8–2.2 is corrected. All 85 sampled actor projections stay inside the safe frame. Pass. |
| 05 car | 1.85–23.40 | Turns remain on the roadway. The 9.50 overhead switch keeps the selected car in frame. At 14.91–23.40 the separately timed native SUMO junction shows the selected queueing vehicle advancing into its turn. All 139 sampled projections remain visible. Pass. |
| 06 station | 1.80–22.00 | Bus approach, modelled dwell and departure at PJ133. Elevated train at Taman Jaya from 7.83, tunnel cutaway at KLCC from 14.07, then KL Sentral inspector by 20.09. All 79 tracked projections are safe. Pass. |
| 07 comparison | 2.77–7.08 | Baseline and scenario share centre, pitch, bearing, zoom and terrain height, including the selected link at 38.41295 m. Morning/evening displayed values change and return on scrub. The panel explicitly describes representative corridor flow and the 78 entries × 2,000 vehicles sample. Minor label defect at 4.48. The two taxi subclasses appear under the same “Taxi & e-hailing” name. |
| 08 recovery | 1.82–10.52 | KLCC, narrow view, Kuala Langat and an intercepted GPS update. At 8.90 and 10.43 the actor log retains the same bus, its coordinates 101.560685° E, 3.022501° N and its visibility. The movie composites only the left 420 pixels of the desktop layout into the portrait inset, concealing the selected marker and part of the interrupted status and clock. GPS state retention passes the trace check. Movie evidence needs correction. |
| 09 portrait | 0–6.24 | On the native-size phone capture, the inspector opens/closes, the towers and outer zone are visible and the clock remains accessible. Pass. |

The image capture p95 / worst wall-time gaps in milliseconds for 01–09 respectively were 67/108, 79/147, 88/131, 92/158, 97/192, 93/159, 116/208, 85/195 and 83/107. Browser animation callback p95 was 16.8 ms throughout. Its worst gaps were 16.8, 33.4, 33.3, 33.4, 33.4, 66.7, 116.8, 233.2 and 83.3 ms. All 503 sampled vehicle or traveller projections fall inside their safe frames across 02–06 and 08. Each movie is encoded at 25 fps with real source frame times. None of the nine capture logs reports a browser error.
