"""Reproduce a two-case SUMO junction diagnostic and measured trajectory replay."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model import default_scenario, simulate

SIGNAL = "cluster_1496340531_4754536284_4754536289_4754536295"
STEP = 0.5
WINDOW = (270, 450)
RADIUS = 85


def run(args):
    process = subprocess.run([str(arg) for arg in args], capture_output=True, text=True)
    if process.returncode:
        raise RuntimeError(process.stderr[-2500:])


def binary(name):
    return shutil.which(name) or Path(sys.executable).parent / name


def write_xml(path, root):
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def write_json(path, value):
    path.write_text(json.dumps(value, separators=(",", ":"), allow_nan=False))


def driveable(lane):
    allow = lane.get("allow", "").split()
    return (not allow or "passenger" in allow) and "passenger" not in lane.get("disallow", "").split()


def coordinates(shape, center):
    return [[round(float(x) - center[0], 2), round(float(y) - center[1], 2)]
            for x, y in (point.split(",") for point in shape.split())]


class Junction:
    def __init__(self, network):
        net = ET.parse(network).getroot()
        self.edges = {e.get("id"): e for e in net.findall("edge")}
        self.lanes = {lane.get("id"): lane for e in self.edges.values() for lane in e.findall("lane")}
        junction = net.find(f"junction[@id='{SIGNAL}']")
        if junction is None:
            raise ValueError("The four-arm Kajang junction is missing from this network snapshot")
        self.center = (float(junction.get("x")), float(junction.get("y")))
        self.before = defaultdict(list)
        self.after = defaultdict(list)
        self.movements = []
        seen = set()
        self.lamps = []
        for c in net.findall("connection"):
            a, b = c.get("from"), c.get("to")
            if a.startswith(":") or b.startswith(":") or c.get("dir") == "t":
                continue
            lane = self.lanes[a + "_" + c.get("fromLane")]
            if not driveable(lane) or not driveable(self.lanes[b + "_" + c.get("toLane")]):
                continue
            self.before[b].append((a, c.get("dir")))
            self.after[a].append((b, c.get("dir")))
            if c.get("tl") != SIGNAL:
                continue
            xy = coordinates(lane.get("shape"), self.center)
            self.lamps.append(dict(index=int(c.get("linkIndex")), lane=lane.get("id"), shape=xy[-2:], direction=c.get("dir")))
            if (a, b) in seen:
                continue
            seen.add((a, b))
            self.movements.append(dict(origin=a, destination=b, direction=c.get("dir"), signalIndex=int(c.get("linkIndex"))))
        self.arms = sorted({m["origin"] for m in self.movements})
        if len(self.arms) != 4:
            raise ValueError("Expected four driveable approaches")
        route_edges = set()
        for m in self.movements:
            before = self.extension(m["origin"], incoming=True)
            after = self.extension(m["destination"], incoming=False)
            m["edges"] = list(reversed(before)) + after
            route_edges.update(m["edges"])
        # Include each routed lane plus the connecting internal lanes and nearby
        # parallel carriageways so both the road envelope and turning paths are spatially correct.
        self.geometry = []
        for id, edge in self.edges.items():
            for lane in edge.findall("lane"):
                if not driveable(lane):
                    continue
                points = coordinates(lane.get("shape"), self.center)
                if not any(abs(x) < RADIUS + 14 and abs(y) < RADIUS + 14 for x,y in points):
                    continue
                self.geometry.append(dict(id=lane.get("id"), internal=id.startswith(":"), points=points,
                                          width=float(lane.get("width", "3.2")), route=id in route_edges))
        self.polygon = coordinates(junction.get("shape"), self.center)
        self.junctions = []
        for node in net.findall("junction"):
            if node.get("type") == "internal" or not node.get("shape"):
                continue
            points = coordinates(node.get("shape"), self.center)
            if len(points) >= 3 and any(max(abs(x), abs(y)) <= RADIUS+35 for x,y in points):
                self.junctions.append(points)
        self.program = [dict(duration=float(p.get("duration")), state=p.get("state"))
                        for p in net.find(f"tlLogic[@id='{SIGNAL}']").findall("phase")]

    def extension(self, first, incoming):
        path = [first]
        length = float(self.edges[first].find("lane").get("length"))
        neighbors = self.before if incoming else self.after
        while length < 125 and len(path) < 15:
            edge = self.edges[path[-1]]
            options = [(nid, direction) for nid, direction in neighbors[path[-1]] if nid not in path]
            if not options:
                break
            nid, _ = max(options, key=lambda item: (item[1] == "s",
                         self.edges[item[0]].get("name") == edge.get("name"), item[0]))
            path.append(nid)
            length += float(self.edges[nid].find("lane").get("length"))
        return path

    def routes(self, path, count):
        root = ET.Element("routes")
        by_arm = defaultdict(dict)
        for index, m in enumerate(self.movements):
            ET.SubElement(root, "route", id=f"r{index}", edges=" ".join(m["edges"]))
            by_arm[m["origin"]][m["direction"]] = index
        turns = ["s", "l", "s", "r", "s", "r", "s", "l"]
        trips = {}
        for i in range(count):
            arm = self.arms[i % 4]
            direction = turns[(i // 4 + i % 4) % len(turns)]
            index = by_arm[arm][direction]
            vid = f"v{i:03d}"
            trips[vid] = self.movements[index]
            ET.SubElement(root, "vehicle", id=vid, depart=f"{900*i/count:.3f}", route=f"r{index}",
                          departLane="best", departSpeed="max")
        write_xml(path, root)
        return trips


def collect_replay(folder, site, trips):
    tracks = defaultdict(list)
    cx, cy = site.center
    for _, step in ET.iterparse(folder / "fcd.xml", events=("end",)):
        if step.tag != "timestep":
            continue
        time = float(step.get("time"))
        if WINDOW[0] <= time <= WINDOW[1]:
            for v in step:
                x, y = float(v.get("x")) - cx, float(v.get("y")) - cy
                if max(abs(x), abs(y)) <= RADIUS + 8:
                    tracks[v.get("id")].append([time, round(x,2), round(y,2), float(v.get("angle")),
                                               float(v.get("speed")), v.get("lane")])
        step.clear()
    states = []
    for step in ET.parse(folder / "signals.xml").getroot().findall("tlsState"):
        time, value = float(step.get("time")), step.get("state")
        if WINDOW[0] <= time <= WINDOW[1] and (not states or states[-1][1] != value):
            states.append([time, value])
    if not states:
        raise RuntimeError("No native signal states in replay interval")
    candidates = []
    for id, samples in tracks.items():
        move = trips[id]
        if move["direction"] not in ("l","r"):
            continue
        turns = [v for v in samples if v[5].startswith(":" + SIGNAL)]
        if not turns:
            continue
        start, end = turns[0][0], turns[-1][0] + STEP
        waiting = [v for v in samples if v[4] < 0.1 and v[0] < start and math.hypot(v[1],v[2]) <= 55]
        if len(waiting) < 10 or samples[0][0] > waiting[0][0] - 3 or samples[-1][0] < end + 3:
            continue
        # A turn with an actual standing queue, an approach and an observed exit.
        first_wait = waiting[0]
        nearby = sum(any(abs(p[0]-first_wait[0]) < 0.01 and p[4] < 0.1 and
                         math.hypot(p[1]-first_wait[1],p[2]-first_wait[2]) < 32 for p in rows)
                     for rows in tracks.values())
        ranked = (nearby >= 2, 6 <= start - first_wait[0] <= 30, nearby, -abs(start - first_wait[0]-14))
        candidates.append((ranked, id, first_wait[0], start, end, len(waiting)*STEP, nearby))
    if not candidates:
        raise RuntimeError("No measured queue-to-turn trajectory in the retained interval")
    _, id, waiting, turn, exit_time, stopped, nearby = max(candidates)
    move = trips[id]
    focus = dict(id=id, wait=waiting, turn=turn, exit=exit_time, stoppedSeconds=stopped, stoppedNearby=nearby,
                 direction=move["direction"], fromStreet=site.edges[move["origin"]].get("name") or "Unnamed local road",
                 toStreet=site.edges[move["destination"]].get("name") or "Unnamed local road",
                 signalIndex=move["signalIndex"], originEdge=move["origin"], destinationEdge=move["destination"])
    # Drop geometry IDs per sample after validating the complete observed focus turn.
    return dict(start=WINDOW[0], end=WINDOW[1], step=STEP, signals=states, focus=focus,
                tracks={id: [v[:5] for v in rows] for id,rows in tracks.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corridor-share", type=float, default=.025)
    parser.add_argument("--work", type=Path, default=ROOT/".cache/sumo")
    parser.add_argument("--output", type=Path, default=ROOT/"public/diagnostics")
    args = parser.parse_args()
    if not 0 < args.corridor_share <= 1:
        raise ValueError("Corridor share must be in (0,1]")
    work, output = args.work.resolve(), args.output.resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    osm = work / "kajang.osm"
    network = work / "kajang.net.xml"
    run(["osmium","extract","-b","101.775,2.979,101.797,3.001",Path(os.environ.get("KV_DATA_DIR",ROOT/"public/data"))/"network-20250101.osm.pbf","-o",osm,"-O"])
    run([binary("netconvert"),"--osm-files",osm,"--lefthand","--no-turnarounds","--junctions.join",
         "--tls.guess-signals","--output.street-names","--output-file",network])
    site = Junction(network)
    summary = dict(engine="Eclipse SUMO 1.29.0", sourceType="microscopic diagnostic", geography="Jalan Wan Siew × Jalan Kajang Raya, Kajang",
                   sumoSignalId=SIGNAL, networkSnapshot="2025-01-01", arms=site.arms,
                   limits=f"Assumed {100*args.corridor_share:g}% of incoming regional AM demand, equal approach shares and 50/25/25 straight/left/right turns. SUMO signal programme generated from OSM. Car demand changes in the bus-lane case. Local lanes and signal timing are fixed. These diagnostic arrivals are separate from regional flows.")
    replay = dict(site=summary["geography"], coordinates=[101.779985,2.9828293], osmNode="1496340531",
                  bounds=[-RADIUS,-RADIUS,RADIUS,RADIUS], seed=2025, networkSnapshot=summary["networkSnapshot"],
                  geometry=site.geometry, junction=site.polygon, junctions=site.junctions, lamps=site.lamps, phases=site.program, cases={})
    for case in ("baseline","bus_lane"):
        doc = default_scenario()
        if case == "bus_lane":
            doc.update(id="Kajang bus lane",edits=[dict(type="bus_lane",zoneId="kajang",value=1)])
        model = simulate(doc)
        incoming = [l for l in model["links"] if l["destination"]=="kajang" and l["origin"]!="kajang"]
        hourly = sum(l["periods"]["am"]["vehiclesPerHour"] for l in incoming)
        count = round(hourly * args.corridor_share / 4)
        folder = work / case
        folder.mkdir(exist_ok=True)
        trips = site.routes(folder/"routes.xml", count)
        additional = ET.Element("additional")
        ET.SubElement(additional, "timedEvent", type="SaveTLSStates", source=SIGNAL, dest=str(folder/"signals.xml"))
        write_xml(folder/"junction.add.xml", additional)
        run([binary("sumo"),"-n",network,"-r",folder/"routes.xml","-a",folder/"junction.add.xml","--seed","2025",
             "--begin","0","--end","1800","--step-length",str(STEP),"--no-step-log","--tripinfo-output",folder/"trips.xml",
             "--tripinfo-output.write-unfinished","true","--fcd-output",folder/"fcd.xml"])
        complete = [t for t in ET.parse(folder/"trips.xml").findall("tripinfo") if float(t.get("arrival","-1"))>=0]
        if not complete:
            raise ValueError("No completed movement")
        measures = dict(regionalRunId=model["runId"], inputCorridors=[l["id"] for l in incoming],
                        sumIncomingVehiclesPerHour=hourly, boundaryShare=args.corridor_share,
                        vehiclesScheduled15min=count, vehiclesFinished=len(complete), vehiclesUnfinishedOrUninserted=count-len(complete),
                        meanTimeLossSeconds=round(sum(float(t.get("timeLoss")) for t in complete)/len(complete),3),
                        meanWaitingSeconds=round(sum(float(t.get("waitingTime")) for t in complete)/len(complete),3),
                        fcdSHA256=hashlib.sha256((folder/"fcd.xml").read_bytes()).hexdigest())
        summary[case] = measures
        replay["cases"][case] = dict(**measures, **collect_replay(folder,site,trips))
    write_json(output/"sumo-junction-replay.json", replay)
    (output/"sumo-junction.json").write_text(json.dumps(summary,indent=2)+"\n")


if __name__ == "__main__":
    main()
