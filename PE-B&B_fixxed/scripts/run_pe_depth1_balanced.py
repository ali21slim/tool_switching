"""PI-style balanced PE Depth-1 training collection (r=10..13)."""
from collections import Counter
import argparse
import json
import math
import os
from pathlib import Path
import sys
import time
import uuid
import subprocess
import psutil

sys.dont_write_bytecode = True
# Import the already tested compiler discovery, native worker and budget helpers.
import run_pe_depth1_expanded as expanded
import pe_depth1_data as data
from pe_depth1_store import Budget, INVOCATIONS, writer, COMPLETE, CENSORED, OPERATIONS
from pe_expanded_campaign import CampaignStore, QUARANTINE, run
from pe_expanded_sources import roster
from pe_balanced_scheduler import BalancedScheduler, BUCKETS, CAPS, WEIGHTS, PARENT_CAP
from pe_balanced_legacy import load
from pe_expanded_report import csv_file

shared, a1 = data.shared, data.a1
ONLINE = data.PE_ROOT / 'online'
SCHEMA = 'pe_depth1_balanced_v1'


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hours', '--max-wall-hours', type=expanded.positive, required=True)
    parser.add_argument('--workers', type=int, default=0, help='Evaluation workers (default up to four); one additional discovery worker')
    parser.add_argument('--output-dir', type=Path, default=ONLINE / 'balanced_v1')
    parser.add_argument('--legacy-dir', type=Path, default=ONLINE / 'expanded_train_v1', help='Read-only previous expanded training archive')
    parser.add_argument('--worker', type=Path)
    parser.add_argument('--cmake-generator')
    parser.add_argument('--cmake-platform')
    parser.add_argument('--reserved-manifest', type=Path, action='append', default=[])
    parser.add_argument('--progress-seconds', type=expanded.positive, default=30.)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--initial-waterline', type=int, default=1000, help='Initial per-depth count; doubles dynamically')
    args = parser.parse_args(argv)
    args.seconds = args.hours * 3600
    if not math.isfinite(args.seconds) or args.initial_waterline < 1:
        parser.error('Invalid duration or initial waterline')
    cpus = getattr(os, 'process_cpu_count', os.cpu_count)() or 1
    memory = shared.memory_limit()
    maximum = max(1, min(max(1, cpus - 1), max(1, memory // (256 * 1024**2) - 1)))
    if not 0 <= args.workers <= maximum:
        parser.error(f'--workers must be 0..{maximum}')
    args.workers = args.workers or min(4, maximum)
    args.memory = memory // (args.workers + 1)
    args.output_dir = args.output_dir.resolve()
    args.legacy_dir = args.legacy_dir.resolve()
    args.worker = args.worker.resolve() if args.worker else None
    args.reserved_manifest = [p.resolve() for p in args.reserved_manifest]
    if (args.output_dir == args.legacy_dir or args.output_dir in args.legacy_dir.parents or
            args.legacy_dir in args.output_dir.parents):
        parser.error('New and legacy archives must be separate directories')
    return args


def enrollment(args, check=lambda: None):
    enrolled = roster('train', args.reserved_manifest, check, balanced=True)
    legacy = load(args.legacy_dir, enrolled['parents'], enrolled['inputs'], check)
    parents = [p for p in enrolled['parents'] if p['n'] >= min(BUCKETS) + 2]
    return enrolled, parents, legacy


def config(args):
    return dict(schema=SCHEMA, split='train', trajectory_source='original_order',
                pipeline_variant='standalone_published_PE', policy=data.POLICY,
                feature_schema_sha256=data.SCHEMA['sha256'], depths=list(BUCKETS),
                reserved_manifests=[str(p) for p in args.reserved_manifest],
                weights={str(k): v for k,v in WEIGHTS.items()}, caps={str(k): v for k,v in CAPS.items()},
                parent_cap_s=PARENT_CAP, min_prefix_jobs=2, initial_waterline=args.initial_waterline,
                discovery='single_depth_cursor_replay', legacy_archive=str(args.legacy_dir.relative_to(data.ROOT))
                if args.legacy_dir.is_relative_to(data.ROOT) else str(args.legacy_dir))


def describe(enrolled, parents, legacy):
    return dict(eligible_originals=len(enrolled['parents']), generation_originals=len(parents),
                by_split=dict(Counter(p['split'] for p in parents)),
                by_n=dict(sorted(Counter(p['n'] for p in parents).items())),
                eligible_by_r={r: sum(p['n'] >= r+2 for p in parents) for r in BUCKETS},
                legacy_labels=len(legacy['keys']), legacy_excluded=legacy['excluded'],
                legacy_target_counts=dict(legacy['target_counts']))


def summary(out, enrolled, parents, legacy, store, scheduler, status, budget):
    # Validate the separation of the two datasets. Old data remains read-only.
    if legacy['keys'] & store.valid.keys():
        raise ValueError('New journal overlaps the read-only legacy archive')
    counts = scheduler.counts()
    scheduler.refresh()
    coverage = []
    for r in BUCKETS:
        for p in scheduler.by_depth[r]:
            key = p['parent_id'], r
            previous = store.collections.get(key, {}).get('collection', {}).get('status')
            coverage.append(dict(parent_id=key[0], n=p['n'], r=r,
                complete=store.bucket_complete[key], captured=len(store.by_bucket.get(key, {})),
                legacy_cursor=legacy['cursors'].get(key,0), collection_status=previous or
                    ('LEGACY_PROVEN' if key in legacy['proven'] else 'NOT_STARTED'),
                parent_worker_s=scheduler.parent_spent[key[0]],
                parent_cap_exhausted=scheduler.parent_left(key[0]) <= .05))
    csv_file(out/'parent_depth_coverage.csv', coverage, ('parent_id','n','r','complete','captured','legacy_cursor',
             'collection_status','parent_worker_s','parent_cap_exhausted'))
    csv_file(out/'source_census.csv', enrolled['source_census'], ('original_instance_id','parent_id','fingerprint',
             'family','n','catalog_split','frozen_split','enrolled','reason','frozen_assignments','aliases'))
    # An explicit manifest is safer than rewriting historical labels or presenting them as new measurements.
    union = dict(schema=SCHEMA, legacy=legacy['manifest'], new=dict(directory='.',
        ledger_sha256=a1.sha(out/CampaignStore.ledger),
        completed_file=COMPLETE, eligible_state_ids=sorted(store.valid)),
        total_unique=len(legacy['keys'])+len(store.valid), training_status='PENDING_E11_REVIEW')
    shared.durable_save(out/'training_union_manifest.json', union)
    result = dict(status=status, **describe(enrolled, parents, legacy), new_complete=len(store.valid), completed=len(store.valid),
                  new_by_r=dict(Counter(row['r'] for row in store.valid.values())),
                  combined_target_counts=dict(counts), combined_eligible_labels=union['total_unique'],
                  censored=len(store.records[CENSORED]), quarantined=len(store.records[QUARANTINE]),
                  worker_seconds_by_r=dict(scheduler.spent), waterline=next(iter(scheduler.quotas.values())),
                  parent_caps_exhausted=sum(scheduler.parent_left(p['parent_id']) <= .05 for p in parents),
                  invocation_wall_s=budget.clock()-budget.start, training_status='PENDING_E11_REVIEW')
    shared.durable_save(out/'summary.json', result)
    return result


def refuse_conflicts():
    # Like PI, refuse simultaneous generation controllers, including router timing.
    for proc in psutil.process_iter(('pid', 'name', 'cmdline'), ad_value=None):
        if proc.pid == os.getpid():
            continue
        name = (proc.info['name'] or '').lower()
        cmd = proc.info['cmdline'] or []
        scripts = [Path(arg).name.lower() for arg in cmd if arg.lower().endswith('.py')]
        if name.startswith('ssp_') or (name.startswith('python') and any(s.startswith((
                'run_pi_', 'pi_depth1_', 'run_pe_', 'run_router_', 'run_cbb.py',
                'run_branching_', 'run_graph_', 'run_initializer_', 'run_mlsb_', 'run_paper_pi_'))
                for s in scripts) and not any(flag in cmd for flag in ('--dry-run', 'status', 'report', '--help'))):
            raise ValueError(f'Another solver/generation campaign is active (PID {proc.pid}); stop it first')


def execute(args, began):
    refuse_conflicts()
    out = args.output_dir
    for directory in (out, *out.parents):
        if (directory/'label_commit.json').exists() or (directory != out and (directory/CampaignStore.ledger).exists()):
            raise ValueError(f'Output would modify another campaign: {directory}')
    with writer(out/'.campaign.lock'):
        # Lock the historical archive while scanning and collecting; never rewrite it.
        # The frozen hashes in the new manifest also detect later external changes.
        from contextlib import nullcontext
        with (writer(args.legacy_dir/'.campaign.lock') if args.legacy_dir.exists() else nullcontext()):
            path = out/'manifest.json'
            old = a1.read(path) if path.exists() else None
            if old is None and any(p.name not in {'.campaign.lock', 'budget.json'} for p in out.iterdir()):
                raise ValueError('New output directory is not empty')
            settings = config(args)
            if old is not None and old['config'] != settings:
                raise ValueError('Balanced configuration changed; use a separate output directory')
            budget = Budget(out/'budget.json', args.seconds, began=began,
                            reserve=expanded.reserve(args.seconds), per_invocation=True)
            invocation = uuid.uuid4().hex
            with budget:
                enrolled, parents, legacy = enrollment(args, budget.check)
                frozen = dict(inputs=enrolled['inputs'], parents=parents,
                              legacy=legacy['manifest'])
                if old and old['frozen'] != frozen:
                    raise ValueError('Frozen enrollment or legacy archive changed; use a new output directory')
                manifest = old or dict(config=settings, frozen=frozen, status='STARTING')
                shared.durable_save(path, manifest)
                shared.durable_save(out/'feature_schema.json', data.SCHEMA)
                store = CampaignStore(out, recover=True, check=budget.check)
                if legacy['keys'] & store.snapshots.keys():
                    raise ValueError('Balanced archive has duplicate legacy snapshots')
                store.external_keys = legacy['keys']
                scheduler = BalancedScheduler(parents, store, legacy, initial_waterline=args.initial_waterline)
                status, error = 'INTERRUPTED', None
                setup = budget.clock() - began
                try:
                    args.worker, native_configuration = expanded.worker_path(args, budget, out)
                    build = expanded.build_info(args.worker, native_configuration, budget)
                    previous = manifest.get('solver_build')
                    if previous:
                        # Same source and same binary within each new campaign.
                        comparable = lambda obj: {k:v for k,v in obj.items() if k != 'git_commit'}
                        if comparable(previous) != comparable(build):
                            raise ValueError('Native build differs from this balanced campaign; use a new output directory')
                        build = previous
                    manifest.update(solver_build=build, status='RUNNING')
                    shared.durable_save(path, manifest)
                    print(f'[PE balanced] {len(parents)} eligible generation originals; {len(legacy["keys"])} eligible historical labels; '
                          f'{args.workers} evaluators + 1 discovery; {args.hours:g} hours this invocation', file=sys.stderr, flush=True)
                    setup = budget.clock() - began
                    status = run(store, scheduler, budget, args, invocation, build)
                except shared.BudgetExpired:
                    status = 'TIME_BUDGET_REACHED'
                except KeyboardInterrupt:
                    status = 'INTERRUPTED'
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    status, error = 'FAILED', str(exc)
                budget.prepare_shutdown()
                if not store.poisoned:
                    store.commit(**{INVOCATIONS: [dict(invocation_id=invocation, reason=status, workers=args.workers,
                        setup_wall_s=setup, dispatch_wall_s=store.dispatch_s, archive_commit_wall_s=store.commit_s,
                        serialization_s=store.serialization_s, command=sys.argv)]})
                    scheduler = scheduler.rebuild()
                    result = summary(out, enrolled, parents, legacy, store, scheduler, status, budget)
                    manifest['summary'] = result
                manifest['status'] = status
                if error:
                    manifest['last_error'] = error
                else:
                    manifest.pop('last_error',None)
                shared.durable_save(path, manifest)
            print(json.dumps(dict(status=status, output_dir=str(out), summary=manifest.get('summary'))))
            if error:
                print(f'[PE balanced] {error}', file=sys.stderr)
            return 2 if error else 0


def main(argv=None):
    began = time.monotonic()
    args = parse(argv)
    if args.dry_run:
        enrolled, parents, legacy = enrollment(args)
        print(json.dumps(dict(status='DRY_RUN', **describe(enrolled, parents, legacy),
            config=config(args), output_dir=str(args.output_dir), workers=args.workers), indent=2))
        return 0
    try:
        return execute(args, began)
    except shared.BudgetExpired:
        print('[PE balanced] Time budget reached during setup', file=sys.stderr)
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f'[PE balanced] {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
