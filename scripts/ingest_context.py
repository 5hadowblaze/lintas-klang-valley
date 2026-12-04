"""Prepare state vehicle registrations and survey vehicle ownership margins."""
import pyarrow.parquet as pq
from ingest_geo import write

def build(src,out):
    parq=pq.ParquetFile(src/"jpj")
    counts=parq.read(columns=["state","category"]).to_pandas().groupby(["state","category"]).size()
    offices={s:{c:int(n) for c,n in counts[s].items()} for s in ("Selangor","W.P. Kuala Lumpur","W.P. Putrajaya","Rakan Niaga")}
    ownership={"date":"2024","units":"percent of households","order":["total","urban","rural"],
               "Selangor":{"car":[97.9,98.1,92.5],"motorcycle":[75.1,74.3,94.0],"cycle":[29.4,29.0,38.3]},
               "Kuala Lumpur":{"car":[97.9,97.9,None],"motorcycle":[62.3,62.3,None],"cycle":[24.3,24.3,None]},
               "Putrajaya":{"car":[99.6,99.6,None],"motorcycle":[62.0,62.0,None],"cycle":[32.0,32.0,None]}}
    write(out/"contextual-controls.json",dict(registrations=dict(date="2025",units="registration transactions by office state or partner portal",
             byOffice=offices,recordsAllMalaysia=parq.metadata.num_rows,carFileRecords=pq.ParquetFile(src/"jpjcars").metadata.num_rows),ownership=ownership))
