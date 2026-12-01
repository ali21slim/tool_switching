"""Report Experiment A exclusively from preserved, validated wrappers."""
from collections import Counter,defaultdict
import datetime as dt
from pathlib import Path
import statistics as stats

METHODS=('baseline','dijkstra_full','astar_full','dijkstra_no_anytime','dijkstra_goal_only','astar_no_anytime','astar_goal_only',
         'ms_count_dijkstra','ms_time_dijkstra','ms_count_astar','ms_time_astar')


def avg(values): return stats.mean(values) if values else 0
def med(values): return stats.median(values) if values else 0
def distribution(values):
    return f'{avg(values):.3f} / {med(values):.3f} / {min(values):.3f} / {max(values):.3f}' if values else 'N/A'
def wtl(records,key):
    diffs=[r['baseline_U']-r[key] for r in records if r[key] is not None]
    return f'{sum(d>0 for d in diffs)}/{sum(d==0 for d in diffs)}/{sum(d<0 for d in diffs)}'
def gain(r): return r['baseline_U']-r['returned_U']


def write_report(out,wrappers,manifest,verification):
    valid=[w for w in wrappers if w['status']=='VALID']
    groups={m:[w['output'] for w in valid if w['method']==m] for m in METHODS}
    by_id=defaultdict(dict)
    for w in valid: by_id[w['instance']['instance_id']][w['method']]=w
    lines=['# SSP Experiment A: graph search versus diverse greedy completion','',
           f"Generated UTC: {dt.datetime.now(dt.timezone.utc).isoformat()}. Manifest `{manifest['signature']}`.",'',
           '## Headline outcomes','',
           f"528 planned slots; {len(wrappers)} preserved slots; {verification['launched_processes']} actually launched processes. "
           f"Status counts: `{verification['status_counts']}`. Dependency skips are not independent algorithm failures and are excluded from all quality/runtime statistics.",'',
           f"V1 regression-equivalence checks passed on {verification['regression_validated']}/144 baseline/full results. "
           f"Current returned sums: `{verification['actual_returned_sums']}`. Every accepted result was validated against the corresponding saved V1 objectives, returned permutation and best-source label; timing was allowed to differ.",'']
    def table(headers,rows):
        lines.append('| '+' | '.join(headers)+' |'); lines.append('| '+' | '.join('---' for _ in headers)+' |')
        lines.extend('| '+' | '.join(str(v) for v in row)+' |' for row in rows); lines.append('')
    def paired(a,b):
        return [(name,m[a]['output'],m[b]['output']) for name,m in by_id.items() if a in m and b in m]
    def pair_counts(pairs):
        delta=[b['returned_U']-a['returned_U'] for _,a,b in pairs]
        return sum(x>0 for x in delta),sum(x==0 for x in delta),sum(x<0 for x in delta),delta
    for core in ('dijkstra','astar'):
        full=core+'_full'; rr=groups[full]
        if rr:
            lines += [f"**{full}**: {wtl(rr,'returned_U')} wins/ties/losses against baseline; returned U sum {sum(r['returned_U'] for r in rr)}. "
                      f"Mean/median returned U {avg([r['returned_U'] for r in rr]):.3f}/{med([r['returned_U'] for r in rr]):.3f}; "
                      f"mean/median total time {avg([r['total_elapsed_ms'] for r in rr]):.3f}/{med([r['total_elapsed_ms'] for r in rr]):.3f} ms.",'']
        for suffix in ('no_anytime','goal_only'):
            large=[w['output'] for w in valid if w['method']==core+'_'+suffix and int(w['instance']['n_jobs'])>=30]
            lines += [f"For n=30-70, **{core}_{suffix}** improves {sum(gain(r)>0 for r in large)}/{len(large)} returned bounds, "
                      f"ties {sum(gain(r)==0 for r in large)}, finds a method candidate on {sum(not r['used_emergency_fallback'] for r in large)}, "
                      f"and has {sum(r['used_emergency_fallback'] for r in large)} explicit no-candidate fallbacks.",'']
        for kind in ('count','time'):
            p=paired(full,'ms_'+kind+'_'+core); better,equal,worse,delta=pair_counts(p)
            lines += [f"Against **ms_{kind}_{core}** (N={len(p)}), full is better/equal/worse on {better}/{equal}/{worse}; "
                      f"the multistart control strictly beats full on {worse} cases. Mean competitor-minus-full U is {avg(delta):.3f}.",'']
    lines += ['The ablations and paired comparisons below answer whether completions account for the returned improvements. '
              'Full-versus-multistart differences compare complete algorithms under the specified controls; they do not isolate magazine information as a single causal factor. '
              'One observed timing budget per instance provides no timing confidence interval or generalization claim.','',
              '## Method matrix and frozen controls','']
    definitions={
        'baseline':'Original greedy KTNS plus its original at-most-three accepted first-improving relocations.',
        'dijkstra_full':'g ranking; generated goals, scheduled anytime and terminal greedy completions.',
        'astar_full':'g+h ranking; generated goals, scheduled anytime and terminal greedy completions.',
        'dijkstra_no_anytime':'Same Dijkstra exploration; goals and terminal completions only.',
        'astar_no_anytime':'Same A* exploration; goals and terminal completions only.',
        'dijkstra_goal_only':'Same Dijkstra exploration; only actual generated complete search goals.',
        'astar_goal_only':'Same A* exploration; only actual generated complete search goals.',
        'ms_count_dijkstra':'Shared magazine-free generator; K from current Dijkstra-full anytime+terminal calls.',
        'ms_count_astar':'Shared magazine-free generator; K from current A*-full anytime+terminal calls.',
        'ms_time_dijkstra':'Shared magazine-free generator; B from current Dijkstra-full incremental search ms.',
        'ms_time_astar':'Shared magazine-free generator; B from current A*-full incremental search ms.'}
    table(['ID','Definition'],[(m,definitions[m]) for m in METHODS])
    lines += ['All methods compute the unchanged baseline independently. Each non-baseline method applies the original relocation helper once to its single best full candidate after generation, '
              'accepting at most three first-improving moves. Strictly lower KTNS cost alone replaces a method candidate; ties preserve first discovery and source. Final ties choose baseline. '
              'Null raw/refined values identify absent method candidates, never worse returned solutions. Baseline is not relocated a second time.','',
              'The existing search engine retains (visited byte mask, full magazine byte mask, order, insertion route cost g, incremental demand). Initial free loading uses at most the frequency and partner seeds per first job. '
              'Legal transitions insert only missing required tools and sample at most three distinct eviction sets: least remaining frequency, largest IDs, and protect-next-job. '
              'Deduplication uses (visited,magazine), lower g then lexical order. Dijkstra ranking is (g,-depth,order,magazine); A* uses (g+h,-depth,g,order,magazine), '
              'where h counts unloaded tools with remaining demand. Depth never outranks a smaller g in Dijkstra. The same rank selects and truncates. '
              'Limits are 3000 non-goal expansions, frontier 256, eviction limit 3. Incumbents never affect exploration. Goals are checked on generation, never enqueued.','',
              'Full rollouts run before pop/expansion 1, every 100th, and the first pop at each depth multiple of 5; coincident triggers run once. '
              'Terminal selection independently takes four smallest-f and four deepest states, then deduplicates their partial orders in selection order without refill. '
              'No-anytime disables just scheduled rollouts; goal-only disables both completion mechanisms. FNV-1a pop digests and all non-completion exploration counters are compared per core, '
              'as are full/no-anytime terminal prefix arrays. Digest encoding uses the specified little-endian integers and ascending-ID byte masks.','',
              'Multistart prefix index q starts at zero; step is the smallest integer >=2 coprime to n; start=(floor(n/2)+step*(q mod n)) mod n. '
              'Round=floor(q/n), target prefix lengths cycle through [1,2,3,5,8,13] capped at n, and final appended rank is floor(round/6) mod 3 (capped at the remaining candidate count minus one). '
              'Other appended prefix jobs have rank zero under (partial KTNS,job ID). Duplicate prefix tuples are skipped, q still advances, and 20000 consecutive duplicates exhaust the generator. '
              'n=1 emits [0] once. The same greedy_complete helper appends the smallest-ID minimum-KTNS job and evaluates the full order once. Prefix construction is charged separately.','',
              'Count controls exclude search goals from K. Time controls use exact current full search_elapsed_ms, excluding baseline and including full-method refinement. '
              'Generation starts after baseline, guarantees a first candidate, checks elapsed time only between candidates, and has a 10000-completion safety cap. '
              'Final relocation occurs after generation and may add overrun. No cancellation, estimated historical budgets, parameter tuning, or parallel methods are used.','',
              'An execution ERROR/TIMEOUT preserves its wrapper and permits independent methods to continue. Its corresponding multistart slots are DEPENDENCY_ERROR with executed=false and null targets. '
              'A successful full output that differs from V1 is a fatal correctness failure and stops the campaign. Successful K=0 references run count controls at K=0.','',
              '## Quality against baseline','',
              'W/T/L compares objective to baseline; missing raw candidates are excluded from raw W/T/L and counted explicitly. Percent gains exclude zero baseline. Gains are baseline minus returned U.','']
    quality=[]
    for m,rr in groups.items():
        gains=[gain(r) for r in rr]; percentages=[100*gain(r)/r['baseline_U'] for r in rr if r['baseline_U']>0]
        quality.append((m,len(rr),sum(r['returned_U'] for r in rr),f'{avg(gains):.3f}/{med(gains):.3f}',f'{avg(percentages):.3f}',
                        sum(r['baseline_U']==0 for r in rr),wtl(rr,'method_raw_U'),sum(r['method_raw_U'] is None for r in rr),
                        wtl(rr,'method_refined_U'),wtl(rr,'returned_U'),f'{sum(g>0 for g in gains)}/{len(rr)}',max(gains,default='N/A')))
    table(['Method','Valid N','Sum returned U','Mean/median gain','Mean % gain','Excluded base=0','Raw W/T/L','Missing raw','Refined W/T/L','Returned W/T/L','Improve fraction','Largest gain'],quality)
    table(['Method','Raw U mean/median/min/max','Refined U mean/median/min/max','Returned U mean/median/min/max'],
          [(m,distribution([r['method_raw_U'] for r in rr if r['method_raw_U'] is not None]),distribution([r['method_refined_U'] for r in rr if r['method_refined_U'] is not None]),distribution([r['returned_U'] for r in rr])) for m,rr in groups.items()])
    lines += ['## Primary paired comparisons','',
              'Positive competitor-minus-full U favors full. Only jointly valid pairs enter. Every tie, including one-insertion differences on other pairs, remains visible.','']
    pairs=[]
    for core in ('dijkstra','astar'):
        for other in (core+'_no_anytime',core+'_goal_only','ms_count_'+core,'ms_time_'+core): pairs.append((core+'_full',other))
    pairs.append(('dijkstra_full','astar_full'))
    pair_rows=[]
    for a,b in pairs:
        p=paired(a,b); better,equal,worse,delta=pair_counts(p)
        examples=[]
        for sign,label in ((1,'full better'),(-1,'competitor better')):
            match=next(((name,x,y) for name,x,y in p if (y['returned_U']-x['returned_U'])*sign>0),None)
            examples.append(f"{label}: {match[0]} ({match[1]['returned_U']} vs {match[2]['returned_U']})" if match else label+': none')
        pair_rows.append((a,b,len(p),f'{better}/{equal}/{worse}',f'{avg(delta):.3f}/{med(delta):.3f}',worse,'; '.join(examples)))
    table(['Full/reference','Competitor','N','Full better/equal/worse','Mean/median delta U','Competitor strict wins','Examples'],pair_rows)
    lines += ['### Every valid paired objective difference','']
    table(['Instance','Reference','Competitor','Reference U','Competitor U','Competitor-reference'],
          [(name,a,b,x['returned_U'],y['returned_U'],y['returned_U']-x['returned_U']) for a,b in pairs for name,x,y in paired(a,b)])
    lines += ['## Time and computation','',
              'All times in milliseconds; each distribution is mean / median / minimum / maximum. These are single-run observations. '
              'Actual search time includes final refinement; generation time stops before it. Verification KTNS calls occur outside measured time.','']
    timekeys=('baseline_elapsed_ms','search_elapsed_ms','total_elapsed_ms','candidate_generation_elapsed_ms','completion_elapsed_ms','time_budget_overrun_ms')
    table(['Method','Baseline ms','Incremental ms','Total ms','Generation ms','Completion ms','Overrun ms'],
          [(m,*(distribution([r[k] for r in rr]) for k in timekeys)) for m,rr in groups.items()])
    table(['Method','Completed prefixes mean/median/min/max','Target K mean/median/min/max','Target ms mean/median/min/max','Generation minus target ms','Exhaustions','Safety cap hits'],
          [(m,distribution([r['multistart_completions'] for r in rr]),distribution([r['target_completions'] for r in rr if r['target_completions'] is not None]),
            distribution([r['target_search_ms'] for r in rr if r['target_search_ms'] is not None]),
            distribution([r['candidate_generation_elapsed_ms']-r['target_search_ms'] for r in rr if r['target_search_ms'] is not None]),
            sum(r['prefix_generator_exhausted'] for r in rr),sum(r['safety_cap_hit'] for r in rr)) for m,rr in groups.items() if m.startswith('ms_')])
    categories=('baseline','prefix','completion','goal','refinement','verification')
    table(['Method',*(k+' KTNS calls (sum)' for k in categories),'Total calls (sum)'],
          [(m,*(sum(r[k+'_ktns_calls'] for r in rr) for k in categories),sum(r['total_ktns_calls'] for r in rr)) for m,rr in groups.items()])
    table(['Method','Expansions sum/range','Goals sum','Anytime sum','Terminal sum','Discarded sum','Deduplicated sum','Maximum frontier','Prefix examined/duplicates/emitted'],
          [(m,f"{sum(r['expansions'] for r in rr)} / {min((r['expansions'] for r in rr),default=0)}-{max((r['expansions'] for r in rr),default=0)}",
            sum(r['goal_states_found'] for r in rr),sum(r['anytime_greedy_completions'] for r in rr),sum(r['terminal_greedy_completions'] for r in rr),
            sum(r['discarded_frontier_states'] for r in rr),sum(r['deduplicated_states'] for r in rr),max((r['maximum_frontier_size'] for r in rr),default=0),
            '/'.join(str(sum(r[k] for r in rr)) for k in ('prefix_candidates_examined','prefix_duplicates_skipped','unique_prefixes_emitted'))) for m,rr in groups.items()])
    lines += ['### Matched quality versus actual observed time','']
    table(['Instance','Full','Full U / incremental ms','Control','Control U / incremental ms','Target K or ms','Overrun ms'],
          [(name,core+'_full',f"{a['returned_U']} / {a['search_elapsed_ms']:.3f}",'ms_'+kind+'_'+core,
            f"{b['returned_U']} / {b['search_elapsed_ms']:.3f}",b['target_completions'] if kind=='count' else f"{b['target_search_ms']:.17g}",f"{b['time_budget_overrun_ms']:.3f}")
           for core in ('dijkstra','astar') for kind in ('count','time') for name,a,b in paired(core+'_full','ms_'+kind+'_'+core)])
    lines += ['## Improvement attribution','',
              'Best-source labels refer to the first discovery of the best raw cost, before relocation and baseline fallback. '
              'Raw improvement sources and final relocation changes are reported separately; a missing method candidate is not a raw loss.','']
    table(['Method','Raw-best source counts','Raw wins by source','Anytime strict incumbent updates','Multistart strict incumbent updates','Raw to refined improvements','Refined to returned improvements (baseline selected)'],
          [(m,dict(Counter(r['method_best_source'] for r in rr)),dict(Counter(r['method_best_source'] for r in rr if r['method_raw_U'] is not None and r['method_raw_U']<r['baseline_U'])),
            sum(r['anytime_greedy_improvements'] for r in rr),sum(r['multistart_improvements'] for r in rr),sum(r['method_raw_U'] is not None and r['method_refined_U']<r['method_raw_U'] for r in rr),
            sum(r['method_refined_U'] is not None and r['returned_U']<r['method_refined_U'] for r in rr)) for m,rr in groups.items()])
    for core in ('dijkstra','astar'):
        rr=groups[core+'_full']; rawwins=[r for r in rr if r['method_raw_U']<r['baseline_U']]
        rolloutwins=sum(r['method_best_source'] in ('anytime','terminal') for r in rawwins)
        p=paired(core+'_full',core+'_goal_only')
        necessary=sum(a['returned_U']<a['baseline_U'] and b['returned_U']>=a['baseline_U'] for _,a,b in p)
        fullwins=sum(a['returned_U']<a['baseline_U'] for _,a,b in p)
        lines += [f"{core}: {rolloutwins}/{len(rawwins)} strict raw wins were first discovered by greedy rollouts. "
                  f"Of {fullwins} paired full returned improvements, {necessary} disappear in goal-only (a descriptive ablation measure of dependence on completions, including downstream refinement).",'']
        large=[w['output'] for w in valid if w['method']==core+'_goal_only' and int(w['instance']['n_jobs'])>=30]
        lines += [f"For {core} goal-only on n>=30, {sum(r['goal_states_found']>0 for r in large)}/{len(large)} runs found any actual complete search goal; "
                  f"{sum(r['used_emergency_fallback'] for r in large)} returned baseline because no candidate existed. These nulls are not counted as worse returned solutions.",'']
    lines += ['## Family and job-size breakdown','',
              'All defined buckets are retained, including ties. Very small buckets, especially n=8/9/25, cannot support reliable generalization.','']
    breakdown=[]
    for dimension in ('family','n_jobs'):
        labels=sorted({w['instance'][dimension] for w in wrappers},key=lambda x:int(x) if dimension=='n_jobs' else x)
        for label in labels:
            for method in METHODS:
                rr=[w['output'] for w in valid if w['method']==method and w['instance'][dimension]==label]
                breakdown.append((dimension+'='+label,method,len(rr),wtl(rr,'returned_U'),f'{avg([gain(r) for r in rr]):.3f}',sum(r['used_emergency_fallback'] for r in rr)))
    table(['Group','Method','Valid N','Returned W/T/L','Mean gain','No method candidate'],breakdown)
    lines += ['## All planned slots','',
              'Rows with invalid or skipped outputs use N/A for quality and method time. External wall time is preserved in the JSON/CSV.','']
    # Explicitly show unattempted slots only if a correctness failure forced an early stop.
    index={(w['instance']['instance_id'],w['method']):w for w in wrappers}
    instances=[]; seen=set()
    for w in wrappers:
        r=w['instance']
        if r['instance_id'] not in seen: instances.append(r);seen.add(r['instance_id'])
    import csv
    with (out/'selection.csv').open(encoding='utf-8',newline='') as f: instances=list(csv.DictReader(f))
    rows=[]
    for instance in instances:
        for method in METHODS:
            w=index.get((instance['instance_id'],method))
            if not w:
                rows.append((instance['instance_id'],f"{instance['n_jobs']}/{instance['n_tools']}/{instance['capacity']}",method,'NOT_ATTEMPTED','false',*(['N/A']*12)))
                continue
            r=w['output'] if w['status']=='VALID' else None
            def get(key): return r[key] if r else 'N/A'
            def ms(key): return f'{r[key]:.3f}' if r else 'N/A'
            raw=f"runs/{instance['instance_id']}__{method}.json"
            target=w['target_completions'] if w['target_completions'] is not None else w['target_search_ms']
            rows.append((instance['instance_id'],f"{instance['n_jobs']}/{instance['n_tools']}/{instance['capacity']}",method,w['status'],str(w['executed']).lower(),
                         '/'.join(str(get(k)) for k in ('baseline_U','method_raw_U','method_refined_U','returned_U')),
                         gain(r) if r else 'N/A',ms('total_elapsed_ms'),ms('search_elapsed_ms'),get('expansions'),get('goal_states_found'),
                         '/'.join(str(get(k)) for k in ('anytime_greedy_completions','terminal_greedy_completions','multistart_completions')),get('method_best_source'),
                         target if target is not None else 'N/A',ms('candidate_generation_elapsed_ms'),ms('time_budget_overrun_ms'),f'[JSON]({raw})'))
    table(['Instance','n/m/c','Method','Status','Executed','Base/raw/refined/returned U','Gain','Total ms','Incremental observed ms','Expansions','Goals','Anytime/terminal/MS','Source','Target K or ms','Generation ms','Overrun ms','Raw JSON'],rows)
    lines += ['## Named case studies','']
    candidates={'Graph beats time-matched multistart':[],'Graph loses to time-matched multistart':[],'Completion ablation changes returned result':[]}
    for core in ('dijkstra','astar'):
        for name,a,b in paired(core+'_full','ms_time_'+core):
            if a['returned_U']<b['returned_U']: candidates['Graph beats time-matched multistart'].append((name,core+'_full','ms_time_'+core))
            if a['returned_U']>b['returned_U']: candidates['Graph loses to time-matched multistart'].append((name,core+'_full','ms_time_'+core))
        for suffix in ('no_anytime','goal_only'):
            for name,a,b in paired(core+'_full',core+'_'+suffix):
                if a['returned_U']!=b['returned_U']: candidates['Completion ablation changes returned result'].append((name,core+'_full',core+'_'+suffix))
    for title,choices in candidates.items():
        lines += ['### '+title,'']; selected=[];seen=set()
        for choice in choices:
            if choice[0] not in seen: selected.append(choice);seen.add(choice[0])
            if len(selected)==2: break
        if not selected: lines += ['No cases qualify.','']
        for name,a,b in selected:
            lines += ['**'+name+'**','']
            for method in (a,b):
                r=by_id[name][method]['output']
                lines += [f"{method}: baseline/raw/refined/returned U = {r['baseline_U']}/{r['method_raw_U']}/{r['method_refined_U']}/{r['returned_U']}; source {r['method_best_source']}; "
                          f"incremental {r['search_elapsed_ms']:.3f} ms, target {r['target_search_ms']} ms.",'',
                          f"Raw method order (KTNS {r['method_raw_U']}): `{r['method_raw_permutation']}`.",'',
                          f"Refined method order (KTNS {r['method_refined_U']}): `{r['method_best_permutation']}`.",'',
                          f"Returned order (KTNS {r['returned_U']}): `{r['returned_permutation']}`.",'']
    lines += ['## Failures and exclusions','']
    failures=[w for w in wrappers if w['status']!='VALID']
    if not failures: lines += ['No execution errors, timeouts, dependency skips, or correctness failures.','']
    else:
        table(['Instance','Method','Status','Executed','Dependency','Reason'],[(w['instance']['instance_id'],w['method'],w['status'],w['executed'],w['dependency_method'],w['reason']) for w in failures])
    lines += ['## Conclusion and interpretation limits','']
    for core in ('dijkstra','astar'):
        p=paired(core+'_full','ms_time_'+core); better,equal,worse,_=pair_counts(p)
        pc=paired(core+'_full','ms_count_'+core); cb,ce,cw,_=pair_counts(pc)
        lines += [f"{core} full versus time control: {better} graph wins, {equal} ties, {worse} multistart wins. "
                  f"Versus count control: {cb} graph wins, {ce} ties, {cw} multistart wins. "
                  'These counts, together with per-instance actual times, describe how often the simpler generator recovers or improves the incumbent.','']
        if p:
            sum_full=sum(a['returned_U'] for _,a,b in p);sum_ms=sum(b['returned_U'] for _,a,b in p)
            lines += [f"On the jointly valid time-control pairs, {core} full totals U={sum_full}, versus multistart U={sum_ms}. "
                      +('No strictly better full result was observed against this time-matched multistart; an added quality benefit from expensive graph exploration is not established under this control.' if better==0 else
                        f'The full graph algorithm adds returned quality on {better} cases against this particular time control, while the simpler control matches or improves it on {equal+worse}. This is algorithm-level evidence, not an isolated effect of magazine-state information.'),'']
            if equal+worse>=better:
                lines += ['These observations do not demonstrate that expensive graph exploration is a generally preferable initializer to the simpler control; retain the paired quality/time tradeoffs rather than claiming it is essential.','']
            else:
                lines += ['The observed full-method quality advantage warrants a separately frozen follow-up if its added construction work is acceptable; exact-solver benefits remain untested.','']
    p=paired('dijkstra_full','astar_full'); better,equal,worse,delta=pair_counts(p)
    lines += [f"Dijkstra full versus A* full: {better}/{equal}/{worse} better/equal/worse, mean A*-minus-Dijkstra U {avg(delta):.3f}. "
              'Small differences and ties must be weighed against construction cost. The ablation results above identify when generated search goals alone retain improvements. '
              'No conclusion that magazine exploration is essential follows merely from a full-method win: the controls differ in prefix policy as well as representation, '
              'and a different pre-frozen multistart strategy could change the result.','',
              'This frozen training-sample experiment is exploratory. Initializers return feasible heuristic upper bounds, not optimality proofs or approximation ratios. '
              'Frontier expansions are not PI-B&B nodes. No result establishes generalization or reductions in exact-solver tree size or runtime. '
              'No exact solver benchmark, TSB/MLSB campaign, HGS, model, downloads, or optimization package was used.','',
              '## Reproduction, verification and provenance','',
              f"Executable `{manifest['identity']['executable']}`; SHA-256 `{manifest['identity']['executable_sha256']}`.",'',
              f"Compiler: `{manifest['identity']['compiler'].splitlines()[0]}`. OS: `{manifest['identity']['os']}`. CPU: `{manifest['identity']['cpu']}`. Python: `{manifest['identity']['python']}`.",'',
              f"CSV bytes SHA-256 `{manifest['identity']['selection_bytes_sha256']}`. Original V1 manifest and complete V1 file hashes are preserved in manifest.json. "
              'The original identity computation and byte copy are independently verified; all input catalog metadata, train splits, and normalized hashes are checked. '
              'All edited C++/Python/CMake/test sources and the exact method order/settings are hashed. V1 files, source files, and executable remained unchanged during measurement.','',
              'Preparation checks and full captured logs:','']
    for step in manifest['preparation']:
        lines += [f"- Exit {step['exit_code']}: `{' '.join(step['command'])}`"]
        if 'unittest' in step['command']:
            lines += ['', '```text',(step['stdout']+step['stderr']).strip(),'```','']
        if step['command'][0]=='ctest': lines += ['', '```text',step['stdout'].strip(),'```','']
    lines += ['', 'Launch/resume from repository root with Python 3.11+, CMake and the C++17 compiler on PATH (Windows setup is in README):','',
              '```sh','python3 scripts/run_initializer_experiment_A.py','```','',
              '```powershell','python scripts/run_initializer_experiment_A.py','```','',
              'The same command verifies provenance and saved decoded output, preserves all attempts including failed/dependency slots, runs only missing slots, and rebuilds CSV/report exclusively from wrappers. '
              'A changed manifest or a completed full-method V1 mismatch stops execution. Budgets always come from current validated full outputs; no historical budget substitution. '
              'Fresh processes execute one at a time, in the frozen method order. All have the same external 120-second watchdog.','',
              'Saved under `results/initializer_experiment_A/`: `selection.csv`, `manifest.json`, `runs.csv`, `REPORT.md`, `verification.json`, and '
              '`runs/<instance_id>__<method>.json`. Implementation: `src/magazine_search.cpp`, `src/multistart.cpp`, scoped telemetry in `src/ktns.cpp`, '
              '`src/initializer_main.cpp`, runner `scripts/run_initializer_experiment_A.py`, and this report generator `scripts/initializer_experiment_A_report.py`.']
    from run_initializer_experiment_A import atomic
    atomic(out/'REPORT.md',('\n'.join(lines)+'\n').encode())
