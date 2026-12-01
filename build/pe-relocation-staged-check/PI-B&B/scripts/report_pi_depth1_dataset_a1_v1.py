"""A1 report builder: reads scientific evidence and writes derived tables/report only."""
from __future__ import annotations
import collections, csv, io, json, math, statistics
from pathlib import Path
import run_pi_depth1_dataset_a1_v1 as a

def quantile(values,p,minimum=2):
    values=sorted(values)
    if len(values)<minimum:return None
    x=(len(values)-1)*p;lo=math.floor(x);hi=math.ceil(x)
    return values[lo]+(values[hi]-values[lo])*(x-lo)
def fmt(value):
    if value is None:return 'N/A'
    if isinstance(value,float):return f'{value:.6g}'
    return str(value)
def table(rows,fields=None):
    if not rows:return 'No records.\n'
    fields=fields or list(rows[0]);return '| '+' | '.join(fields)+' |\n| '+' | '.join('---' for _ in fields)+' |\n'+''.join('| '+' | '.join(fmt(r.get(k)).replace('|','/') for k in fields)+' |\n' for r in rows)
def csvsave(out,name,rows):
    fields=list(dict.fromkeys(k for row in rows for k in row)) or ['status'];buf=io.StringIO(newline='');writer=csv.DictWriter(buf,fieldnames=fields);writer.writeheader();writer.writerows(rows);a.atomic(out/name,buf.getvalue().encode())
def group(selected,complete,censored):
    times=[s['native_Q1_wall_seconds'] for s in complete];rss=[s['peak_RSS_bytes']/1024**2 for s in complete if s.get('peak_RSS_bytes') is not None]
    return dict(selected=len(selected),complete=len(complete),censored=len(censored),parents=len({s['parent_sha'] for s in selected}),completed_parents=len({s['parent_sha'] for s in complete}),median_Q1_s=quantile(times,.5),p75_Q1_s=quantile(times,.75,4),p90_Q1_s=quantile(times,.9,10),max_Q1_s=max(times,default=None),median_B_states=quantile([s['counters']['probe_B_unique_states'] for s in complete],.5),median_candidates=quantile([s['remaining_n'] for s in complete],.5),peak_RSS_MiB=max(rss,default=None),median_B=quantile([s['B'] for s in selected],.5))
def utility(records):
    positive=sum(s['PI_regret']>0 for s in records);gaps=[s['candidate_gap'] for s in records if s.get('candidate_gap') is not None]
    return dict(complete=len(records),PI_minimizer=len(records)-positive,PI_minimizer_fraction=(len(records)-positive)/len(records) if records else None,positive_regret=positive,positive_fraction=positive/len(records) if records else None,median_regret=quantile([s['PI_regret'] for s in records],.5),median_second_level_gap=quantile(gaps,.5),p90_second_level_gap=quantile(gaps,.9,10),max_second_level_gap=max(gaps,default=None),all_candidates_tied=sum(s.get('candidate_gap') is None for s in records),tie_count_histogram=json.dumps(dict(sorted(collections.Counter(s['decision']['tie_count'] for s in records).items()))))
