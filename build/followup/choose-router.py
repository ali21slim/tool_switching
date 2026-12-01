import sys,time
from pathlib import Path
sys.path.insert(0,"router")
import run_cbb as cbb
registry=cbb.balanced.scan_inputs(cbb.targeted.DEFAULT_SPLIT,cbb.Budget(30))
entries=dict(registry["original"],**registry["extension"])
worker=Path("build/followup/linux-router/ssp_router").resolve()
config=dict(cbb.source_config(cbb.PAPER_T_MAX),HGS="disabled")
success=[]
checked=0
for name,parent in entries.items():
    if parent["n"]!=10: continue
    checked+=1
    if checked > 25: break
    instance=cbb.pick_training(entries,name)
    with cbb.Budget(8.) as budget:
        snapshot,diag=cbb.prepare(worker,instance,budget,config,cap=3.)
        print("pre",name,snapshot["status"] if snapshot else diag["status"],diag.get("termination_reason"),flush=True)
        if not snapshot or snapshot["status"]!="ROUTE_ELIGIBLE": continue
        rows=[cbb.run_exact_from_snapshot(worker,snapshot,algorithm,1.,budget,instance,config) for algorithm in ("PI","PE")]
    print("arms", [(row["status"],row.get("termination_reason"),row.get("wall_seconds")) for row in rows], flush=True)
    if all(row["status"]=="PROVEN" for row in rows):
        print(name,[round(row["wall_seconds"],6) for row in rows], flush=True)
        success.append(name)
    if len(success)==7: break
