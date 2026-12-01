"""Measured research V2 tables, generated exclusively from saved wrappers."""
from collections import Counter,defaultdict
import hashlib
import json
import math
import re
import statistics as st
import run_initializer_research_v2 as c

def mean(v):return st.mean(v) if v else None
def median(v):return st.median(v) if v else None
def fmt(x):return 'N/A' if x is None else f'{x:.3f}' if isinstance(x,float) else str(x)
def dist(v):return '/'.join(fmt(x) for x in (mean(v),median(v),min(v) if v else None,max(v) if v else None))
def good(w):return w is not None and w['status']=='VALID'
def is_opt(w):return good(w) and w['output']['status']=='OPTIMAL'
def quality(rr):
    gains=[r['baseline_U']-r['returned_U'] for r in rr]
    percentages=[100*(r['baseline_U']-r['returned_U'])/r['baseline_U'] for r in rr if r['baseline_U']>0]
    return [len(rr),sum(r['returned_U'] for r in rr) if rr else None,mean([r['returned_U'] for r in rr]),median([r['returned_U'] for r in rr]),
            f'{sum(x>0 for x in gains)}/{sum(x==0 for x in gains)}/{sum(x<0 for x in gains)}',sum(r['method_raw_U'] is None for r in rr),
            sum(r['method_raw_U']-r['method_refined_U'] for r in rr if r['method_raw_U'] is not None),mean(percentages),sum(r['baseline_U']==0 for r in rr),max(gains) if gains else None,
            dict(Counter(r['method_best_source'] for r in rr))]

