# Daily resident presence

The People map estimates where the population of 11 Klang Valley reporting authorities spends a representative weekday. At midnight on the 2025 baseline it assigns 8,932,700 residents to 4,191 populated or activity-bearing kilometre cells. During the day it moves people from home, through travel, to an activity and back. A field survey or anonymised travel diary would be needed to validate a particular neighbourhood's daytime occupancy.

## Where people live and spend time

The residential surface uses the constrained 2025 R2025A v1 WorldPop raster for Malaysia. The builder assigns each positive 100 m pixel by its centre to a reporting authority and a 1 km square in UTM zone 47N. It rescales the raster values separately to each authority's DOSM-based control and uses largest remainders to allocate whole residents. The authority controls already reconcile the eight administrative districts through a fractional raster crosswalk. A scenario's updated resident total rescales its cells using the same within-authority proportions. [WorldPop Malaysia raster](https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2025/MYS/v1/100m/constrained/mys_pop_2025_CN_100m_R2025A_v1.tif) · [WorldPop dataset](https://doi.org/10.5258/SOTON/WP00839) · [DOSM district population](https://open.dosm.gov.my/data-catalogue/population_district)

Employment, education and other activities have distinct destination weights. The builder intersects polygons in the dated OSM extract with the authority's portion of each grid square and assigns point features to their containing cell. Floor area uses footprint area multiplied by mapped storeys, with one storey assumed when missing and a maximum of 80. The area basis uses square metres. A polygon representing a facility can contribute its area and one site occurrence to their separate components. Each component is normalised within its authority before applying the assumptions below. [OpenStreetMap contributors, archived by Geofabrik](https://download.geofabrik.de/asia/malaysia-singapore-brunei-250101.osm.pbf) · [OSM attribution and ODbL](https://www.openstreetmap.org/copyright)

| Activity | Local allocation within the destination authority |
| --- | --- |
| Work | 45% tagged workplace floor space, 25% commercial or industrial land including retail and ports, 20% mapped office, shop, healthcare and related workplace sites, 10% resident distribution |
| Education | 50% mapped education area, 35% education sites, 15% resident distribution |
| Errands and social activities | 25% mapped retail and social activity area, 45% shops, civic, health, leisure and other activity sites, 30% resident distribution |

The resident component provides spatial support in areas with incomplete mapping. Mapped features include 80,099 qualifying workplace building polygons, 2,424 work land-use polygons and 2,049 education site records across nodes and polygons. Building and campus polygons can overlap. These records provide relative attractiveness. Employment headcounts, enrolment and occupancy rates per building remain unknown. The residential and activity surfaces stay at their reference geography when a scenario redistributes people or jobs at authority level.

Each cell carries its authority, integer kilometre grid coordinates, area inside the authority and a representative point inside that area. Some squares straddle an authority boundary and have one component per authority. The WGS84 bounding box encloses the whole square. Larger areas can group the grid coordinates by successive factors of two. Of the 4,191 cells, 2,772 have a mapped place name within 2.5 km in the same authority. A nearby name describes approximate location. It does not establish an administrative neighbourhood boundary.

## How the clock moves people

1. Start with a solved scenario's origin–destination person journeys by period and mode. Remove the explicitly estimated gateway contribution from each matching mode, direction and period. These regional-edge records include assumed external visitors and airport flows outside the resident control. Freight, vehicles and rail gate counts do not generate additional residents.
2. Recover each pair's daily home-to-activity tours from both directions of the three period matrices, using the same outbound fractions as the regional assignment. Nonnegative least squares accommodates imported matrices that cannot be reproduced exactly by a single closed-tour pair. Same-authority tours use half of the daily journeys. The run's job and population controls have already shaped these destination totals in the regional gravity model.
3. Allocate each tour to a purpose and a paired departure and return window. The synthetic population's four equal main-activity strata are work, education, errands and social activities. Extra tours enter the errands category. The assumed workday dwell centres on 8.2 hours, education on 5.8 and other activities on 1.8, with shorter work and school stays and longer errands represented. A fit to the regional assignment preserves its AM, PM and off-peak departure loads for feasible unmodified matrices. The two journey durations come from the scenario's direction, departure period and resident-weighted modal journey times, bounded to 1–180 minutes.
4. For distinct rail-bearing transit and cycle–transit shares only, use the relative *within-period* hourly pattern from recorded Komuter ticket transactions. The 15 October 2025 file supplies 19,036 intra-region trips in 23 reported hourly bins. Missing 03:00 uses a neutral adjustment. The timing data contain transaction hours; actual train departure and arrival hours remain unknown. Other modes use the assumed purpose clock. Rapid Rail's 681,999 station-pair trips are daily observations and stay on the separate rail evidence map. [KTMB hourly origin–destination measurements](https://data.gov.my/data-catalogue/ridership_od_komuter) · [Rapid Rail daily origin–destination measurements](https://data.gov.my/data-catalogue/ridership_od_rapidrail_daily)
5. Disperse each cohort's departure across its assigned window and advance the same mass through outbound arrival, return departure and home arrival. Calculate stocks every five minutes and interpolate to the requested minute. In transit, half of the mass is assigned to its home end and half to its activity end. This accounting convention gives a complete regional stock during travel. The transport map supplies routes separately. Departures and arrivals in the detail view are totals for the selected hour and actual modelled direction, including return trips.
6. Cap the simultaneous absence of an origin's residents by its population. If an imported demand matrix implies an impossible amount of travelling, reduce that origin's tours proportionally and expose the scale and reconciliation error. Within-authority tours leave home cells and dwell in activity-weighted cells, even though their authority does not change. All tours complete before midnight. Independent overnight shifts, open tours and travel chains with several non-home stops are outside this daily representation.

## Counts exposed to the map

`preparePresence(run, geography, railEvidence?)` returns `at(minute)`, `detail(idOrArray, minute)` and `diagnostics`. Times use integer service-day minutes in Asia/Kuala_Lumpur, with a repeating 24-hour clock. Each frame's `cells` typed array follows the source geography's cell order.

| Field | Meaning |
| --- | --- |
| `residentPopulation` | Residents normally living in the selected area |
| `home` | Residents presently at home |
| `visitors` | People dwelling at an activity, including residents on a local tour |
| `travelling` | Selection's share of residents in transit, split equally between endpoints |
| `present` | Home + activity dwell + endpoint share of travel |
| `arrivals`, `departures` | Person journeys arriving or leaving during the selected hour |
| `topOrigins`, `topDestinations` | Ranked counterpart authorities for those hourly arrivals or departures, including movements within the same authority |
| `residentFlows.outbound` | Residents of the selection who left home during the hour, grouped by the authority of their activity |
| `residentFlows.returning` | Residents of the selection who arrived back home during the hour, grouped by the authority of the activity they left |
| `flows` | Every directed authority pair in the selected hour, with outbound and return departures distinguished |

Both resident lists use the same paired tours as the home stock. Each row carries the counterpart authority’s `id`, `name` and unrounded `count`. The lists include same-authority tours and zero counts. For a neighbourhood or cluster, each direction uses the selected share of the home authority’s residential population. A return enters the hour when the resident reaches home, including the scenario’s modelled travel time.

The detail method accepts an authority, a cell, or a union of these IDs. For a neighbourhood, outbound departures and homeward arrivals follow the residential surface, while activity arrivals and homeward departures follow the purpose-specific opportunity surface. A neighbourhood's counterpart is known at authority resolution. Cell-to-cell travel is not observed. Fractional values preserve the model's weights and should be rounded for display.

## Reproduce and check

The builder requires Python 3.11+, NumPy, rasterio, pyproj, SciPy, Shapely 2, pyosmium and the osmium command line. It checks the original WorldPop and Geofabrik inputs against the SHA-256 digests in `sources/inputs.lock.json`. It writes only the derived geography into the app.

```sh
python3 scripts/people_geography.py --cache .cache/raw/blobs
node --test tests/people-model.test.mjs
```

The targeted tests run the actual Python regional assignment, check 1,440 consecutive minute stocks, reconcile all authority/period/direction flows, exercise same-zone and return commuting, distinguish hourly and daily observations and bound unrealistic imported demand. A supplied `KV_PEOPLE_RAIL_JSON` replaces the default `public/data/people-rail.json` for testing against a separately staged evidence build.

For baseline run `KV-AF1FEC4FC0A3`, the fitted day carries 9,602,652.50 resident tours with 80,394.30 external gateway journeys excluded. The sum of all cell stocks at every minute agreed with 8,932,700 to within 0.000001 person. Departures totalled 19,205,305, with each regional period within 0.001 journeys of the source resident assignments. Noon modelled KL presence was 2,533,211 against 2,075,200 home residents. These checks establish internal accounting and reproducibility. Direct empirical validation of daytime neighbourhood occupancy remains open.
