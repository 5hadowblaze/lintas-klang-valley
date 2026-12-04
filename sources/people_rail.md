# Station-to-station observations on 15 October 2025

The two operators report different time resolutions. Komuter gives the hour in which the ticket transaction occurred. A Rawang → KL Sentral transaction between 08:00 and 08:59 falls in the 08:00 bin, regardless of the train's departure time. That bin contains 117 trips for this pair. Rapid Rail reports full-day journeys. KLCC → Ampang Park contributed 3,106 trips that day, and Ampang Park → KLCC contributed 2,792. Both datasets count trips and can include repeat travel by one person. [Komuter ticketing methodology](https://data.gov.my/data-catalogue/ridership_od_komuter) and [Rapid Rail gate methodology](https://data.gov.my/data-catalogue/ridership_od_rapidrail_daily).

| Measure | Komuter hourly | Rapid Rail daily |
| --- | ---: | ---: |
| Source trips after removing subtotals | 29,088 | 681,999 |
| Trips with both endpoints inside the 11 authorities | 19,036 | 681,999 |
| Matched directed cells | 3,105 | 16,644 |
| Distinct station codes | 43 | 146 |
| Same-station trips included above | 30 | 17,274 |

The Komuter source included 9,365 trips with one endpoint outside the study area, 644 with two external endpoints and 43 involving an administrative label (“Penalty” or “Unknown”). No Komuter transaction cell was reported for 03:00. Rapid Rail provided 146 origin codes and 114 destination codes. The 260 separately published station subtotals each reconcile to the retained directed cells and are excluded from the totals. The file preserves 2,156 explicit Rapid Rail zero cells. An absent cell represents an unavailable observation.

Station coordinates and stable IDs come from the pinned KTMB and Rapid Rail GTFS stop tables. The regional inventory uses a December 2026 service proxy, and the study boundary uses 1 January 2025 OpenStreetMap geometry. Observations retain the 15 October 2025 ticketing date. Komuter uses unique station names with seven reviewed spelling/abbreviation mappings. Rapid Rail keeps distinct interchange gate codes, normalizes number padding and the PY/PYL prefix, and matches the Kajang Line’s KG18 Bukit Bintang to GTFS KG18A. The monorail’s MR06 Bukit Bintang maps separately to MR6. The downloadable JSON retains the source labels, hashes, licence, exclusions and aliases. [Official transit feed documentation](https://developer.data.gov.my/realtime-api/gtfs-static).

Rebuild with Python, PyArrow and Shapely from the repository root.

```sh
python scripts/people_rail.py
python -m unittest discover -s tests -p test_people_rail.py
```

Each station record includes its authority ID in `zone`. Both cell arrays reference zero-based entries in `stations`. An hourly row contains origin, destination, local transaction-hour integer and count. A daily row contains origin, destination and full-day count. The earlier booked journey, subsequent mode or station-to-station path cannot be inferred from the observations.

## Station coordinate and inventory checks

Both KTMB records place Seri Setia (53500) and Setia Jaya (53600) at 101.611430° E, 3.083373° N. The pinned OpenStreetMap extract places Setia Jaya's named train-stop node 6762860758 within 20 metres of that position. Seri Setia's named train-stop node 6762842359 is 1,170 metres east at 101.6219044° E, 3.0845354° N. The observations map uses the latter node for Seri Setia. Each station's two opposite-direction stops belong to a different named stop area. The JSON keeps the original coordinates, both OSM node IDs, the relation ID and the distance. All 189 observed station IDs have distinct displayed coordinates after the correction. [Seri Setia stop area](https://www.openstreetmap.org/relation/9985650) and [Setia Jaya stop area](https://www.openstreetmap.org/relation/9985649).

The comparison covers every in-bound stop in the locked KTMB and Rapid Rail feeds. All 43 regional Komuter IDs have records. Of the 160 regional Rapid Rail codes, 14 have no independent gate observation. Eleven Sri Petaling codes share the Ampang line's stop positions on their common section. The three remaining line-specific codes at Putra Heights, Kwasa Damansara and Tun Razak Exchange are within 58 metres of a same-named observed code. The coverage table lists them separately and assigns no additional trips. Seven further sites in the raw Rapid GTFS belong to the Sunway bus rapid transit service. Another 20 belong to the Shah Alam LRT, which opened on 29 June 2026, after the observation date. [Transport Ministry opening confirmation in Parliament](https://hansard.parlimen.gov.my/hansard/dewan-rakyat/2026-06-29).

The station-position XML is an exact extraction of six objects from the locked national OSM snapshot, attributed to © OpenStreetMap contributors under ODbL 1.0. Recreate it with osmium-tool 1.19.1 and a local copy of the 1 January 2025 Geofabrik PBF. The compact project network PBF also retains all four named stop nodes.

```sh
osmium getid -F pbf malaysia-singapore-brunei-250101.osm.pbf n6762842359 n7132901480 n6762860758 n9901332523 r9985649 r9985650 -f osm -o /tmp/people_rail_stops.osm
cmp sources/people_rail_stops.osm /tmp/people_rail_stops.osm
```
