# Klang Valley simulator verification

[Open Lintas](../) · [Play the nine browser walkthroughs](./) · [Independent timestamped review](checks/visual-review-verified.md)

The reviewed application build is `3b12dcea28c120029e9ad0ee5f41ad9aa8d7ec9d`. The regional baseline is `KV-AF1FEC4FC0A3` and the doubled Kajang feeder run is `KV-31E7CB70121B`. All nine recordings use seed 2025. The model represents Wednesday 15 October 2025, Malaysia time. Bus and rail schedules use a proxy Wednesday, 9 December 2026. The final feed-interruption scene explicitly switches to the timestamp of the saved bus GPS feed.

## What changed during review

The early car route cut across water. Directed OSM geometry corrected the alignment. The full-viewport recorder now captures the replay clock and responsive portrait layout. Following a taxi or switching a moving car to overhead keeps the selected actor visible. The two comparison cameras share a terrain target as well as the horizontal pose. Stale-feed playback retains the selected bus and its last coordinates.

Reviewing a held arrival exposed a final pedestrian connector into the river. The corrected walk ends at Central Market's mapped entrance, OSM node 11598035775 at 101.6954105° E, 3.1451617° N. The transferred passenger follows the pedestrian network. Schematic snaps between network and stop positions, and unknown step-free conditions, are labelled. Across 1,315 candidate path/profile combinations, 1,314 passed checks against 3,712 mapped water polygons and grade-separated crossings. The unsupported Subang Jaya–Kajang wheelchair approach is excluded. [Spatial audit](checks/pedestrian-water-audit.json)

Every final movie was decoded and reviewed as sequential frames with event times and browser diagnostics. Across the nine movies, 497 recorded follow probes had 0 outside the camera's safe frame. Each gallery entry links its original clip, camera states, source capture times and frame trace. The 25 fps container can repeat a source screenshot. [Machine checks](checks/recordings.json) · [Prior review of the shoreline, labels and resize](checks/visual-review-release.md) · [Earlier camera review](checks/visual-review-final.md)

Two side-by-side comparisons match the old and new footage at the same action. One starts at the regional orbit. The other aligns both journeys to their arrival event. [Matched orbit](matched-region.mp4) · [Matched arrival](matched-arrival.mp4)

James Potter's Zone One keeps orbit, reset, station departures and vehicle inspection accessible above the London map. Lintas uses that interaction pattern with a persistent replay clock, a source label on each selected vehicle and one shared camera during scenario comparison. [Zone One](https://london.jamespotter.dev/) · [Creator's project page](https://jamespotter.dev/)

## Desktop frame pacing

The benchmark uses Chrome 158.0.8127.108, Apple M5 Pro, 24 GiB RAM, Metal and a 1920 × 1080 viewport at DPR 1. A new browser context reached map/model readiness in 792 ms against the running server. Each scene was panned without recording. The local movie encoder and browser animation-frame interval have separate timing records.

| Scene | Mean map fps | 95th percentile frame | Longest interval | Loaded tiles | JS heap | Browser RSS¹ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Klang Valley | 57.6 | 18.4 ms | 138.7 ms | 142 | 125 MiB | 1259 MiB |
| KLCC / Petronas | 59.7 | 20.4 ms | 32.8 ms | 175 | 316 MiB | 1573 MiB |
| Port Klang | 58.9 | 18.7 ms | 68.7 ms | 194 | 439 MiB | 1791 MiB |

¹ Summing resident process sizes can count shared pages more than once. JVM and API memory are separate. [Full benchmark and frame intervals](frame-pacing.json)

## Model and field validation

- Across eleven jurisdictions, the weighted population export represents 8,932,700 residents and 19,205,305 weekday resident journeys. Stable IDs connect 3,872 sampled households, 4,840 people and 7,260 tours. When a sampled mode lacks a verified path, the exporter resamples the remaining eligible modes and records that decision. [Population audit](checks/population-audit.json)
- The Kajang morning corridor carries 83 native link entries in the baseline and 78 under the doubled feeder. Multiplying the 0.05% sample by 2,000 and dividing by three hours yields 55,333 and 52,000 modelled vehicles/hour. Both views now identify these as representative corridor volumes and show separate occupied and empty taxis. 684 link-period records were checked across both engines and both runs. [CSV verification](checks/corridor-exports.json) · [Browser checks](checks/ui-checks.json)
- The native MATSim job `KV-AF1FEC4FC0A3-NDD79F7B3` completed 5,499 of 5,499 sampled road plans. Across 11,653 operated transit trips, 1,561 of 1,627 intended passenger journeys completed. 66 were deferred after missed boarding. [Native job](checks/native-job.json)
- On 2,463 held-out rail station pairs, the model gave 102,139 gate trips against 108,307 observed. Mean absolute error was 51.3 daily gate trips per pair. On 1,007 independently held-out bus passages on 70 routes, GPS-derived times differed from the proxy schedule by 112.1 seconds on average in absolute terms. [Rail and road coverage](../diagnostics/validation.json) · [Bus residuals and route coverage](../diagnostics/bus-holdout.json)
- The SILO housing study `SILO-C4CE23F47086C075` compares four policy cases under three assumptions through 2035. The future-year intervention check compares like-for-like regional population and job controls. R5 reports access to jobs, mapped schools and health services. [Housing results](../diagnostics/silo-growth.json) · [R5 results](../diagnostics/r5-access.json) · [Intervention checks](checks/interventions.json)

## Open evidence requests

The 2025 road count source supplies annual all-vehicle daily totals. A directional, geocoded site, reporting interval and vehicle class are needed for street-level volume error or bias. A weighted local household travel diary would constrain mode switching. Dated station entrances, working lifts, ramps and kerbs are needed to verify continuous wheelchair access. Route-specific micromobility permissions, actual taxi pickup records and a historical service snapshot would improve other affected outputs. Schematic station connectors, lane offsets, dwell times and representative kerb activity set limits on fine-scale inference. These field checks remain open. [Sources and data requests](../data/sources.json) · [Coverage by jurisdiction and mode](../data/mode-coverage.json)
