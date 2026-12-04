"""Summarise native QSim entry events without mixing them with analytic assignment."""

from collections import defaultdict


def with_road_views(run):
    result = dict(run)
    native = (result.get("engineProducts") or {}).get("matsim")
    if not native or not native.get("links"):
        return result
    buckets = defaultdict(list)
    for row in native["links"]:
        buckets[row["linkId"], row["period"]].append(row)
    metrics = {}
    for link in result["links"]:
        periods = {}
        for period in ("am", "pm", "offpeak"):
            rows = buckets[link["id"], period]
            classes = {
                row["vehicleClass"]: row["expandedVehiclesPerHour"] for row in rows
            }
            n = sum(x["sampleCount"] for x in rows)
            seconds = (
                sum(x["sampleCount"] * x["meanSeconds"] for x in rows) / n
                if n
                else None
            )
            periods[period] = {
                "vehiclesPerHour": round(sum(classes.values()), 4),
                "byClass": classes,
                "sampleCount": n,
                "speedKph": round(link["km"] * 3600 / seconds, 3) if seconds else None,
                "direction": f"{link['origin']} → {link['destination']}",
            }
        metrics[link["id"]] = periods
    result["nativeRoadMetrics"] = metrics
    return result


def metric(link, run, period, engine):
    if engine == "matsim":
        metrics = run.get("nativeRoadMetrics")
        if not metrics:
            raise ValueError("No matched native MATSim run at this resolution")
        return metrics[link["id"]][period]
    return link["periods"][period]
