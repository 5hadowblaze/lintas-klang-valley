# Lintas · Klang Valley mobility atlas

[Open the simulator on your phone or computer](https://5hadowblaze.github.io/lintas-klang-valley/) · [Watch the nine recorded walkthroughs](https://5hadowblaze.github.io/lintas-klang-valley/review/)

Lintas models regional transport and housing in the Klang Valley. The map covers Greater Kuala Lumpur’s ten core authorities plus Kuala Langat. It opens on Wednesday 15 October 2025 at 08:00 Malaysia time. The regional model has eleven travel analysis zones. Streets, mapped facilities, buildings, stations and vehicle paths have finer geometry than the demand estimates.

## People through the day

Tap an area to follow its residents. **Morning 08:00** shows their destinations as they leave home. **Evening 18:00** shows where they return from. Tap **Details** to see the estimated trips for every other area and the journeys within the home authority. The clock uses Malaysia time. [Kajang at 08:00](https://5hadowblaze.github.io/lintas-klang-valley/?view=people&place=kajang&hour=8) · [Kajang at 18:00](https://5hadowblaze.github.io/lintas-klang-valley/?view=people&place=kajang&hour=18) · [Watch the phone demo](https://5hadowblaze.github.io/lintas-klang-valley/review/kajang-flows.mp4)

[Play the population map](https://5hadowblaze.github.io/lintas-klang-valley/?view=people) · [Watch the 17-second day replay](https://5hadowblaze.github.io/lintas-klang-valley/review/people-day.mp4). Move the clock or tap an hour in the chart. Each circle grows with the number of regional residents estimated to be present. Compare its outline at midnight with its size now. Tap an area to see where journeys are coming from and going to. Zoom from local authorities to neighbourhood cells. The finest cells are approximately one kilometre across.

Use the map-view menu to switch to recorded rail travel on **15 October 2025**. The [08:00 KTM Komuter view at Rawang](https://5hadowblaze.github.io/lintas-klang-valley/?view=komuter&place=ktmb%3A17800&hour=8) shows station pairs by ticket transaction hour. The [Rapid Rail view at KLCC](https://5hadowblaze.github.io/lintas-klang-valley/?view=rapid&place=rkl%3AKJ10) shows full-day gate pairs. The people map covers all modelled resident travel modes. Housing, activity locations and trip timing determine where the model places people during the day. [Model and validation](model/PEOPLE.md) · [KTMB source](https://data.gov.my/data-catalogue/ridership_od_komuter) · [Prasarana source](https://data.gov.my/data-catalogue/ridership_od_rapidrail_daily)

## Web edition

The public simulator runs on GitHub Pages. Search for KLCC to explore the 3D map, or tap **Compare** to see the baseline beside a doubled Kajang feeder service. On a narrow screen, **Inspector** opens the analysis panel. The initial studies load from prepared files. The first custom run downloads a Python runtime and model inputs, then calculates on your device. Imported CSV and Parquet evidence stays in that browser.

The web edition includes prepared MATSim and SILO studies. Use the local installation for new native Java jobs and live GPS refresh. The public clock includes the dated, saved data.gov.my bus and feeder observations. Access to the October historical GPS records is through the original publisher.

To build the Pages files after the setup below, run `npm run build:pages`. The output is `dist-pages/`. Set `PAGES_BASE` to the hosting path, including its leading and trailing slash, when building for another location. The public repository serves its `gh-pages` branch and keeps the application source on `main`.

## Start the app

On the configured machine, run `npm start` from this directory and open [Lintas](http://127.0.0.1:8765/). Set the `PORT` environment variable to use another local port. The first launch builds the browser bundle if needed. Map tiles, regional model data, fonts, example runs and validation results are prepared locally. Live GPS refresh is optional.

For a fresh installation, use Node 20 or later, npm and Python 3.14 with binary wheels for the pinned packages. The live API, default city and saved native road products run without a JVM. To compute new SILO housing scenarios or native MATSim jobs, install a JDK 21 including `javac` and complete the runtime installation below.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci
npm run build
npm start
```

```sh
.venv/bin/python scripts/model_install.py
.venv/bin/python engines/silo/run.py --install
```

MATSim verifies the release archive. If GitHub release downloads are restricted, pass the downloaded publisher archive via `--archive /path/to/matsim-2025.0-release.zip`. SILO verifies each runtime jar and compiles the KL housing adapter. The app queues scenario and native jobs on one local worker. See [transport equations and JVM options](model/README.md) and [housing controls and events](engines/silo/README.md).

## Explore and compare

1. Use the search field to find KLCC, Port Klang, Kajang or KL Sentral. Select a station for its service date, timetable and observed gate entries where a matching station code exists. **Watch a scheduled stop** follows the vehicle through the call.
2. Choose **Explore → Journeys**. The Petaling Jaya–Kuala Lumpur example has one traveller, four legs and two boardings. Change to step-free routing to see the mapped evidence and its limitations. Selecting the taxi example reveals its empty approach, passenger movement and empty repositioning.
3. In **Scenarios**, choose a local authority and edit. The default doubles Kajang feeder frequency. Draw a feeder, rail extension, cycle route or rezoning area on the map. Finish the geometry and run the scenario. **Inspect largest flow change** selects the affected directed corridor.
4. **Compare** locks the maps to one clock and camera. Scrub between periods. **Export → Link flows by period** uses the same engine, direction, comparison run and time bucket as the inspector. Select the road engine under Layers. A MATSim entry count is expanded by its sample weight once. The three-hour morning and evening volumes are displayed as hourly rates.
5. For a 2030 or 2035 horizon, the scenario and its reference use the same SILO regional population and employment control. **Growth** compares baseline, transport only, rezoning only and combined cases under low, central and high responses. See the counts of housed and unhoused households alongside the results for income and car-access groups.
6. The clock menu includes the five-minute archive from **15 October 2025** and the latest saved bus feed. Refresh the latter to poll the publisher. A failed refresh retains the last available GPS positions with their times. The model clock continues to 29:59 for services after midnight.

## What each result means

| Product | Engine and unit |
| --- | --- |
| Regional travel and mode shift | Balanced tour/destination model, availability-conditioned mode choice, iterative road assignment. Outcomes are weighted person journeys, legs, boardings, minutes, MYR, passenger-km and vehicle-km. |
| Native road volumes | MATSim 2025 QSim link-entry events. Prepared road cases use a 0.05% sample and a weight of 2,000. New jobs accept 0.05% or 0.2%. Each road is a **directional model corridor**, potentially bundling many real streets. Sampling uncertainty is particularly large on quiet links. |
| Public transport | Weekday GTFS schedule and headway proxy for 9 December 2026. Bus GPS and gate observations retain their observation dates. Estimated feeder itineraries and archived pings have separate position-source labels. |
| Accessibility | R5/r5py origin-to-destination routing. Jobs are estimated at eleven zone points. Schools, clinics and hospitals are mapped OSM sites. 30-, 45- and 60-minute thresholds measure access from each origin point. Regional mode reports also show car-free and step-free candidates. |
| Long-term location | SILO housing construction and search events, followed by a new representative transport day each year. Regulated capacity and two rent bands are assumptions. |
| Independent checks | AequilibraE balances and assigns car vehicle OD. SUMO simulates four approaches at Jalan Wan Siew and Jalan Kajang Raya using an assumed share of regional boundary flow. **Evidence → Kajang junction replay** shows measured simulation positions, speeds and signal phases. Optuna uses training rail pairs. SALib measures parameter sensitivity. Held-out rail and bus observations are scored separately. |

The app exposes [API documentation](http://127.0.0.1:8765/docs), the [editable scenario schema](http://127.0.0.1:8765/openapi.json), [source register](public/data/sources.json), [directed network and territory audit](public/data/spatial-audit.json), [boundary](public/data/boundary.geojson), [authority/district crosswalk](public/data/zone-crosswalk.parquet), [source rebuild instructions](sources/README.md), [software reuse and licences](public/data/upstream-reuse.json) and [recording gallery](http://127.0.0.1:8765/review/). The [example scenarios](scenarios) and [behavioural parameters](model/parameters.json) can be reused independently of the browser. The full weighted resident sample is available under Export as linked household, person, journey, leg, path and vehicle tables.

## Import better evidence

Open **Evidence → Import data**, choose the evidence type, and download its CSV template. CSV and Parquet use the same field names. Import a local scenario JSON to restore saved edits. Imported evidence stays in `runtime/imports`; moving a saved scenario to a different installation also requires its source file. Changes get their own regional run and the original case remains available.

- **Diary or OD** requires an origin, destination, period, purpose, mode, date, source, person-journey unit and count. Diary rows also require an anonymised identifier and sampling weight. Matching OD cells are updated. The diary weight is applied once.
- **Taxi summary** requires a zone, period, pickups, occupied and empty km, and pickup-weighted mean wait. A licence count cannot supply those fields.
- **Walking count** can update local walk-only odds if its full-period duration, observed capture share and directional path-to-OD crosswalk are supplied. Use `scope=walk_only`, `matched_mode=walk`, `matched_origin`, `matched_destination`, `link_id`, `direction`, `capture_share`, `interval_minutes` and `use=training`. Otherwise it remains a count observation.
- **Rail gate pair** requires observed station identifiers, `gate_trips`, date and period. A matched training row updates local odds with shrinkage. Holdout rows report the reference prediction and coverage. Gate OD alone cannot identify the complete door-to-door journey.
- **Road count** requires a station, date, direction, interval, class and unit. For a residual against a period rate use `vehicles_per_hour`, the directed model `link_id` and a matching direction. Annual all-vehicle ADT has its own unit and stays separate from directional hourly estimates.

A higher-quality calibration needs a dated, weighted local person-trip diary, classed/directional counts at geocoded stations, historical GTFS and station-access/lift/infrastructure inventories. The default city uses coarse zones, aggregated roads, a later timetable, estimated jobs, imputed building heights and transferred behavioural assumptions. These limits affect neighbourhood traffic, access and equity estimates. A verified past intervention requires matching supply, network and observation snapshots on both sides of its opening. The release does not establish a causal historical treatment effect.

## Rebuild and verify

Install the lighter server environment above for service tests. For a full data rebuild use [the dedicated geospatial environment](sources/README.md). Extract mapped opportunities with `.venv/bin/python engines/opportunities.py .cache/raw/blobs/d19af867db747db29afae780a3b56fb19cd4305e5a4d69b09a33f44315af1d1d`. For independent engines use a separate Python 3.12 environment with JDK 21 and osmium-tool on PATH.

```sh
python3.12 -m venv .cache/transport
.cache/transport/bin/python -m pip install -r engines/requirements.txt
.cache/transport/bin/snakemake -s workflow/Snakefile --cores 1
.venv/bin/python -m pytest -q tests/test_service.py
.venv/bin/python -m unittest discover -s tests -p model_regression.py -v
node scripts/city_checks.mjs
python3 scripts/ingest_reuse_check.py
```

R5py obtains its compatible R5 jar on first use. With restricted package access, place the [7.5.1-r5py release jar](https://github.com/r5py/r5/releases/download/v7.5.1-r5py/r5-v7.5.1-r5py-all.jar) at `.cache/r5/r5.jar`. R5 requests 4 GB of JVM heap. The independent geodata rebuild downloads several hundred MB of publisher materials. Raw event logs, imported evidence, cached runtimes, user results and build products are kept outside version control.

With the local server running, use current Chrome, Playwright, FFmpeg and Pillow for visual verification. The recordings include real interactions in the production build. The benchmark runs without a recorder and reports both animation-frame timing and actual MapLibre render timestamps. A clean Chrome context measures browser cold start against an already running server.

```sh
node scripts/verify_ui.mjs
node scripts/verify_interventions.mjs
python3 scripts/verify_exports.py
node scripts/capture.mjs reproduction
.cache/transport/bin/python scripts/review_frames.py evidence/reproduction
python3 scripts/check_release.py evidence/reproduction
node scripts/benchmark.mjs
```

See [data and recording credits](public/DATA-LICENSES.md) for attribution, the applicable data licences and historical data access. Map data © OpenStreetMap contributors and Protomaps. Building and terrain attributions, source vintages, mesh authorship, checksums and vertical limitations appear in the [city manifest](public/city/manifest.json). The application links to the original publishers and upstream licences from **Evidence → Upstream attribution**.

The [recorded walkthroughs and timestamped review](http://127.0.0.1:8765/review/) include full browser captures, camera coordinates, actual frame timings and matched before/after footage. In the interchange example, the destination is the mapped public entrance to Central Market. The active-travel audit checks route geometry against surface water and tagged bridges or tunnels. Lift operation and step-free entrance continuity still require a dated station survey.
