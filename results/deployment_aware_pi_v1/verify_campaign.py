"""Run the actual staged scheduler on a small training-only readiness fixture."""

from concurrent.futures import ThreadPoolExecutor
import time

from audit import OUT, freeze, read, require
import campaign
from collection import AUDIT, BUCKETS, MEMORY, QUOTAS, ROSTERS, Budget
from campaign_resources import CampaignMemory


def main():
    directory = OUT / "verification/campaign-integration"
    names = {"Catanzaro__Tabela2__datA1", "Yanasse__Tabela2__L13-1",
             "Catanzaro__Tabela4__datB10", "Crama__Tabela4__s1n008"}
    roster = [row for row in read(ROSTERS)["cohorts"]["train"] if row["instance_id"] in names]
    require(len(roster) == len(names), "Pilot fixture left the training roster")
    config = dict(preprocessing=read(AUDIT)["active_preprocessing"], parent_seconds=80.,
                  discovery_seconds=5., capture_limits=[2] * 12, workers=2)
    quota = {r: (2 if r < 10 else 0) for r in BUCKETS}
    campaign.QUOTAS = dict(QUOTAS, train=quota)
    budget = Budget(time.monotonic(), 65.)
    budget.campaign_memory = CampaignMemory(2 * MEMORY + 1024**3, workers=2)
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda row: campaign.invoke(row, directory, config, budget), roster))
        campaign.label_vectors(directory, roster, "train", config, budget, workers)
    selection = campaign.select_labels(directory, roster, "train", config)
    require(sum(selection["counts"].values()) > 0
            and {result["route"] for result in results if "route" in result} == {"PI", "PE"}
            and any(result["status"] == "PREPROCESS_PROVEN" for result in results),
            "The staging fixture did not cover both routes and preprocessing proofs")
    freeze(directory / "report.json", dict(coverage=results, selection=selection))
    print(selection["counts"])


if __name__ == "__main__":
    main()
