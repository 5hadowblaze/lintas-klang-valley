"""Check independent held-out household controls and stock-flow conservation."""
import argparse
import json
from collections import defaultdict
from pathlib import Path
from run import CASES, GROUPS

def check(path):
    data=json.loads(path.read_text())
    assert data["engine"].startswith("SILO ")
    by=defaultdict(list)
    for row in data["annual"]:by[(row["assumption"],row["year"])].append(row)
    for rows in by.values():
        assert {r["case"] for r in rows}==set(CASES)
        for field in ("population","jobs","households"):assert len({r[field] for r in rows})==1
        assert all(r["standingDwellings"]>=r["households"]-r["unhousedHouseholds"] for r in rows)
        assert all(sum(r["dailyPersonJourneysByMode"].values())>0 for r in rows)
    for row in data["growth"]:
        assert row["occupiedDwellings"]+row["unhousedHouseholds"]==row["households"]==sum(row[k] for k in GROUPS)
        assert row["standingDwellings"]+row["permittedRemaining"]==row["dwellingCapacity"]
        assert row["occupiedBudget"]<=row["stockBudget"] and row["occupiedMarket"]<=row["stockMarket"]
        assert row["budgetRentRM"]>0 and row["marketRentRM"]>0
    for row in data["validation"]["householdHoldout2024"]:
        assert round((row["estimatedHouseholds"]/row["observedHouseholds"]-1)*100,2)==row["relativeErrorPct"]
    print(data["runId"],"conserved controls across",len(by),"year/response cohorts,",len(data["growth"]),"zonal records")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("file",type=Path);check(p.parse_args().file)
