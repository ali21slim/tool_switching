"""Sequential online Depth-1 pilot and timeout calibration; archives are read-only."""
from __future__ import annotations
import argparse
import collections
import csv
import json
import subprocess
import time
from pathlib import Path
import run_pi_depth1_dataset_a1_v1 as a1
import run_pi_depth1_dataset_a2_v1 as a2

ROOT = a1.ROOT
OUT = ROOT / 'results/pi_depth1_dataset_v1/online'
BUILD = ROOT / 'build/online_release'
BINARY = BUILD / 'ssp_pi_depth1_online.exe'
PAPER = BUILD / 'ssp_paper.exe'
TEST = BUILD / 'ssp_pi_depth1_online_tests.exe'


def build(directory=BUILD):
    a1.tools_env()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for command in (["cmake", "-S", str(ROOT), "-B", str(directory), "-G", "MinGW Makefiles", "-DCMAKE_BUILD_TYPE=Release"],
                    ["cmake", "--build", str(directory), "--target", "ssp_pi_depth1_online", "ssp_pi_depth1_online_tests", "ssp_paper", "-j", "2"]):
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)


def parent(meta):
    n, m, c, matrix = a1.requirements(ROOT / meta['normalized_path'])
    return dict(parent_id=meta['instance_id'], family=meta['family'], path=meta['normalized_path'],
                parent_sha=a1.sha(ROOT / meta['normalized_path']), n=n, m=m, c=c, requirements=matrix,
                original_job_ids=list(range(n)), original_tool_ids=list(range(m)))


def state_key(p, row):
    # Full instance plus exact incumbent solution, not only its objective.
    return a1.digest(dict(instance=dict(n=p['n'], m=p['m'], c=p['c'], requirements=p['requirements']),
                          prefix=row['prefix'], U=row['U'], incumbent_solution=row['incumbent_solution'],
                          policy='published_pi', insertion_order='ascending_position', node_convention='root_included'))


def trace_rows(path):
    """A killed process can leave a final incomplete write; keep all complete rows."""
    rows = []
    if not path.exists():
        return rows
    data = path.read_text(encoding='utf-8').splitlines()
    for i, line in enumerate(data):
        try:
            rows.append(json.loads(line))
        except ValueError:
            if i != len(data)-1:
                raise
    return rows


def collect(out, parents):
    completed, censored, seen = [], [], set()
    for p in parents:
        trace = out / 'raw' / p['parent_id'] / 'online' / 'decisions.jsonl'
        rows = trace_rows(trace)
        for row in rows:
            key = state_key(p, row)
            row.update(state_sha256=key, parent_id=p['parent_id'], parent_sha=p['parent_sha'],
                       family=p['family'], original_n=p['n'], m=p['m'], c=p['c'],
                       requirements=p['requirements'], trajectory_id=p['parent_id']+'__online_v1',
                       feature_names=a1.read(out/'feature_names.json'), raw_trace=a1.rel(trace))
            if row['fallback']:
                a1.need('Q1' not in row, 'Censored vector must not be a training label')
                censored.append(row)
                continue
            a1.need([q['job'] for q in row['Q1']] == row['remaining'], 'Incomplete candidate vector')
            if key not in seen:
                completed.append(row)
                seen.add(key)
    a1.jsonl(out/'completed_labels.jsonl', completed)
    a1.jsonl(out/'censored.jsonl', censored)
    return completed, censored


