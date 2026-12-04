"""Independent AequilibraE IPF and all-or-nothing assignment of car vehicle OD."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".cache/matplotlib"))
import numpy as np
import pandas as pd
from aequilibrae.distribution import Ipf
from aequilibrae.matrix import AequilibraeMatrix
from aequilibrae.paths.graph import Graph
from aequilibrae.paths.results.assignment_results import AssignmentResults
from aequilibrae.paths.all_or_nothing import allOrNothing
from model import simulate, default_scenario


def assess(run):
    zone_ids = [z["id"] for z in run["zones"]]
    ids = {name: i for i, name in enumerate(zone_ids)}
    n = len(zone_ids)
    observed = np.zeros((n, n))
    for row in run["od"]:
        if (
            row["period"] == "am"
            and row["mode"] == "car"
            and row["origin"] in ids
            and row["destination"] in ids
        ):
            observed[ids[row["origin"]], ids[row["destination"]]] += (
                row["journeys"] / run["provenance"]["parameters"]["carOccupancy"]
            )
    matrix = AequilibraeMatrix()
    matrix.create_empty(zones=n, matrix_names=["car"])
    matrix.index[:] = np.arange(n) + 1
    matrix.computational_view(["car"])
    # Distance-decay seed, independently balanced to the same analytic trip ends.
    points = np.array([[z["lon"] * 111, z["lat"] * 111] for z in run["zones"]])
    matrix.matrix_view[:] = np.exp(
        -np.linalg.norm(points[:, None] - points[None, :], axis=2) / 18
    )
    vectors = pd.DataFrame(
        {"productions": observed.sum(axis=1), "attractions": observed.sum(axis=0)},
        index=matrix.index,
    )
    ipf = Ipf(
        matrix=matrix,
        vectors=vectors,
        row_field="productions",
        column_field="attractions",
    )
    ipf.fit()
    balanced = ipf.output
    edges = []
    xwalk = {}
    for l in run["links"]:
        if (
            l["origin"] == l["destination"]
            or l["origin"] not in ids
            or l["destination"] not in ids
        ):
            continue
        edge_id = len(edges) + 1
        edges.append(
            {
                "link_id": edge_id,
                "a_node": 1 + ids[l["origin"]],
                "b_node": 1 + ids[l["destination"]],
                "direction": 1,
                "minutes": 60 * l["km"] / max(1, l["periods"]["am"]["speedKph"]),
            }
        )
        xwalk[edge_id] = l["id"]
    graph = Graph()
    graph.network = pd.DataFrame(edges)
    graph.prepare_graph(np.arange(n, dtype=np.int64) + 1, remove_dead_ends=False)
    graph.set_graph("minutes")
    graph.set_blocked_centroid_flows(False)
    result = AssignmentResults()
    result.set_cores(1)
    result.prepare(graph, balanced)
    check = allOrNothing("car", balanced, graph, result)
    check.execute()
    values = balanced.matrix_view.reshape(n, n)
    links = [
        {
            "link": xwalk[int(row.link_id)],
            "assignedCarVehicles": round(float(result.link_loads[int(row.id), 0]), 4),
        }
        for row in graph.graph.itertuples()
    ]
    return {
        "runId": run["runId"],
        "period": "am",
        "units": "car vehicles per 3-hour period",
        "matrixSum": float(values.sum()),
        "maxRowResidual": float(
            np.abs(values.sum(axis=1) - observed.sum(axis=1)).max()
        ),
        "maxColumnResidual": float(
            np.abs(values.sum(axis=0) - observed.sum(axis=0)).max()
        ),
        "intrazonalUnloaded": float(np.trace(values)),
        "links": links,
    }


result = {
    "engine": "AequilibraE 1.5.0",
    "method": "independent distance-decay seed, iterative proportional fitting, static all-or-nothing assignment. Uses modelled car trip ends and congested AM skim. Internal zonal trips stay off the interzonal graph.",
}
for key, spec in [
    ("baseline", None),
    (
        "scenario",
        {
            **default_scenario(),
            "id": "double-kajang-feeder",
            "edits": [{"type": "feeder_frequency", "zoneId": "kajang", "value": 2}],
        },
    ),
]:
    result[key] = assess(simulate(spec))
(ROOT / "public/diagnostics/static-assignment.json").write_text(
    json.dumps(result, allow_nan=False)
)
