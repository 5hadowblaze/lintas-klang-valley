"""Independent OSMnx / NetworkX topology check and DuckDB Spatial population reconciliation."""
import json,subprocess
from pathlib import Path
import networkx as nx
import osmnx as ox
import duckdb
from ingest_geo import write

def build(src,out):
    source=out/"network-20250101.osm.pbf"
    principal=src/"arterial-audit.osm.pbf"
    xml=src/"arterial-audit.osm"
    subprocess.run(["osmium","tags-filter",str(source),"w/highway=motorway,motorway_link,trunk,trunk_link,primary,primary_link,secondary,secondary_link","-O","-o",str(principal)],check=True)
    subprocess.run(["osmium","cat",str(principal),"-O","-o",str(xml)],check=True)
    graph=ox.graph_from_xml(xml,simplify=True,retain_all=True)
    component=max(nx.strongly_connected_components(graph),key=len)
    simple=ox.convert.to_undirected(graph)
    zones=json.loads((out/"zones.json").read_text())
    from pyproj import Transformer
    projected=ox.project_graph(graph,to_crs="EPSG:32647")
    transform=Transformer.from_crs(4326,32647,always_xy=True)
    nearest={z["id"]:int(ox.distance.nearest_nodes(projected,*transform.transform(z["lon"],z["lat"]))) for z in zones}
    components={k:node in component for k,node in nearest.items()}
    db=duckdb.connect();db.execute("SET extension_directory=?", [str(src/"duckdb-extensions")])
    db.execute("LOAD spatial")
    sums=db.execute("""SELECT SUM(residents), SUM(ST_Area(ST_Transform(geometry,
        'EPSG:4326','EPSG:32647', always_xy := true)))/1e6 FROM read_parquet(?)""",
        [str(out/"zone-crosswalk.parquet")]).fetchone()
    write(out/"spatial-audit.json",dict(osmnxVersion=ox.__version__,networkxVersion=nx.__version__,
        duckdbVersion=duckdb.__version__,polygonResidents=sums[0],polygonAreaKm2=round(sums[1],4),
        graphNodes=graph.number_of_nodes(),graphEdges=graph.number_of_edges(),largestStrongComponentNodes=len(component),
        componentShare=round(len(component)/len(graph),4),weakComponents=nx.number_weakly_connected_components(graph),
        undirectedCircuity=round(ox.stats.circuity_avg(simple),4),anchorInLargestStrongComponent=components,
        source="Geofabrik 2025-01-01 complete-way 6 km buffered major roads",
        limitations="Independent principal-way topology only. Turn restrictions, capacities and mode-specific access are outside this topology audit."))

if __name__=="__main__":
    import sys
    build(Path(sys.argv[1]),Path(sys.argv[2]))
