# C05 live Router interruption and resume

The canonical readiness CLI accepts repeatable `--original-id` values on start to scope a new campaign to explicitly approved training originals. The filtered plan is frozen and used unchanged on resume. The controller now stores a SHA-256 digest for the committed prefix of every journal stream and validates all streams before repairing an uncommitted tail. The Linux native worker also binds its lifetime to its controller.

The live experiment used five approved Catanzaro originals, the native canonical Ubuntu Release worker, diagnostic C-B&B preprocessing without HGS, common exact caps of 1, 2 and 4 seconds, and a 45-second campaign budget. Jobs and split inputs were identical for the reference and interrupted campaigns. No learned model is involved in these fixed published PI/PE collection arms. Separate learned-policy correctness regressions remain applicable.

```bash
SSP_CAMPAIGN_MEMORY_BYTES=1073741824 SSP_MAX_WORKERS=1 python -B scripts/verify_live_router_resume.py \
  --worker build/followup/linux-router/ssp_router --output /tmp/ssp-live-exact-followup \
  Catanzaro__Tabela1__datA3 Catanzaro__Tabela1__datA4 Catanzaro__Tabela1__datA9 \
  Catanzaro__Tabela2__datA8 Catanzaro__Tabela3__datA10
```

The harness waits until the controller has durably committed at least one pair, identifies a live native child for a booked operation, and sends SIGINT to the controller while the child is held stopped. It checks that the controller exits 130 and the native process tree is gone, then calls the CLI's documented `resume` command. It verifies the intact byte prefix of each stream, hash and record boundaries, worker/source/registry configuration equality, the interrupted-attempt classification and absence of duplicate labels. All compared final pairs carry both complete exact arms. The deterministic comparison covers original identity, specification and pair keys, instance fingerprint and both exact proof outcomes and objectives.

Stage timing, wall budgets, snapshot digests containing timing, raw attempt metadata and timing-derived preferences can differ between runs. Within each campaign, the committed snapshot digest remains authoritative for replay. The first successful experiment interrupted preprocessing. The second interrupted an exact arm. Both recovered five pairs and agreed with their separate uninterrupted reference. The Router's unit of completion is a pair of exact-arm observations. Incomplete arms did not produce completed pairs. [Preprocessing evidence](evidence/live-router-resume.json) · [Exact-arm evidence](evidence/live-router-exact-resume.json)

Both campaigns wrote to Ubuntu's native filesystem for the verification. Earlier supervisor runs on a Windows-backed WSL mount encountered transient ENOENT and ENODATA during concurrent reads of the ledger. The harness now retries those transient reads. No running campaign history was edited.