def write_report(out,sets,manifest,verification,blocker=None):
    lock=c.read(out/'winner_lock.json') if (out/'winner_lock.json').exists() else None
    mapping=lock['mapping'] if lock else {}
    screen={method:[c.wrapper('screen',r,method) for r in sets['screen']] for method in c.METHODS}
    confirm={role:[c.wrapper('confirm',r,role) for r in sets['confirm']] for role in c.ROLES}
    bb={(role,p):[c.wrapper('bb',r,role,p) for r in sets['bb']] for role in c.ROLES for p in c.POLICIES}
    sr={m:[w['output'] for w in ww if good(w)] for m,ww in screen.items()}
    cr={role:[w['output'] for w in ww if good(w)] for role,ww in confirm.items()}
    complete=all(counts['NOT_RUN']==0 for counts in verification['counts'].values()) and lock is not None and not blocker
    lines=['# SSP initializer research V2'+(' (partial)' if not complete else ''),'',f"Generated UTC: {c.now()}. Manifest `{manifest['signature']}`.",'']
    def table(headers,rows):
        lines.append('| '+' | '.join(headers)+' |');lines.append('| '+' | '.join('---' for _ in headers)+' |')
        lines.extend('| '+' | '.join(fmt(v).replace('|','/') for v in row)+' |' for row in rows);lines.append('')
    def heading(n,title):lines.extend([f'## {n}. {title}',''])
    def pair(a,b):
        rows=[(x['output'],y['output']) for x,y in zip(a,b) if good(x) and good(y)]
        d=[x['returned_U']-y['returned_U'] for x,y in rows];t=[x['search_elapsed_ms']-y['search_elapsed_ms'] for x,y in rows]
        ratios=[x['search_elapsed_ms']/y['search_elapsed_ms'] for x,y in rows if y['search_elapsed_ms']>0]
        return [len(rows),f'{sum(x<0 for x in d)}/{sum(x==0 for x in d)}/{sum(x>0 for x in d)}',mean(d),median(d),
                sum(x['returned_U'] for x,y in rows) if rows else None,sum(y['returned_U'] for x,y in rows) if rows else None,mean(t),median(t),median(ratios)]
    def link(stage,row,role,policy=None):return '[JSON]('+c.path_for(stage,row,role,policy).relative_to(out).as_posix()+')'
    heading(1,'Executive conclusions')
    table(['Stage','Planned','Attempted slots','Launched processes','VALID','TIMEOUT','RUN_ERROR','CORRECTNESS_ERROR','DEPENDENCY_ERROR','NOT_RUN'],
          [(stage,manifest['identity']['planned'][stage],sum(v for k,v in counts.items() if k!='NOT_RUN'),
            sum(bool(w and w['executed']) for r,role,p,_ in c.slots(stage,sets,mapping) for w in [c.wrapper(stage,r,role,p)]),
            *(counts[k] for k in c.STATES)) for stage,counts in verification['counts'].items()])
    if blocker:lines.extend(['**Execution blocker:** '+str(blocker),''])
    if verification['contradictory_optimal_results']:lines.extend(['**CORRECTNESS FAILURE: contradictory OPTIMAL objectives. No confident exact-solver performance conclusion is supported.**',''])
    if lock:lines.extend([f"Train-only locked finalists: `{mapping}`.",''])
    for role in c.ROLES:
        rr=cr[role]
        if rr:lines.extend([f"Validation {role} ({mapping.get(role,role)}): N={len(rr)}, returned U sum={sum(r['returned_U'] for r in rr)}, mean/median total ms={fmt(mean([r['total_elapsed_ms'] for r in rr]))}/{fmt(median([r['total_elapsed_ms'] for r in rr]))}.",''])
    if len(cr['astar_full'])==24:
        for role in ('winner_dijkstra','winner_astar','winner_prefix','ms40'):
            if len(cr[role])!=24:continue
            q=sum(r['returned_U'] for r in cr[role]);reference=sum(r['returned_U'] for r in cr['astar_full'])
            t=mean([r['total_elapsed_ms'] for r in cr[role]]);rt=mean([r['total_elapsed_ms'] for r in cr['astar_full']])
            lines.extend([f"{role} versus full A* on validation: aggregate U {q} vs {reference}, mean total time {t:.3f} vs {rt:.3f} ms. "
                          +('It meets or beats this reference in both observed aggregate quality and mean total cost.' if q<=reference and t<=rt else 'It does not dominate this reference on both of these observed aggregates.'),''])
    lines.extend(['These are single-run descriptive comparisons, not significance tests. A better initializer is useful end-to-end only if its construction work is repaid by solver work; the completed-tree paired tables below test that question without treating partial timeout trees as complete.',''])
    heading(2,'Provenance and controls')
    lines.extend([f"Catalog SHA-256 `{manifest['identity']['catalog_sha256']}`. Selection hashes `{manifest['identity']['selections']}`. "
                  f"Historical checks: {verification['historical_regression_passed']}/144 accepted baseline/full comparisons, with per-instance evidence in verification.json. "
                  'All 48 training IDs and bytes match Experiment A/V1. The 24 validation IDs are the literal systematic selection, not a random sample. The 21 B&B IDs exclude only the specified three 30-job instances. No test split is used for optimization measurements.','',
                  f"Compiler `{manifest['identity']['compiler'].splitlines()[0]}`; OS `{manifest['identity']['os']}`; CPU `{manifest['identity']['cpu']}`; Python `{manifest['identity']['python']}`.",'',
                  f"Frozen grid: `{list(c.METHODS)}`. Settings: `{manifest['identity']['settings']}`.",'',
                  'Every process constructs the original greedy+at-most-three-relocation baseline. A method keeps only a strictly lower raw KTNS candidate, preserving the first source and order on ties; its best candidate receives the original relocation helper once after generation. Final ties return the unchanged baseline. Missing raw candidates remain null, not fabricated baseline discoveries. Validation KTNS calls are outside measured initializer time.','',
                  'Magazine dynamics reuse original frequency/partner seeds and sampled eviction proposals. New modes use a global best-first waiting queue, with immediate per-child dominance, depth waiting quota, and global cap, in that order. Each depth also has a total popped quota. A cutoff pop is not an expansion. The 40 distinct-prefix completion limit covers cutoff, anytime and terminal sources but not directly generated full goals. Historical full Dijkstra/A* retain their original schedules.','',
                  'Prefix-only states identify the entire ordered prefix and contain no magazine. Ranking uses exact partial-order KTNS, deeper ties then lexical order; every generated edge checks monotonicity. Prefix cache hits are reported. Graph FNV encoding matches Experiment A; prefix-only digest omits magazine bytes because no magazine exists.','',
                  'All methods and phases run sequentially. Stopwatch durations are actual steady-clock observations; corrected controls use each current full-method incremental time, not historical timing. The first corrected candidate is guaranteed. Subsequent q iterations and every prefix/greedy KTNS call check the deadline before and after the call. An expired post-call rollout is discarded but charged; final one-time relocation remains outside the generation stopping policy.',''])
    heading(3,'Stage II quality on all 48 training inputs')
    qheaders=['Method','Valid N','Sum U','Mean U','Median U','W/T/L vs baseline','Missing raw','Raw-refined gain','Mean % gain','Base=0 excluded','Max gain','Raw-best sources']
    table(qheaders,[(m,*quality(sr[m])) for m in c.METHODS])
    lines.extend(['W/T/L uses returned upper bounds; fallback ties remain ties. Null raw candidates are counted separately. Percent gain is defined only for positive baseline U.',''])
    breakdown=[]
    for dimension in ('family','n_jobs'):
        for value in sorted({r[dimension] for r in sets['screen']},key=lambda x:int(x) if dimension=='n_jobs' else x):
            for method in c.METHODS:
                rr=[w['output'] for r,w in zip(sets['screen'],screen[method]) if r[dimension]==value and good(w)]
                breakdown.append((dimension+'='+value,method,*quality(rr)[:6]))
    table(['Group','Method','N','Sum U','Mean U','Median U','W/T/L','Missing raw'],breakdown)
    table(['Method','Large N','Sum U','Mean U','Median U','W/T/L','Missing raw'],
          [(m,*quality([w['output'] for r,w in zip(sets['screen'],screen[m]) if 30<=int(r['n_jobs'])<=70 and good(w)])[:6]) for m in c.METHODS])
    heading(4,'Time and computation on all 48')
    time_keys=('baseline_elapsed_ms','search_elapsed_ms','total_elapsed_ms','completion_elapsed_ms')
    table(['Method','Baseline ms','Incremental ms','Total ms','Completion ms'],[(m,*(dist([r[k] for r in sr[m]]) for k in time_keys)) for m in c.METHODS])
    lines.extend(['Distributions are mean/median/minimum/maximum, in milliseconds. Incremental includes graph/prefix/generator work, all method KTNS work, and final refinement; baseline is measured separately. External process wall times are retained in CSV/JSON.',''])
    phases=('baseline_ktns_calls','prefix_generation_ktns_calls','prefix_scoring_ktns_calls','completion_ktns_calls','goal_ktns_calls','refinement_ktns_calls','verification_ktns_calls')
    table(['Method',*phases],[(m,*(sum(r[k] for r in sr[m]) for k in phases)) for m in c.METHODS])
    counts=('pops','expansions','cutoff_pops','goal_states_found','anytime_greedy_completions','cutoff_greedy_completions','terminal_greedy_completions','multistart_completions','discard_width','discard_pop_quota','discard_global_frontier','dominated','reject_pop_quota','prefix_cache_hits')
    table(['Method',*counts],[(m,*(sum((r[k] or r['popped_states']) if k=='pops' else r[k] for r in sr[m]) for k in counts)) for m in c.METHODS])
    table(['Method','Per-depth popped sums','Per-depth max waiting','Maximum frontier','Max popped depth range'],
          [(m,[sum(r['per_depth_pops'][d] for r in sr[m] if d<len(r['per_depth_pops'])) for d in range(71)],
            [max((r['per_depth_waiting_max'][d] for r in sr[m] if d<len(r['per_depth_waiting_max'])),default=0) for d in range(71)],
            max((r['maximum_frontier_size'] for r in sr[m]),default=0),dist([r['maximum_popped_depth'] for r in sr[m]])) for m in c.METHODS if m[0] in 'dap' and m not in ('dijkstra_full','astar_full')])
    plane={m:(sum(r['returned_U'] for r in rr),sum(r['total_elapsed_ms'] for r in rr)) for m,rr in sr.items() if len(rr)==48}
    pareto=[m for m,(u,t) in plane.items() if not any(u2<=u and t2<=t and (u2<u or t2<t) for m2,(u2,t2) in plane.items() if m2!=m)]
    table(['Method','Aggregate U','Total measured initializer ms','Observed nondominated'],[(m,u,t,m in pareto) for m,(u,t) in plane.items()])
    lines.extend([f"Observed Pareto set: `{pareto}`. It is not a statistically robust frontier, and includes diagnostic controls whose reference-dependent budgets are not finalist-eligible.",''])
    heading(5,'Depth-only, width-only, and combined comparisons')
    pairs=[]
    for core,full in [('d','dijkstra_full'),('a','astar_full')]:
        valid=[m for m in c.METHODS if m.startswith(core+'_') and len(sr[m])==48]
        table(['Family','Best three by sum U','Best three by mean incremental ms'],[(core,sorted(valid,key=lambda m:(sum(r['returned_U'] for r in sr[m]),m))[:3],sorted(valid,key=lambda m:(mean([r['search_elapsed_ms'] for r in sr[m]]),m))[:3])])
        for m in [m for m in c.METHODS if m.startswith(core+'_')]:
            for ref in (full,'ms40'):pairs.append((m,ref,*pair(screen[m],screen[ref])))
            if '_combo_' in m:
                k=int(re.search(r'_k(\d+)',m).group(1));w=int(re.search(r'_w(\d+)',m).group(1))
                for ref in (f'{core}_depth_k{k:02}',f'{core}_width_w{w}'):pairs.append((m,ref,*pair(screen[m],screen[ref])))
    ph=['Challenger','Reference','Joint N','Better/tie/worse','Mean delta U','Median delta U','Challenger sum U','Reference sum U','Mean delta incremental ms','Median delta ms','Median time ratio']
    table(ph,pairs)
    lines.extend(['The pop cap includes cutoff leaves; successor-producing expansions are smaller when depth cutoffs occur. Finite W constrains both waiting counts and lifetime pops at every depth, while queue selection is global across depths. These are not conventional layer-by-layer beams, nor guaranteed shortest-path solvers after pruning. Per-method cutoff/discard evidence is in section 4 and complete 2688-slot screen.csv.',''])
    heading(6,'Magazine information ablation')
    rows=[]
    for k in c.KS:
        for w in c.WS:
            p=f'p_ktns_k{k:02}_w{w}'
            for core in ('d','a'):
                ref=f'{core}_combo_k{k:02}_w{w}';rows.append((p,ref,*pair(screen[p],screen[ref])))
    table(ph,rows)
    lines.extend(['All 12 prefix modes are compared against both magazine-aware combined modes at matching k/W (24 pairings). Prefix KTNS scoring overhead is charged separately in section 4. Ranking and state dynamics both change; these comparisons cannot isolate a single causal contribution from magazine information.',''])
    heading(7,'Multistart comparisons and time-match repair')
    comparisons=[('ms40','astar_full'),('ms40','dijkstra_full')]
    if lock:comparisons += [('ms40',mapping[role]) for role in ('winner_dijkstra','winner_astar','winner_prefix')]
    table(ph,[(a,b,*pair(screen[a],screen[b])) for a,b in comparisons])
    for core in ('dijkstra','astar'):
        name='ms_corrected_time_'+core;table(ph,[(name,core+'_full',*pair(screen[name],screen[core+'_full']))])
        rr=sr[name]
        table(['Method','Target ms','Actual incremental ms','Overrun ms','Aborted prefixes','Interrupted rollouts','Inflight deadline exceeded','Exhausted','Completions'],
              [(name,dist([r['target_search_ms'] for r in rr]),dist([r['search_elapsed_ms'] for r in rr]),dist([r['time_budget_overrun_ms'] for r in rr]),sum(r['aborted_prefixes'] for r in rr),sum(r['interrupted_rollouts'] for r in rr),sum(r['budget_exceeded_while_inflight'] for r in rr),sum(r['prefix_generator_exhausted'] for r in rr),dist([r['multistart_completions'] for r in rr]))])
    lines.extend(['Corrected time targets are not exact runtime matches. First-candidate completion and final relocation may overrun, and already-started KTNS calls finish before an expired rollout is discarded. Every such call and elapsed work is charged. Diagnostic controls never enter the finalist set.',''])
    heading(8,'Winner freeze')
    if lock:
        lines.extend([f"Arithmetic speed threshold: {lock['speed_threshold_ms']:.17g} ms (half current full-A* mean incremental). Winner lock SHA-256 `{c.sha(out/'winner_lock.json')}`.",''])
        for group,entry in lock['groups'].items():
            lines.extend([f"**{group}**: `{entry['winner']}`; status `{entry['status']}`. Eligible speed-filtered IDs: `{[m for m,v in entry['candidates'].items() if v['speed_eligible']]}`.",''])
            table(['Method','Sum U','Median incremental ms','Mean incremental ms','Speed eligible'],[(m,*v['rank'][:2],v['mean_incremental'],v['speed_eligible']) for m,v in sorted(entry['candidates'].items(),key=lambda item:item[1]['rank'])])
        lines.extend(['The ascending (sum U, median incremental ms, ID) tuple was evaluated only on the specified speed-eligible set, or on all fully valid candidates when that set was empty. Full objective/time arrays and exact ranks are in winner_lock.json; no validation outcome was consulted.',''])
    else:lines.extend(['No finalists have been frozen. Downstream roles are not substituted.',''])
    heading(9,'Stage IV untouched validation results')
    table(['Role','Actual config',*qheaders[1:]],[(role,mapping.get(role),*quality(cr[role])) for role in c.ROLES])
    table(['Role','Baseline ms','Incremental ms','Total ms'],[(role,*(dist([r[k] for r in cr[role]]) for k in time_keys[:3])) for role in c.ROLES])
    table(ph,[(a,b,*pair(confirm[a],confirm[b])) for a in c.ROLES for b in ('baseline','ms40','astar_full') if a!=b])
    grouped=[]
    for dim in ('family','n_jobs'):
        for value in sorted({r[dim] for r in sets['confirm']},key=lambda x:int(x) if dim=='n_jobs' else x):
            for role in c.ROLES:
                rr=[w['output'] for r,w in zip(sets['confirm'],confirm[role]) if r[dim]==value and good(w)];grouped.append((dim+'='+value,role,*quality(rr)[:6]))
    table(['Group','Role','N','Sum U','Mean U','Median U','W/T/L','Missing raw'],grouped)
    if lock:
        table(['Winner role','Train N','Train mean % baseline gain','Train mean total ms','Validation N','Validation mean % baseline gain','Validation mean total ms'],
              [(role,len(sr[mapping[role]]),quality(sr[mapping[role]])[7],mean([r['total_elapsed_ms'] for r in sr[mapping[role]]]),len(cr[role]),quality(cr[role])[7],mean([r['total_elapsed_ms'] for r in cr[role]])) for role in ('winner_dijkstra','winner_astar','winner_prefix')])
    lines.extend(['Training and validation have different systematic family/size compositions; raw objective or timing changes across samples are not controlled causal effects. Validation is a one-shot descriptive confirmation, without reselection. There is no Mecler validation/B&B evidence.',''])
    heading(10,'Stage V exact B&B results')
    table(['Role','Policy','Valid solver outputs','OPTIMAL /21','TIME_LIMIT','Watchdog','Error/dependency','Root proofs','Init ms','Solver ms','Combined ms','External solver wall ms','Expert probes sum'],
          [(role,p,sum(good(w) for w in ww),sum(is_opt(w) for w in ww),sum(good(w) and w['output']['status']=='TIME_LIMIT' for w in ww),sum(w is not None and w['status']=='TIMEOUT' for w in ww),
            sum(w is not None and w['status'] not in ('VALID','TIMEOUT') for w in ww),sum(is_opt(w) and w['output']['search_nodes']==0 for w in ww),
            dist([w['initializer_total_ms'] for w in ww if good(w)]),dist([w['output']['elapsed_ms'] for w in ww if good(w)]),dist([w['combined_elapsed_ms'] for w in ww if good(w)]),dist([w['wall_elapsed_ms'] for w in ww if good(w)]),sum(w['output']['expert_probe_nodes'] for w in ww if good(w))) for (role,p),ww in bb.items()])
    completed=[];comparison_rows=[]
    comparisons=[((role,p),('baseline',p)) for p in c.POLICIES for role in c.ROLES if role!='baseline']+[((role,'mlsb'),(role,'baseline')) for role in c.ROLES]
    for a,b in comparisons:
        triples=[(r,x,y) for r,x,y in zip(sets['bb'],bb[a],bb[b]) if is_opt(x) and is_opt(y)]
        delta=[x['output']['search_nodes']-y['output']['search_nodes'] for r,x,y in triples]
        ratios=[x['output']['search_nodes']/y['output']['search_nodes'] for r,x,y in triples if y['output']['search_nodes']>0]
        positive=[v for v in ratios if v>0]
        runtimes=[x['output']['elapsed_ms']/y['output']['elapsed_ms'] for r,x,y in triples if x['output']['elapsed_ms']>0 and y['output']['elapsed_ms']>0]
        combined=[x['combined_elapsed_ms']/y['combined_elapsed_ms'] for r,x,y in triples if x['combined_elapsed_ms']>0 and y['combined_elapsed_ms']>0]
        solved_improvements=[r['instance_id'] for r,x,y in zip(sets['bb'],bb[a],bb[b]) if is_opt(x) and not is_opt(y)]
        excluded=[dict(instance_id=r['instance_id'],challenger=x['output']['status'] if good(x) else x['status'] if x else 'NOT_RUN',reference=y['output']['status'] if good(y) else y['status'] if y else 'NOT_RUN') for r,x,y in zip(sets['bb'],bb[a],bb[b]) if not (is_opt(x) and is_opt(y))]
        completed.append(dict(challenger=a,reference=b,paired_optimal_ids=[r['instance_id'] for r,x,y in triples],excluded=excluded,
                              ratio_sample_size=len(ratios),zero_reference_exclusions=len(triples)-len(ratios),zero_challenger_ratios=sum(v==0 for v in ratios),positive_geo_sample=len(positive),solved_status_improvements=solved_improvements))
        comparison_rows.append((str(a),str(b),len(triples),f'{sum(x<0 for x in delta)}/{sum(x==0 for x in delta)}/{sum(x>0 for x in delta)}',len(ratios),median([100*(1-v) for v in ratios]),math.exp(mean([math.log(v) for v in positive])) if positive else None,len(positive),len(triples)-len(ratios),sum(v==0 for v in ratios),median(runtimes),median(combined),solved_improvements))
    table(['Challenger','Reference','Paired OPTIMAL N','Nodes W/T/L','Ratio N','Median node reduction %','Positive-ratio geomean','Geomean N','Ref=0 excluded','Chall=0 ratios','Median solver-time ratio','Median combined-time ratio','Solved-status improvements'],comparison_rows)
    verification['completed_tree_comparisons']=completed
    table(['Comparison','Paired completed IDs','Excluded cases'],[(str(entry['challenger'])+' vs '+str(entry['reference']),entry['paired_optimal_ids'],entry['excluded']) for entry in completed])
    case_rows=[]
    for r in sets['bb']:
        for role in c.ROLES:
            for p in c.POLICIES:
                w=c.wrapper('bb',r,role,p);o=w['output'] if good(w) else None
                case_rows.append((r['instance_id'],role,p,o['status'] if o else w['status'] if w else 'NOT_RUN',o['initial_objective'] if o else None,o['objective'] if o else None,
                                  o['search_nodes'] if o else None,o['expert_probe_nodes'] if o else None,o['elapsed_ms'] if o else None,w['combined_elapsed_ms'] if o else None,
                                  w['incumbent']['sha256'] if o else None,link('bb',r,role,p) if w else 'N/A'))
    table(['Instance','Role','Policy','Status','Initial U','Final U','DFS nodes (partial if limited)','Probes','Solver ms','Combined ms','Initial-order SHA-256','Wrapper'],case_rows)
    lines.extend(['Nodes and solver-time comparisons above require both results OPTIMAL. TIME_LIMIT rows retain feasible U and partial counters only; watchdog stdout is not trusted as a completed result. Root/root 0/0 is a node-count tie with no ratio; zero challenger/reference>0 gives arithmetic ratio zero but is excluded from the positive-only geometric mean. Solver entry includes input-order parsing/validation and initial KTNS, but excludes initializer process work. Combined measured time is initializer total plus solver elapsed; external subprocess wall clocks are also retained.','',
                  f"OPTIMAL objective agreement: `{verification['optimal_objectives']}`. Contradictions: `{verification['contradictory_optimal_results']}`. "
                  'The unchanged branching functions receive incumbent cost, not its permutation; exact permutations/hashes are nevertheless saved so attribution can be checked. No full-tree ratio is inferred from a timeout.',''])
    heading(11,'Named case studies')
    categories={name:None for name in ('Bounded magazine graph beats full A*','Magazine-free beats matching bounded graph','Multistart wins','Improved U changes completed DFS nodes','Initializer cost not repaid')}
    for row in sets['screen']:
        reference=c.wrapper('screen',row,'astar_full')
        for method in c.METHODS:
            w=c.wrapper('screen',row,method)
            if good(w) and good(reference) and method.startswith(('d_','a_')) and w['output']['returned_U']<reference['output']['returned_U'] and categories['Bounded magazine graph beats full A*'] is None:categories['Bounded magazine graph beats full A*']=(row,w,reference)
        for k in c.KS:
            for width in c.WS:
                a=c.wrapper('screen',row,f'p_ktns_k{k:02}_w{width}');b=c.wrapper('screen',row,f'a_combo_k{k:02}_w{width}')
                if good(a) and good(b) and a['output']['returned_U']<b['output']['returned_U'] and categories['Magazine-free beats matching bounded graph'] is None:categories['Magazine-free beats matching bounded graph']=(row,a,b)
        w=c.wrapper('screen',row,'ms40')
        if good(w) and good(reference) and w['output']['returned_U']<reference['output']['returned_U'] and categories['Multistart wins'] is None:categories['Multistart wins']=(row,w,reference)
    for row in sets['bb']:
        for role in c.ROLES[1:]:
            for p in c.POLICIES:
                a=c.wrapper('bb',row,role,p);b=c.wrapper('bb',row,'baseline',p)
                if not (is_opt(a) and is_opt(b)):continue
                if a['output']['initial_objective']<b['output']['initial_objective'] and a['output']['search_nodes']!=b['output']['search_nodes'] and categories['Improved U changes completed DFS nodes'] is None:categories['Improved U changes completed DFS nodes']=(row,a,b)
                if a['combined_elapsed_ms']>b['combined_elapsed_ms'] and categories['Initializer cost not repaid'] is None:categories['Initializer cost not repaid']=(row,a,b)
    for title,entry in categories.items():
        lines.extend(['### '+title,''])
        if entry is None:lines.extend(['No qualifying saved case.','']);continue
        row,a,b=entry;lines.extend(['**'+row['instance_id']+'**',''])
        for w in (a,b):
            o=w['output'];stage=w['stage'];role=w['role']
            if stage=='bb':
                source=c.wrapper('confirm',row,role)['output']['method_best_source']
                lines.extend([f"{role}/{w['policy']}: initial U={o['initial_objective']}, final U={o['objective']}, nodes={o['search_nodes']}, probes={o['expert_probe_nodes']}, solver={o['elapsed_ms']:.3f} ms, initializer={w['initializer_total_ms']:.3f} ms, combined={w['combined_elapsed_ms']:.3f} ms, source={source}, initial-order SHA-256 `{w['incumbent']['sha256']}`. {link(stage,row,role,w['policy'])}",''])
            else:
                digest=hashlib.sha256(json.dumps(o['returned_permutation'],separators=(',',':')).encode()).hexdigest()
                lines.extend([f"{role}: returned U={o['returned_U']}, raw/refined={o['method_raw_U']}/{o['method_refined_U']}, source={o['method_best_source']}, total={o['total_elapsed_ms']:.3f} ms, incremental={o['search_elapsed_ms']:.3f} ms, order SHA-256 (compact JSON) `{digest}`. {link(stage,row,role)}",''])
    heading(12,'Failures, validation and interpretation limits')
    failures=[]
    for stage in ('screen','confirm','bb'):
        for row,role,p,_ in c.slots(stage,sets,mapping):
            w=c.wrapper(stage,row,role,p)
            if w and w['status']!='VALID':failures.append((stage,row['instance_id'],role,p,w['status'],w['executed'],w['reason'],link(stage,row,role,p)))
    if failures:table(['Stage','Instance','Role','Policy','Status','Executed','Reason','Wrapper'],failures)
    else:lines.extend(['No saved non-VALID slots. Unattempted slots, if any, are listed as NOT_RUN in the stage CSVs.',''])
    for step in manifest['preparation']:
        lines.extend([f"Check exit {step['exit_code']}: `{' '.join(step['command'])}`.",''])
        if step['command'][0]=='ctest' or 'unittest' in step['command']:lines.extend(['```text',(step['stdout']+step['stderr']).strip(),'```',''])
    lines.extend(['Single-run clocks vary with the machine. Training-only finalist selection is descriptive tuning, validation is systematic and contains no Mecler, and industrial representativeness is not established. A better initial U need not repay its construction time. Magazine and prefix modes change multiple factors, including priorities/state dynamics. Bounded search and selected seed/eviction sets do not prove initializer optimality or approximation guarantees. Only exact OPTIMAL B&B outcomes establish the per-instance proof reported here. No new pruning, branching policy, duplicate/subset reduction, learned model, or optimization package was introduced.',''])
    heading(13,'Reproduction')
    lines.extend(['```sh','cmake -S . -B build -DCMAKE_BUILD_TYPE=Release','cmake --build build --config Release','ctest --test-dir build -C Release --output-on-failure','python scripts/run_initializer_research_v2.py all','```','',
                  'Python 3.11+, CMake and the C++17 compiler must be available; use the existing README Windows PATH setup. No arguments is also all. Subcommands screen, confirm, bb, report, status preserve the frozen grid. report/status launch no optimization algorithms. Resume revalidates all source/data/binary identities and refuses stale/corrupt results; it skips both successful and failed recorded attempts. winner_lock.json is recomputed from train-only evidence for verification, never retuned on validation.','',
                  '`selection_train.csv`, `selection_validation.csv`, `selection_bb.csv`, `manifest.json`, `winner_lock.json`, `screen.csv` (2688 rows), `confirm.csv` (144), `bb.csv` (252), `verification.json`, per-run JSON under runs/{screen,confirm,bb}/, and plain-text initial orders under incumbents/. All are under results/initializer_research_v2/. Full parsed executable JSON is preserved in every completed wrapper.','',
                  f"Binary identities: `{manifest['identity']['binaries']}`. Source hashes and protected historical hashes are in manifest.json. Winner lock linkage is `{manifest.get('winner_lock_sha256')}`. Source/data/binary checks: `{verification['sources_binaries_history_unchanged']}`."])
    c.save(out/'verification.json',verification)
    target='REPORT.md' if complete else 'PARTIAL_REPORT.md'
    c.atomic(out/target,('\n'.join(lines)+'\n').encode())