def report(out, parents, manifest):
    complete, censored = collect(out, parents)
    text = ['# Online Depth-1 correctness pilot', '',
            'Incumbents evolve from the ordinary PI identity-order feasible solution. No optimum or certificate is supplied.',
            'Selection uses catalog size/ID and complete ordinary PI baseline metadata only; no teacher outcomes. Root-pruned candidates are skipped.',
            'Each parent has at most 900 seconds across its ordinary PI and online runs. Raw completed decisions survive interruption; interrupted runs are never restarted.', '',
            '| Parent | PI status / objective | Online status / objective | PI actual nodes | Online actual nodes | Labels / censored | Fallbacks |',
            '|---|---|---|---:|---:|---:|---:|']
    issues, details = [], []
    for p in parents:
        base = a1.read(out/'raw'/p['parent_id']/'baseline'/'result.json')
        result = a1.read(out/'raw'/p['parent_id']/'online'/'result.json')
        b = base['output']; o = result['output']
        if 'partial_diagnostics' in o:
            o = dict(o['partial_diagnostics'], status=o['status'], complete=False)
        labels = [r for r in complete if r['parent_id']==p['parent_id']]
        cuts = [r for r in censored if r['parent_id']==p['parent_id']]
        text.append(f"| {p['parent_id']} | {b.get('status')} / {b.get('objective', '?')} | {o.get('status')} / {o.get('objective', '?')} | {b.get('tree_nodes', '?')} | {o.get('actual_dfs_nodes', '?')} | {len(labels)} / {len(cuts)} | {o.get('fallback_count', len(cuts))} |")
        if o.get('complete') and b.get('status')=='COMPLETE' and o['objective']!=b['objective']:
            issues.append(p['parent_id']+': objective mismatch')
        by_size = dict(sorted(collections.Counter(r['remaining_n'] for r in labels).items()))
        disagreements = sum(r['PI_job']!=r['selected_job'] for r in labels)
        elapsed = base['external_wall_seconds']+result['external_wall_seconds']
        details.extend(['', f"**{p['parent_id']}**: complete labels by remaining jobs: `{by_size}`; PI/Depth-1 disagreements: {disagreements}.",
                     f"Incumbent changes: {o.get('incumbent_changes', '?')}; initial/final incumbent: {o.get('initial_incumbent', '?')}/{o.get('objective', '?')}. Actual visited-leaf improvements: `{o.get('improvements', [])}`.",
                     f"Combined external runtime: {elapsed:.3f} s; probe overhead: {o.get('probe_seconds', '?')} s; hypothetical logical probe nodes: {o.get('probe_nodes', '?')}. These probe nodes are separate from actual DFS nodes."])
    text.extend(details)
    text.extend(['', f'Native correctness checks: `{manifest["correctness"]}`.',
                 f'Correctness issues: {issues or "none detected"}.',
                 'Whole-vector timeouts produce no training label and select ordinary PI. Descendants carry the mixed-trajectory flag. No fixed-U tree-size guarantee is asserted.',
                 'Deduplication includes full requirements, capacity, ordered prefix, incumbent objective and solution, and solver conventions.',
                 'Resuming reuses immutable raw results and reconstructs deduplicated labels. It does not rerun interrupted or completed trajectories.',
                 'No large generation campaign or model training was run.'])
    a1.atomic(out/'REPORT.md', ('\n'.join(text)+'\n').encode())
    manifest.update(completed_labels=len(complete), censored=len(censored), correctness_issues=issues,
                    finished_utc=a1.now())
    a1.save(out/'manifest.json', manifest)
    a1.need(not issues, 'Pilot objective mismatch')


