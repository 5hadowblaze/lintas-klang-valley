# Public source and Pages packaging

Make a fresh source snapshot from the reviewed, tracked tree. Start its public history with the staged, filtered snapshot so earlier revisions cannot expose excluded rows.

| Scope | Public source | Pages artifact |
| --- | --- | --- |
| Application, model and licensed derived geography | Include source, dependency locks, input registers, attribution, tests and build scripts. | Include built UI, openly licensed data actually used by it, the intended map distribution and its credits. Keep the ODbL data or regional rebuild instructions available from the repository. |
| Original task and machine state | Exclude `.product-work/`, the source checkout’s `.git/`, package/virtual-environment caches, `.runtime/`, `runtime/`, `.cache/`, `node_modules/`, `output/`, local environment files, personal editor settings and user-imported files. | Use staged build output and named preparation steps. Never copy a working directory or user job database wholesale. |
| Historical KRI rows | Stage `public/` and run the publication filter before creating the first public commit. It removes the passage Parquet and replaces the five-minute GPS sample with source metadata and an empty observation list. The offline source analysis can be reconstructed under the archive publisher’s terms. | Apply the same filter to the built site. Directly licensed Prasarana positions from December and the independently calculated historical aggregate results remain available. |
| Source snapshots | Include the 13 reviewed files in `sources/snapshots/`. The government Parquets hold published aggregate/registration attributes. JPJ snapshots contain registration date, vehicle descriptors and reporting state. Gate records contain station-pair counts. The official GTFS archives contain public service tables and agency metadata. Preserve their official bytes and checksums. The OSM XML contains mapped objects and timestamps. | The browser needs the derived timetable and station metadata. It does not need a second copy of the raw Parquets/GTFS archives. |
| Native programs | Include the adapters, version/checksum lock, run summaries and independently generated reference results listed in `sources/pages-reference/`. Download upstream engine runtimes from their documented sources for local reconstruction. | Include prepared data and the documented browser runtime. The production static site does not ship desktop JVM installations or potentially private temporary job inputs. |
| Walkthroughs | The verified nine films and matched comparison clips show the app. The historical failure recording is labelled. Preserve the timestamps, license notice and map credits. Loopback URLs in camera metadata identify the capture environment. The four GTFS validator reports use portable relative paths. | Publish the curated evidence gallery, review, films, posters and provenance it links. Link its map imagery to the same credits available in the map UI. |

## Static response set

Using the backend environment from `requirements.txt`, run from a staged checkout and choose output directories appropriate to the deployment.

```sh
python scripts/pages_snapshots.py public/pages-data
python scripts/pages_publication.py public
```

The second command modifies only the specified staging tree. When Vite copies `public/` into a built site, the same command can verify and filter `dist/`. The filter is idempotent. Publish the filtered copy, retain the local research archive separately and link the [data and imagery notice](../public/DATA-LICENSES.md).

The generator recomputes the two transport responses from their exact public scenarios and attaches the corresponding prepared engine products. Its manifest records the named response paths, SHA-256 and byte size, run IDs and service day, and all three SILO parent scenarios. The main API remains the source for timetable normalization and station-use matching. Timetable start, end and frequency values are local seconds after midnight. The station-usage dictionary contains measured entries only; missing keys carry no station observation.

The three reference documents in `sources/pages-reference/` freeze a baseline SILO run, a Kajang-only SILO run and the independently rerun baseline MATSim event product. The combined Kajang feeder and rezoning reference is sourced directly from `public/diagnostics/silo-growth.json`. New native products must match the engine check, baseline run ID, input edits, seed, service date and scenario year. The generator fails on mismatches. Housing retains all four cases and all three response sensitivities.

The static `buses.json` holds 92 city and 121 feeder service positions from the government API, with pseudonymised vehicle IDs and source timestamps. The separate `observations.json` holds station/system usage, dated ADT statistics and feed metadata. The diagnostics response publishes the aggregated KRI validation analysis. The station, GPS and synthetic model exports describe different measured or simulated units.

## Publication checks

- Confirm the public Git tree has no `.product-work`, human upload, raw KRI archive, original KRI GPS row sample, passage Parquet, home-directory strings or secrets. The restricted files should be absent from every public revision as well as the Pages artifact.
- Confirm the stub at `data/observed-20251015.json` declares its publication status and contains zero rows. Check both diagnostic responses for omitted individual examples and file references. The footer or credits and evidence gallery must provide the source/licence notice.
- Verify each entry in `pages-data/manifest.json` against the bytes deployed and check baseline, Kajang, native rerun and three housing IDs. Test the map at the project Pages path. For split/in-browser tiles, retain the geographic source attribution and licence links visible with the map.
