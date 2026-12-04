"""Materialise labelled household/person/tour samples using the regional model's probabilities."""

import collections
import csv
import hashlib
import io
import json
import math
import random
import zipfile
from model.demand import tour_matrix
from model.engine import solved, scenario_key
from model.itinerary import build


def select_choice(weights, u):
    items = sorted((k, max(0, v)) for k, v in weights.items() if v > 0)
    if not items:
        return None
    target = u * sum(v for _, v in items)
    for k, w in items:
        target -= w
        if target <= 0:
            return k
    return items[-1][0]


def export_people(scenario, run_id):
    s, key = scenario_key(scenario)
    ctx, assigned = solved(key)
    zones = ctx[0]
    params = ctx[-1]
    tours = tour_matrix(zones, params)
    tables = {
        name: []
        for name in (
            "households",
            "persons",
            "tours",
            "journeys",
            "legs",
            "vehicle_movements",
        )
    }
    geoms = {}
    totals = collections.Counter()
    unavailable_modes = collections.Counter()

    def geometry_id(coords):
        payload = json.dumps(coords, separators=(",", ":"))
        ident = "path-" + hashlib.sha256(payload.encode()).hexdigest()[:14]
        if ident not in geoms:
            geoms[ident] = coords
        return ident

    for zone in zones:
        home = zone["id"]
        target_tours = sum(tours[home, z["id"]] for z in zones)
        for destination in zones:
            dest = destination["id"]
            share = tours[home, dest] / target_tours
            for stratum in range(16):
                tag = f"{s['seed']}-{home}-{dest}-{stratum}"
                rng = random.Random(tag)
                members = 2 if stratum % 4 == 0 else 1
                u = (stratum + 0.5) / 16
                band = "low" if u < 0.4 else "middle" if u < 0.8 else "high"
                car = rng.random() < max(
                    0,
                    min(
                        1,
                        zone.get("householdCarPct", params["carAvailability"] * 100)
                        / 100
                        + {"low": -0.17, "middle": 0, "high": 0.16}[band],
                    ),
                )
                moto = (
                    rng.random()
                    < zone.get(
                        "householdMotorcyclePct", params["motorcycleAvailability"] * 100
                    )
                    / 100
                )
                # Weight residents first. Split each cohort into floor/ceiling tours per day.
                n = params["tripsPerResident"] / 2
                lower = math.floor(n)
                for tours_per_person, fraction in (
                    (lower, 1 - (n - lower)),
                    (lower + 1, n - lower),
                ):
                    if fraction <= 0:
                        continue
                    wt = zone["population"] * share * fraction / (16 * members)
                    hh = (
                        "H-"
                        + hashlib.sha256(
                            f"{tag}-{tours_per_person}".encode()
                        ).hexdigest()[:14]
                    )
                    main_activity = ["work", "education", "errand", "social"][
                        stratum % 4
                    ]
                    has_work_tour = main_activity == "work" and tours_per_person > 0
                    tables["households"].append(
                        dict(
                            householdId=hh,
                            modelledCommuters=members if has_work_tour else 0,
                            home=home,
                            incomeBand=band,
                            syntheticMembers=members,
                            carAvailable=int(car),
                            motorcycleAvailable=int(moto),
                            weight=wt,
                        )
                    )
                    persons = [hh.replace("H-", "P-") + f"-{i}" for i in range(members)]
                    for pid in persons:
                        tables["persons"].append(
                            dict(
                                personId=pid,
                                householdId=hh,
                                hasWorkTour=int(has_work_tour),
                                mainActivity=main_activity
                                if tours_per_person
                                else "home",
                                weight=wt,
                            )
                        )
                    totals["residents"] += wt * members
                    previous_end = 0
                    for t in range(tours_per_person):
                        purpose = main_activity if t == 0 else "errand"
                        tour_id = hh + f"-T{t}"
                        stored_mode = None
                        departed_home = False
                        dep = (
                            (430 + stratum * 4)
                            if t == 0 and stratum % 2 == 0
                            else (665 + stratum * 5 if t == 0 else previous_end + 60)
                        )
                        for outbound, (o, d) in enumerate(((home, dest), (dest, home))):
                            depart = max(dep, previous_end + (48 if outbound else 0))
                            if outbound and t == 0 and stratum % 2 == 0:
                                depart = max(depart, 975 + stratum * 5)
                            tod = depart % 1440
                            period = (
                                "am"
                                if 420 <= tod < 600
                                else "pm"
                                if 960 <= tod < 1140
                                else "offpeak"
                            )
                            rec = assigned[period][0][o, d]
                            choices = dict(
                                rec["distribution"].get((band, car, moto), (1, {}))[1]
                            )
                            if (
                                outbound
                                and stored_mode in ("car", "motorcycle", "cycle")
                                and stored_mode in choices
                            ):
                                mode = stored_mode
                            else:
                                if outbound:
                                    for k in ("car", "motorcycle", "cycle"):
                                        if stored_mode != k:
                                            choices.pop(k, None)
                                mode = select_choice(choices, rng.random())
                            first_choice = mode
                            reason = ""
                            if outbound and not departed_home:
                                mode = None
                                reason = "The outward journey could not be routed."
                            while mode is not None:
                                trip = build(
                                    o, d, mode, period, s, ctx, rec, start_minute=depart
                                )
                                if trip["feasible"]:
                                    break
                                reason = trip["reason"]
                                unavailable_modes[mode] += 1
                                choices.pop(mode, None)
                                # A private vehicle left at home cannot serve the return.
                                if outbound:
                                    for private in ("car", "motorcycle", "cycle"):
                                        if private != stored_mode:
                                            choices.pop(private, None)
                                mode = select_choice(choices, rng.random())
                            if mode is None:
                                trip = {"legs": [], "vehicles": [], "endMinute": depart, "boardings": 0}
                                totals["unroutedPersonDemand"] += wt * members
                            if not outbound:
                                stored_mode = mode
                                departed_home = mode is not None
                                first_departure = depart
                            previous_end = trip["endMinute"]
                            trip_key = tour_id + ("-out" if not outbound else "-return")
                            movement_ids = {}
                            for m in trip["vehicles"]:
                                vid = movement_ids.setdefault(
                                    m["id"],
                                    trip_key
                                    + "-"
                                    + m["mode"]
                                    + "-"
                                    + str(len(movement_ids)),
                                )
                                occupancy = members if m["occupancy"] > 0 else 0
                                tables["vehicle_movements"].append(
                                    dict(
                                        vehicleId=vid,
                                        partyTourId=tour_id,
                                        mode=m["mode"],
                                        role=m["role"],
                                        startMinute=m["startMinute"],
                                        endMinute=m["endMinute"],
                                        passengersOrOccupants=occupancy,
                                        distanceKm=m["distanceKm"],
                                        pathId=geometry_id(m["coordinates"]),
                                        weight=wt,
                                        source=m.get("source", "modelled"),
                                    )
                                )
                            paid = [
                                leg["costRM"] / members
                                if leg["mode"] in ("car", "taxi", "motorcycle")
                                else leg["costRM"]
                                for leg in trip["legs"]
                            ]
                            for idx, pid in enumerate(persons):
                                individual_tour = tour_id + "-" + str(idx)
                                if outbound:
                                    tables["tours"].append(
                                        dict(
                                            tourId=individual_tour,
                                            partyTourId=tour_id,
                                            personId=pid,
                                            homeZone=home,
                                            activityZone=dest,
                                            mainActivity=purpose,
                                            leaveHomeMinute=first_departure,
                                            returnHomeMinute=previous_end,
                                            weight=wt,
                                        )
                                    )
                                jid = pid + f"-{t}-{outbound}"
                                tables["journeys"].append(
                                    dict(
                                        journeyId=jid,
                                        personId=pid,
                                        householdId=hh,
                                        tourId=individual_tour,
                                        partyTourId=tour_id,
                                        origin=o,
                                        destination=d,
                                        purpose=purpose
                                        if not outbound
                                        else "return home",
                                        period=period,
                                        primaryMode=mode,
                                        firstChoice=first_choice,
                                        routingStatus="routed" if mode else "unrouted demand",
                                        routingNote=reason,
                                        startMinute=depart,
                                        endMinute=previous_end,
                                        boardings=trip["boardings"],
                                        costRM=round(sum(paid), 3),
                                        weight=wt,
                                    )
                                )
                                for k, leg in enumerate(trip["legs"]):
                                    role = leg["role"]
                                    if idx and leg["mode"] in ("car", "motorcycle"):
                                        role = (
                                            "passenger"
                                            if leg["mode"] == "car"
                                            else "pillion"
                                        )
                                    tables["legs"].append(
                                        dict(
                                            journeyId=jid,
                                            sequence=k + 1,
                                            mode=leg["mode"],
                                            role=role,
                                            fromPlace=leg["from"],
                                            toPlace=leg["to"],
                                            startMinute=leg["startMinute"],
                                            endMinute=leg["endMinute"],
                                            distanceKm=leg["distanceKm"],
                                            costRM=round(paid[k], 3),
                                            vehicleId=movement_ids.get(
                                                leg.get("vehicleId"), ""
                                            ),
                                            serviceId=leg.get("serviceId") or "",
                                            geometryId=geometry_id(leg["coordinates"]),
                                            weight=wt,
                                        )
                                    )
                                if mode:
                                    totals["personJourneys"] += wt
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:

        def add(name, raw):
            stamp = zipfile.ZipInfo(name, date_time=(2025, 10, 15, 0, 0, 0))
            archive.writestr(
                stamp, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=3
            )

        for name, rows in tables.items():
            output = io.StringIO()
            w = csv.DictWriter(output, rows[0].keys())
            w.writeheader()
            w.writerows(rows)
            add(name + ".csv", output.getvalue())
        add("paths.json", json.dumps(geoms, separators=(",", ":")))
        meta = {
            "runId": run_id,
            "serviceDate": s["serviceDate"],
            "timeZone": "Asia/Kuala_Lumpur",
            "crs": "EPSG:4326",
            "seed": s["seed"],
            "counts": {k: len(v) for k, v in tables.items()},
            "expanded": dict(totals),
            "unavailablePathDraws": dict(unavailable_modes),
            "routingMethod": "For a sampled party with an unavailable mapped itinerary, redraw from its remaining eligible mode probabilities using the same seeded random stream. Keep unresolved demand as a separate record, with no boardings or vehicle movements.",
            "scope": "Synthetic resident-tour sample with 16 behavioural draws per OD, weighted for origin populations and trip production. Stable household and person IDs across scenarios with the same seed; one or two co-travellers. Work-tour incidence describes the modelled weekday, and is not an estimate of official employment. Household members in a party travel together. Sample mode shares are discrete draws. Regional published mode shares use all probability strata. Gateway flows, fleet repositioning outside sampled trips, and freight are in the full run export.",
            "units": "Leg km and 2025 MYR; times are service minutes including next day. Expand each table once using weight. Shared travellers link to the same id and split road operating charges and taxi fares evenly. Service vehicle occupancy here counts only the sampled party.",
        }
        add("manifest.json", json.dumps(meta, indent=2))
    return buf.getvalue()
