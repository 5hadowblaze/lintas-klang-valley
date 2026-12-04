# Recording protocol
Service date 2025-10-15 (Wednesday), Asia/Kuala_Lumpur; seed 2025. Baseline and a 2× Kajang feeder scenario, same population. Set the replay explicitly per shot. Record independent clips from the production build, at desktop 1440×900 DPR 1, plus a 1920×1080 frame timing pass and narrow viewport recovery. Save camera coordinates, clip file, Git revision, timing samples and run IDs in the capture manifest. Inspect the rendered output as ordered timestamped decoded frames. Retain matching captures after a visible fix.
 
| Sequence | Reproducible action | Acceptance |
|---|---|---|
| 01 Region to street | Region, orbit, central KL, Port Klang; 08:00 | Eased transitions, continuous clock, recognisable buildings and regional labels |
| 02 Interchange journey | Petaling Jaya to Kuala Lumpur, transit and step-free | Inspect one ID through a crossing, wait, feeder, rail and egress |
| 03 Cycle and motorcycle | Select sample riders in the same run | Direction, continuous junction travel and permitted route |
| 04 Taxi and kerb | Taxi approach, pickup, occupied and empty; select freight stop | Zero passenger kilometres on empty legs, loading delay |
| 05 Car | Follow AM car, overhead view | Carriageway, heading and stable follow |
| 06 Transit interchange | Inspect bus, train and KL Sentral | Dwell, track, stops, correct source and timing |
| 07 Compare | Double Kajang feeder frequency; side-by-side AM, evening, resume | Locked camera and clock; same exported flow as inspector |
| 08 Stress | Pan peak, narrow resize, Kuala Langat, interruption | Controls, fallback, regional continuity and frame times |

The integrated capture uses the full composited browser viewport at 1440×900, plus a separate 420×800 portrait recording. The source screenshots carry wall-clock times. FFmpeg preserves their elapsed timing in a 25 fps H.264 movie. Capture frames, browser animation-frame intervals and followed-object screen positions are stored separately. The no-recorder 1920×1080 benchmark measures application rendering. The clock is reset to service minute 480 after the city is ready. All interaction sequences use the ordinary page controls.

The interchange sequence follows PJ133 Sheraton PJ, elevated Taman Jaya and the KLCC underground cutaway. The bus dwell is a labelled model assumption because its GTFS arrival and departure are equal. The car sequence also opens a separate SUMO junction run at Jalan Wan Siew × Jalan Kajang Raya, where native vehicle traces and the signal phase show a stopped car progressing through a turn. The stress sequence interrupts an actual feed refresh call after loading its archived response.