def pilot(out=OUT, small_cap=30., large_cap=180., instance_seconds=900.):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with a2.writer(out):
        build()
        checks = subprocess.run([str(TEST)], cwd=ROOT, capture_output=True, text=True, timeout=60)
        a1.atomic(out/'correctness_stdout.txt', checks.stdout.encode())
        a1.atomic(out/'correctness_stderr.txt', checks.stderr.encode())
        a1.need(checks.returncode==0, 'Native correctness checks failed: '+checks.stderr)
        # Read existing feature names directly from the established feature header.
        header=(ROOT/'src/paper_ssp/mlp.hpp').read_text()
        import re
        names=re.findall(r'"([^"]+)"', header.split('names={',1)[1].split('};',1)[0])
        a1.save(out/'feature_names.json', names)
        settings = dict(small_cap=small_cap, large_cap=large_cap, instance_seconds=instance_seconds,
                        caps={str(r):cap for r,cap in a2.CAPS.items()}, memo_limit=1000000, incumbent_mode='evolving')
        sources = ['src/paper_ssp/online_depth1.hpp','src/paper_ssp/online_depth1_main.cpp',
                   'src/paper_ssp/core.hpp','src/paper_ssp/depth1.hpp','src/paper_ssp/mlp.hpp',
                   'scripts/run_pi_depth1_online_data_v1.py','tests/test_pi_depth1_online.cpp']
        fingerprint = dict(settings=settings, sources={s:a1.sha(ROOT/s) for s in sources})
        if (out/'manifest.json').exists():
            manifest=a1.read(out/'manifest.json')
            a1.need(manifest['fingerprint']==fingerprint, 'Resume configuration/source mismatch')
        else:
            manifest=dict(schema_version=1, source='online_depth1_trajectory', fingerprint=fingerprint,
                          created_utc=a1.now(), correctness=json.loads(checks.stdout),
                          selection='per family: ascending n, m, capacity, original ID; first non-root-pruned complete ordinary PI within 60 seconds; at most 5 candidates')
            a1.save(out/'manifest.json', manifest)
        parents = a1.lines(out/'parents.jsonl')
        catalog=list(csv.DictReader((ROOT/'data/catalog.csv').open(newline='', encoding='utf-8')))
        for family in ('Yanasse','Crama','Catanzaro'):
            if any(p['family']==family for p in parents):
                continue
            candidates=sorted((m for m in catalog if m['family']==family), key=lambda m:(int(m['n_jobs']), int(m['n_tools']), int(m['capacity']), m['instance_id']))[:5]
            selected=None
            for meta in candidates:
                p=parent(meta)
                print('Ordinary PI selection:',p['parent_id'],flush=True)
                raw=a2.invoke(out/'raw'/p['parent_id']/'baseline', [PAPER], min(60., instance_seconds),
                              dict(instance=str(ROOT/p['path']), mode='paper_pi', seconds=min(59., instance_seconds-1), memo_limit=1000000))
                b=raw['output']
                if b.get('status')=='COMPLETE' and b.get('tree_nodes',0)>0:
                    selected=p
                    break
            a1.need(selected is not None, 'No complete nontrivial baseline in the five smallest '+family+' candidates; clarification needed')
            parents.append(selected)
            a1.jsonl(out/'parents.jsonl', parents)
        for p in parents:
            directory=out/'raw'/p['parent_id']/'online'
            baseline=a1.read(out/'raw'/p['parent_id']/'baseline'/'result.json')
            seconds=max(.01,instance_seconds-baseline['external_wall_seconds'])
            directory.mkdir(parents=True,exist_ok=True)
            request=dict(instance=str(ROOT/p['path']),trace=str(directory/'decisions.jsonl'),seconds=max(0.,seconds-.5),
                         small_cap=small_cap,large_cap=large_cap,memo_limit=1000000)
            print('Online Depth-1 pilot:',p['parent_id'],flush=True)
            a2.invoke(directory,[BINARY],seconds,request)
            collect(out,parents)
        report(out,parents,manifest)
        print('Pilot complete:',out/'REPORT.md',flush=True)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['pilot', 'calibrate', 'generate', 'report', 'status'])
    parser.add_argument('--small-cap',type=float,default=30.)
    parser.add_argument('--large-cap',type=float,default=180.)
    parser.add_argument('--instance-seconds',type=float,default=900.)
    parser.add_argument('--instances',type=int,default=24)
    parser.add_argument('--budget-hours',type=float,default=4.)
    parser.add_argument('--duration-hours',type=float,default=12.)
    parser.add_argument('--campaign',default='generation_12h_v1')
    args=parser.parse_args(argv)
    a1.need(args.small_cap>=0 and args.large_cap>=0 and 1<args.instance_seconds<=900, 'Invalid pilot limits')
    if args.command in ('generate','report','status'):
        from pi_depth1_generation_12h import generate, report_saved, status_saved
        a1.need(args.campaign=='generation_12h_v1','Unknown generation campaign')
        if args.command=='report':
            return report_saved()
        if args.command=='status':
            return status_saved()
        a1.need(args.duration_hours==12,'This campaign has exactly twelve cumulative running hours')
        a1.need(args.small_cap==30 and args.large_cap==180,'Generation uses fixed whole-vector caps')
        return generate(duration_hours=args.duration_hours)
    if args.command=='calibrate':
        a1.need(args.instance_seconds==900, 'Calibration retains the 900-second shared safety ceiling')
        a1.need(args.instances==24 and 0<args.budget_hours<=4, 'Calibration requires 24 parents and at most four hours')
        from pi_depth1_instance_calibration import calibrate
        return calibrate(instances=args.instances,budget_hours=args.budget_hours,
                         small_cap=args.small_cap,large_cap=args.large_cap)
    return pilot(small_cap=args.small_cap,large_cap=args.large_cap,instance_seconds=args.instance_seconds)


if __name__=='__main__':
    main()