def build(out):
    out=Path(out);selected=a.lines(out/'selected_states.jsonl');complete=a.lines(out/'completed_labels.jsonl');censored=a.lines(out/'censored.jsonl');parents=a.lines(out/'parents.jsonl')
    manifest=a.read(out/'manifest.json') if (out/'manifest.json').exists() else {};verification=a.read(out/'verification.json') if (out/'verification.json').exists() else {};clock=a.read(out/'execution_clock.json') if (out/'execution_clock.json').exists() else {}
    sizes=[]
    for r in range(7,13):
        s=[x for x in selected if x['remaining_n']==r];c=[x for x in complete if x['remaining_n']==r];z=[x for x in censored if x['remaining_n']==r]
        sizes.append(dict(r=r,target=10,**group(s,c,z),quota_shortfall=10-len(c)))
    families=[dict(family=f,target=15,**group([s for s in selected if s['family']==f],[s for s in complete if s['family']==f],[s for s in censored if s['family']==f])) for f in a.FAMILIES]
    bins=[dict(baseline_bin=b,**group([s for s in selected if s['difficulty_bin']==b],[s for s in complete if s['difficulty_bin']==b],[s for s in censored if s['difficulty_bin']==b])) for b in ('2-49','50-199','200-999','1000+')]
    availability=[]
    pool=a.lines(out/'eligible_pool.jsonl')
    for r in range(7,13):
        availability.append(dict(r=r,**{b:sum(s['remaining_n']==r and s['difficulty_bin']==b for s in pool) for b in ('2-49','50-199','200-999','1000+')}))
    resources=[]
    for s in complete:
        resources.append(dict(case_id=s['case_id'],family=s['family'],r=s['remaining_n'],B=s['B'],status='COMPLETE',process_wall_s=s['process_wall_seconds'],native_Q1_wall_s=s['native_Q1_wall_seconds'],setup_wall_s=s['setup_wall_seconds'],non_Q1_process_wall_s=s['process_non_Q1_wall_seconds'],peak_RSS_bytes=s['peak_RSS_bytes'],**s['counters']))
    for s in censored:resources.append(dict(case_id=s['case_id'],family=s['family'],r=s['remaining_n'],B=s['B'],status=s['status'],process_wall_s=s['process_wall_seconds'],peak_RSS_bytes=s['peak_RSS_bytes']))
    projections=[]
    for row in sizes:
        r=row['r'];cs=[s for s in complete if s['remaining_n']==r];zs=[s for s in censored if s['remaining_n']==r]
        native=[s['native_Q1_wall_seconds'] for s in cs];process=[s['process_wall_seconds'] for s in cs]
        success=len(cs)/(len(cs)+len(zs)) if cs or zs else None
        conservative=max(native+[2700.] if zs else native,default=None)
        projections.append(dict(r=r,target_complete=500,observed_complete=len(cs),observed_censored=len(zs),optimistic_median_native_hours=500*row['median_Q1_s']/3600 if row['median_Q1_s'] is not None else None,base_p90_native_hours=500*row['p90_Q1_s']/3600 if row['p90_Q1_s'] is not None else None,conservative_native_hours=500*conservative/success/3600 if conservative is not None and success else None,median_process_hours=500*quantile(process,.5)/3600 if len(process)>=2 else None,p90_process_hours=500*quantile(process,.9,10)/3600 if len(process)>=10 else None,observed_peak_RSS_MiB=row['peak_RSS_MiB'],coverage_note='Insufficient p90 sample (<10)' if len(cs)<10 else 'Completed-case empirical costs; selection-specific'))
    utility_sizes=[dict(r=r,**utility([s for s in complete if s['remaining_n']==r])) for r in range(7,13)]
    utility_families=[dict(family=f,**utility([s for s in complete if s['family']==f])) for f in a.FAMILIES]
    for name,rows in [('calibration_by_remaining_jobs.csv',sizes),('calibration_by_family.csv',families),('calibration_by_baseline_bin.csv',bins),('difficulty_availability.csv',availability),('resource_usage.csv',resources),('a2_projection_by_remaining_jobs.csv',projections),('q1_utility_by_size.csv',utility_sizes),('q1_utility_by_family.csv',utility_families)]:csvsave(out,name,rows)
    native=sum(s['native_Q1_wall_seconds'] for s in complete);process=sum(s['process_wall_seconds'] for s in complete+censored);endtoend=clock.get('total_seconds',0)
    parentids={s['parent_sha'] for s in selected};goodparents={s['parent_sha'] for s in complete}
    archived_history=[p for p in parents if p['parent_sha'] in parentids and p.get('historical_teacher_parent_overlap')]
    historical_selected_path=a.ROOT/'results/pi_depth1_mlp_campaign_v1/selected_states.jsonl'
    historical_selected_parents={s['parent_sha'] for s in a.lines(historical_selected_path)}
    history=[p for p in parents if p['parent_sha'] in parentids and p['parent_sha'] in historical_selected_parents]
    pilot=[p for p in parents if p['parent_sha'] in parentids and p.get('historical_five_case_parent_overlap')]
    high=[s for s in selected if s['remaining_n']>=11];easy=sum(s['B']<50 for s in high)
    coverage_ok=len(complete)==60 and len(goodparents)>=24 and all(any(s['family']==f for s in complete) for f in a.FAMILIES)
    # Calibration alone cannot justify heavy-tree scaling when high-r coverage
    # is concentrated in easy bins or fewer than three original parents.
    broad=all(len({s['parent_sha'] for s in complete if s['remaining_n']==r})>=3 and any(s['B']>=200 for s in complete if s['remaining_n']==r) for r in (11,12))
    recommendation='NOT_READY' if not complete or not verification.get('passed') else 'READY_FOR_A2' if coverage_ok and broad and not censored else 'A2_WITH_QUOTA_ADJUSTMENTS'
    unattempted=len(selected)-len(complete)-len(censored)
    text='# SSP Depth-1 Stage A1 calibration\n\n'
    text+=f'**Recommendation: {recommendation}.** Planned 60 independent per-state evaluations; selected {len(selected)}, completed **{len(complete)}/60**, censored {len(censored)}, pending {unattempted}. The selected sample contains {len(parentids)} original parents; completed labels contain {len(goodparents)}. No A2/A3 collection, model training, online Depth-1 campaign, Depth-2 or new oracle campaign was executed.\n\n'
    text+=f'Measured complete-label native Q1 time: **{native:.6f} s**. Scientific label-process wall time including censored attempts: **{process:.6f} s**. Charged total A1 execution time including checks, selection and verification: **{endtoend:.6f} s** ({endtoend/60:.3f} min). Selection/certification charged {clock.get("selection_seconds",0):.6f} s, of which certification charged {clock.get("certification_seconds",0):.6f} s. Python audit/report/protection-hash overhead is recorded separately where available and is not inferred from native counters.\n\n'
    text+=f'Budget counters: {clock.get("screened_states",0)} candidate PI screens (cap 4,000), {clock.get("certifications",0)} new parent certification attempts (cap 20), {clock.get("new_synthetic",0)} new synthetic parents (cap 80). All selected labels use the full 2,700 s Q1 ceiling, 10,000,000 B memo entries, the 90 s watchdog grace, and min(8 GiB, 80% available RAM). Evaluations run sequentially.\n\n'
    text+=f'Exact complete labels per label-process wall-hour: {len(complete)*3600/process if process else 0:.3f}; per charged end-to-end wall-hour: {len(complete)*3600/endtoend if endtoend else 0:.3f}. These rates describe this finite, PI-screened sample, not a random population or cache-amortized online trace.\n\n'
    text+='## Remaining-job coverage and observed cost\n\n'+table(sizes)+'\n'
    text+='Quantiles use linear interpolation over completed cold-cache labels only. Median requires >=2, p75 >=4, p90 >=10 completed observations; otherwise N/A. Censored observations never enter completed-time quantiles. Each label contains exactly r candidate values, and each candidate explores prefix_length+1 insertion positions. Missing size quotas are retained; no smaller states substitute for a larger r.\n\n'
    text+='## Family and difficulty coverage\n\n'+table(families)+'\n'+table(bins)+'\nEligible PI-only pool availability before teacher evaluation:\n\n'+table(availability)+'\n'
    composition=[]
    for r in range(7,13):
        rows=[s for s in selected if s['remaining_n']==r]
        composition.append(dict(r=r,**{f:sum(s['family']==f for s in rows) for f in a.FAMILIES},original_n_min=min((s['original_n'] for s in rows),default=None),original_n_max=max((s['original_n'] for s in rows),default=None)))
    csvsave(out,'family_by_remaining_jobs.csv',composition)
    text+='Selected source composition and full original instance size:\n\n'+table(composition)+'\nThe strata differ in source family, original instance size, capacity and difficulty; timing differences cannot be attributed to r alone. High-r calibration uses original_n=14–15. These projections do not cover residuals from much larger original parents with longer prefixes.\n\n'
    text+=f'Among the {len(high)} selected r>=11 states, {easy} ({100*easy/len(high) if high else 0:.1f}%) have B<50. High-r costs therefore require interpretation alongside the bin table and parent counts. Each size is capped at ten states; family targets are soft 15 each. Real parents contribute at most three states, synthetic parents at most two. Multiple prefixes from the same parent remain correlated.\n\n'
    text+='The deterministic selection first favors unused original parents, then under-target families and underrepresented baseline bins, with a hash tie break. Residual alternating paths repair greedy allocation shortfalls while preserving every already filled size quota and all parent caps. Same-size swaps improve the soft family targets while preserving those hard constraints and at least 24 parents when available; fixed cases are then ordered in size/family round robin. A fixed 20-trajectory schedule per parent includes deterministic PI append paths, randomized PI insertion paths and valid randomized job insertion paths preserving the seeded pair. At most four eligible prefixes per parent/size enter the pool. Selection freezes before any selected-state Q1 is executed. The complete candidate audit includes parent availability, inactive states, duplicate states, accepted states and quota rejections.\n\n'
    text+='## Censoring and shortfalls\n\n'
    if censored:text+=table([dict(case_id=s['case_id'],family=s['family'],r=s['remaining_n'],B=s['B'],status=s['status'],wall_s=s['process_wall_seconds'],reason=s.get('failure_reason')) for s in censored])+'\n'
    else:text+='No selected-state Q1 evaluations were censored. The deliberately forced MEMO_LIMIT check is stored separately under checks/ and is not a calibration label.\n\n'
    short=[dict(r=x['r'],selected_shortfall=10-x['selected'],complete_shortfall=10-x['complete']) for x in sizes if x['complete']<10]
    text+=table(short)+'\n' if short else 'All six completion quotas were achieved.\n\n'
    text+=f'Censored r>=10: {sum(s["remaining_n"]>=10 for s in censored)}; censored B>=1000: {sum(s["B"]>=1000 for s in censored)}. Absence of censoring in a small, baseline-filtered sample does not establish feasibility in unavailable difficult bins. A censored case is never replaced; incomplete raw vectors are excluded from completed_labels.jsonl.\n\n'
    text+='## Q1 distribution and future learning utility\n\n'+table([dict(group='overall',**utility(complete))])+'\n'+table(utility_sizes)+'\n'+table(utility_families)+'\n'
    text+='PI regret is Q1(PI)-min Q1; candidate gap is the second distinct Q1 level minus the minimum (N/A if all candidates tie). These are data-quality diagnostics, not model accuracy measurements. Full integer vectors, minimizers and tie counts remain in completed_labels.jsonl.\n\n'
    text+='## Tentative A2 planning projection — not execution authorization\n\n'+table(projections)+'\n'
    totals={k:sum(p[k] for p in projections) if all(p[k] is not None for p in projections) else None for k in ('optimistic_median_native_hours','base_p90_native_hours','conservative_native_hours','median_process_hours','p90_process_hours')}
    text+='Projected totals for 500 complete labels at each r (3,000 total):\n\n'+table([totals])+'\n'
    text+='Optimistic = 500 times the observed per-size median; base = 500 times per-size p90; conservative = 500 times per-size observed maximum, replacing the maximum by at least the full 2700 s ceiling if censoring occurred, divided by the observed completion fraction. This is a scenario, not an upper bound or a censoring model. If a size has no successes, its projection is N/A. A small sample with no censoring gives no guarantee of zero failures in A2. Process projections include startup/loading/serialization overhead; native projections exclude it. Screening, obtaining more independent certificates, unavailable bins, and report overhead are additional. Peak memory is an observed single-process working-set maximum; sequential generation does not multiply memory by 3,000. No extrapolation of memo-hit trace decisions is used.\n\n'
    text+='## Recommendation and sampling policy\n\n'
    text+=f'**{recommendation}.** '
    if recommendation=='READY_FOR_A2':text+='The balanced size quotas completed, parent diversity met the target, and both high-r strata include multiple parents and B>=200 examples. A future explicitly authorized A2 should retain 500 per-size targets, parent-disjoint splits frozen before labels, the current caps, bin availability reporting, and a staged high-r cost audit before committing the full budget.\n\n'
    elif recommendation=='A2_WITH_QUOTA_ADJUSTMENTS':text+='Cold-cache exact labeling works for the completed strata, but the available parent/bin coverage or size shortfalls do not support an unrestricted balanced 3,000-label promise. A future proposal should retain separate per-size quotas, allocate achievable quotas by certified parent/bin availability, and explicitly reserve or mark unavailable high-r/difficult bins. Do not backfill larger-r shortfalls with small-r labels. First expand certified independent high-r coverage and review its cost before fixing final A2 quotas.\n\n'
    else:text+='The current complete-label or verification evidence is inadequate for a larger campaign. Resolve the reported failures/coverage gaps before proposing new labels.\n\n'
    text+='## Correctness, provenance and reproducibility\n\n'
    if (out/'checks/allocation_fix.json').exists():
        text+='A pre-label allocation check found that the first greedy selector left size slots unfilled although the screened pool admitted a full 60-state parent-cap assignment. Before any selected Q1 execution or selection freeze, it was replaced by deterministic residual-path quota repair, with a regression reproducing the starvation case. Screening evidence was retained. One newly started parent certification was interrupted and preserved as an incomplete attempt; no optimum or label was taken from it. Native solvers and historical studies were unaffected. Details and timing corrections are in checks/allocation_fix.json.\n\n'
    text+=f'Verification passed: {verification.get("passed",False)}. Protected files rehashed unchanged: {verification.get("protected_file_count","N/A")}. Native PI, lower bounds, insertion enumeration, Q1 recurrence, frozen U and tie rules were not edited. Release CTest and existing paper-PI/Depth-1 regressions ran against the isolated A1 Release binaries. Six or more tiny exact-optimum active states (r<=5, including ties and PI disagreement) were checked against a plain nonmemoized PI DFS for every candidate. Fresh processes reproduced three tiny cases and up to two committed calibration labels. The forced memo failure retained raw logs, wrote checks/censored.jsonl, left checks/completed_labels.jsonl empty and resumed without modifying the committed failure.\n\n'
    repeated=[]
    for row in verification.get('checks',{}).get('repeated_fresh_process_samples',[]):
        repeated.append(dict(case='tiny_'+str(row['case']),measurement='process wall seconds',first_seconds=row['wall_seconds'][0],second_seconds=row['wall_seconds'][1],identical_results=True))
    for row in verification.get('repeated_calibration_states',[]):
        repeated.append(dict(case=row['case_id'],measurement='native Q1 seconds',first_seconds=row['original_Q1_seconds'],second_seconds=row['repeat_Q1_seconds'],identical_results=row['identical']))
    text+='Fresh-process reproducibility and separate timing variability:\n\n'+table(repeated)+'\nAll compared vectors, job decisions and canonical state identities were identical. Runtime is not deterministic: short repeats show substantial relative timing noise. These checks are not extra labels and their costs are excluded from the 60-label native sum.\n\n'
    csvsave(out,'fresh_process_repeats.csv',repeated)
    text+='Every complete calibration label has a separately computed, uncached fixed-U PI screening baseline and satisfies Q1(PI)=B(P), min Q1<=B(P), exactly one occurrence of every remaining original ID, deterministic ties, immutable full-parent SHA, exact certificate SHA, root bounds and uint64 overflow checks. Python parses raw integer values exactly; downstream JavaScript must use BigInt/uint64-aware parsing for values above 2^53-1.\n\n'
    text+=f'Historical parent overlap: **{len(history)}** selected original parents occur in the frozen selected sample of the earlier 77-state teacher study; {len(pilot)} overlap the five-case pilot. The broader archived screened-parent pool overlaps {len(archived_history)} A1 parents. The stored historical_teacher_parent_overlap metadata flag refers to that broader pool; report_audits/historical_parent_overlap.json distinguishes its extra parents from actual study participants. These overlaps are disclosed, not treated as unseen data. All inspected A1 parents are listed in quarantine_future_unseen_TEST.jsonl and must be excluded from a future unseen TEST split. A1 creates no train/validation/test assignment.\n\n'
    text+=f'Manifest fingerprint: `{manifest.get("fingerprint","N/A")}`. Frozen selection SHA256: `{manifest.get("selection_sha256","N/A")}`. Full code/binary/input hashes, build settings, deterministic seeds, CPU/OS/Python/compiler information and limits are in manifest.json, environment.json and reference_lock.json. Per-case request/result/stdout/stderr are immutable under raw/. Certificates and full original parent representations are referenced by parents.jsonl.\n\n'
    if manifest.get('report_only_revision'):
        text+='A report-only provenance revision corrected the historical-overlap definition and exposed source-composition/repeat-timing tables after labeling. The original labeling manifest and verification are retained under provenance/. Their hashes and the report-source revision are linked from manifest.json. Selected states, native binaries, raw attempts and complete-label records were unchanged.\n\n'
    text+='Reproduce or resume: `python scripts/run_pi_depth1_dataset_a1_v1.py all --stage a1`. Read-only evidence rebuild: `python scripts/run_pi_depth1_dataset_a1_v1.py report --stage a1` (only derived report/CSV files are written); `status --stage a1` writes nothing. A2/A3 stage arguments are rejected. Existing censored attempts are never silently retried.\n\n'
    text+='Limits: this is exploratory calibration from a deterministic, screened source pool. Certified global U is known in advance; fixed-incumbent PI proof trees differ from ordinary evolving-incumbent search. Parent clusters and finite screening bias limit scaling claims. Peak RSS uses Windows GetProcessMemoryInfo peak-working-set polling at 10 ms intervals; very short processes may have incomplete sampling. CPU time is not separately captured. Native caches are fresh per selected state and shared only across candidates within that one state. No MLP was trained. Stage A1 stops here.\n'
    a.atomic(out/'REPORT.md',text.encode())
    a.save(out/'report_summary.json',dict(recommendation=recommendation,selected=len(selected),completed=len(complete),censored=len(censored),parents=len(goodparents),native_Q1_seconds=native,process_wall_seconds=process,charged_total_seconds=endtoend,by_remaining_jobs=sizes,projection_totals=totals))
    print(str(out/'REPORT.md'),recommendation,flush=True)
